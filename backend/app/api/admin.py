"""Admin API: analytics, AI command matrix (probe/keys/priority/prompt lab),
users, services, settings, promo codes, Telegram broadcasts, logs, audit.
"""
from datetime import datetime, UTC, timedelta
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.core.database import get_db
from app.models.content import Document
from app.models.ecosystem import DuelChallenge, ExamReminder, FlashcardDeck, VisualDiagram
from app.models.learning import AdminAction, AIProviderStatus, Exam, SystemLog
from app.models.service import Service, Task, TaskStatus
from app.models.user import PromoCode, ReferralCampaign, ReferralReward, User, UserTier
from app.schemas.admin import AdminUserUpdate, CampaignCreate, PromoCreate, ServiceUpdate, SettingsUpdate
from app.schemas.auth import UserOut
from app.services import settings_service
from app.services.ai.generation import (
    clear_cooldowns,
    generate_text,
    get_runtime_telemetry,
    probe_provider,
)
from app.services.ai.registry import provider_statuses

router = APIRouter(prefix="/admin", tags=["Admin"])


class AIProviderConfigUpdate(BaseModel):
    keys: Optional[dict[str, str]] = None
    models: Optional[dict[str, str]] = None
    priority: Optional[list[str]] = None


class AIProviderTestRequest(BaseModel):
    provider: Optional[str] = None


class AIPromptTestRequest(BaseModel):
    provider: str
    prompt: str = Field(min_length=1, max_length=2000)
    system: str = ""


class BroadcastRequest(BaseModel):
    message: str = Field(min_length=2, max_length=3500)
    faculty: Optional[str] = None  # None = all, or medical/law/general/teacher/premium


class WebAppConfigUpdate(BaseModel):
    webapp_url: str = Field(min_length=8, max_length=500)


async def _audit(db: AsyncSession, admin: User, action: str, target_type: str, target_id: str, details: dict | None = None):
    db.add(AdminAction(admin_id=admin.id, action=action, target_type=target_type, target_id=str(target_id), details=details))


@router.get("/analytics")
async def analytics(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    total_users = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    active_users = (await db.execute(select(func.count()).select_from(User).where(User.is_active == True))).scalar_one()  # noqa: E712
    premium_users = (await db.execute(select(func.count()).select_from(User).where(User.tier == UserTier.PREMIUM))).scalar_one()
    total_tasks = (await db.execute(select(func.count()).select_from(Task))).scalar_one()
    succeeded_tasks = (await db.execute(select(func.count()).select_from(Task).where(Task.status == TaskStatus.SUCCEEDED))).scalar_one()
    failed_tasks = (await db.execute(select(func.count()).select_from(Task).where(Task.status == TaskStatus.FAILED))).scalar_one()
    total_docs = (await db.execute(select(func.count()).select_from(Document))).scalar_one()
    total_exams = (await db.execute(select(func.count()).select_from(Exam))).scalar_one()
    total_decks = (await db.execute(select(func.count()).select_from(FlashcardDeck))).scalar_one()
    total_duels = (await db.execute(select(func.count()).select_from(DuelChallenge))).scalar_one()
    total_diagrams = (await db.execute(select(func.count()).select_from(VisualDiagram))).scalar_one()
    total_reminders = (await db.execute(select(func.count()).select_from(ExamReminder))).scalar_one()

    fac_rows = (await db.execute(select(User.faculty, func.count()).group_by(User.faculty))).all()
    faculty_breakdown = {str(f or "general"): int(c) for f, c in fac_rows}

    top_referrers = (await db.execute(
        select(User.full_name, User.faculty, User.xp, User.credits, func.count(ReferralReward.id).label("rewards"))
        .outerjoin(ReferralReward, ReferralReward.referrer_id == User.id)
        .group_by(User.id)
        .order_by(func.count(ReferralReward.id).desc(), User.xp.desc())
        .limit(8)
    )).all()

    return {
        "total_users": int(total_users),
        "active_users": int(active_users),
        "premium_users": int(premium_users),
        "total_tasks": int(total_tasks),
        "succeeded_tasks": int(succeeded_tasks),
        "failed_tasks": int(failed_tasks),
        "total_docs": int(total_docs),
        "total_exams": int(total_exams),
        "total_decks": int(total_decks),
        "total_duels": int(total_duels),
        "total_diagrams": int(total_diagrams),
        "total_reminders": int(total_reminders),
        "faculty_breakdown": faculty_breakdown,
        "top_ambassadors": [
            {"name": n, "faculty": f, "xp": xp, "credits": cr, "rewards": int(rw)}
            for n, f, xp, cr, rw in top_referrers
        ],
        "webapp_url": settings_service.get_cached_webapp_url(),
    }


@router.get("/users")
async def list_users(
    admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
    search: Optional[str] = Query(default=None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    stmt = select(User)
    count_stmt = select(func.count()).select_from(User)
    if search:
        pattern = f"%{search.strip()}%"
        cond = (User.full_name.ilike(pattern)) | (User.email.ilike(pattern)) | (User.telegram_id.ilike(pattern))
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    total = (await db.execute(count_stmt)).scalar_one()
    rows = (await db.execute(stmt.order_by(User.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    return {"total": int(total), "items": [UserOut.model_validate(u).model_dump(mode="json") for u in rows]}


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: UUID, payload: AdminUserUpdate, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="Foydalanuvchi topilmadi")
    if payload.role is not None:
        user.role = payload.role
    if payload.tier is not None:
        user.tier = payload.tier
    if payload.credits is not None:
        user.credits = payload.credits
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.premium_days is not None:
        now = datetime.now(UTC)
        base = user.premium_until if (user.premium_until and user.premium_until > now) else now
        user.premium_until = base + timedelta(days=payload.premium_days)
        user.tier = "premium"
    await _audit(db, admin, "user.update", "user", user.id, payload.model_dump(exclude_none=True))
    await db.commit()
    await db.refresh(user)
    return user


@router.get("/services")
async def list_services(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Service).order_by(Service.slug))).scalars().all()
    return [{"id": str(s.id), "name": s.name, "slug": s.slug, "credit_cost": s.credit_cost,
             "tier_required": s.tier_required, "is_active": s.is_active} for s in rows]


@router.patch("/services/{service_id}")
async def update_service(service_id: UUID, payload: ServiceUpdate, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    svc = (await db.execute(select(Service).where(Service.id == service_id))).scalar_one_or_none()
    if svc is None:
        raise HTTPException(status_code=404, detail="Xizmat topilmadi")
    if payload.credit_cost is not None:
        svc.credit_cost = payload.credit_cost
    if payload.tier_required is not None:
        svc.tier_required = payload.tier_required
    if payload.is_active is not None:
        svc.is_active = payload.is_active
    if payload.name is not None:
        svc.name = payload.name
    if payload.description is not None:
        svc.description = payload.description
    await _audit(db, admin, "service.update", "service", svc.id, payload.model_dump(exclude_none=True))
    await db.commit()
    return {"id": str(svc.id), "credit_cost": svc.credit_cost, "tier_required": svc.tier_required, "is_active": svc.is_active}


@router.get("/settings")
async def get_settings_admin(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    return await settings_service.get_all_settings(db)


@router.patch("/settings")
async def update_settings(payload: SettingsUpdate, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    for k, v in payload.values.items():
        await settings_service.set_setting(db, k, v)
    await _audit(db, admin, "settings.update", "settings", "app", payload.values)
    await db.commit()
    return await settings_service.get_all_settings(db)


@router.get("/referral/rewards")
async def list_rewards(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db),
                       limit: int = Query(50, ge=1, le=200)):
    rows = (await db.execute(select(ReferralReward).order_by(ReferralReward.created_at.desc()).limit(limit))).scalars().all()
    return [{"id": str(r.id), "referrer_id": str(r.referrer_id), "referred_id": str(r.referred_id),
             "reward_type": r.reward_type, "amount": r.amount, "status": str(r.status),
             "transaction_id": r.transaction_id, "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]


@router.get("/promo-codes")
async def list_promos(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(PromoCode).order_by(PromoCode.created_at.desc()))).scalars().all()
    return [{"id": str(p.id), "code": p.code, "reward_type": p.reward_type, "reward_amount": p.reward_amount,
             "max_uses": p.max_uses, "used_count": p.used_count, "is_active": p.is_active,
             "expires_at": p.expires_at.isoformat() if p.expires_at else None} for p in rows]


@router.post("/promo-codes", status_code=201)
async def create_promo(payload: PromoCreate, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    code = payload.code.strip().upper()
    existing = (await db.execute(select(PromoCode).where(PromoCode.code == code))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Bu promo-kod allaqachon mavjud")
    promo = PromoCode(code=code, reward_type=payload.reward_type, reward_amount=payload.reward_amount,
                      max_uses=payload.max_uses, expires_at=payload.expires_at, created_by_id=admin.id)
    db.add(promo)
    await _audit(db, admin, "promo.create", "promo_code", code, payload.model_dump(mode="json"))
    await db.commit()
    await db.refresh(promo)
    return {"id": str(promo.id), "code": promo.code}


@router.post("/campaigns", status_code=201)
async def create_campaign(payload: CampaignCreate, admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    camp = ReferralCampaign(name=payload.name, description=payload.description, reward_config=payload.reward_config,
                            start_date=payload.start_date, end_date=payload.end_date, is_active=payload.is_active,
                            created_by_id=admin.id)
    db.add(camp)
    await _audit(db, admin, "campaign.create", "campaign", payload.name, payload.model_dump(mode="json"))
    await db.commit()
    await db.refresh(camp)
    return {"id": str(camp.id), "name": camp.name}


@router.get("/ai-providers")
async def ai_providers(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db)):
    statuses = provider_statuses()
    telemetry = get_runtime_telemetry()
    db_rows = {
        r.provider_name: r
        for r in (await db.execute(select(AIProviderStatus))).scalars().all()
    }
    enriched = []
    for s in statuses:
        name = s["provider"]
        row = db_rows.get(name)
        rt = telemetry.get(name, {})
        enriched.append({
            **s,
            "active_model": rt.get("last_model") or (row.active_model if row else None),
            "latency_ms": rt.get("last_latency_ms") or (row.latency_ms if row else None),
            "success_count": max(rt.get("success_count", 0), row.success_count if row else 0),
            "error_count": max(rt.get("error_count", 0), row.error_count if row else 0),
            "last_error": rt.get("last_error") or (row.error_message if row else None),
            "cooldown_seconds": rt.get("cooldown_seconds", 0),
            "last_checked": rt.get("last_checked") or (row.last_checked.isoformat() if row and row.last_checked else None),
        })
    return enriched


@router.post("/ai-providers/test")
async def test_ai_providers(payload: AIProviderTestRequest, admin: User = Depends(get_current_admin)):
    clear_cooldowns()
    statuses = provider_statuses()
    targets = [payload.provider] if payload.provider else [
        s["provider"] for s in statuses if not s["is_demo"] and s["configured"]
    ]
    results = []
    for name in targets:
        results.append(await probe_provider(name))
    return {"results": results}


@router.post("/ai-providers/config")
async def update_ai_provider_config(
    payload: AIProviderConfigUpdate,
    admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    if payload.keys is not None:
        existing_keys = await settings_service.get_any_setting(db, "ai_keys_override") or {}
        if not isinstance(existing_keys, dict):
            existing_keys = {}
        for k, v in payload.keys.items():
            if v is not None and str(v).strip():
                existing_keys[k.lower()] = str(v).strip()
            elif v == "":
                existing_keys.pop(k.lower(), None)
        await settings_service.set_setting(db, "ai_keys_override", existing_keys)
    if payload.models is not None:
        existing_models = await settings_service.get_any_setting(db, "ai_models_override") or {}
        if not isinstance(existing_models, dict):
            existing_models = {}
        for k, v in payload.models.items():
            if v and str(v).strip():
                existing_models[k.lower()] = str(v).strip()
            elif v == "":
                existing_models.pop(k.lower(), None)
        await settings_service.set_setting(db, "ai_models_override", existing_models)
    if payload.priority is not None:
        await settings_service.set_setting(db, "ai_priority_override", payload.priority)

    await db.flush()
    await settings_service.hydrate_runtime_config(db)
    clear_cooldowns()
    await _audit(db, admin, "ai.config", "ai_providers", "runtime", {
        "updated_keys": list((payload.keys or {}).keys()),
        "models": payload.models,
        "priority": payload.priority,
    })
    await db.commit()
    return {"ok": True, "providers": provider_statuses()}


@router.post("/ai-providers/prompt-test")
async def admin_prompt_lab(payload: AIPromptTestRequest, admin: User = Depends(get_current_admin)):
    res = await generate_text(payload.prompt, system=payload.system, preferred_provider=payload.provider)
    return {
        "text": res.text,
        "provider": res.provider,
        "model": res.model,
        "ai_mode": res.ai_mode,
        "latency_ms": res.latency_ms,
    }


@router.post("/broadcast")
async def broadcast_message(
    payload: BroadcastRequest,
    admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    from app.services.telegram_bot import get_running_bot

    bot = get_running_bot()
    if bot is None:
        raise HTTPException(status_code=503, detail="Telegram bot hozir ishlamayapti")
    stmt = select(User).where(User.is_active == True, User.telegram_id.isnot(None))  # noqa: E712
    if payload.faculty == "premium":
        stmt = stmt.where(User.tier == UserTier.PREMIUM)
    elif payload.faculty and payload.faculty != "all":
        stmt = stmt.where(User.faculty == payload.faculty)

    users = (await db.execute(stmt)).scalars().all()
    sent, failed = 0, 0
    for u in users:
        try:
            await bot.send_message(chat_id=int(u.telegram_id), text=payload.message)
            sent += 1
        except Exception:
            failed += 1
    await _audit(db, admin, "broadcast.send", "telegram", payload.faculty or "all", {"sent": sent, "failed": failed})
    await db.commit()
    return {"sent": sent, "failed": failed, "total_targets": len(users)}


@router.get("/webapp-config")
async def get_webapp_config(admin: User = Depends(get_current_admin)):
    return {"webapp_url": settings_service.get_cached_webapp_url()}


@router.post("/webapp-config")
async def set_webapp_config(
    payload: WebAppConfigUpdate,
    admin: User = Depends(get_current_admin),
    db: AsyncSession = Depends(get_db),
):
    url = payload.webapp_url.strip().rstrip("/")
    if not url.startswith("https://"):
        raise HTTPException(status_code=400, detail="Telegram Mini App uchun URL https:// bilan boshlanishi shart")
    await settings_service.set_setting(db, "webapp_url", url)
    await _audit(db, admin, "webapp.url", "settings", "webapp_url", {"url": url})
    await db.commit()
    from app.services.telegram_bot import sync_menu_button
    await sync_menu_button()
    return {"ok": True, "webapp_url": url}


@router.get("/tasks")
async def list_tasks(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db),
                     limit: int = Query(50, ge=1, le=200)):
    rows = (await db.execute(select(Task).order_by(Task.created_at.desc()).limit(limit))).scalars().all()
    return [{"id": str(t.id), "user_id": str(t.user_id), "status": str(t.status),
             "error_message": t.error_message, "retry_count": t.retry_count,
             "created_at": t.created_at.isoformat() if t.created_at else None} for t in rows]


@router.get("/logs")
async def list_logs(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db),
                    limit: int = Query(50, ge=1, le=200)):
    rows = (await db.execute(select(SystemLog).order_by(SystemLog.created_at.desc()).limit(limit))).scalars().all()
    return [{"id": str(r.id), "level": r.level, "message": r.message, "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]


@router.get("/audit")
async def list_audit(admin: User = Depends(get_current_admin), db: AsyncSession = Depends(get_db),
                     limit: int = Query(50, ge=1, le=200)):
    rows = (await db.execute(select(AdminAction).order_by(AdminAction.created_at.desc()).limit(limit))).scalars().all()
    return [{"id": str(r.id), "admin_id": str(r.admin_id), "action": r.action, "target_type": r.target_type,
             "target_id": r.target_id, "details": r.details, "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]
