"""Shared text & vision generation router with smart cooldown, telemetry, and fallback.

- Tries configured real providers in priority order (Gemini, Groq, NVIDIA, OpenRouter, OpenAI, HuggingFace, DeepSeek, Ollama).
- Automatically skips providers currently in cooldown (unless all configured providers are in cooldown).
- Logs exact sanitized failures & latencies into memory telemetry + SystemLog/AIProviderStatus.
- If no real provider is configured and AI_ALLOW_DEMO=true -> DemoProvider (always labelled ai_mode="demo").
"""
import asyncio
import logging
import time
from datetime import datetime, UTC
from typing import Optional

from app.core.config import get_settings
from app.services.ai.base import AIResult, ProviderAuthError, QuotaExceeded
from app.services.ai.registry import get_all_providers, get_priority_order

logger = logging.getLogger("ziyo.ai.router")

# In-memory cooldown & live telemetry per provider
_COOLDOWN_UNTIL: dict[str, float] = {}
_TELEMETRY: dict[str, dict] = {}


def _record_telemetry(
    provider: str,
    ok: bool,
    model: str = "",
    latency_ms: int = 0,
    error: str | None = None,
) -> None:
    rec = _TELEMETRY.setdefault(
        provider,
        {"success_count": 0, "error_count": 0, "last_error": None, "last_model": None, "last_latency_ms": None, "last_checked": None},
    )
    rec["last_checked"] = datetime.now(UTC).isoformat()
    if ok:
        rec["success_count"] += 1
        rec["last_error"] = None
        rec["last_model"] = model
        rec["last_latency_ms"] = latency_ms
        _COOLDOWN_UNTIL.pop(provider, None)
    else:
        rec["error_count"] += 1
        rec["last_error"] = error
        rec["last_latency_ms"] = latency_ms


def get_runtime_telemetry() -> dict[str, dict]:
    now = time.time()
    out = {}
    for name, rec in _TELEMETRY.items():
        cd = _COOLDOWN_UNTIL.get(name, 0.0)
        out[name] = {
            **rec,
            "cooldown_seconds": max(0, int(cd - now)),
        }
    return out


def clear_cooldowns() -> None:
    _COOLDOWN_UNTIL.clear()


async def _persist_status(provider: str, ok: bool, model: str, latency_ms: int, error: str | None) -> None:
    try:
        from sqlalchemy import select
        from app.core.database import async_session_maker
        from app.models.learning import AIProviderStatus, SystemLog

        async with async_session_maker() as db:
            row = (await db.execute(
                select(AIProviderStatus).where(AIProviderStatus.provider_name == provider)
            )).scalar_one_or_none()
            now = datetime.now(UTC)
            if row is None:
                row = AIProviderStatus(
                    provider_name=provider,
                    is_available=ok,
                    active_model=model or None,
                    latency_ms=latency_ms or None,
                    success_count=1 if ok else 0,
                    error_count=0 if ok else 1,
                    last_checked=now,
                    error_message=error,
                )
                db.add(row)
            else:
                row.is_available = ok
                if model:
                    row.active_model = model
                if latency_ms:
                    row.latency_ms = latency_ms
                if ok:
                    row.success_count = (row.success_count or 0) + 1
                    row.error_message = None
                else:
                    row.error_count = (row.error_count or 0) + 1
                    row.error_message = (error or "")[:1000]
                row.last_checked = now
            if not ok and error:
                db.add(SystemLog(level="warning", message=f"AI fallback [{provider}]: {error[:500]}", context={"provider": provider}))
            await db.commit()
    except Exception:
        # Telemetry must never crash generation
        pass


_PERSIST_TASKS: set[asyncio.Task] = set()


def _schedule_persist(provider: str, ok: bool, model: str, latency_ms: int, error: str | None) -> None:
    try:
        loop = asyncio.get_running_loop()
        task = loop.create_task(_persist_status(provider, ok, model, latency_ms, error))
        _PERSIST_TASKS.add(task)
        task.add_done_callback(_PERSIST_TASKS.discard)
    except RuntimeError:
        pass


async def flush_telemetry() -> None:
    if _PERSIST_TASKS:
        await asyncio.gather(*list(_PERSIST_TASKS), return_exceptions=True)


async def generate_text(
    prompt: str,
    system: str = "",
    preferred_provider: Optional[str] = None,
    **kwargs,
) -> AIResult:
    settings = get_settings()
    providers = get_all_providers()
    order = get_priority_order()
    if preferred_provider and preferred_provider in providers and preferred_provider != "demo":
        order = [preferred_provider] + [p for p in order if p != preferred_provider]

    configured: list[str] = []
    for name in order:
        p = providers.get(name)
        if p and p.is_configured():
            configured.append(name)

    if not configured:
        if settings.AI_ALLOW_DEMO:
            return await providers["demo"].generate_text(prompt, system=system)
        raise RuntimeError(
            "Hech qanday AI provayder sozlanmagan. Env da GEMINI_API_KEY / GROQ_API_KEY / "
            "NVIDIA_API_KEY / OPENAI_API_KEY / OPENROUTER_API_KEY dan birini sozlang."
        )

    now = time.time()
    active = [n for n in configured if _COOLDOWN_UNTIL.get(n, 0.0) <= now]
    # If all configured providers are cooling down, still try them sorted by earliest cooldown
    candidates = active if active else sorted(configured, key=lambda n: _COOLDOWN_UNTIL.get(n, 0.0))

    errors: list[str] = []
    for name in candidates:
        p = providers[name]
        try:
            res = await p.generate_text(prompt, system=system, **kwargs)
            _record_telemetry(name, ok=True, model=res.model, latency_ms=res.latency_ms)
            _schedule_persist(name, True, res.model, res.latency_ms, None)
            return res
        except ProviderAuthError as e:
            err = str(e)
            logger.warning("AI provider auth error [%s]: %s", name, err)
            _COOLDOWN_UNTIL[name] = time.time() + 180
            _record_telemetry(name, ok=False, error=err)
            _schedule_persist(name, False, "", 0, err)
            errors.append(err)
        except QuotaExceeded as e:
            err = str(e)
            logger.warning("AI provider quota/rate [%s]: %s", name, err)
            _COOLDOWN_UNTIL[name] = time.time() + 45
            _record_telemetry(name, ok=False, error=err)
            _schedule_persist(name, False, "", 0, err)
            errors.append(err)
        except Exception as e:
            err = f"{name}: {type(e).__name__}: {str(e)[:180]}"
            logger.warning("AI provider error [%s]: %s", name, err)
            _COOLDOWN_UNTIL[name] = time.time() + 20
            _record_telemetry(name, ok=False, error=err)
            _schedule_persist(name, False, "", 0, err)
            errors.append(err)

    raise QuotaExceeded(" | ".join(errors[-3:]))


async def analyze_image(
    image_bytes: bytes,
    mime_type: str,
    prompt: str,
    system: str = "",
    **kwargs,
) -> AIResult:
    """Try vision-capable configured providers (Gemini -> Groq -> OpenAI -> OpenRouter)."""
    settings = get_settings()
    providers = get_all_providers()
    order = get_priority_order()
    vision_candidates = [
        n for n in order
        if providers.get(n) and providers[n].is_configured() and getattr(providers[n], "supports_vision", False)
    ]
    if not vision_candidates:
        if settings.AI_ALLOW_DEMO:
            return await providers["demo"].generate_text(
                f"[Rasm tahlili DEMO] {prompt}", system=system
            )
        raise RuntimeError("Rasm tahlili uchun Vision AI provayder (Gemini / Groq / OpenAI / OpenRouter) sozlanmagan.")

    errors: list[str] = []
    for name in vision_candidates:
        p = providers[name]
        try:
            res = await p.analyze_image(image_bytes, mime_type, prompt, system=system, **kwargs)
            _record_telemetry(name, ok=True, model=res.model, latency_ms=res.latency_ms)
            _schedule_persist(name, True, res.model, res.latency_ms, None)
            return res
        except Exception as e:
            err = f"{name} vision: {str(e)[:180]}"
            logger.warning("Vision fallback error [%s]: %s", name, err)
            _record_telemetry(name, ok=False, error=err)
            _schedule_persist(name, False, "", 0, err)
            errors.append(err)
    raise QuotaExceeded(" | ".join(errors[-3:]))


async def probe_provider(provider_name: str) -> dict:
    """Live diagnostic ping for a single provider (used in Admin Command Matrix)."""
    providers = get_all_providers()
    p = providers.get(provider_name)
    if p is None:
        return {"provider": provider_name, "ok": False, "error": "Topilmadi"}
    if provider_name == "demo":
        return {"provider": "demo", "ok": True, "model": "template-v1", "latency_ms": 1}
    if not p.is_configured():
        return {"provider": provider_name, "ok": False, "configured": False, "error": "API kalit kiritilmagan"}
    t0 = time.perf_counter()
    try:
        res = await p.generate_text("Reply with one word: OK", system="Respond concisely.", temperature=0.0, max_tokens=16)
        ms = res.latency_ms or int((time.perf_counter() - t0) * 1000)
        _record_telemetry(provider_name, ok=True, model=res.model, latency_ms=ms)
        await _persist_status(provider_name, True, res.model, ms, None)
        return {"provider": provider_name, "ok": True, "configured": True, "model": res.model, "latency_ms": ms}
    except Exception as e:
        ms = int((time.perf_counter() - t0) * 1000)
        err = str(e)[:240]
        _record_telemetry(provider_name, ok=False, latency_ms=ms, error=err)
        await _persist_status(provider_name, False, "", ms, err)
        return {"provider": provider_name, "ok": False, "configured": True, "latency_ms": ms, "error": err}
