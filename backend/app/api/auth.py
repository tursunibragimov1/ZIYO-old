"""Auth endpoints: register, login, refresh, me, telegram link & cryptographic WebApp initData verification."""
import hashlib
import hmac
import json
import time
from datetime import datetime, UTC
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import create_access_token, create_refresh_token, get_password_hash, verify_password, verify_token
from app.models.user import User, UserRole
from app.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TelegramAuthRequest,
    TelegramWebAppAuthRequest,
    TokenResponse,
    UserOut,
    UserUpdate,
)
from app.services import referral as referral_service, settings_service

settings = get_settings()
router = APIRouter(prefix="/auth", tags=["Auth"])


def _tokens(user: User) -> TokenResponse:
    role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
    tier_val = user.tier.value if hasattr(user.tier, "value") else str(user.tier)
    return TokenResponse(
        access_token=create_access_token(str(user.id), user.email, role_val, tier_val),
        refresh_token=create_refresh_token(str(user.id), user.email, role_val, tier_val),
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


def verify_telegram_webapp_init_data(init_data: str, bot_token: str, max_age_seconds: int = 86400 * 7) -> dict:
    """Verify Telegram WebApp initData using HMAC-SHA256 per official Telegram docs."""
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        raise ValueError("initData da hash yo'q")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    computed = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(computed, received_hash):
        raise ValueError("initData imzosi noto'g'ri")

    auth_date = int(pairs.get("auth_date") or 0)
    if auth_date and abs(time.time() - auth_date) > max_age_seconds:
        raise ValueError("initData muddati eskirgan")

    user_raw = pairs.get("user")
    if not user_raw:
        raise ValueError("initData da user ma'lumoti yo'q")
    return {
        "user": json.loads(user_raw),
        "start_param": pairs.get("start_param"),
    }


def _is_env_admin(telegram_id: str) -> bool:
    admin_tg = (settings.ADMIN_TELEGRAM_ID or "").strip()
    return bool(admin_tg) and str(telegram_id) == admin_tg


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)):
    existing = (await db.execute(select(User).where(User.email == payload.email))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Bu email allaqachon ro'yxatdan o'tgan")
    if payload.phone:
        by_phone = (await db.execute(select(User).where(User.phone == payload.phone))).scalar_one_or_none()
        if by_phone is not None:
            raise HTTPException(status_code=409, detail="Bu telefon allaqachon ro'yxatdan o'tgan")

    free_credits = await settings_service.get_setting(db, "free_total_credits")
    user = User(
        email=payload.email,
        phone=payload.phone,
        password_hash=get_password_hash(payload.password),
        full_name=payload.full_name,
        referral_code=referral_service.generate_referral_code(),
        credits=free_credits,
        mode=payload.mode or "simple",
        faculty=payload.faculty or "general",
        university=payload.university,
    )
    db.add(user)
    await db.flush()

    if payload.referral_code:
        referrer = await referral_service.resolve_referrer(db, payload.referral_code, user.id)
        if referrer is not None:
            user.referred_by_id = referrer.id

    await db.commit()
    await db.refresh(user)
    return _tokens(user)


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = (await db.execute(select(User).where(User.email == payload.email.lower()))).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email yoki parol noto'g'ri")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Akkaunt bloklangan")
    user.last_login_at = datetime.now(UTC)
    await db.commit()
    return _tokens(user)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(payload: RefreshRequest, db: AsyncSession = Depends(get_db)):
    data = verify_token(payload.refresh_token, "refresh")
    if data is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token yaroqsiz")
    user = (await db.execute(select(User).where(User.id == data.sub))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Foydalanuvchi topilmadi")
    return _tokens(user)


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
async def update_me(payload: UserUpdate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.phone is not None:
        user.phone = payload.phone
    if payload.mode is not None:
        user.mode = payload.mode
    if payload.faculty is not None:
        user.faculty = payload.faculty
    if payload.university is not None:
        user.university = payload.university
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/telegram", response_model=TokenResponse)
async def telegram_auth(payload: TelegramAuthRequest, db: AsyncSession = Depends(get_db)):
    """Link/create account by Telegram id (for trusted backend-to-backend use)."""
    user = (await db.execute(select(User).where(User.telegram_id == payload.telegram_id))).scalar_one_or_none()
    if user is None:
        free_credits = await settings_service.get_setting(db, "free_total_credits")
        user = User(
            email=f"tg_{payload.telegram_id}@telegram.local",
            password_hash=get_password_hash(f"tg-{payload.telegram_id}-{settings.SECRET_KEY[:8]}"),
            full_name=payload.full_name or payload.username or "Telegram foydalanuvchisi",
            referral_code=referral_service.generate_referral_code(),
            credits=free_credits,
            telegram_id=payload.telegram_id,
            role=UserRole.ADMIN if _is_env_admin(payload.telegram_id) else UserRole.USER,
        )
        db.add(user)
        await db.flush()
        if payload.referral_code:
            referrer = await referral_service.resolve_referrer(db, payload.referral_code, user.id)
            if referrer is not None:
                user.referred_by_id = referrer.id
    elif _is_env_admin(payload.telegram_id) and user.role != UserRole.ADMIN:
        user.role = UserRole.ADMIN
    await db.commit()
    await db.refresh(user)
    return _tokens(user)


@router.post("/telegram-webapp", response_model=TokenResponse)
async def telegram_webapp_auth(payload: TelegramWebAppAuthRequest, db: AsyncSession = Depends(get_db)):
    """Cryptographically verified Telegram Mini App authentication via initData."""
    bot_token = (settings.TELEGRAM_BOT_TOKEN or "").strip()
    if not bot_token:
        raise HTTPException(status_code=503, detail="TELEGRAM_BOT_TOKEN sozlanmagan")
    try:
        verified = verify_telegram_webapp_init_data(payload.init_data, bot_token)
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Telegram tekshiruvi xatosi: {e}")

    tg_user = verified["user"]
    tg_id = str(tg_user.get("id") or "").strip()
    if not tg_id:
        raise HTTPException(status_code=401, detail="Telegram ID topilmadi")

    full_name = " ".join(filter(None, [tg_user.get("first_name"), tg_user.get("last_name")])).strip()
    username = tg_user.get("username")
    start_param = payload.start_param or verified.get("start_param") or ""
    ref_code = None
    if start_param and not start_param.lower().startswith(("duel_", "pack_", "deck_")):
        ref_code = start_param

    user = (await db.execute(select(User).where(User.telegram_id == tg_id))).scalar_one_or_none()
    if user is None:
        free_credits = await settings_service.get_setting(db, "bot_free_credits")
        user = User(
            email=f"tg_{tg_id}@telegram.local",
            password_hash=get_password_hash(f"tg-{tg_id}-{settings.SECRET_KEY[:12]}"),
            full_name=full_name or username or "ZIYO+ Talabasi",
            referral_code=referral_service.generate_referral_code(),
            credits=free_credits,
            telegram_id=tg_id,
            role=UserRole.ADMIN if _is_env_admin(tg_id) else UserRole.USER,
            is_verified=True,
        )
        db.add(user)
        await db.flush()
        if ref_code:
            referrer = await referral_service.resolve_referrer(db, ref_code, user.id)
            if referrer is not None:
                user.referred_by_id = referrer.id
    else:
        if not user.is_active:
            raise HTTPException(status_code=403, detail="Akkaunt bloklangan")
        if full_name and user.full_name != full_name:
            user.full_name = full_name
        if _is_env_admin(tg_id) and user.role != UserRole.ADMIN:
            user.role = UserRole.ADMIN
        # Ilgari referalsiz kelgan foydalanuvchi endi referal havola orqali kelsa bog'laymiz
        if ref_code and user.referred_by_id is None:
            referrer = await referral_service.resolve_referrer(db, ref_code, user.id)
            if referrer is not None:
                user.referred_by_id = referrer.id
        user.last_login_at = datetime.now(UTC)

    await db.commit()
    await db.refresh(user)
    return _tokens(user)
