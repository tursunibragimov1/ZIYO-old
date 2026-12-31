"""Resolve the real Telegram bot username for referral / share links.

The env var TELEGRAM_BOT_USERNAME can be empty or wrong. When the bot starts,
it saves the real @username from Telegram getMe into app settings. Links use
that value first, so tapping a referral link always opens the real bot.
"""
import logging

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import async_session_maker
from app.models.settings import AppSetting

logger = logging.getLogger("ziyo.bot_links")
settings = get_settings()

_RUNTIME_USERNAME: str | None = None
SETTING_KEY = "bot_username"
DEFAULT_BOT_USERNAME = "B1limdonai2_bot"


def _clean(value: str | None) -> str:
    raw = (value or "").strip()
    for prefix in ("https://t.me/", "http://t.me/", "t.me/", "@"):
        if raw.lower().startswith(prefix):
            raw = raw[len(prefix):]
    return raw.strip("/").split("?")[0].strip()


def set_bot_username(username: str | None) -> None:
    global _RUNTIME_USERNAME
    clean = _clean(username)
    if clean:
        _RUNTIME_USERNAME = clean


def get_cached_bot_username() -> str:
    """Sync fast path for places that have no DB session (share dicts)."""
    if _RUNTIME_USERNAME:
        return _RUNTIME_USERNAME
    env = _clean(settings.TELEGRAM_BOT_USERNAME)
    return env or DEFAULT_BOT_USERNAME


async def _fetch_me_username() -> str | None:
    token = (settings.TELEGRAM_BOT_TOKEN or "").strip()
    if not token:
        return None
    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get(f"https://api.telegram.org/bot{token}/getMe")
            data = resp.json()
        if data.get("ok"):
            return _clean(((data.get("result") or {}).get("username")) or "")
    except Exception as e:  # noqa: BLE001
        logger.warning("getMe orqali bot username olinmadi: %s", e)
    return None


async def save_bot_username_db(username: str) -> None:
    """Store the real bot username so the web process uses the same one."""
    clean = _clean(username)
    if not clean:
        return
    set_bot_username(clean)
    try:
        async with async_session_maker() as db:
            row = (await db.execute(
                select(AppSetting).where(AppSetting.key == SETTING_KEY)
            )).scalar_one_or_none()
            if row is None:
                db.add(AppSetting(key=SETTING_KEY, value=clean))
            else:
                row.value = clean
            await db.commit()
    except Exception as e:  # noqa: BLE001
        logger.debug("bot_username saqlanmadi: %s", e)


async def get_bot_username(db=None) -> str:
    """Return the correct bot username: runtime -> DB -> getMe -> env."""
    global _RUNTIME_USERNAME
    if _RUNTIME_USERNAME:
        return _RUNTIME_USERNAME

    async def _read_db(session) -> str | None:
        try:
            row = (await session.execute(
                select(AppSetting).where(AppSetting.key == SETTING_KEY)
            )).scalar_one_or_none()
            val = _clean(row.value) if row is not None and isinstance(row.value, str) else ""
            return val or None
        except Exception:
            return None

    if db is not None:
        val = await _read_db(db)
        if val:
            set_bot_username(val)
            return val

    fetched = await _fetch_me_username()
    if fetched:
        set_bot_username(fetched)
        await save_bot_username_db(fetched)
        return fetched

    env = _clean(settings.TELEGRAM_BOT_USERNAME)
    return env or DEFAULT_BOT_USERNAME
