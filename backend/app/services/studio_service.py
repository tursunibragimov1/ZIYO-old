"""ZIYO+ 2.0 Ecosystem Services: Flashcards, Exam Reminders, Viral Duels, Study Packs, Visual Diagrams, Streaks & Leaderboard."""
import logging
import secrets
import string
from datetime import datetime, UTC, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_maker
from app.models.ecosystem import (
    DuelChallenge,
    DuelParticipant,
    ExamReminder,
    Flashcard,
    FlashcardDeck,
    StudyPack,
    VisualDiagram,
)
from app.models.learning import Exam, MaterialChunk, Material, Question
from app.models.user import User
from app.services import faculty_ai, referral as referral_service, settings_service
from app.services.bot_service import BotError

logger = logging.getLogger("ziyo.studio")


def _short_code(prefix: str = "", length: int = 8) -> str:
    alphabet = string.ascii_uppercase + string.digits
    body = "".join(secrets.choice(alphabet) for _ in range(length))
    return f"{prefix}{body}"


async def record_study_activity(db: AsyncSession, user: User, xp_gain: int = 15) -> dict:
    """Update daily study streak + XP atomically inside caller's transaction."""
    today = datetime.now(UTC).date()
    today_str = today.isoformat()
    yesterday_str = (today - timedelta(days=1)).isoformat()

    if user.last_active_date == today_str:
        pass
    elif user.last_active_date == yesterday_str:
        user.streak_days = (user.streak_days or 0) + 1
        user.last_active_date = today_str
    else:
        user.streak_days = 1
        user.last_active_date = today_str

    if user.streak_days > (user.longest_streak or 0):
        user.longest_streak = user.streak_days
    user.xp = (user.xp or 0) + max(0, xp_gain)
    return {
        "xp": user.xp,
        "streak_days": user.streak_days,
        "longest_streak": user.longest_streak,
    }


async def _get_user_by_id_or_tg(db: AsyncSession, user_id: UUID | None = None, telegram_id: int | None = None) -> User:
    if user_id is not None:
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    elif telegram_id is not None:
        user = (await db.execute(select(User).where(User.telegram_id == str(telegram_id)))).scalar_one_or_none()
    else:
        user = None
    if user is None:
        raise BotError("Foydalanuvchi topilmadi. Avval tizimga kiring.")
    return user


# ---------------------------------------------------------------- Flashcards

async def create_flashcard_deck_ai(
    user_id: UUID,
    topic: str,
    faculty: str | None = None,
    count: int = 8,
    subject_id: UUID | None = None,
) -> dict:
    async with async_session_maker() as db:
        user = await _get_user_by_id_or_tg(db, user_id=user_id)
        cost = await settings_service.get_setting(db, "flashcard_credits")
        if user.credits < cost:
            raise BotError(f"Kredit yetarli emas. Kerak: {cost}, sizda: {user.credits}.")

        context_text = None
        if subject_id is not None:
            chunks = (await db.execute(
                select(MaterialChunk)
                .join(Material, MaterialChunk.material_id == Material.id)
                .where(Material.subject_id == subject_id)
                .order_by(MaterialChunk.page_number)
                .limit(12)
            )).scalars().all()
            if chunks:
                context_text = "\n\n".join(c.content[:500] for c in chunks)

        fac = faculty or user.faculty or "general"
        cards_data, ai = await faculty_ai.generate_flashcards_ai(
            topic=topic, faculty=fac, count=count, context_text=context_text
        )

        user.credits -= cost
        deck = FlashcardDeck(
            user_id=user.id,
            subject_id=subject_id,
            title=topic[:255],
            faculty=fac,
            description=f"{ai.provider} ({ai.ai_mode}) yordamida tuzilgan {len(cards_data)} ta kartochka",
            share_code=_short_code(length=8),
        )
        db.add(deck)
        await db.flush()
        created_cards = []
        for c in cards_data:
            card = Flashcard(
                deck_id=deck.id,
                front=c["front"],
                back=c["back"],
                hint=c.get("hint"),
                mnemonic=c.get("mnemonic"),
                source_ref=c.get("source_ref"),
            )
            db.add(card)
            created_cards.append(card)
        await record_study_activity(db, user, xp_gain=25)
        await referral_service.grant_first_use_rewards(db, user)
        await db.commit()
        return {
            "id": str(deck.id),
            "title": deck.title,
            "faculty": deck.faculty,
            "share_code": deck.share_code,
            "ai_mode": ai.ai_mode,
            "provider": ai.provider,
            "cards": [
                {
                    "id": str(c.id), "front": c.front, "back": c.back,
                    "hint": c.hint, "mnemonic": c.mnemonic, "source_ref": c.source_ref,
                    "mastery": c.mastery,
                }
                for c in created_cards
            ],
        }


async def list_flashcard_decks(user_id: UUID) -> list[dict]:
    async with async_session_maker() as db:
        decks = (await db.execute(
            select(FlashcardDeck).where(FlashcardDeck.user_id == user_id).order_by(FlashcardDeck.created_at.desc())
        )).scalars().all()
        out = []
        for d in decks:
            cards = (await db.execute(select(Flashcard).where(Flashcard.deck_id == d.id))).scalars().all()
            mastered = sum(1 for c in cards if c.mastery >= 3)
            out.append({
                "id": str(d.id),
                "title": d.title,
                "faculty": d.faculty,
                "description": d.description,
                "share_code": d.share_code,
                "imports_count": d.imports_count,
                "cards_count": len(cards),
                "mastered_count": mastered,
                "created_at": d.created_at.isoformat() if d.created_at else None,
            })
        return out


async def get_flashcard_deck(user_id: UUID, deck_id: UUID) -> dict:
    async with async_session_maker() as db:
        deck = (await db.execute(
            select(FlashcardDeck).where(FlashcardDeck.id == deck_id, FlashcardDeck.user_id == user_id)
        )).scalar_one_or_none()
        if deck is None:
            raise BotError("Kartochkalar to'plami topilmadi.")
        cards = (await db.execute(
            select(Flashcard).where(Flashcard.deck_id == deck_id).order_by(Flashcard.created_at)
        )).scalars().all()
        return {
            "id": str(deck.id),
            "title": deck.title,
            "faculty": deck.faculty,
            "share_code": deck.share_code,
            "imports_count": deck.imports_count,
            "cards": [
                {
                    "id": str(c.id), "front": c.front, "back": c.back,
                    "hint": c.hint, "mnemonic": c.mnemonic, "source_ref": c.source_ref,
                    "mastery": c.mastery, "review_count": c.review_count,
                }
                for c in cards
            ],
        }


async def review_flashcard(user_id: UUID, card_id: UUID, known: bool) -> dict:
    async with async_session_maker() as db:
        card = (await db.execute(
            select(Flashcard).join(FlashcardDeck, Flashcard.deck_id == FlashcardDeck.id)
            .where(Flashcard.id == card_id, FlashcardDeck.user_id == user_id)
        )).scalar_one_or_none()
        if card is None:
            raise BotError("Kartochka topilmadi.")
        card.review_count += 1
        if known:
            card.mastery = min(5, card.mastery + 1)
            days = [0, 1, 3, 7, 14, 30][card.mastery]
        else:
            card.mastery = max(0, card.mastery - 1)
            days = 0
        card.next_review_at = datetime.now(UTC) + timedelta(days=days)
        user = await _get_user_by_id_or_tg(db, user_id=user_id)
        prog = await record_study_activity(db, user, xp_gain=8 if known else 3)
        await db.commit()
        return {"card_id": str(card.id), "mastery": card.mastery, "next_review_days": days, **prog}


async def import_shared_deck(user_id: UUID, share_code: str) -> dict:
    """Import another student's flashcard deck via viral share link; reward creator."""
    code = share_code.strip().upper()
    async with async_session_maker() as db:
        src = (await db.execute(
            select(FlashcardDeck).where(FlashcardDeck.share_code == code)
        )).scalar_one_or_none()
        if src is None:
            raise BotError("Ulashilgan to'plam topilmadi.")
        user = await _get_user_by_id_or_tg(db, user_id=user_id)
        if src.user_id == user.id:
            return {"already_owned": True, "deck_id": str(src.id), "title": src.title}

        src_cards = (await db.execute(select(Flashcard).where(Flashcard.deck_id == src.id))).scalars().all()
        new_deck = FlashcardDeck(
            user_id=user.id,
            title=f"{src.title}",
            faculty=src.faculty,
            description=f"Ulashilgan to'plam ({len(src_cards)} ta kartochka)",
            share_code=_short_code(length=8),
        )
        db.add(new_deck)
        await db.flush()
        for c in src_cards:
            db.add(Flashcard(
                deck_id=new_deck.id, front=c.front, back=c.back,
                hint=c.hint, mnemonic=c.mnemonic, source_ref=c.source_ref,
            ))
        src.imports_count += 1
        creator = (await db.execute(select(User).where(User.id == src.user_id))).scalar_one_or_none()
        if creator is not None:
            creator.credits += 15
            creator.xp = (creator.xp or 0) + 20
        await record_study_activity(db, user, xp_gain=15)
        await db.commit()
        return {"already_owned": False, "deck_id": str(new_deck.id), "title": new_deck.title, "cards_count": len(src_cards)}


# ---------------------------------------------------------------- Visual Diagrams

async def create_visual_diagram(user_id: UUID, topic: str, faculty: str | None = None) -> dict:
    async with async_session_maker() as db:
        user = await _get_user_by_id_or_tg(db, user_id=user_id)
        cost = await settings_service.get_setting(db, "diagram_credits")
        if user.credits < cost:
            raise BotError(f"Kredit yetarli emas. Kerak: {cost}, sizda: {user.credits}.")
        fac = faculty or user.faculty or "general"
        graph, ai = await faculty_ai.generate_interactive_diagram(topic, fac)
        user.credits -= cost
        diag = VisualDiagram(
            user_id=user.id,
            title=graph.get("title") or topic,
            faculty=fac,
            topic=topic,
            graph=graph,
            ai_mode=ai.ai_mode,
            provider=ai.provider,
        )
        db.add(diag)
        await record_study_activity(db, user, xp_gain=20)
        await referral_service.grant_first_use_rewards(db, user)
        await db.commit()
        return {
            "id": str(diag.id),
            "title": diag.title,
            "faculty": diag.faculty,
            "topic": diag.topic,
            "graph": diag.graph,
            "ai_mode": diag.ai_mode,
            "provider": diag.provider,
            "created_at": diag.created_at.isoformat() if diag.created_at else None,
        }


async def list_visual_diagrams(user_id: UUID, limit: int = 20) -> list[dict]:
    async with async_session_maker() as db:
        rows = (await db.execute(
            select(VisualDiagram).where(VisualDiagram.user_id == user_id)
            .order_by(VisualDiagram.created_at.desc()).limit(limit)
        )).scalars().all()
        return [
            {
                "id": str(r.id), "title": r.title, "faculty": r.faculty, "topic": r.topic,
                "graph": r.graph, "ai_mode": r.ai_mode, "provider": r.provider,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]


# ---------------------------------------------------------------- Exam Reminders

async def create_exam_reminder(
    user_id: UUID,
    title: str,
    exam_at: datetime,
    subject: str | None = None,
    faculty: str | None = None,
    notes: str | None = None,
    generate_plan: bool = True,
) -> dict:
    async with async_session_maker() as db:
        user = await _get_user_by_id_or_tg(db, user_id=user_id)
        fac = faculty or user.faculty or "general"
        if exam_at.tzinfo is None:
            exam_at = exam_at.replace(tzinfo=UTC)
        hours_left = max(1.0, (exam_at - datetime.now(UTC)).total_seconds() / 3600.0)
        cram_plan = None
        if generate_plan:
            cram_plan, _ = await faculty_ai.generate_cram_plan_ai(title, subject, fac, hours_left)

        rem = ExamReminder(
            user_id=user.id,
            title=title[:255],
            subject=subject,
            faculty=fac,
            exam_at=exam_at,
            notes=notes,
            cram_plan=cram_plan,
        )
        db.add(rem)
        await record_study_activity(db, user, xp_gain=10)
        await db.commit()
        await db.refresh(rem)
        return _reminder_dict(rem)


def _reminder_dict(r: ExamReminder) -> dict:
    now = datetime.now(UTC)
    ea = r.exam_at if r.exam_at.tzinfo else r.exam_at.replace(tzinfo=UTC)
    secs = max(0, int((ea - now).total_seconds()))
    return {
        "id": str(r.id),
        "title": r.title,
        "subject": r.subject,
        "faculty": r.faculty,
        "exam_at": ea.isoformat(),
        "seconds_left": secs,
        "notes": r.notes,
        "cram_plan": r.cram_plan,
        "is_completed": r.is_completed,
    }


async def list_exam_reminders(user_id: UUID) -> list[dict]:
    async with async_session_maker() as db:
        rows = (await db.execute(
            select(ExamReminder).where(ExamReminder.user_id == user_id)
            .order_by(ExamReminder.is_completed, ExamReminder.exam_at.asc())
        )).scalars().all()
        return [_reminder_dict(r) for r in rows]


async def complete_exam_reminder(user_id: UUID, reminder_id: UUID) -> dict:
    async with async_session_maker() as db:
        rem = (await db.execute(
            select(ExamReminder).where(ExamReminder.id == reminder_id, ExamReminder.user_id == user_id)
        )).scalar_one_or_none()
        if rem is None:
            raise BotError("Eslatma topilmadi.")
        rem.is_completed = True
        await db.commit()
        return _reminder_dict(rem)


async def delete_exam_reminder(user_id: UUID, reminder_id: UUID) -> None:
    async with async_session_maker() as db:
        rem = (await db.execute(
            select(ExamReminder).where(ExamReminder.id == reminder_id, ExamReminder.user_id == user_id)
        )).scalar_one_or_none()
        if rem is None:
            raise BotError("Eslatma topilmadi.")
        await db.delete(rem)
        await db.commit()


async def dispatch_due_reminders(bot) -> int:
    """Check upcoming exams and send Telegram reminders (24h, 3h, 30m windows)."""
    if bot is None:
        return 0
    sent_count = 0
    now = datetime.now(UTC)
    async with async_session_maker() as db:
        rows = (await db.execute(
            select(ExamReminder, User)
            .join(User, ExamReminder.user_id == User.id)
            .where(ExamReminder.is_completed == False)  # noqa: E712
        )).all()
        for rem, user in rows:
            if not user.telegram_id:
                continue
            ea = rem.exam_at if rem.exam_at.tzinfo else rem.exam_at.replace(tzinfo=UTC)
            diff = (ea - now).total_seconds()
            if diff < -3600:
                rem.is_completed = True
                continue
            msg = None
            if rem.remind_30m and not rem.sent_30m and 0 < diff <= 1900:
                rem.sent_30m = True
                msg = f"🚨 30 DAQIQA QOLDI!\n📝 Imtihon: {rem.title}\nChuqur nafas oling — siz tayyorsiz! Mini Appda oxirgi tezkor ko'zdan kechirishni oching."
            elif rem.remind_3h and not rem.sent_3h and 1900 < diff <= 3 * 3600 + 300:
                rem.sent_3h = True
                msg = f"⏰ 3 SOAT QOLDI!\n📝 Imtihon: {rem.title}\nFlashcardlardan bir marta o'tib chiqing va chalg'imang."
            elif rem.remind_24h and not rem.sent_24h and 3 * 3600 + 300 < diff <= 24 * 3600 + 600:
                rem.sent_24h = True
                msg = f"📅 ERTAGA IMTIHON!\n📝 {rem.title}\nZIYO+ da 24 soatlik tayyor reja va flashcardlar sizni kutmoqda."
            if msg:
                try:
                    await bot.send_message(chat_id=int(user.telegram_id), text=msg)
                    sent_count += 1
                except Exception as e:
                    logger.warning("Reminder send failed for tg=%s: %s", user.telegram_id, e)
        await db.commit()
    return sent_count


# ---------------------------------------------------------------- Viral Duels

async def create_duel(
    user_id: UUID,
    topic: str,
    faculty: str | None = None,
    count: int = 5,
    exam_id: UUID | None = None,
) -> dict:
    async with async_session_maker() as db:
        user = await _get_user_by_id_or_tg(db, user_id=user_id)
        fac = faculty or user.faculty or "general"
        questions: list[dict] = []

        if exam_id is not None:
            exam = (await db.execute(
                select(Exam).where(Exam.id == exam_id, Exam.user_id == user_id)
            )).scalar_one_or_none()
            if exam is None:
                raise BotError("Imtihon topilmadi.")
            q_rows = (await db.execute(
                select(Question).where(Question.exam_id == exam_id).order_by(Question.question_number).limit(10)
            )).scalars().all()
            for q in q_rows:
                if q.options:
                    questions.append({
                        "question_text": q.question_text,
                        "options": q.options,
                        "correct_answer": q.correct_answer or "A",
                        "explanation": q.explanation,
                    })
            title = exam.title
        else:
            questions, _ = await faculty_ai.generate_quiz_questions_ai(topic, fac, count)
            title = f"{topic} — Bilim Jangi"

        if not questions:
            raise BotError("Duel uchun kamida 1 ta savol kerak.")

        duel = DuelChallenge(
            code=_short_code(length=8),
            creator_id=user.id,
            title=title[:255],
            faculty=fac,
            topic=topic[:255],
            questions=questions,
        )
        db.add(duel)
        await record_study_activity(db, user, xp_gain=20)
        await db.commit()
        await db.refresh(duel)
        return _duel_public_dict(duel, [])


def _duel_public_dict(duel: DuelChallenge, participants: list[tuple[DuelParticipant, str]], include_answers: bool = False) -> dict:
    from app.services.bot_links import get_cached_bot_username
    bot_name = get_cached_bot_username()
    return {
        "id": str(duel.id),
        "code": duel.code,
        "title": duel.title,
        "faculty": duel.faculty,
        "topic": duel.topic,
        "plays_count": duel.plays_count,
        "share_link": f"https://t.me/{bot_name}?start=duel_{duel.code}",
        "questions": [
            {
                "index": i,
                "question_text": q["question_text"],
                "options": q.get("options", []),
                **({"correct_answer": q.get("correct_answer"), "explanation": q.get("explanation")} if include_answers else {}),
            }
            for i, q in enumerate(duel.questions or [])
        ],
        "leaderboard": [
            {
                "name": name,
                "score": p.score,
                "correct": p.correct_count,
                "total": p.total_count,
                "time_sec": p.time_sec,
            }
            for p, name in participants
        ],
    }


async def get_duel_by_code(code: str) -> dict:
    clean = code.strip().upper().removeprefix("DUEL_")
    async with async_session_maker() as db:
        duel = (await db.execute(select(DuelChallenge).where(DuelChallenge.code == clean))).scalar_one_or_none()
        if duel is None:
            raise BotError("Duel topilmadi.")
        parts = (await db.execute(
            select(DuelParticipant, User.full_name)
            .join(User, DuelParticipant.user_id == User.id)
            .where(DuelParticipant.duel_id == duel.id)
            .order_by(DuelParticipant.score.desc(), DuelParticipant.time_sec.asc())
        )).all()
        return _duel_public_dict(duel, parts)


async def submit_duel(user_id: UUID, code: str, answers: dict[str, str], time_sec: int = 0) -> dict:
    clean = code.strip().upper().removeprefix("DUEL_")
    async with async_session_maker() as db:
        user = await _get_user_by_id_or_tg(db, user_id=user_id)
        duel = (await db.execute(select(DuelChallenge).where(DuelChallenge.code == clean))).scalar_one_or_none()
        if duel is None:
            raise BotError("Duel topilmadi.")

        questions = duel.questions or []
        correct = 0
        details = []
        for idx, q in enumerate(questions):
            given = (answers.get(str(idx)) or "").strip().upper()[:1]
            expected = str(q.get("correct_answer") or "A").strip().upper()[:1]
            ok = bool(given and given == expected)
            if ok:
                correct += 1
            details.append({
                "index": idx,
                "given": given,
                "correct_answer": expected,
                "is_correct": ok,
                "explanation": q.get("explanation"),
            })
        total = len(questions)
        score = round(correct * 100 / total, 1) if total else 0.0

        existing = (await db.execute(
            select(DuelParticipant).where(DuelParticipant.duel_id == duel.id, DuelParticipant.user_id == user.id)
        )).scalar_one_or_none()
        bonus_credits = 0
        if existing is None:
            part = DuelParticipant(
                duel_id=duel.id,
                user_id=user.id,
                score=score,
                correct_count=correct,
                total_count=total,
                time_sec=max(1, int(time_sec)),
                answers=answers,
            )
            db.add(part)
            duel.plays_count += 1
            # Viral duel reward for challenger & creator when friend completes duel
            if duel.creator_id != user.id:
                reward = await settings_service.get_setting(db, "duel_reward_credits")
                user.credits += reward
                bonus_credits = reward
                creator = (await db.execute(select(User).where(User.id == duel.creator_id))).scalar_one_or_none()
                if creator is not None:
                    creator.credits += reward
                    creator.xp = (creator.xp or 0) + 25
        else:
            if score >= existing.score:
                existing.score = score
                existing.correct_count = correct
                existing.time_sec = max(1, int(time_sec))
                existing.answers = answers

        prog = await record_study_activity(db, user, xp_gain=30 + correct * 5)
        await db.commit()

        parts = (await db.execute(
            select(DuelParticipant, User.full_name)
            .join(User, DuelParticipant.user_id == User.id)
            .where(DuelParticipant.duel_id == duel.id)
            .order_by(DuelParticipant.score.desc(), DuelParticipant.time_sec.asc())
        )).all()
        res = _duel_public_dict(duel, parts, include_answers=True)
        res.update({
            "my_score": score,
            "my_correct": correct,
            "my_total": total,
            "bonus_credits": bonus_credits,
            "details": details,
            **prog,
        })
        return res


# ---------------------------------------------------------------- Study Packs & Leaderboard

async def create_study_pack(user_id: UUID, title: str, faculty: str, pack_type: str, content: dict) -> dict:
    async with async_session_maker() as db:
        user = await _get_user_by_id_or_tg(db, user_id=user_id)
        pack = StudyPack(
            code=_short_code(length=8),
            creator_id=user.id,
            title=title[:255],
            faculty=faculty or user.faculty or "general",
            pack_type=pack_type,
            content=content,
        )
        db.add(pack)
        await db.commit()
        await db.refresh(pack)
        from app.services.bot_links import get_bot_username
        bot_name = await get_bot_username(db)
        return {
            "id": str(pack.id),
            "code": pack.code,
            "title": pack.title,
            "faculty": pack.faculty,
            "pack_type": pack.pack_type,
            "share_link": f"https://t.me/{bot_name}?start=pack_{pack.code}",
        }


async def get_study_pack_by_code(code: str) -> dict:
    clean = code.strip().upper().removeprefix("PACK_")
    async with async_session_maker() as db:
        pack = (await db.execute(select(StudyPack).where(StudyPack.code == clean))).scalar_one_or_none()
        if pack is None:
            raise BotError("Material paketi topilmadi.")
        creator = (await db.execute(select(User).where(User.id == pack.creator_id))).scalar_one_or_none()
        return {
            "id": str(pack.id),
            "code": pack.code,
            "title": pack.title,
            "faculty": pack.faculty,
            "pack_type": pack.pack_type,
            "content": pack.content,
            "imports_count": pack.imports_count,
            "creator_name": creator.full_name if creator else "Talaba",
        }


async def import_study_pack(user_id: UUID, code: str) -> dict:
    clean = code.strip().upper().removeprefix("PACK_")
    async with async_session_maker() as db:
        user = await _get_user_by_id_or_tg(db, user_id=user_id)
        pack = (await db.execute(select(StudyPack).where(StudyPack.code == clean))).scalar_one_or_none()
        if pack is None:
            raise BotError("Material paketi topilmadi.")
        if pack.creator_id != user.id:
            pack.imports_count += 1
            creator = (await db.execute(select(User).where(User.id == pack.creator_id))).scalar_one_or_none()
            if creator:
                creator.credits += 15
                creator.xp = (creator.xp or 0) + 20
        if pack.pack_type == "diagram":
            db.add(VisualDiagram(
                user_id=user.id,
                title=pack.title,
                faculty=pack.faculty,
                topic=pack.title,
                graph=pack.content,
                ai_mode="shared",
                provider="community",
            ))
        await record_study_activity(db, user, xp_gain=15)
        await db.commit()
        return {"ok": True, "title": pack.title, "pack_type": pack.pack_type, "content": pack.content}


async def get_leaderboard(faculty: str | None = None, limit: int = 20) -> list[dict]:
    async with async_session_maker() as db:
        stmt = select(User).where(User.is_active == True)  # noqa: E712
        if faculty and faculty != "all":
            stmt = stmt.where(User.faculty == faculty)
        rows = (await db.execute(stmt.order_by(User.xp.desc(), User.streak_days.desc()).limit(limit))).scalars().all()
        return [
            {
                "rank": idx + 1,
                "name": u.full_name,
                "faculty": u.faculty,
                "university": u.university,
                "xp": u.xp,
                "streak_days": u.streak_days,
                "tier": str(u.tier.value if hasattr(u.tier, "value") else u.tier),
            }
            for idx, u in enumerate(rows)
        ]
