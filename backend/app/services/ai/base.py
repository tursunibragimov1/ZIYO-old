"""AI provider adapter interface with multimodal vision support."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class QuotaExceeded(Exception):
    """Raised when a free-tier quota is exhausted -> fallback or task WAITING."""


class ProviderAuthError(Exception):
    """Raised when an API key is missing, invalid, or forbidden (401/403)."""


class ProviderModelError(Exception):
    """Raised when the requested model does not exist or is deprecated (404/400)."""


@dataclass
class AIResult:
    text: str
    provider: str
    ai_mode: str  # "real" | "demo"
    model: str = ""
    latency_ms: int = 0
    usage: dict = field(default_factory=dict)


class AIProvider(ABC):
    name: str = "base"
    ai_mode: str = "real"
    supports_vision: bool = False

    @abstractmethod
    async def generate_text(self, prompt: str, system: str = "", **kwargs) -> AIResult:
        ...

    async def analyze_image(
        self,
        image_bytes: bytes,
        mime_type: str,
        prompt: str,
        system: str = "",
        **kwargs,
    ) -> AIResult:
        raise NotImplementedError(f"{self.name} rasm tahlilini qo'llab-quvvatlamaydi")

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Default: no embeddings (keyword retrieval fallback in RAG)."""
        return [[0.0] for _ in texts]

    @abstractmethod
    def is_configured(self) -> bool:
        """True only if a real API key / local endpoint is actually set up."""
        ...

    def is_available(self) -> bool:
        return self.is_configured()

    def get_name(self) -> str:
        return self.name
