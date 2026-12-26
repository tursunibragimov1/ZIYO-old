"""Provider registry: orders real providers by priority, handles demo fallback and telemetry."""
from app.core.config import get_settings
from app.services.ai.base import AIProvider
from app.services.ai.demo import DemoProvider
from app.services.ai.http_providers import (
    DeepSeekProvider,
    GeminiProvider,
    GroqProvider,
    HuggingFaceProvider,
    NvidiaProvider,
    OllamaProvider,
    OpenAIProvider,
    OpenRouterProvider,
)

_PROVIDERS: dict[str, AIProvider] = {
    "gemini": GeminiProvider(),
    "groq": GroqProvider(),
    "nvidia": NvidiaProvider(),
    "openai": OpenAIProvider(),
    "openrouter": OpenRouterProvider(),
    "huggingface": HuggingFaceProvider(),
    "deepseek": DeepSeekProvider(),
    "ollama": OllamaProvider(),
    "demo": DemoProvider(),
}

_RUNTIME_PRIORITY: list[str] = []


def set_runtime_priority(priority: list[str] | None) -> None:
    _RUNTIME_PRIORITY.clear()
    if priority:
        for p in priority:
            name = str(p).strip().lower()
            if name in _PROVIDERS and name != "demo" and name not in _RUNTIME_PRIORITY:
                _RUNTIME_PRIORITY.append(name)


def get_priority_order() -> list[str]:
    settings = get_settings()
    base = _RUNTIME_PRIORITY or list(settings.AI_PROVIDER_PRIORITY)
    out = []
    for name in base:
        if name in _PROVIDERS and name != "demo" and name not in out:
            out.append(name)
    for name in _PROVIDERS:
        if name != "demo" and name not in out:
            out.append(name)
    return out


def get_all_providers() -> dict[str, AIProvider]:
    return dict(_PROVIDERS)


def get_provider() -> AIProvider:
    settings = get_settings()
    for name in get_priority_order():
        p = _PROVIDERS.get(name)
        if p and p.is_configured():
            return p
    if settings.AI_ALLOW_DEMO:
        return _PROVIDERS["demo"]
    raise RuntimeError(
        "Hech qanday AI provayder sozlanmagan. Env da GEMINI_API_KEY / GROQ_API_KEY / "
        "NVIDIA_API_KEY / OPENAI_API_KEY / OPENROUTER_API_KEY dan birini sozlang."
    )


def provider_statuses() -> list[dict]:
    order = get_priority_order()
    out = []
    for idx, name in enumerate(order):
        p = _PROVIDERS[name]
        masked = p.masked_key() if hasattr(p, "masked_key") else None
        models = p.get_models() if hasattr(p, "get_models") else []
        out.append({
            "provider": name,
            "priority": idx + 1,
            "ai_mode": p.ai_mode,
            "configured": p.is_configured(),
            "supports_vision": getattr(p, "supports_vision", False),
            "masked_key": masked,
            "models": models,
            "is_demo": False,
        })
    demo = _PROVIDERS["demo"]
    out.append({
        "provider": "demo",
        "priority": len(order) + 1,
        "ai_mode": demo.ai_mode,
        "configured": True,
        "supports_vision": False,
        "masked_key": None,
        "models": ["template-v1"],
        "is_demo": True,
    })
    return out
