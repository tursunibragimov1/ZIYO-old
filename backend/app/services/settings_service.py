"""Admin-configurable settings stored in DB (fallback to .env defaults).

Supports numeric settings (credits, limits) as well as string/JSON settings
(webapp_url, runtime AI provider overrides, prompt presets).
"""
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.settings import AppSetting

settings = get_settings()

DEFAULTS: dict[str, int] = {
    "referral_reward_credits": settings.REFERRAL_REWARD_CREDITS,
    "referral_reward_premium_days": settings.REFERRAL_REWARD_PREMIUM_DAYS,
    "free_total_credits": settings.FREE_TOTAL_CREDITS,
    "premium_monthly_credits": settings.PREMIUM_MONTHLY_CREDITS,
    "essay_credits": settings.ESSAY_CREDITS,
    "presentation_credits": settings.PRESENTATION_CREDITS,
    "exam_credits": settings.EXAM_CREDITS,
    "tutor_credits": settings.TUTOR_CREDITS_PER_MSG,
    "subject_chat_credits": settings.SUBJECT_CHAT_CREDITS_PER_MSG,
    "max_referrals_per_user": settings.MAX_REFERRALS_PER_USER,
    "free_max_subjects": settings.FREE_MAX_SUBJECTS,
    "bot_free_credits": settings.BOT_FREE_CREDITS,
    "duel_reward_credits": 25,
    "flashcard_credits": 5,
    "diagram_credits": 10,
}

# Runtime string cache for quick sync access (e.g. webapp_url)
_STRING_CACHE: dict[str, str] = {}


async def get_setting(db: AsyncSession, key: str) -> int:
    row = (await db.execute(select(AppSetting).where(AppSetting.key == key))).scalar_one_or_none()
    if row is not None and isinstance(row.value, (int, float)):
        return int(row.value)
    return int(DEFAULTS.get(key, 0))


async def get_any_setting(db: AsyncSession, key: str, default: Any = None) -> Any:
    row = (await db.execute(select(AppSetting).where(AppSetting.key == key))).scalar_one_or_none()
    if row is not None and row.value is not None:
        return row.value
    return default


async def get_all_settings(db: AsyncSession) -> dict[str, int]:
    rows = (await db.execute(select(AppSetting))).scalars().all()
    out = dict(DEFAULTS)
    for r in rows:
        if isinstance(r.value, (int, float)):
            out[r.key] = int(r.value)
    return out


async def set_setting(db: AsyncSession, key: str, value: Any) -> None:
    row = (await db.execute(select(AppSetting).where(AppSetting.key == key))).scalar_one_or_none()
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    if key == "webapp_url" and isinstance(value, str):
        _STRING_CACHE["webapp_url"] = value.strip().rstrip("/")


def get_cached_webapp_url() -> str | None:
    import os
    for attr in ("WEBAPP_URL", "PUBLIC_URL", "RENDER_EXTERNAL_URL"):
        val = (os.environ.get(attr) or getattr(settings, attr, None) or "").strip()
        if val:
            if not val.startswith("http"):
                val = "https://" + val
            return val.rstrip("/")
    cached = _STRING_CACHE.get("webapp_url")
    if cached:
        return cached
    return None


async def hydrate_runtime_config(db: AsyncSession) -> None:
    """Load webapp_url + AI key/model/priority overrides from DB into runtime memory."""
    from app.services.ai.http_providers import set_runtime_overrides
    from app.services.ai.registry import set_runtime_priority

    webapp_url = await get_any_setting(db, "webapp_url")
    if isinstance(webapp_url, str) and webapp_url.strip():
        val = webapp_url.strip().rstrip("/")
        if not val.startswith("http"):
            val = "https://" + val
        _STRING_CACHE["webapp_url"] = val

    keys = await get_any_setting(db, "ai_keys_override")
    models = await get_any_setting(db, "ai_models_override")
    priority = await get_any_setting(db, "ai_priority_override")
    set_runtime_overrides(
        keys=keys if isinstance(keys, dict) else None,
        models=models if isinstance(models, dict) else None,
    )
    set_runtime_priority(priority if isinstance(priority, list) else None)
