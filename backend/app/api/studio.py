"""ZIYO+ 2.0 Studio API: Bootstrap, Faculty AI, Vision Lab, Flashcards, Diagrams, Reminders, Duels, Packs, Leaderboard."""
from datetime import datetime, UTC
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models.content import Document
from app.models.ecosystem import DuelChallenge, ExamReminder, FlashcardDeck, VisualDiagram
from app.models.learning import ChatMessage, ChatSession, Exam, Material, MaterialChunk, Subject
from app.models.user import User
from app.services import faculty_ai, referral as referral_service, settings_service, studio_service
from app.services.ai.base import QuotaExceeded
from app.services.ai.generation import generate_text
from app.services.ai.registry import provider_statuses
from app.services.bot_service import BotError
from app.services.credits import is_premium_active

settings = get_settings()
router = APIRouter(prefix="/studio", tags=["Studio"])


def _err(e: BotError) -> HTTPException:
    msg = str(e)
    code = 402 if "Kredit yetarli emas" in msg else 400
    return HTTPException(status_code=code, detail=msg)


# ---------- Schemas ----------

class StudioTutorRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    faculty: Optional[str] = Field(default=None, pattern="^(medical|law|general|teacher)$")
    mode: str = Field(default="step", max_length=40)
    subject: Optional[str] = Field(default=None, max_length=255)
    session_id: Optional[UUID] = None


class FlashcardGenerateRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=255)
    faculty: Optional[str] = Field(default=None, pattern="^(medical|law|general|teacher)$")
    count: int = Field(default=8, ge=3, le=15)
    subject_id: Optional[UUID] = None


class FlashcardReviewRequest(BaseModel):
    known: bool


class DiagramGenerateRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=255)
    faculty: Optional[str] = Field(default=None, pattern="^(medical|law|general|teacher)$")


class ReminderCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=255)
    exam_at: datetime
    subject: Optional[str] = Field(default=None, max_length=255)
    faculty: Optional[str] = Field(default=None, pattern="^(medical|law|general|teacher)$")
    notes: Optional[str] = Field(default=None, max_length=1000)
    generate_plan: bool = True


class DuelCreateRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=255)
    faculty: Optional[str] = Field(default=None, pattern="^(medical|law|general|teacher)$")
    count: int = Field(default=5, ge=2, le=15)
    exam_id: Optional[UUID] = None


class DuelSubmitRequest(BaseModel):
    answers: dict[str, str]
    time_sec: int = Field(default=30, ge=1, le=3600)


class PackCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=255)
    faculty: Optional[str] = None
    pack_type: str = Field(default="diagram", pattern="^(diagram|notes|cram)$")
    content: dict


# ---------- Bootstrap ----------

@router.get("/bootstrap")
async def bootstrap(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    providers = provider_statuses()
    real_providers = [p["provider"] for p in providers if not p["is_demo"] and p["configured"]]
    docs = (await db.execute(
        select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc()).limit(25)
    )).scalars().all()
    subjects = (await db.execute(
        select(Subject).where(Subject.user_id == user.id).order_by(Subject.created_at.desc())
    )).scalars().all()
    subj_out = []
    for s in subjects:
        cnt = (await db.execute(select(func.count()).select_from(Material).where(Material.subject_id == s.id))).scalar_one()
        subj_out.append({"id": str(s.id), "name": s.name, "description": s.description, "materials_count": int(cnt)})

    exams = (await db.execute(
        select(Exam).where(Exam.user_id == user.id).order_by(Exam.created_at.desc()).limit(20)
    )).scalars().all()
    decks = await studio_service.list_flashcard_decks(user.id)
    reminders = await studio_service.list_exam_reminders(user.id)
    diagrams = await studio_service.list_visual_diagrams(user.id, limit=15)
    leaderboard = await studio_service.get_leaderboard(limit=10)
    ref_count = (await db.execute(
        select(func.count()).select_from(User).where(User.referred_by_id == user.id)
    )).scalar_one()
    bot_name = settings.TELEGRAM_BOT_USERNAME or "ziyo_plus_bot"
    costs = await settings_service.get_all_settings(db)
    role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
    tier_val = user.tier.value if hasattr(user.tier, "value") else str(user.tier)
    is_admin_flag = role_val == "admin" or (
        bool((settings.ADMIN_TELEGRAM_ID or "").strip())
        and str(user.telegram_id or "") == (settings.ADMIN_TELEGRAM_ID or "").strip()
    )

    return {
        "user": {
            "id": str(user.id),
            "full_name": user.full_name,
            "email": user.email,
            "role": "admin" if is_admin_flag else role_val,
            "tier": "premium" if is_premium_active(user) else tier_val,
            "credits": user.credits,
            "mode": user.mode,
            "faculty": user.faculty or "general",
            "university": user.university,
            "xp": user.xp or 0,
            "streak_days": user.streak_days or 0,
            "longest_streak": user.longest_streak or 0,
            "referral_code": user.referral_code,
            "referral_link": f"https://t.me/{bot_name}?start={user.referral_code}",
            "referrals_count": int(ref_count),
            "telegram_id": user.telegram_id,
        },
        "ai": {
            "mode": "real" if real_providers else "demo",
            "configured_providers": real_providers,
            "vision_ready": any(p.get("supports_vision") and p.get("configured") for p in providers),
        },
        "faculties": faculty_ai.FACULTY_PROFILES,
        "costs": {
            "essay": costs.get("essay_credits", 50),
            "presentation": costs.get("presentation_credits", 50),
            "exam": costs.get("exam_credits", 30),
            "tutor": costs.get("tutor_credits", 5),
            "subject_chat": costs.get("subject_chat_credits", 10),
            "flashcards": costs.get("flashcard_credits", 5),
            "diagram": costs.get("diagram_credits", 10),
        },
        "documents": [
            {
                "id": str(d.id),
                "title": d.title,
                "document_type": str(d.document_type.value if hasattr(d.document_type, "value") else d.document_type),
                "status": str(d.status.value if hasattr(d.status, "value") else d.status),
                "file_format": d.file_format,
                "ai_mode": (d.generation_config or {}).get("ai_mode"),
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in docs
        ],
        "subjects": subj_out,
        "exams": [
            {"id": str(e.id), "title": e.title, "total_questions": e.total_questions}
            for e in exams
        ],
        "flashcards": decks,
        "reminders": reminders,
        "diagrams": diagrams,
        "leaderboard": leaderboard,
    }


# ---------- Faculty Tutor & Vision Lab ----------

@router.post("/tutor")
async def studio_tutor(payload: StudioTutorRequest, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    cost = await settings_service.get_setting(db, "tutor_credits")
    if user.credits < cost:
        raise HTTPException(status_code=402, detail=f"Kredit yetarli emas. Kerak: {cost}")
    user.credits -= cost

    fac = payload.faculty or user.faculty or "general"
    sys_prompt, prompt = faculty_ai.build_tutor_prompt(
        question=payload.question, faculty=fac, mode=payload.mode, subject=payload.subject
    )

    session_id = payload.session_id
    if session_id is None:
        session = ChatSession(user_id=user.id, title=f"{fac}: {payload.question[:60]}")
        db.add(session)
        await db.flush()
        session_id = session.id
    else:
        session = (await db.execute(
            select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
        )).scalar_one_or_none()
        if session is None:
            raise HTTPException(status_code=404, detail="Suhbat topilmadi")

    db.add(ChatMessage(session_id=session_id, role="user", content=payload.question))
    try:
        ai = await generate_text(prompt, system=sys_prompt)
    except QuotaExceeded as e:
        await db.rollback()
        raise HTTPException(status_code=503, detail=f"AI provayderlar band: {e}")

    db.add(ChatMessage(session_id=session_id, role="assistant", content=ai.text, sources=[]))
    prog = await studio_service.record_study_activity(db, user, xp_gain=12)
    await referral_service.grant_first_use_rewards(db, user)
    await db.commit()
    return {
        "answer": ai.text,
        "session_id": str(session_id),
        "ai_mode": ai.ai_mode,
        "provider": ai.provider,
        "model": ai.model,
        "credits": user.credits,
        **prog,
    }


@router.post("/vision")
async def studio_vision(
    file: UploadFile = File(...),
    prompt: str = Form(default="Ushbu rasmni batafsil tushuntirib ber."),
    faculty: Optional[str] = Form(default=None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    raw = await file.read()
    if not raw or len(raw) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Rasm bo'sh yoki 15MB dan katta.")
    cost = await settings_service.get_setting(db, "tutor_credits")
    if user.credits < cost:
        raise HTTPException(status_code=402, detail=f"Kredit yetarli emas. Kerak: {cost}")
    user.credits -= cost

    mime = file.content_type or "image/jpeg"
    fac = faculty or user.faculty or "general"
    try:
        ai = await faculty_ai.analyze_visual_study_image(raw, mime, prompt, fac)
    except QuotaExceeded as e:
        await db.rollback()
        raise HTTPException(status_code=503, detail=f"Vision AI band: {e}")
    except RuntimeError as e:
        await db.rollback()
        raise HTTPException(status_code=422, detail=str(e))

    prog = await studio_service.record_study_activity(db, user, xp_gain=18)
    await referral_service.grant_first_use_rewards(db, user)
    await db.commit()
    return {
        "answer": ai.text,
        "ai_mode": ai.ai_mode,
        "provider": ai.provider,
        "model": ai.model,
        "credits": user.credits,
        **prog,
    }


# ---------- Subject Summary (RAG) ----------

@router.post("/subjects/{subject_id}/summary")
async def studio_subject_summary(subject_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    subj = (await db.execute(select(Subject).where(Subject.id == subject_id, Subject.user_id == user.id))).scalar_one_or_none()
    if subj is None:
        raise HTTPException(status_code=404, detail="Fan topilmadi")
    chunks = (await db.execute(
        select(MaterialChunk, Material.title)
        .join(Material, MaterialChunk.material_id == Material.id)
        .where(Material.subject_id == subject_id)
        .order_by(MaterialChunk.page_number)
        .limit(24)
    )).all()
    if not chunks:
        raise HTTPException(status_code=400, detail="Avval fanga material (PDF/DOCX) yuklang")
    cost = await settings_service.get_setting(db, "subject_chat_credits")
    if user.credits < cost:
        raise HTTPException(status_code=402, detail=f"Kredit yetarli emas. Kerak: {cost}")
    user.credits -= cost

    ctx = "\n\n".join(f"[{title}, {c.page_number or '?'}-sahifa]\n{c.content[:700]}" for c, title in chunks)[:12000]
    try:
        ai = await generate_text(
            f"Quyidagi materiallar asosida mukammal imtihon konspekti tuz: asosiy atamalar, qoidalar, va xulosa.\n\n{ctx}",
            system=faculty_ai.get_faculty_profile(user.faculty)["system"],
        )
    except QuotaExceeded as e:
        await db.rollback()
        raise HTTPException(status_code=503, detail=str(e))
    prog = await studio_service.record_study_activity(db, user, xp_gain=20)
    await db.commit()
    return {"answer": ai.text, "ai_mode": ai.ai_mode, "provider": ai.provider, "credits": user.credits, **prog}


# ---------- Flashcards ----------

@router.get("/flashcards")
async def list_flashcards(user: User = Depends(get_current_user)):
    return await studio_service.list_flashcard_decks(user.id)


@router.post("/flashcards/generate")
async def generate_flashcards(payload: FlashcardGenerateRequest, user: User = Depends(get_current_user)):
    try:
        return await studio_service.create_flashcard_deck_ai(
            user_id=user.id, topic=payload.topic, faculty=payload.faculty,
            count=payload.count, subject_id=payload.subject_id,
        )
    except BotError as e:
        raise _err(e)


@router.get("/flashcards/{deck_id}")
async def get_flashcard_deck(deck_id: UUID, user: User = Depends(get_current_user)):
    try:
        return await studio_service.get_flashcard_deck(user.id, deck_id)
    except BotError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/flashcards/cards/{card_id}/review")
async def review_flashcard(card_id: UUID, payload: FlashcardReviewRequest, user: User = Depends(get_current_user)):
    try:
        return await studio_service.review_flashcard(user.id, card_id, payload.known)
    except BotError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/flashcards/import/{share_code}")
async def import_flashcard_deck(share_code: str, user: User = Depends(get_current_user)):
    try:
        return await studio_service.import_shared_deck(user.id, share_code)
    except BotError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ---------- Visual Diagrams ----------

@router.get("/diagrams")
async def list_diagrams(user: User = Depends(get_current_user)):
    return await studio_service.list_visual_diagrams(user.id)


@router.post("/diagrams/generate")
async def generate_diagram(payload: DiagramGenerateRequest, user: User = Depends(get_current_user)):
    try:
        return await studio_service.create_visual_diagram(user.id, payload.topic, payload.faculty)
    except BotError as e:
        raise _err(e)


# ---------- Exam Reminders ----------

@router.get("/reminders")
async def list_reminders(user: User = Depends(get_current_user)):
    return await studio_service.list_exam_reminders(user.id)


@router.post("/reminders")
async def create_reminder(payload: ReminderCreateRequest, user: User = Depends(get_current_user)):
    try:
        return await studio_service.create_exam_reminder(
            user_id=user.id, title=payload.title, exam_at=payload.exam_at,
            subject=payload.subject, faculty=payload.faculty, notes=payload.notes,
            generate_plan=payload.generate_plan,
        )
    except BotError as e:
        raise _err(e)


@router.patch("/reminders/{reminder_id}/complete")
async def complete_reminder(reminder_id: UUID, user: User = Depends(get_current_user)):
    try:
        return await studio_service.complete_exam_reminder(user.id, reminder_id)
    except BotError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.delete("/reminders/{reminder_id}")
async def delete_reminder(reminder_id: UUID, user: User = Depends(get_current_user)):
    try:
        await studio_service.delete_exam_reminder(user.id, reminder_id)
        return {"ok": True}
    except BotError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ---------- Viral Duels ----------

@router.post("/duels")
async def create_duel(payload: DuelCreateRequest, user: User = Depends(get_current_user)):
    try:
        return await studio_service.create_duel(
            user_id=user.id, topic=payload.topic, faculty=payload.faculty,
            count=payload.count, exam_id=payload.exam_id,
        )
    except BotError as e:
        raise _err(e)


@router.get("/duels/{code}")
async def get_duel(code: str, user: User = Depends(get_current_user)):
    try:
        return await studio_service.get_duel_by_code(code)
    except BotError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/duels/{code}/submit")
async def submit_duel(code: str, payload: DuelSubmitRequest, user: User = Depends(get_current_user)):
    try:
        return await studio_service.submit_duel(user.id, code, payload.answers, payload.time_sec)
    except BotError as e:
        raise _err(e)


# ---------- Study Packs & Leaderboard ----------

@router.post("/packs")
async def create_pack(payload: PackCreateRequest, user: User = Depends(get_current_user)):
    return await studio_service.create_study_pack(
        user.id, payload.title, payload.faculty or user.faculty, payload.pack_type, payload.content
    )


@router.get("/packs/{code}")
async def get_pack(code: str, user: User = Depends(get_current_user)):
    try:
        return await studio_service.get_study_pack_by_code(code)
    except BotError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/packs/{code}/import")
async def import_pack(code: str, user: User = Depends(get_current_user)):
    try:
        return await studio_service.import_study_pack(user.id, code)
    except BotError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/leaderboard")
async def leaderboard(faculty: Optional[str] = Query(default=None), user: User = Depends(get_current_user)):
    return await studio_service.get_leaderboard(faculty=faculty, limit=25)
