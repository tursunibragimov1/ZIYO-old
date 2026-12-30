"""Real multi-provider HTTP adapters with multi-key rotation, model fallback, and Vision AI.

Supported providers:
- Gemini (GEMINI_API_KEY / GOOGLE_API_KEY) + Vision
- Groq (GROQ_API_KEY) + Llama 4 Scout Vision
- NVIDIA NIM (NVIDIA_API_KEY / NVAPI_KEY)
- OpenAI / ChatGPT (OPENAI_API_KEY) + Vision
- OpenRouter (OPENROUTER_API_KEY) + Vision
- HuggingFace Router (HUGGINGFACE_API_KEY / HF_TOKEN)
- DeepSeek (DEEPSEEK_API_KEY)
- Ollama (OLLAMA_BASE_URL — explicit only)
"""
import base64
import logging
import os
import re
import time
from typing import Optional

import httpx

from app.core.config import get_settings
from app.services.ai.base import (
    AIProvider,
    AIResult,
    ProviderAuthError,
    ProviderModelError,
    QuotaExceeded,
)

logger = logging.getLogger("ziyo.ai")

# Runtime overrides set by Admin UI (stored in DB, hydrated on startup/update)
_RUNTIME_KEYS: dict[str, str] = {}
_RUNTIME_MODELS: dict[str, str] = {}

# Gemini model discovery cache: {"models": [...], "expires_at": float}
_GEMINI_DISCOVERY_CACHE: dict[str, object] = {}
_GEMINI_DISCOVERY_TTL = 24 * 60 * 60
_GEMINI_EXCLUDE_HINTS = (
    "embed", "rerank", "whisper", "tts", "image", "moderation", "guard",
    "vision-only", "native-audio", "audio", "live", "veo", "nano-banana",
    "learnlm", "aqa",
)
_GEMINI_MODEL_PREFERENCE = (
    "3.8-flash", "3.6-flash", "3.5-flash-lite", "3.1-flash-lite", "2.5-flash-lite",
    "2.5-flash", "3.8", "3.6", "flash-lite", "flash", "2.5-pro", "3.1-pro", "3.8-pro",
)


def set_runtime_overrides(keys: dict[str, str] | None = None, models: dict[str, str] | None = None) -> None:
    if keys is not None:
        _RUNTIME_KEYS.clear()
        for k, v in keys.items():
            if v and str(v).strip():
                _RUNTIME_KEYS[k.lower()] = str(v).strip()
    if models is not None:
        _RUNTIME_MODELS.clear()
        for k, v in models.items():
            if v and str(v).strip():
                _RUNTIME_MODELS[k.lower()] = str(v).strip()


def _sanitize_error(msg: str) -> str:
    """Strip any accidental API key strings from error messages before logging/display."""
    msg = re.sub(r"AIza[0-9A-Za-z\-_]{20,}", "[REDACTED_KEY]", msg)
    msg = re.sub(r"(sk-|gsk_|nvapi-|hf_)[0-9A-Za-z\-_]{10,}", "[REDACTED_KEY]", msg)
    msg = re.sub(r"key=[^&\s]+", "key=[REDACTED]", msg)
    return msg[:320]


def _rank_gemini_models(names: list[str]) -> list[str]:
    """Keep text-chat Gemini models and rank strongest Flash first."""
    kept: list[str] = []
    for raw in names:
        name = str(raw or "").strip().lower()
        if name.startswith("models/"):
            name = name[len("models/"):]
        if not name.startswith("gemini-") or name in kept:
            continue
        if any(hint in name for hint in _GEMINI_EXCLUDE_HINTS):
            continue
        kept.append(name)

    def _rank(model: str) -> tuple[int, int]:
        for idx, pref in enumerate(_GEMINI_MODEL_PREFERENCE):
            if pref in model:
                return (0, idx)
        return (1, 0)

    ranked: list[str] = []
    for model in sorted(kept, key=_rank):
        ranked.append(model)
    return ranked


async def _discover_gemini_models(api_key: str, *, force: bool = False) -> list[str]:
    """Fetch the models this Gemini key can use (cached 24h). Key goes in a header only."""
    now = time.time()
    cached = _GEMINI_DISCOVERY_CACHE.get("models")
    expires_at = float(_GEMINI_DISCOVERY_CACHE.get("expires_at") or 0)
    if not force and isinstance(cached, list) and expires_at > now:
        return list(cached)
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
                headers={"x-goog-api-key": api_key},
            )
        if resp.status_code >= 400:
            return list(cached) if isinstance(cached, list) else []
        data = resp.json()
        names: list[str] = []
        for item in data.get("models") or []:
            methods = item.get("supportedGenerationMethods") or []
            if methods and "generateContent" not in methods:
                continue
            names.append(str(item.get("name") or ""))
        ranked = _rank_gemini_models(names)
        if ranked:
            _GEMINI_DISCOVERY_CACHE["models"] = ranked
            _GEMINI_DISCOVERY_CACHE["expires_at"] = now + _GEMINI_DISCOVERY_TTL
            return list(ranked)
    except Exception:
        pass
    return list(cached) if isinstance(cached, list) else []


def _split_keys(raw: Optional[str]) -> list[str]:
    if not raw:
        return []
    parts = [p.strip() for p in re.split(r"[,;\n]+", raw) if p.strip()]
    # Filter obvious placeholder strings
    return [
        p for p in parts
        if not p.lower().startswith(("your_", "change-me", "xxx", "<"))
    ]


def _resolve_keys(provider: str, *env_attrs: str) -> list[str]:
    settings = get_settings()
    found: list[str] = []
    if provider in _RUNTIME_KEYS:
        found.extend(_split_keys(_RUNTIME_KEYS[provider]))
    for attr in env_attrs:
        val = os.environ.get(attr) or getattr(settings, attr, None)
        for k in _split_keys(val):
            if k not in found:
                found.append(k)
    return found


def _resolve_models(provider: str, setting_attr: str, defaults: list[str]) -> list[str]:
    settings = get_settings()
    models: list[str] = []
    if provider in _RUNTIME_MODELS:
        models.append(_RUNTIME_MODELS[provider])
    configured = os.environ.get(setting_attr) or getattr(settings, setting_attr, None)
    if configured and configured.strip() and configured.strip() not in models:
        models.append(configured.strip())
    for d in defaults:
        if d not in models:
            models.append(d)
    return models


def _raise_for_status(resp: httpx.Response, provider: str) -> None:
    code = resp.status_code
    if code < 400:
        return
    body = _sanitize_error(resp.text or "")
    low = body.lower()
    if code == 429 or "rate limit" in low or "quota" in low or "resource_exhausted" in low or "too many requests" in low:
        raise QuotaExceeded(f"{provider} ({code}): limit/kvota tugadi — {body[:160]}")
    if code in (401, 403) or "invalid api key" in low or "unauthorized" in low:
        raise ProviderAuthError(f"{provider} ({code}): API kalit xato yoki ruxsat yo'q — {body[:160]}")
    if code == 404 or "model" in low and ("not found" in low or "does not exist" in low or "deprecated" in low):
        raise ProviderModelError(f"{provider} ({code}): model topilmadi — {body[:160]}")
    if code == 402 or "insufficient" in low or "balance" in low or "credit" in low:
        raise QuotaExceeded(f"{provider} ({code}): balans/kredit tugagan — {body[:160]}")
    raise RuntimeError(f"{provider} HTTP {code}: {body[:200]}")


async def _openai_compatible_chat(
    *,
    provider: str,
    url: str,
    api_key: str,
    model: str,
    prompt: str,
    system: str = "",
    temperature: float = 0.7,
    max_tokens: int = 2048,
    extra_headers: dict | None = None,
    timeout: float = 65.0,
    image_bytes: bytes | None = None,
    mime_type: str = "image/jpeg",
) -> AIResult:
    messages: list[dict] = []
    if system:
        messages.append({"role": "system", "content": system})
    if image_bytes is not None:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        messages.append({
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
            ],
        })
    else:
        messages.append({"role": "user", "content": prompt})

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, headers=headers, json=payload)
    latency_ms = int((time.perf_counter() - t0) * 1000)
    _raise_for_status(resp, provider)
    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError(f"{provider}: bo'sh javob qaytdi")
    text = (choices[0].get("message") or {}).get("content") or ""
    if not text.strip():
        raise RuntimeError(f"{provider}: matn bo'sh")
    return AIResult(
        text=text.strip(),
        provider=provider,
        ai_mode="real",
        model=model,
        latency_ms=latency_ms,
        usage=data.get("usage") or {},
    )


class _MultiKeyMixin:
    name: str = "base"
    env_attrs: tuple[str, ...] = ()
    model_attr: str = ""
    default_models: list[str] = []

    def get_keys(self) -> list[str]:
        return _resolve_keys(self.name, *self.env_attrs)

    def get_models(self) -> list[str]:
        return _resolve_models(self.name, self.model_attr, self.default_models)

    def is_configured(self) -> bool:
        return bool(self.get_keys())

    def masked_key(self) -> str | None:
        keys = self.get_keys()
        if not keys:
            return None
        k = keys[0]
        if len(k) <= 8:
            return "****"
        return f"{k[:4]}…{k[-4:]}" + (f" (+{len(keys)-1})" if len(keys) > 1 else "")


class GeminiProvider(_MultiKeyMixin, AIProvider):
    name = "gemini"
    supports_vision = True
    env_attrs = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
    model_attr = "GEMINI_MODEL"
    default_models = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-2.5-flash"]

    async def _call(
        self,
        api_key: str,
        model: str,
        prompt: str,
        system: str = "",
        image_bytes: bytes | None = None,
        mime_type: str = "image/jpeg",
        temperature: float = 0.7,
    ) -> AIResult:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        parts: list[dict] = [{"text": prompt}]
        if image_bytes is not None:
            parts.append({
                "inline_data": {
                    "mime_type": mime_type,
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }
            })
        body: dict = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": 4096},
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=65.0) as client:
            resp = await client.post(url, headers={"x-goog-api-key": api_key}, json=body)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        _raise_for_status(resp, self.name)
        data = resp.json()
        cands = data.get("candidates") or []
        if not cands:
            raise RuntimeError("gemini: javob nomzodlari bo'sh")
        cand_parts = (cands[0].get("content") or {}).get("parts") or []
        text = "\n".join(p.get("text", "") for p in cand_parts if p.get("text")).strip()
        if not text:
            raise RuntimeError("gemini: bo'sh matn qaytdi")
        return AIResult(
            text=text,
            provider=self.name,
            ai_mode="real",
            model=model,
            latency_ms=latency_ms,
            usage=data.get("usageMetadata") or {},
        )

    async def generate_text(self, prompt: str, system: str = "", **kwargs) -> AIResult:
        return await self._try_keys_models(prompt=prompt, system=system, **kwargs)

    async def analyze_image(
        self, image_bytes: bytes, mime_type: str, prompt: str, system: str = "", **kwargs
    ) -> AIResult:
        return await self._try_keys_models(
            prompt=prompt, system=system, image_bytes=image_bytes, mime_type=mime_type, **kwargs
        )

    async def _try_keys_models(self, **kwargs) -> AIResult:
        keys = self.get_keys()
        configured_models = self.get_models()
        last_err: Exception | None = None
        for key in keys:
            tried: list[str] = []
            # 1) Configured model first, then discovery. Discovery is called only
            #    when a model is rejected or the configured list runs out.
            queue = list(configured_models)
            discovered_loaded = False
            while queue or not discovered_loaded:
                if not queue:
                    discovered_loaded = True
                    try:
                        found = await _discover_gemini_models(key)
                    except Exception:
                        found = []
                    queue.extend(m for m in found if m not in tried)
                    if not queue:
                        break
                model = queue.pop(0)
                if model in tried:
                    continue
                tried.append(model)
                try:
                    return await self._call(api_key=key, model=model, **kwargs)
                except ProviderModelError as e:
                    last_err = e
                    continue
                except QuotaExceeded as e:
                    last_err = e
                    break  # key quota hit -> try next key
                except Exception as e:
                    last_err = e
                    continue
        if last_err:
            raise last_err
        raise ProviderAuthError("gemini: kalit sozlanmagan")


class _OpenAICompatProvider(_MultiKeyMixin, AIProvider):
    endpoint: str = ""
    vision_models: list[str] = []
    extra_headers: dict = {}
    timeout: float = 65.0

    async def _try_keys_models(
        self,
        prompt: str,
        system: str = "",
        image_bytes: bytes | None = None,
        mime_type: str = "image/jpeg",
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **kwargs,
    ) -> AIResult:
        keys = self.get_keys()
        models = self.vision_models if (image_bytes is not None and self.vision_models) else self.get_models()
        last_err: Exception | None = None
        for key in keys:
            for model in models:
                try:
                    return await _openai_compatible_chat(
                        provider=self.name,
                        url=self.endpoint,
                        api_key=key,
                        model=model,
                        prompt=prompt,
                        system=system,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        extra_headers=self.extra_headers,
                        timeout=self.timeout,
                        image_bytes=image_bytes,
                        mime_type=mime_type,
                    )
                except ProviderModelError as e:
                    last_err = e
                    continue
                except QuotaExceeded as e:
                    last_err = e
                    break
                except Exception as e:
                    last_err = e
                    continue
        if last_err:
            raise last_err
        raise ProviderAuthError(f"{self.name}: kalit sozlanmagan")

    async def generate_text(self, prompt: str, system: str = "", **kwargs) -> AIResult:
        return await self._try_keys_models(prompt=prompt, system=system, **kwargs)

    async def analyze_image(
        self, image_bytes: bytes, mime_type: str, prompt: str, system: str = "", **kwargs
    ) -> AIResult:
        if not self.supports_vision:
            raise NotImplementedError(f"{self.name} rasm tahlilini qo'llab-quvvatlamaydi")
        return await self._try_keys_models(
            prompt=prompt, system=system, image_bytes=image_bytes, mime_type=mime_type, **kwargs
        )


class GroqProvider(_OpenAICompatProvider):
    name = "groq"
    supports_vision = True
    env_attrs = ("GROQ_API_KEY",)
    model_attr = "GROQ_MODEL"
    default_models = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "gemma2-9b-it"]
    vision_models = ["meta-llama/llama-4-scout-17b-16e-instruct"]
    endpoint = "https://api.groq.com/openai/v1/chat/completions"


class NvidiaProvider(_OpenAICompatProvider):
    name = "nvidia"
    supports_vision = False
    env_attrs = ("NVIDIA_API_KEY", "NVAPI_KEY")
    model_attr = "NVIDIA_MODEL"
    default_models = [
        "meta/llama-3.3-70b-instruct",
        "qwen/qwen2.5-72b-instruct",
        "nvidia/llama-3.1-nemotron-70b-instruct",
    ]
    endpoint = "https://integrate.api.nvidia.com/v1/chat/completions"
    timeout = 80.0


class OpenAIProvider(_OpenAICompatProvider):
    name = "openai"
    supports_vision = True
    env_attrs = ("OPENAI_API_KEY",)
    model_attr = "OPENAI_MODEL"
    default_models = ["gpt-4o-mini", "gpt-4.1-mini"]
    vision_models = ["gpt-4o-mini", "gpt-4.1-mini"]
    endpoint = "https://api.openai.com/v1/chat/completions"


class OpenRouterProvider(_OpenAICompatProvider):
    name = "openrouter"
    supports_vision = True
    env_attrs = ("OPENROUTER_API_KEY",)
    model_attr = "OPENROUTER_MODEL"
    default_models = [
        "meta-llama/llama-3.3-70b-instruct:free",
        "google/gemma-3-27b-it:free",
        "qwen/qwen-2.5-72b-instruct:free",
    ]
    vision_models = ["google/gemma-3-27b-it:free"]
    endpoint = "https://openrouter.ai/api/v1/chat/completions"
    extra_headers = {"HTTP-Referer": "https://ziyoplus.uz", "X-Title": "ZIYO+ Platform"}


class HuggingFaceProvider(_OpenAICompatProvider):
    name = "huggingface"
    supports_vision = False
    env_attrs = ("HUGGINGFACE_API_KEY", "HF_TOKEN")
    model_attr = "HUGGINGFACE_MODEL"
    default_models = [
        "meta-llama/Llama-3.1-8B-Instruct",
        "Qwen/Qwen2.5-72B-Instruct",
    ]
    endpoint = "https://router.huggingface.co/v1/chat/completions"
    timeout = 90.0


class DeepSeekProvider(_OpenAICompatProvider):
    name = "deepseek"
    supports_vision = False
    env_attrs = ("DEEPSEEK_API_KEY",)
    model_attr = "DEEPSEEK_MODEL"
    default_models = ["deepseek-chat"]
    endpoint = "https://api.deepseek.com/chat/completions"


class OllamaProvider(AIProvider):
    name = "ollama"
    supports_vision = False

    def is_configured(self) -> bool:
        settings = get_settings()
        base = (os.environ.get("OLLAMA_BASE_URL") or settings.OLLAMA_BASE_URL or "").strip()
        return bool(base)

    def masked_key(self) -> str | None:
        settings = get_settings()
        base = (os.environ.get("OLLAMA_BASE_URL") or settings.OLLAMA_BASE_URL or "").strip()
        return base or None

    def get_models(self) -> list[str]:
        settings = get_settings()
        return [os.environ.get("OLLAMA_MODEL") or settings.OLLAMA_MODEL]

    async def generate_text(self, prompt: str, system: str = "", **kwargs) -> AIResult:
        settings = get_settings()
        base = (os.environ.get("OLLAMA_BASE_URL") or settings.OLLAMA_BASE_URL or "").strip()
        if not base:
            raise ProviderAuthError("ollama: OLLAMA_BASE_URL sozlanmagan")
        url = base.rstrip("/") + "/api/generate"
        model = self.get_models()[0]
        payload = {"model": model, "prompt": prompt, "stream": False}
        if system:
            payload["system"] = system
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(url, json=payload)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        _raise_for_status(resp, self.name)
        data = resp.json()
        return AIResult(
            text=data.get("response", ""),
            provider=self.name,
            ai_mode="real",
            model=model,
            latency_ms=latency_ms,
        )
