"""ZIYO+ 2.0 Telegram bot (python-telegram-bot polling) — FastAPI bilan bitta jarayonda.

Bot va Telegram Mini App sinxron ishlaydi:
- ``MenuButtonWebApp`` + inline ``WebAppInfo`` tugmalari (WEBAPP_URL sozlanganda).
- Deep-linklar: ``duel_<CODE>``, ``pack_<CODE>``, ``deck_<CODE>``, referal kod.
- To'g'ridan-to'g'ri rasm yuborilganda Vision AI (anatomiya, yuridik hujjat, test) tahlili.
- Imtihon eslatmalari (24h / 3h / 30m) + Admin AI diagnostics, broadcast, WebApp URL sozlash.
"""
import asyncio
import logging
from pathlib import Path
from uuid import UUID

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    MenuButtonWebApp,
    ReplyKeyboardMarkup,
    Update,
    WebAppInfo,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from app.core.config import get_settings
from app.services import bot_service, settings_service, soya_game, studio_service
from app.services.bot_service import BotError

settings = get_settings()
logger = logging.getLogger("ziyo.telegram_bot")

_BOT_APP: Application | None = None
_LOCK_FH = None
_BG_TASKS: set[asyncio.Task] = set()


# ------------------------------------------------------------------ lock

def _acquire_lock() -> bool:
    """Bir vaqtda faqat bitta bot nusxasi (polling Conflict dan himoya)."""
    global _LOCK_FH
    try:
        import fcntl
    except ImportError:
        return True
    try:
        path = Path(settings.BOT_LOCK_FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(path, "w")  # noqa: SIM115
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fh.write("locked\n")
        fh.flush()
        _LOCK_FH = fh
        return True
    except (BlockingIOError, OSError) as e:
        logger.warning("Bot lock olinmadi (%s) — boshqa nusxa ishlayapti", e)
        return False


def _release_lock() -> None:
    global _LOCK_FH
    if _LOCK_FH is not None:
        try:
            _LOCK_FH.close()
        except Exception:  # noqa: BLE001
            pass
        _LOCK_FH = None


# ------------------------------------------------------------------ status & menu sync

def get_running_bot():
    if _BOT_APP is not None:
        return _BOT_APP.bot
    return None


def bot_status() -> dict:
    """Health endpoint uchun holat. Token qiymati HECH QACHON qaytarilmaydi."""
    running = False
    if _BOT_APP is not None:
        try:
            running = bool(_BOT_APP.updater and _BOT_APP.updater.running)
        except Exception:  # noqa: BLE001
            running = False
    return {
        "enabled": bool(settings.ENABLE_TELEGRAM_BOT),
        "configured": bool((settings.TELEGRAM_BOT_TOKEN or "").strip()),
        "running": running,
        "webapp_url": settings_service.get_cached_webapp_url(),
    }


def _webapp_url(start_param: str | None = None, path: str = "/app") -> str | None:
    base = settings_service.get_cached_webapp_url()
    if not base or not base.startswith("https://"):
        return None
    url = f"{base}{path}"
    if start_param:
        url += f"?startapp={start_param}"
    return url


async def sync_menu_button() -> None:
    """Agar HTTPS WEBAPP_URL mavjud bo'lsa, Telegram chat pastidagi Mini App tugmasini yoqish."""
    bot = get_running_bot()
    url = _webapp_url()
    if bot is None or not url:
        return
    try:
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text="🚀 ZIYO+", web_app=WebAppInfo(url=url))
        )
        logger.info("Mini App menu button synced: %s", url)
    except Exception as e:  # noqa: BLE001
        logger.warning("Menu button sync failed: %s", e)


# ------------------------------------------------------------------ helpers

def _tg_id(update: Update) -> int:
    return int(update.effective_user.id)


def _chunks(text: str, size: int = 4000) -> list[str]:
    text = text or ""
    return [text[i:i + size] for i in range(0, len(text), size)] or [""]


async def _send(update: Update, text: str, reply_markup=None) -> None:
    chat = update.effective_chat
    parts = _chunks(text)
    for i, part in enumerate(parts):
        await chat.send_message(
            part,
            reply_markup=reply_markup if i == len(parts) - 1 else None,
        )


BTN_STUDY = "📚 O'qish"
BTN_GAME = "🎮 O'yin"
BTN_REFERRAL = "🎁 Do'stlar"
BTN_PROFILE = "👤 Profil"
BTN_HOME = "🏠 Menyu"
# Eski nomlar (moslik uchun)
BTN_SUBJECTS = BTN_STUDY
BTN_TUTOR = "🧠 AI ustoz"
BTN_SETTINGS = "⚙️ Sozlamalar"


def main_keyboard() -> ReplyKeyboardMarkup:
    """Minimal asosiy menyu: 4 ta tugma + (bo'lsa) bitta Mini App tugmasi."""
    rows: list[list[KeyboardButton]] = []
    wurl = _webapp_url()
    if wurl:
        rows.append([KeyboardButton("🚀 Mini App", web_app=WebAppInfo(url=wurl))])
    rows.extend([
        [KeyboardButton(BTN_STUDY), KeyboardButton(BTN_GAME)],
        [KeyboardButton(BTN_REFERRAL), KeyboardButton(BTN_PROFILE)],
    ])
    return ReplyKeyboardMarkup(
        rows,
        resize_keyboard=True,
        is_persistent=True,
    )


def home_keyboard() -> ReplyKeyboardMarkup:
    """Ichki bo'limlar uchun: pastda faqat 'Asosiy menyu' tugmasi."""
    return ReplyKeyboardMarkup(
        [[KeyboardButton(BTN_HOME)]],
        resize_keyboard=True,
    )


def _studio_inline_keyboard(start_param: str | None = None) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    wurl = _webapp_url(start_param=start_param)
    if wurl:
        rows.append([InlineKeyboardButton("🚀 ZIYO+ ochish", web_app=WebAppInfo(url=wurl))])
    rows.extend([
        [
            InlineKeyboardButton("📝 Referat", callback_data="menu:essay"),
            InlineKeyboardButton("📊 Taqdimot", callback_data="menu:presentation"),
        ],
        [
            InlineKeyboardButton("🧠 AI ustoz", callback_data="menu:tutor"),
            InlineKeyboardButton("📝 Imtihon", callback_data="menu:exam"),
        ],
        [
            InlineKeyboardButton("🎓 Yo'nalish", callback_data="menu:faculty"),
            InlineKeyboardButton("📖 Fanlarim", callback_data="menu:subjects"),
        ],
    ])
    return InlineKeyboardMarkup(rows)


async def _send_inner(update: Update, text: str, inline_markup=None) -> None:
    """Ichki javob: bitta xabar, doimiy asosiy klaviatura bilan. Ortiqcha matn yo'q."""
    if inline_markup is None:
        await _send(update, text, reply_markup=main_keyboard())
    else:
        await _send(update, text, reply_markup=inline_markup)


def _spawn(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _BG_TASKS.add(task)
    task.add_done_callback(_BG_TASKS.discard)
    return task


async def _watch_task(bot, chat_id: int, telegram_id: int, task_id) -> None:
    try:
        for _ in range(80):
            await asyncio.sleep(3)
            try:
                st = await bot_service.get_task_status(telegram_id, task_id)
            except Exception:  # noqa: BLE001
                continue
            status = str(st.get("status", "")).lower()
            if "succeeded" in status:
                try:
                    path, _fmt = await bot_service.get_document_file(
                        telegram_id, UUID(str((st.get("output_data") or {}).get("document_id")))
                    )
                except Exception as e:  # noqa: BLE001
                    logger.exception("Hujjat fayli olinmadi: %s", e)
                    await bot.send_message(chat_id, "✅ Vazifa tayyor, lekin faylni yuborib bo'lmadi. /profile orqali tekshiring.")
                    return
                with open(path, "rb") as fh:
                    await bot.send_document(chat_id=chat_id, document=fh, filename=path.name)
                return
            if "failed" in status:
                err_text = st.get("error_message") or "noma'lum xato"
                await bot.send_message(chat_id, f"❌ Xato: {err_text}")
                return
            if "waiting" in status:
                await bot.send_message(chat_id, "⏳ Bepul AI kvotasi tugadi — vazifa WAITING holatida. Kvota bo'shagach avtomatik davom etadi.")
                return
        await bot.send_message(chat_id, "⏳ Vazifa hali bajarilmoqda. Holatni /profile orqali tekshiring.")
    except Exception:  # noqa: BLE001
        logger.exception("Task kuzatuvchisi xato berdi")


async def _download_bytes(message) -> tuple[bytes, str]:
    if message.document is not None:
        f = await message.document.get_file()
        return bytes(await f.download_as_bytearray()), message.document.file_name or "file.pdf"
    if message.photo:
        f = await message.photo[-1].get_file()
        return bytes(await f.download_as_bytearray()), "photo.jpg"
    raise BotError("Fayl topilmadi. PDF yoki rasm yuboring.")


# ------------------------------------------------------------------ commands

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args or []
    arg = args[0].strip() if args else ""
    ref = arg if (arg and not arg.lower().startswith(("duel_", "pack_", "deck_"))) else None
    try:
        user = await bot_service.ensure_user(
            _tg_id(update), update.effective_user.username,
            update.effective_user.full_name, ref,
        )
    except BotError as e:
        await _send(update, f"⚠️ {e}")
        return

    # Deep-link: SOYA anonim o'yiniga qo'shilish
    if arg.lower().startswith("soya_"):
        code = arg[5:].strip().upper()
        await _soya_join_and_show(update, context, code)
        return

    # Deep-link: Duel challenge
    if arg.lower().startswith("duel_"):
        code = arg[5:]
        try:
            duel = await studio_service.get_duel_by_code(code)
            wurl = _webapp_url(start_param=f"duel_{duel['code']}")
            if wurl:
                kb = InlineKeyboardMarkup([[InlineKeyboardButton("⚔️ Duelni boshlash (Mini App)", web_app=WebAppInfo(url=wurl))]])
                await _send(
                    update,
                    f"⚔️ Sizni Bilim Jangiga chaqirishdi!\n"
                    f"📌 Mavzu: {duel['title']}\n"
                    f"❓ Savollar: {len(duel['questions'])} ta\n\n"
                    f"G'olib va ishtirokchilarga bonus kredit beriladi!",
                    reply_markup=kb,
                )
                return
            await _send(
                update,
                f"⚔️ Bilim Jangi: {duel['title']} ({len(duel['questions'])} savol)\n"
                f"Mini App URL sozlangach to'g'ridan-to'g'ri ilovada o'ynash mumkin!",
                reply_markup=main_keyboard(),
            )
            return
        except BotError as e:
            await _send(update, f"⚠️ {e}")

    # Deep-link: Shared Study Pack
    if arg.lower().startswith("pack_"):
        code = arg[5:]
        try:
            pack = await studio_service.get_study_pack_by_code(code)
            await studio_service.import_study_pack(user.id, code)
            await _send(
                update,
                f"📦 '{pack['title']}' o'quv xaritasi studiyangizga saqlandi!",
                reply_markup=_studio_inline_keyboard(start_param=arg),
            )
            return
        except BotError:
            pass

    # Deep-link: Shared Flashcard Deck
    if arg.lower().startswith("deck_"):
        code = arg[5:]
        try:
            res = await studio_service.import_shared_deck(user.id, code)
            await _send(
                update,
                f"🃏 '{res['title']}' flashcard to'plami sizga qo'shildi!",
                reply_markup=_studio_inline_keyboard(start_param=arg),
            )
            return
        except BotError:
            pass

    await _send(
        update,
        "👋 ZIYO+\nO'qish, tayyorlash va o'yin — bir joyda.\nKerakli bo'limni tanlang 👇",
        reply_markup=main_keyboard(),
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _send(
        update,
        "ℹ️ Asosiy buyruqlar\n"
        "/start — menyu\n"
        "/game — 🔮 SOYA anonim o'yini\n"
        "/tutor <savol> — AI ustoz\n"
        "/essay <mavzu> — referat\n"
        "/presentation <mavzu> — taqdimot\n"
        "/duel <mavzu> — 1v1 test\n"
        "/remind <mavzu> — imtihon eslatmasi\n"
        "/subjects — fanlarim\n"
        "/profile — profil\n"
        "/referral — do'stlar havolasi\n"
        "/credits — kreditlar",
        reply_markup=main_keyboard(),
    )


async def profile_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        await bot_service.ensure_user(_tg_id(update), update.effective_user.username,
                                      update.effective_user.full_name)
        p = await bot_service.get_profile(_tg_id(update))
    except BotError as e:
        await _send(update, f"⚠️ {e}")
        return
    await _send(
        update,
        f"👤 {p['full_name']}\n"
        f"🎓 {p['faculty']} · {p['mode']}\n"
        f"💎 {p['credits']} kredit · {p['tier']}\n"
        f"🔥 {p['streak_days']} kun · ⚡ {p['xp']} XP\n"
        f"🎁 {p['referral_code']}",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("⚙️ Sozlamalar", callback_data="menu:settings")]
        ]),
    )


async def credits_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        p = await bot_service.get_profile(_tg_id(update))
    except BotError as e:
        await _send(update, f"⚠️ {e}")
        return
    await _send(update, f"💎 Kreditlar: {p['credits']} · Tarif: {p['tier']}", reply_markup=main_keyboard())


async def referral_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        await bot_service.ensure_user(_tg_id(update), update.effective_user.username,
                                      update.effective_user.full_name)
        s = await bot_service.get_referral_stats(_tg_id(update))
    except BotError as e:
        await _send(update, f"⚠️ {e}")
        return
    await _send(
        update,
        f"🎁 Do'stlarni taklif qiling\n{s['referral_link']}\n\n"
        f"👥 {s['total_referrals']} ta taklif · ✅ {s['completed_rewards']} mukofot\n"
        f"⏳ {s.get('pending_rewards', 0)} kutilmoqda · 💎 {s['total_credits_earned']} kredit\n\n"
        "Do'stingiz havoladan kirib birinchi xizmatdan foydalansa, ikkalangizga kredit beriladi.",
        reply_markup=main_keyboard(),
    )


async def faculty_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from app.services.faculty_ai import FACULTY_PROFILES

    rows = []
    row = []
    for key, prof in FACULTY_PROFILES.items():
        row.append(InlineKeyboardButton(f"{prof['emoji']} {prof['label']}", callback_data=f"faculty:{key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    await _send_inner(
        update,
        "🎓 Kim ekaningizni va yo'nalishingizni tanlang.\n"
        "Shundan keyin AI ustoz, testlar, flashcardlar va taqdimotlar sizga moslashadi:",
        InlineKeyboardMarkup(rows),
    )


async def subjects_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _show_subjects(update, context)


async def tutor_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = " ".join(context.args or []).strip()
    if not q:
        context.user_data["awaiting"] = "tutor_question"
        await _send(update, "🧠 Savolingizni yozing:")
        return
    await _answer_tutor(update, q)


async def essay_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    topic = " ".join(context.args or []).strip()
    if not topic:
        context.user_data["awaiting"] = "essay_topic"
        await _send(update, "📚 Referat mavzusini yozing:")
        return
    await _start_essay(update, context, topic)


async def presentation_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    topic = " ".join(context.args or []).strip()
    if not topic:
        context.user_data["awaiting"] = "presentation_topic"
        await _send(update, "📊 Taqdimot mavzusini yozing:")
        return
    await _ask_presentation_template(update, context, topic)


async def duel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    topic = " ".join(context.args or []).strip()
    if not topic:
        context.user_data["awaiting"] = "duel_topic"
        await _send(update, "⚔️ Bilim Jangi (Duel) mavzusini yozing:")
        return
    await _start_duel(update, topic)


# ------------------------------------------------------------------ SOYA game

def _soya_lobby_text(game: soya_game.SoyaGame, tg_id: int) -> str:
    lines = [
        f"🔮 SOYA · kod {game.code}",
        "Anonim so'z o'yini. Ismlar yashirin — faqat raqamlar.",
        "",
        "Qo'shilganlar:",
    ]
    for p in sorted(game.players.values(), key=lambda x: x.number):
        marks = []
        if p.tg_id == game.host_id:
            marks.append("egasi")
        if p.tg_id == tg_id:
            marks.append("siz")
        suffix = f" ({', '.join(marks)})" if marks else ""
        lines.append(f"#{p.number}{suffix}")
    lines.append("")
    lines.append(
        f"👥 {len(game.players)}/{soya_game.MAX_PLAYERS} · "
        f"kamida {soya_game.MIN_PLAYERS} kishi kerak"
    )
    return "\n".join(lines)


async def _soya_link(code: str) -> str:
    from app.services.bot_links import get_bot_username
    bot_name = await get_bot_username()
    return f"https://t.me/{bot_name}?start=soya_{code}"


def _soya_lobby_kb(game: soya_game.SoyaGame, tg_id: int) -> InlineKeyboardMarkup | None:
    if game.state != "lobby":
        return None
    rows: list[list[InlineKeyboardButton]] = []
    if tg_id == game.host_id:
        rows.append([InlineKeyboardButton("▶️ Boshlash", callback_data=f"soya_start:{game.code}")])
    rows.append([
        InlineKeyboardButton("🔄 Yangilash", callback_data=f"soya_refresh:{game.code}"),
        InlineKeyboardButton("🚪 Chiqish", callback_data=f"soya_leave:{game.code}"),
    ])
    return InlineKeyboardMarkup(rows)


async def _send_soya_lobby(update, game: soya_game.SoyaGame, tg_id: int, prefix: str = "") -> None:
    link = await _soya_link(game.code)
    text = prefix + _soya_lobby_text(game, tg_id) + f"\n\n🔗 Do'stlarga havola:\n{link}"
    await _send(update, text, reply_markup=_soya_lobby_kb(game, tg_id))


async def _soya_join_and_show(update, context, code: str) -> None:
    try:
        user = update.effective_user
        await bot_service.ensure_user(_tg_id(update), user.username, user.full_name)
        game, joined = soya_game.join_game(code, _tg_id(update), user.full_name or "")
    except (BotError, soya_game.SoyaError) as e:
        await _send(update, f"⚠️ {e}", reply_markup=main_keyboard())
        return
    prefix = "✅ Siz o'yinga qo'shildingiz.\n\n" if joined else "🔮 Siz allaqachon bu o'yindasiz.\n\n"
    await _send_soya_lobby(update, game, _tg_id(update), prefix=prefix)


async def _show_study_menu(update) -> None:
    await _send(
        update,
        "📚 O'qish\nNima tayyorlaymiz?",
        reply_markup=_studio_inline_keyboard(),
    )


async def _show_games(update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("awaiting", None)
    await _send(
        update,
        "🎮 O'yinlar\n\n"
        "🔮 SOYA — anonim so'z o'yini.\n"
        "4–10 kishi · ismlar yashirin · 1 so'z ishora · ovoz berish.\n"
        "Hamma bir so'z oladi, faqat bittasida soya bor.",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🔮 Soya yaratish", callback_data="soya_create")],
            [InlineKeyboardButton("🔑 Kod bilan qo'shilish", callback_data="soya_enter")],
        ]),
    )


async def game_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _show_games(update, context)


async def _soya_send(bot, chat_id: int, text: str, kb=None) -> None:
    try:
        await bot.send_message(chat_id=chat_id, text=text, reply_markup=kb)
    except Exception as e:  # noqa: BLE001
        logger.debug("SOYA xabar yuborilmadi %s: %s", chat_id, e)


async def _soya_launch(bot, game: soya_game.SoyaGame) -> None:
    for p in sorted(game.players.values(), key=lambda x: x.number):
        try:
            await bot.send_chat_action(chat_id=p.tg_id, action="typing")
            await bot.send_dice(chat_id=p.tg_id, emoji="🎲")
        except Exception:  # noqa: BLE001
            pass
        await _soya_send(
            bot, p.tg_id,
            f"🔮 So'zingiz: {p.word}\n\n"
            "Bu so'zni hech kimga aytmang.\n"
            "Endi 1 ta so'z bilan ishora yozing (masalan: «issiq»).\n"
            f"⏳ {soya_game.CLUE_LIMIT} soniya",
        )
    _spawn(_soya_watch_clues(bot, game.code, game.round))


async def _soya_submit_clue(update, context, text: str, game: soya_game.SoyaGame) -> None:
    try:
        game, done = soya_game.submit_clue(game.code, _tg_id(update), text)
    except soya_game.SoyaError as e:
        await _send(update, f"⚠️ {e}")
        return
    await _send(update, "✅ Ishora yozildi. Boshqalar kutilmoqda…")
    if done:
        await _soya_broadcast_clues(context.bot, game.code)


async def _soya_broadcast_clues(bot, code: str) -> None:
    game = soya_game.close_clue(code)
    if game is None or game.state != "vote":
        return
    active = soya_game.active_players(game)
    lines = [f"🔮 {game.round}-raund ishoralari:"]
    for p in active:
        lines.append(f"#{p.number} — {p.clue or '—'}")
    text = "\n".join(lines) + "\n\nKim soya? Ovoz bering 👇"
    for p in active:
        rows: list[list[InlineKeyboardButton]] = []
        row: list[InlineKeyboardButton] = []
        for t in active:
            if t.tg_id == p.tg_id:
                continue
            row.append(InlineKeyboardButton(
                f"#{t.number}", callback_data=f"soya_vote:{code}:{t.number}"
            ))
            if len(row) == 4:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        await _soya_send(bot, p.tg_id, text, InlineKeyboardMarkup(rows) if rows else None)
    _spawn(_soya_watch_votes(bot, code, game.round))


async def _soya_finish_vote(bot, code: str) -> None:
    game = soya_game.close_vote(code)
    if game is None or game.last_eliminated is None:
        return
    out_no = game.last_eliminated
    shadow_no = soya_game.shadow_number(game)
    words = f"\n\n🔑 Aholi so'zi: {game.civil_word}\n🌑 Soya so'zi: {game.shadow_word}"
    if game.state == "ended":
        if game.winner == "civil":
            head = (
                f"🗳 #{out_no} chiqarildi.\n"
                f"🎭 #{out_no} — SOYA edi!\n"
                "🎉 Aholi g'alaba qozondi!"
            )
        else:
            head = (
                f"🗳 #{out_no} chiqarildi.\n"
                "😇 U oddiy aholi edi.\n"
                f"🕵️ Soya yashirinib qoldi — #{shadow_no} g'alaba qozondi!"
            )
        for p in game.players.values():
            await _soya_send(bot, p.tg_id, head + words + "\n\nYana o'ynash: 🎮 O'yin")
        return

    head = (
        f"🗳 #{out_no} chiqarildi.\n"
        "😇 U oddiy aholi edi. Soya oramizda…"
    )
    for p in soya_game.active_players(game):
        await _soya_send(
            bot, p.tg_id,
            head + f"\n\n🔮 {game.round}-raund: 1 so'z bilan yangi ishora yozing.",
        )
    for p in game.players.values():
        if not p.active:
            await _soya_send(
                bot, p.tg_id,
                f"👻 Siz kuzatuvchisiz. #{p.number} — siz edingiz. Qolganlar o'ynayapti.",
            )
    _spawn(_soya_watch_clues(bot, code, game.round))


async def _soya_watch_clues(bot, code: str, rnd: int) -> None:
    await asyncio.sleep(soya_game.CLUE_LIMIT + 1)
    game = soya_game.get_game(code)
    if game is not None and game.state == "clue" and game.round == rnd:
        await _soya_broadcast_clues(bot, code)


async def _soya_watch_votes(bot, code: str, rnd: int) -> None:
    await asyncio.sleep(soya_game.VOTE_LIMIT + 1)
    game = soya_game.get_game(code)
    if game is not None and game.state == "vote" and game.round == rnd:
        await _soya_finish_vote(bot, code)


async def remind_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    topic = " ".join(context.args or []).strip()
    if not topic:
        context.user_data["awaiting"] = "remind_title"
        await _send(update, "⏰ Ertangi imtihon nomini yozing (24 soatlik eslatma va reja tuziladi):")
        return
    try:
        await bot_service.ensure_user(_tg_id(update), update.effective_user.username, update.effective_user.full_name)
        rem = await bot_service.create_bot_reminder(_tg_id(update), topic, hours_from_now=24)
        await _send(update, f"⏰ Eslatma qo'shildi: {rem['title']}\nBot imtihondan 3 soat va 30 daqiqa oldin eslatadi!", reply_markup=main_keyboard())
    except BotError as e:
        await _send(update, f"⚠️ {e}")


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await bot_service.is_admin(_tg_id(update)):
        await _send(update, "⛔ Bu buyruq faqat administrator uchun.")
        return
    rows = [
        [InlineKeyboardButton("⚡ AI Provayderlarni Testlash", callback_data="admin:probe_ai")],
        [InlineKeyboardButton("📊 Statistika", callback_data="admin:stats"),
         InlineKeyboardButton("👥 Foydalanuvchilar", callback_data="admin:users")],
        [InlineKeyboardButton("📋 Vazifalar", callback_data="admin:tasks"),
         InlineKeyboardButton("🧾 Audit jurnali", callback_data="admin:audit")],
        [InlineKeyboardButton("🌐 Mini App URL sozlash", callback_data="admin:set_webapp"),
         InlineKeyboardButton("📣 Hammaga xabar", callback_data="admin:broadcast")],
    ]
    admin_url = _webapp_url(path="/admin")
    if admin_url:
        rows.insert(0, [InlineKeyboardButton("🛡️ Admin Cockpit (Mini App)", web_app=WebAppInfo(url=admin_url))])
    await _send_inner(update, "⚙️ Administrator Boshqaruv Markazi:", InlineKeyboardMarkup(rows))


# ------------------------------------------------------------------ flows

async def _answer_tutor(update: Update, question: str) -> None:
    try:
        res = await bot_service.tutor_ask(_tg_id(update), question)
    except BotError as e:
        await _send(update, f"⚠️ {e}")
        return
    prefix = f"🤖 AI ustoz ({res.get('provider')}):\n" if res.get("ai_mode") == "real" else "ℹ️ Demo rejimi:\n"
    await _send_inner(update, prefix + (res.get("answer") or ""))


async def _start_essay(update: Update, context: ContextTypes.DEFAULT_TYPE, topic: str) -> None:
    try:
        await bot_service.ensure_user(_tg_id(update), update.effective_user.username,
                                      update.effective_user.full_name)
        task_id = await bot_service.create_essay(_tg_id(update), topic)
    except BotError as e:
        await _send(update, f"⚠️ {e}")
        return
    await _send_inner(update, "📝 Referat tayyorlanmoqda... Tayyor bo'lgach faylni shu yerga yuboraman.")
    _spawn(_watch_task(context.bot, update.effective_chat.id, _tg_id(update), task_id))


async def _ask_presentation_template(update: Update, context: ContextTypes.DEFAULT_TYPE, topic: str) -> None:
    """Show ready-made slide designs. One tap starts the generation."""
    from app.services.presentation_templates import SLIDE_TEMPLATES

    context.user_data["awaiting"] = None
    context.user_data["presentation_topic_pending"] = topic[:200]
    rows = []
    row = []
    for tpl in SLIDE_TEMPLATES:
        row.append(InlineKeyboardButton(
            f"{tpl['emoji']} {tpl['name']}", callback_data=f"pres_tpl:{tpl['id']}"
        ))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    await _send_inner(
        update,
        f"🎨 \"{topic[:80]}\" mavzusi uchun tayyor dizaynni tanlang.\n"
        "Har biri sodda va chiroyli. Keyin hammasini o'zim tayyorlab beraman.",
        InlineKeyboardMarkup(rows),
    )


async def _start_presentation(update: Update, context: ContextTypes.DEFAULT_TYPE, topic: str, template: str = "navy") -> None:
    from app.services.presentation_templates import template_label

    try:
        await bot_service.ensure_user(_tg_id(update), update.effective_user.username,
                                      update.effective_user.full_name)
        task_id = await bot_service.create_presentation(_tg_id(update), topic, template=template)
    except BotError as e:
        await _send(update, f"⚠️ {e}")
        return
    await _send_inner(
        update,
        f"📊 {template_label(template)} dizaynida taqdimot tayyorlanmoqda...\n"
        "Tayyor bo'lgach faylni shu yerga yuboraman.",
    )
    _spawn(_watch_task(context.bot, update.effective_chat.id, _tg_id(update), task_id))


async def _start_duel(update: Update, topic: str) -> None:
    try:
        await bot_service.ensure_user(_tg_id(update), update.effective_user.username, update.effective_user.full_name)
        duel = await bot_service.create_bot_duel(_tg_id(update), topic)
    except BotError as e:
        await _send(update, f"⚠️ {e}")
        return
    wurl = _webapp_url(start_param=f"duel_{duel['code']}")
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("⚔️ Duelni ochish", web_app=WebAppInfo(url=wurl))]]) if wurl else None
    await _send(
        update,
        f"⚔️ Bilim Jangi tayyor: {duel['title']}\n"
        f"Do'stingizga yuboring:\n{duel['share_link']}",
        reply_markup=kb or main_keyboard(),
    )


async def _show_subjects(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        subjects = await bot_service.list_subjects(_tg_id(update))
    except BotError as e:
        await _send(update, f"⚠️ {e}")
        return
    rows = [[InlineKeyboardButton(f"📖 {s['name']} ({s['materials_count']} fayl)",
                                   callback_data=f"subject:{s['id']}")] for s in subjects]
    rows.append([InlineKeyboardButton("➕ Yangi fan yaratish", callback_data="subject_new")])
    await _send_inner(update, "📖 Mening fanlarim:", InlineKeyboardMarkup(rows))


def _subject_keyboard(subject_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💬 Materiallar bo'yicha savol", callback_data=f"subject_chat:{subject_id}")],
        [InlineKeyboardButton("📝 Konspekt tayyorlash", callback_data=f"subject_summary:{subject_id}")],
        [InlineKeyboardButton("⬆️ Material yuklash (PDF)", callback_data=f"subject_upload:{subject_id}")],
        [InlineKeyboardButton("📂 Materiallar ro'yxati", callback_data=f"subject_materials:{subject_id}")],
        [InlineKeyboardButton("🗑 Fanni o'chirish", callback_data=f"subject_delete:{subject_id}")],
        [InlineKeyboardButton("⬅️ Fanlar ro'yxati", callback_data="menu:subjects")],
        [InlineKeyboardButton(BTN_HOME, callback_data="menu:home")],
    ])


async def _send_exam_question(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    exam = context.user_data.get("exam") or {}
    questions = exam.get("questions") or []
    idx = exam.get("idx", 0)
    if idx >= len(questions):
        await _finish_exam(update, context)
        return
    q = questions[idx]
    options = q.get("options") or []
    text = f"📝 Savol {idx + 1}/{len(questions)}\n{q['question_text']}"
    if options:
        rows = []
        for i, opt in enumerate(options):
            letter = opt[0].upper() if opt and opt[0].isalpha() else chr(65 + i)
            rows.append([InlineKeyboardButton(opt[:60], callback_data=f"exam_answer:{letter}")])
        await _send(update, text, reply_markup=InlineKeyboardMarkup(rows))
    else:
        context.user_data["awaiting"] = "exam_text_answer"
        await _send_inner(update, text + "\n\nJavobingizni matn qilib yozing:")


async def _finish_exam(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    exam = context.user_data.pop("exam", {}) or {}
    answers = exam.get("answers") or {}
    try:
        res = await bot_service.submit_exam_answers(_tg_id(update), UUID(exam["exam_id"]), answers)
    except BotError as e:
        await _send(update, f"⚠️ {e}")
        return
    lines = [f"🏁 Test yakunlandi!\nNatija: {res['score_percent']}% ({res['correct']}/{res['total']} to'g'ri)"]
    for d in res["details"]:
        if not d["is_correct"]:
            correct_text = d.get("correct_answer") or "faylda ko'rsatilmagan"
            lines.append(
                f"\n❌ Noto'g'ri: {d.get('given') or '—'}"
                f"\n✅ To'g'ri javob: {correct_text}"
                + (f"\n💡 {d['explanation']}" if d.get("explanation") else "")
            )
    await _send(update, "\n".join(lines), reply_markup=main_keyboard())


# ------------------------------------------------------------------ text / files

async def _show_main_menu(update: Update, text: str = "Quyidagi xizmatlardan birini tanlang:") -> None:
    await _send(update, text, reply_markup=main_keyboard())


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (update.effective_message.text or "").strip()
    if text == BTN_HOME:
        context.user_data.pop("awaiting", None)
        context.user_data.pop("subject_id", None)
        await _show_main_menu(update)
        return
    if text in (BTN_STUDY, BTN_SUBJECTS):
        context.user_data.pop("awaiting", None)
        await _show_study_menu(update)
        return
    if text == BTN_GAME:
        await _show_games(update, context)
        return
    if text == BTN_REFERRAL:
        context.user_data.pop("awaiting", None)
        await referral_cmd(update, context)
        return
    if text == BTN_PROFILE:
        context.user_data.pop("awaiting", None)
        await profile_cmd(update, context)
        return
    if text == BTN_TUTOR:
        context.user_data["awaiting"] = "tutor_question"
        await _send_inner(update, "🧠 Savolingizni yozing:")
        return
    if text == BTN_SETTINGS:
        context.user_data.pop("awaiting", None)
        await _show_settings(update)
        return

    awaiting = context.user_data.pop("awaiting", None)
    tg = _tg_id(update)
    try:
        # Har qanday matn yoki tugmadan oldin foydalanuvchi bazada borligini kafolatlaymiz
        await bot_service.ensure_user(tg, update.effective_user.username, update.effective_user.full_name)
        if awaiting == "soya_code":
            await _soya_join_and_show(update, context, text.strip().upper())
            return
        if awaiting is None:
            soya = soya_game.find_clue_game(tg)
            if soya is not None:
                await _soya_submit_clue(update, context, text, soya)
                return
        if awaiting == "essay_topic":
            await _start_essay(update, context, text)
        elif awaiting == "presentation_topic":
            await _ask_presentation_template(update, context, text)
        elif awaiting == "tutor_question":
            await _answer_tutor(update, text)
        elif awaiting == "duel_topic":
            await _start_duel(update, text)
        elif awaiting == "remind_title":
            rem = await bot_service.create_bot_reminder(tg, text, hours_from_now=24)
            await _send(update, f"⏰ Eslatma saqlandi: {rem['title']}", reply_markup=main_keyboard())
        elif awaiting == "admin_webapp_url":
            url = await bot_service.admin_set_webapp_url(tg, text)
            await sync_menu_button()
            await _send(update, f"✅ Mini App URL ulandi: {url}/app", reply_markup=main_keyboard())
        elif awaiting == "admin_broadcast":
            targets = await bot_service.admin_broadcast_targets(tg)
            sent = 0
            for chat_id in targets:
                try:
                    await context.bot.send_message(chat_id=chat_id, text=text)
                    sent += 1
                except Exception:
                    pass
            await _send(update, f"📣 Xabar yuborildi: {sent}/{len(targets)}", reply_markup=main_keyboard())
        elif awaiting == "subject_name":
            res = await bot_service.create_subject(tg, text)
            await _send_inner(update, f"✅ Fan yaratildi: {res['name']}\nEndi material yuklang:",
                              _subject_keyboard(res["id"]))
        elif awaiting == "subject_chat":
            sid = context.user_data.pop("subject_id", None)
            if not sid:
                await _send(update, "Avval fanni tanlang (📖 Mening fanlarim).")
                return
            res = await bot_service.subject_chat(tg, UUID(sid), text)
            src = ""
            if res.get("sources"):
                src = "\n\n📄 Manbalar:\n" + "\n".join(
                    f"• {s['title']}, {s['page'] or '?'}-sahifa" for s in res["sources"]
                )
            await _send_inner(update, res["answer"] + src)
        elif awaiting == "promo_code":
            msg = await bot_service.apply_promo(tg, text)
            await _send_inner(update, f"🎉 {msg}")
        elif awaiting == "exam_text_answer":
            exam = context.user_data.get("exam") or {}
            questions = exam.get("questions") or []
            idx = exam.get("idx", 0)
            if idx < len(questions):
                exam.setdefault("answers", {})[questions[idx]["id"]] = text
                exam["idx"] = idx + 1
                await _send_exam_question(update, context)
        else:
            await _show_main_menu(update)
    except BotError as e:
        await _send(update, f"⚠️ {e}")


async def on_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    awaiting = context.user_data.get("awaiting")
    tg = _tg_id(update)
    msg = update.effective_message
    try:
        content, filename = await _download_bytes(msg)
        if awaiting == "exam_file":
            context.user_data.pop("awaiting", None)
            res = await bot_service.process_exam_file(tg, filename, content)
            questions = await bot_service.get_exam_questions(tg, UUID(res["id"]))
            if not questions:
                await _send(update, "⚠️ Fayldan savollar ajratib bo'lmadi. Matnli PDF yuboring yoki savollarni qo'lda tekshiring.")
                return
            context.user_data["exam"] = {"exam_id": res["id"], "questions": questions, "idx": 0, "answers": {}}
            await _send(update, f"✅ {res['total_questions']} ta savol ajratildi. Test boshlanadi!")
            await _send_exam_question(update, context)
        elif awaiting == "upload_material":
            sid = context.user_data.pop("subject_id", None)
            context.user_data.pop("awaiting", None)
            if not sid:
                await _send(update, "Avval fanni tanlang (📖 Mening fanlarim).")
                return
            res = await bot_service.upload_material(tg, UUID(sid), filename, content)
            await _send(update, f"✅ Material yuklandi: {res['title']} ({res['page_count']} sahifa)")
        elif msg.photo:
            # Vision AI automatic analysis for direct photos (anatomy, ECG, legal doc, test)
            await bot_service.ensure_user(tg, update.effective_user.username, update.effective_user.full_name)
            res = await bot_service.analyze_photo_message(tg, content, msg.caption or "")
            prefix = f"🔍 Vision AI ({res['provider']}):\n" if res.get("ai_mode") == "real" else "ℹ️ Demo rejimi:\n"
            await _send(update, prefix + res["answer"], reply_markup=main_keyboard())
        else:
            await _send(update, "Avval menyudan xizmatni tanlang: 📝 Imtihon (fayl yuborish) yoki 📖 Mening fanlarim → Material yuklash.")
    except BotError as e:
        await _send(update, f"⚠️ {e}")


# ------------------------------------------------------------------ callbacks

async def _show_settings(update: Update) -> None:
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🎓 Yo'nalish (Tibbiyot / Yuridik)", callback_data="menu:faculty")],
        [InlineKeyboardButton("🎚 Oddiy rejim", callback_data="mode:simple"),
         InlineKeyboardButton("🎓 Professional rejim", callback_data="mode:pro")],
        [InlineKeyboardButton("🎁 Promo-kod ishlatish", callback_data="promo")],
        [InlineKeyboardButton("🗑 Ma'lumotlarimni o'chirish", callback_data="delete_data")],
    ])
    await _send_inner(update, "⚙️ Sozlamalar:", kb)


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    tg = _tg_id(update)
    chat_update = update

    async def reply(text: str, kb=None):
        if kb is None:
            await _send(chat_update, text, reply_markup=main_keyboard())
        else:
            await _send_inner(chat_update, text, kb)

    try:
        if data.startswith("menu:"):
            section = data.split(":", 1)[1]
            if section == "essay":
                context.user_data["awaiting"] = "essay_topic"
                await reply("📚 Referat mavzusini yozing:")
            elif section == "presentation":
                context.user_data["awaiting"] = "presentation_topic"
                await reply("📊 Taqdimot mavzusini yozing (masalan: Suvning aylanishi):")
            elif section == "tutor":
                context.user_data["awaiting"] = "tutor_question"
                await reply("🧠 Savolingizni yozing:")
            elif section == "exam":
                context.user_data["awaiting"] = "exam_file"
                await reply("📝 Imtihon faylini yuboring (PDF yoki rasm). Savollar OCR / Vision AI orqali ajratiladi:")
            elif section == "duel":
                context.user_data["awaiting"] = "duel_topic"
                await reply("⚔️ Bilim Jangi (Duel) mavzusini yozing:")
            elif section == "game":
                await _show_games(update, context)
            elif section == "faculty":
                await faculty_cmd(update, context)
            elif section == "subjects":
                await _show_subjects(update, context)
            elif section == "referral":
                await referral_cmd(update, context)
            elif section == "profile":
                await profile_cmd(update, context)
            elif section == "settings":
                await _show_settings(update)
            elif section == "home":
                context.user_data.pop("awaiting", None)
                context.user_data.pop("subject_id", None)
                await _show_main_menu(update)
            return

        if data == "soya_create":
            existing = soya_game.find_active_game(tg)
            if existing is not None:
                await _send_soya_lobby(chat_update, existing, tg,
                                       prefix="🔮 Siz allaqachon o'yindasiz.\n\n")
                return
            try:
                game = soya_game.create_game(tg, update.effective_user.full_name or "")
            except soya_game.SoyaError as e:
                await _send(chat_update, f"⚠️ {e}")
                return
            await _send_soya_lobby(chat_update, game, tg)
            return

        if data == "soya_enter":
            context.user_data["awaiting"] = "soya_code"
            await _send(chat_update, "🔑 O'yin kodini yozing:")
            return

        if data.startswith("soya_refresh:"):
            code = data.split(":", 1)[1]
            game = soya_game.get_game(code)
            if game is None:
                await _send(chat_update, "⚠️ O'yin topilmadi yoki tugagan.")
                return
            await _send_soya_lobby(chat_update, game, tg)
            return

        if data.startswith("soya_leave:"):
            code = data.split(":", 1)[1]
            try:
                soya_game.leave_lobby(code, tg)
            except soya_game.SoyaError as e:
                await _send(chat_update, f"⚠️ {e}")
                return
            await _send(chat_update, "🚪 O'yindan chiqdingiz.", reply_markup=main_keyboard())
            return

        if data.startswith("soya_start:"):
            code = data.split(":", 1)[1]
            try:
                game = soya_game.start_game(code, tg)
            except soya_game.SoyaError as e:
                await query.answer(str(e)[:180], show_alert=True)
                return
            await query.answer("O'yin boshlandi! 🎲")
            try:
                await query.edit_message_reply_markup(reply_markup=None)
            except Exception:  # noqa: BLE001
                pass
            await _soya_launch(context.bot, game)
            return

        if data.startswith("soya_vote:"):
            parts = data.split(":")
            if len(parts) != 3 or not parts[2].isdigit():
                return
            code = parts[1]
            try:
                game, done = soya_game.submit_vote(code, tg, int(parts[2]))
            except soya_game.SoyaError as e:
                await query.answer(str(e)[:180], show_alert=True)
                return
            await query.answer("Ovoz qabul qilindi ✅")
            try:
                await query.edit_message_reply_markup(reply_markup=None)
            except Exception:  # noqa: BLE001
                pass
            if done:
                await _soya_finish_vote(context.bot, code)
            return

        if data.startswith("pres_tpl:"):
            template = data.split(":", 1)[1]
            topic = context.user_data.pop("presentation_topic_pending", None)
            if not topic:
                await reply("Mavzu esdan chiqdi. Iltimos, mavzuni qayta yozing.")
                return
            await _start_presentation(update, context, topic, template)
            return

        if data.startswith("faculty:"):
            fac = data.split(":", 1)[1]
            try:
                await bot_service.set_faculty(tg, fac)
            except BotError as e:
                await reply(f"⚠️ {e}")
                return
            from app.services.faculty_ai import get_faculty_profile
            prof = get_faculty_profile(fac)
            await reply(f"✅ Yo'nalish saqlandi: {prof['emoji']} {prof['label']}")
            return

        if data.startswith("mode:"):
            mode = data.split(":", 1)[1]
            await bot_service.set_mode(tg, mode)
            await reply(f"✅ Rejim o'rnatildi: {mode}")
            return

        if data == "promo":
            context.user_data["awaiting"] = "promo_code"
            await reply("🎁 Promo-kodni yozing:")
            return

        if data == "delete_data":
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Ha, o'chirish", callback_data="delete_data_confirm")],
                [InlineKeyboardButton("⬅️ Bekor qilish", callback_data="menu:settings")],
            ])
            await reply("⚠️ Barcha ma'lumotlaringiz va fayllaringiz o'chiriladi. Tasdiqlaysizmi?", kb)
            return
        if data == "delete_data_confirm":
            await bot_service.delete_user_data(tg)
            await reply("🗑 Ma'lumotlaringiz o'chirildi. Qayta boshlash uchun /start bosing.")
            return

        if data == "subject_new":
            context.user_data["awaiting"] = "subject_name"
            await reply("📖 Yangi fan nomini yozing:")
            return

        if data.startswith("subject:"):
            sid = data.split(":", 1)[1]
            await reply("📖 Fan:", _subject_keyboard(sid))
            return

        if data.startswith("subject_chat:"):
            sid = data.split(":", 1)[1]
            context.user_data["awaiting"] = "subject_chat"
            context.user_data["subject_id"] = sid
            await reply("💬 Savolingizni yozing (faqat shu fan materiallari asosida javob beriladi):")
            return

        if data.startswith("subject_summary:"):
            sid = data.split(":", 1)[1]
            res = await bot_service.subject_summary(tg, UUID(sid))
            prefix = "" if res.get("ai_mode") == "real" else "ℹ️ Demo rejimi:\n"
            await reply(prefix + res["answer"])
            return

        if data.startswith("subject_upload:"):
            sid = data.split(":", 1)[1]
            context.user_data["awaiting"] = "upload_material"
            context.user_data["subject_id"] = sid
            await reply("⬆️ PDF/ma'ruza faylini yuboring:")
            return

        if data.startswith("subject_materials:"):
            sid = data.split(":", 1)[1]
            mats = await bot_service.list_materials(tg, UUID(sid))
            text = "📂 Materiallar:\n" + ("\n".join(f"• {m['title']} ({m['page_count']} sahifa)" for m in mats) or "Hali material yo'q.")
            await reply(text, _subject_keyboard(sid))
            return

        if data.startswith("subject_delete_confirm:"):
            sid = data.split(":", 1)[1]
            await bot_service.delete_subject(tg, UUID(sid))
            await reply("🗑 Fan o'chirildi.")
            return

        if data.startswith("subject_delete:"):
            sid = data.split(":", 1)[1]
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Ha, o'chirish", callback_data=f"subject_delete_confirm:{sid}")],
                [InlineKeyboardButton("⬅️ Bekor qilish", callback_data=f"subject:{sid}")],
            ])
            await reply("⚠️ Fanni va barcha materiallarini o'chirishni tasdiqlaysizmi?", kb)
            return

        if data.startswith("exam_answer:"):
            letter = data.split(":", 1)[1]
            exam = context.user_data.get("exam") or {}
            questions = exam.get("questions") or []
            idx = exam.get("idx", 0)
            if idx >= len(questions):
                return
            q = questions[idx]
            exam.setdefault("answers", {})[q["id"]] = letter
            exam["idx"] = idx + 1
            correct = q.get("correct_answer")
            if correct:
                fb = "✅ To'g'ri!" if letter.upper() == str(correct).upper() else f"❌ Noto'g'ri. To'g'ri javob: {correct}"
            else:
                fb = "ℹ️ Bu savolning to'g'ri javobi faylda ko'rsatilmagan."
            if q.get("explanation"):
                fb += f"\n💡 {q['explanation']}"
            await reply(fb)
            await _send_exam_question(update, context)
            return

        if data.startswith("admin:"):
            if not await bot_service.is_admin(tg):
                await reply("⛔ Faqat administrator uchun.")
                return
            section = data.split(":", 1)[1]
            if section == "probe_ai":
                await _send(chat_update, "⏳ Barcha AI provayderlar jonli tekshirilmoqda...")
                results = await bot_service.admin_probe_ai(tg)
                if not results:
                    await reply("⚠️ Hech qanday AI kalit topilmadi. Hosting env ga GEMINI_API_KEY / GROQ_API_KEY / NVIDIA_API_KEY kiriting.")
                    return
                lines = ["⚡ AI Provayder Diagnostikasi:"]
                for r in results:
                    if r.get("ok"):
                        lines.append(f"✅ {r['provider']}: {r.get('model')} ({r.get('latency_ms')}ms)")
                    else:
                        lines.append(f"❌ {r['provider']}: {r.get('error')}")
                await reply("\n".join(lines))
            elif section == "set_webapp":
                context.user_data["awaiting"] = "admin_webapp_url"
                await reply("🌐 Mini App uchun HTTPS domeningizni yuboring (masalan: https://my-app.bot-hosting.net):")
            elif section == "broadcast":
                context.user_data["awaiting"] = "admin_broadcast"
                await reply("📣 Barcha faol foydalanuvchilarga yuboriladigan xabar matnini yozing:")
            elif section == "stats":
                s = await bot_service.admin_stats(tg)
                providers = ", ".join(
                    f"{p['provider']}({'real' if p['ai_mode'] == 'real' and p['configured'] else p['ai_mode']})"
                    for p in s["ai_providers"]
                )
                await reply(
                    f"📊 Statistika:\nFoydalanuvchilar: {s['total_users']} (faol: {s['active_users']}, premium: {s['premium_users']})\n"
                    f"Vazifalar: {s['total_tasks']} (xato: {s['failed_tasks']})\n"
                    f"Referal mukofotlari: {s['completed_referral_rewards']}\n"
                    f"OCR/Vision: {'bor' if s['ocr_available'] else 'yo‘q'}\nAI: {providers}"
                )
            elif section == "users":
                users = await bot_service.admin_list_users(tg, limit=15)
                await reply("👥 Oxirgi foydalanuvchilar:\n" + "\n".join(
                    f"• {u['full_name']} (tg:{u['telegram_id']}) — {u['credits']} kredit, {u['tier']}" for u in users
                ) or "Yo'q")
            elif section == "tasks":
                tasks = await bot_service.admin_list_tasks(tg, limit=15)
                await reply("📋 Oxirgi vazifalar:\n" + "\n".join(
                    f"• {t['status']} retry={t['retry_count']} {t.get('error_message') or ''}" for t in tasks
                ) or "Yo'q")
            elif section == "audit":
                rows = await bot_service.admin_list_audit(tg, limit=15)
                await reply("🧾 Audit jurnali:\n" + "\n".join(
                    f"• {r['action']} → {r['target_type']}:{r['target_id']}" for r in rows
                ) or "Yo'q")
            return
    except BotError as e:
        await reply(f"⚠️ {e}")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.exception("Telegram handler xatosi", exc_info=context.error)
    if isinstance(update, Update) and update.effective_chat is not None:
        try:
            await update.effective_chat.send_message(
                "⚠️ Kutilmagan xato yuz berdi. Iltimos, keyinroq qayta urinib ko'ring."
            )
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ lifecycle

def build_application(token: str) -> Application:
    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("profile", profile_cmd))
    app.add_handler(CommandHandler("credits", credits_cmd))
    app.add_handler(CommandHandler("referral", referral_cmd))
    app.add_handler(CommandHandler("faculty", faculty_cmd))
    app.add_handler(CommandHandler("subjects", subjects_cmd))
    app.add_handler(CommandHandler("tutor", tutor_cmd))
    app.add_handler(CommandHandler("essay", essay_cmd))
    app.add_handler(CommandHandler("presentation", presentation_cmd))
    app.add_handler(CommandHandler("duel", duel_cmd))
    app.add_handler(CommandHandler("game", game_cmd))
    app.add_handler(CommandHandler("remind", remind_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.Document.ALL | filters.PHOTO, on_document))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_error_handler(error_handler)
    return app


async def _shutdown_app(app: Application) -> None:
    try:
        if app.updater is not None and app.updater.running:
            await app.updater.stop()
    except Exception:  # noqa: BLE001
        logger.exception("Updater to'xtatishda xato")
    try:
        await app.stop()
    except Exception:  # noqa: BLE001
        logger.exception("Application.stop da xato")
    try:
        await app.shutdown()
    except Exception:  # noqa: BLE001
        logger.exception("Application.shutdown da xato")


async def start_telegram_bot() -> Application | None:
    global _BOT_APP
    if not settings.ENABLE_TELEGRAM_BOT:
        logger.info("Telegram bot o'chirilgan (ENABLE_TELEGRAM_BOT=false)")
        return None
    token = (settings.TELEGRAM_BOT_TOKEN or "").strip()
    if not token:
        logger.warning("TELEGRAM_BOT_TOKEN yo'q — Telegram bot ishga tushmadi (faqat veb API ishlaydi).")
        return None
    if _BOT_APP is not None:
        return _BOT_APP
    if not _acquire_lock():
        return None

    app = build_application(token)
    try:
        await app.initialize()
        await app.start()
        await app.updater.start_polling(
            drop_pending_updates=True,
            allowed_updates=Update.ALL_TYPES,
        )
        _BOT_APP = app
        try:
            me = await app.bot.get_me()
            from app.services.bot_links import save_bot_username_db
            await save_bot_username_db(me.username)
            logger.info("Telegram bot polling boshlandi: @%s", me.username)
        except Exception:  # noqa: BLE001
            logger.warning("Bot polling boshlandi (get_me tekshiruvi o'tmadi)")
        await sync_menu_button()
        return app
    except Exception:  # noqa: BLE001
        logger.exception("Telegram bot ishga tushmadi — TELEGRAM_BOT_TOKEN ni tekshiring")
        await _shutdown_app(app)
        _release_lock()
        return None


async def stop_telegram_bot(app: Application | None = None) -> None:
    global _BOT_APP
    target = app or _BOT_APP
    if target is not None:
        await _shutdown_app(target)
    if _BOT_APP is target:
        _BOT_APP = None
    _release_lock()
    logger.info("Telegram bot to'xtatildi")


async def _standalone_reminder_loop() -> None:
    while True:
        try:
            await asyncio.sleep(60)
            bot = get_running_bot()
            if bot is not None:
                await studio_service.dispatch_due_reminders(bot)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning("Standalone reminder loop error: %s", e)


async def run_standalone() -> None:
    """Alohida jarayon sifatida ishlatish (telegram-bot/ hosting uchun)."""
    from app.core.database import async_session_maker, close_db, init_db
    from app.services import seed as seed_service

    await init_db()
    async with async_session_maker() as db:
        await seed_service.seed(db)
        await settings_service.hydrate_runtime_config(db)

    app = await start_telegram_bot()
    if app is None:
        raise SystemExit(
            "Bot ishga tushmadi: TELEGRAM_BOT_TOKEN ni tekshiring "
            "(yoki ENABLE_TELEGRAM_BOT=true qiling)."
        )
    rem_task = asyncio.create_task(_standalone_reminder_loop())
    try:
        await asyncio.Event().wait()
    except asyncio.CancelledError:
        pass
    finally:
        rem_task.cancel()
        try:
            await rem_task
        except asyncio.CancelledError:
            pass
        await stop_telegram_bot(app)
        await close_db()


def main() -> None:
    asyncio.run(run_standalone())


if __name__ == "__main__":
    main()
