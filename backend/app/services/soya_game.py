"""SOYA — anonim ko'p o'yinchi so'z o'yini (bot ichida, xotirada).

Qoida:
- 4–10 kishi lobbida yig'iladi (har biri bot bilan shaxsiy chatda).
- Hamma bitta so'z oladi, lekin bittasida (SOYA) yaqin boshqa so'z bo'ladi.
- Hech kim o'zining soya ekanini bilmaydi. Ismlar yashirin: faqat #1, #2...
- Har kim 1 so'z bilan anonim ishora yozadi.
- Hamma ovoz beradi. Eng ko'p ovoz olgan o'yinchi chiqadi.
- Soya topilsa — aholi yutadi. Soya 2 kishi qolguncha yashasa — soya yutadi.

O'yin holati jarayon xotirasida saqlanadi (disk/RAM tejaydi).
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

MIN_PLAYERS = 4
MAX_PLAYERS = 10
LOBBY_TTL = 30 * 60
ACTIVE_TTL = 60 * 60
ENDED_TTL = 10 * 60
CLUE_LIMIT = 75
VOTE_LIMIT = 60
CLUE_MAX_LEN = 40

WORDS: list[tuple[str, str]] = [
    ("Osh", "Lag'mon"), ("Choy", "Qahva"), ("Non", "Bo'g'irsoq"),
    ("Maktab", "Universitet"), ("Shifokor", "Hamshira"), ("Quyosh", "Oy"),
    ("Yomg'ir", "Qor"), ("Mushuk", "It"), ("Avtobus", "Metro"),
    ("Telefon", "Kompyuter"), ("Kitob", "Daftar"), ("Qalam", "Ruchka"),
    ("Futbol", "Basketbol"), ("Qish", "Kuz"), ("Dengiz", "Ko'l"),
    ("Tog'", "Tepa"), ("Poyezd", "Samolyot"), ("Shahar", "Qishloq"),
    ("Bozor", "Do'kon"), ("Tort", "Pechene"), ("Olma", "Nok"),
    ("Qo'shiq", "Kuy"), ("Kino", "Teatr"), ("Bayram", "To'y"),
    ("Uy", "Chodir"), ("Ertalab", "Tushlik"), ("Tun", "Kech"),
    ("Sovuq", "Muz"), ("Gul", "Daraxt"), ("Baliq", "Qush"),
    ("Qalamdon", "Sumka"), ("Sport", "Zal"), ("Bola", "O'g'il"),
    ("Onam", "Buvim"), ("Bog'", "O'rmon"), ("Yulduz", "Sayohat"),
]

_rng = random.Random()
_games: dict[str, SoyaGame] = {}


class SoyaError(Exception):
    """Foydalanuvchiga ko'rsatiladigan o'yin xatosi."""


@dataclass
class SoyaPlayer:
    tg_id: int
    number: int
    name: str
    word: str = ""
    active: bool = True
    clue: str | None = None
    vote: int | None = None


@dataclass
class SoyaGame:
    code: str
    host_id: int
    state: str = "lobby"  # lobby | clue | vote | ended
    round: int = 0
    players: dict[int, SoyaPlayer] = field(default_factory=dict)
    shadow_id: int | None = None
    civil_word: str = ""
    shadow_word: str = ""
    winner: str | None = None  # civil | shadow
    last_eliminated: int | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    deadline: float | None = None


# ---------------------------------------------------------------- registry

def _new_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(50):
        code = "".join(_rng.choice(alphabet) for _ in range(5))
        if code not in _games:
            return code
    raise SoyaError("O'yin kodi yaratilmadi. Qayta urinib ko'ring.")


def cleanup_expired(now: float | None = None) -> None:
    now = now or time.time()
    for code, g in list(_games.items()):
        age = now - g.updated_at
        if g.state == "ended" and age > ENDED_TTL:
            _games.pop(code, None)
        elif g.state == "lobby" and age > LOBBY_TTL:
            _games.pop(code, None)
        elif g.state in ("clue", "vote") and age > ACTIVE_TTL:
            _games.pop(code, None)


def reset_games() -> None:
    """Testlar uchun."""
    _games.clear()


def get_game(code: str) -> SoyaGame | None:
    cleanup_expired()
    game = _games.get((code or "").strip().upper())
    if game is not None:
        game.updated_at = time.time()
    return game


def player_by_number(game: SoyaGame, number: int) -> SoyaPlayer | None:
    for p in game.players.values():
        if p.number == number:
            return p
    return None


def active_players(game: SoyaGame) -> list[SoyaPlayer]:
    return sorted([p for p in game.players.values() if p.active], key=lambda p: p.number)


def find_active_game(tg_id: int) -> SoyaGame | None:
    cleanup_expired()
    for g in _games.values():
        if g.state in ("lobby", "clue", "vote") and tg_id in g.players:
            return g
    return None


def find_clue_game(tg_id: int) -> SoyaGame | None:
    g = find_active_game(tg_id)
    if g is not None and g.state == "clue":
        p = g.players.get(tg_id)
        if p is not None and p.active and not p.clue:
            return g
    return None


# ---------------------------------------------------------------- lobby

def create_game(host_id: int, host_name: str = "") -> SoyaGame:
    cleanup_expired()
    existing = find_active_game(host_id)
    if existing is not None:
        raise SoyaError(f"Siz allaqachon o'yindasiz (kod: {existing.code}).")
    game = SoyaGame(code=_new_code(), host_id=host_id)
    game.players[host_id] = SoyaPlayer(tg_id=host_id, number=1, name=host_name or "O'yinchi")
    _games[game.code] = game
    return game


def join_game(code: str, tg_id: int, name: str = "") -> tuple[SoyaGame, bool]:
    """Returns (game, joined_now)."""
    game = get_game(code)
    if game is None:
        raise SoyaError("O'yin topilmadi yoki muddati tugagan.")
    if tg_id in game.players:
        return game, False
    if game.state != "lobby":
        raise SoyaError("O'yin allaqachon boshlangan. Yangi o'yin yarating.")
    if len(game.players) >= MAX_PLAYERS:
        raise SoyaError("O'yin to'lgan (maksimum 10 kishi).")
    number = max(p.number for p in game.players.values()) + 1
    game.players[tg_id] = SoyaPlayer(tg_id=tg_id, number=number, name=name or "O'yinchi")
    game.updated_at = time.time()
    return game, True


def leave_lobby(code: str, tg_id: int) -> SoyaGame | None:
    game = get_game(code)
    if game is None:
        return None
    if game.state != "lobby":
        raise SoyaError("O'yin boshlangan — chiqib bo'lmaydi.")
    game.players.pop(tg_id, None)
    if not game.players:
        _games.pop(game.code, None)
        return None
    if tg_id == game.host_id:
        game.host_id = min(game.players.values(), key=lambda p: p.number).tg_id
    game.updated_at = time.time()
    return game


# ---------------------------------------------------------------- play

def start_game(code: str, tg_id: int) -> SoyaGame:
    game = get_game(code)
    if game is None:
        raise SoyaError("O'yin topilmadi yoki muddati tugagan.")
    if tg_id != game.host_id:
        raise SoyaError("Faqat o'yin egasi boshlay oladi.")
    if game.state != "lobby":
        raise SoyaError("O'yin allaqachon boshlangan.")
    if len(game.players) < MIN_PLAYERS:
        raise SoyaError(f"Kamida {MIN_PLAYERS} kishi kerak. Hozir: {len(game.players)}.")
    game.civil_word, game.shadow_word = _rng.choice(WORDS)
    ids = list(game.players.keys())
    game.shadow_id = _rng.choice(ids)
    for pid, p in game.players.items():
        p.word = game.shadow_word if pid == game.shadow_id else game.civil_word
        p.active = True
        p.clue = None
        p.vote = None
    game.round = 1
    game.state = "clue"
    game.winner = None
    game.last_eliminated = None
    game.deadline = time.time() + CLUE_LIMIT
    game.updated_at = time.time()
    return game


def submit_clue(code: str, tg_id: int, text: str) -> tuple[SoyaGame, bool]:
    """Returns (game, all_done)."""
    game = get_game(code)
    if game is None or game.state != "clue":
        raise SoyaError("Hozir ishora yozish vaqti emas.")
    p = game.players.get(tg_id)
    if p is None or not p.active:
        raise SoyaError("Siz bu raundda o'ynamaysiz.")
    if p.clue:
        raise SoyaError("Siz bu raundda ishora yozdingiz.")
    clue = " ".join((text or "").split())[:CLUE_MAX_LEN]
    if not clue:
        raise SoyaError("Bo'sh ishora bo'lmaydi. 1 so'z yozing.")
    p.clue = clue
    game.updated_at = time.time()
    done = all(pl.clue for pl in active_players(game))
    return game, done


def close_clue(code: str) -> SoyaGame | None:
    game = get_game(code)
    if game is None or game.state != "clue":
        return game
    game.state = "vote"
    for p in game.players.values():
        p.vote = None
    game.deadline = time.time() + VOTE_LIMIT
    game.updated_at = time.time()
    return game


def submit_vote(code: str, tg_id: int, target_number: int) -> tuple[SoyaGame, bool]:
    """Returns (game, all_done)."""
    game = get_game(code)
    if game is None or game.state != "vote":
        raise SoyaError("Hozir ovoz berish vaqti emas.")
    p = game.players.get(tg_id)
    if p is None or not p.active:
        raise SoyaError("Siz bu raundda ovoz bera olmaysiz.")
    if p.vote is not None:
        raise SoyaError("Siz allaqachon ovoz berdingiz.")
    target = player_by_number(game, target_number)
    if target is None or not target.active:
        raise SoyaError("Bu o'yinchi faol emas.")
    if target.tg_id == tg_id:
        raise SoyaError("O'zingizga ovoz bera olmaysiz.")
    p.vote = target_number
    game.updated_at = time.time()
    done = all(pl.vote is not None for pl in active_players(game))
    return game, done


def close_vote(code: str) -> SoyaGame | None:
    """Tally votes. Sets state: clue (next round) or ended."""
    game = get_game(code)
    if game is None or game.state != "vote":
        return game
    voters = active_players(game)
    counts: dict[int, int] = {}
    for p in voters:
        if p.vote is not None:
            counts[p.vote] = counts.get(p.vote, 0) + 1
    if counts:
        top = max(counts.values())
        tied = [n for n, c in counts.items() if c == top]
        out_number = _rng.choice(tied)
    else:
        out_number = _rng.choice([p.number for p in voters])
    out = player_by_number(game, out_number)
    if out is not None:
        out.active = False
    game.last_eliminated = out_number
    game.updated_at = time.time()

    if out is not None and out.tg_id == game.shadow_id:
        game.state = "ended"
        game.winner = "civil"
        game.deadline = None
        return game

    remaining = active_players(game)
    if game.shadow_id in [p.tg_id for p in remaining] and len(remaining) <= 2:
        game.state = "ended"
        game.winner = "shadow"
        game.deadline = None
        return game
    if not remaining:
        game.state = "ended"
        game.winner = "civil"
        game.deadline = None
        return game

    for p in game.players.values():
        p.clue = None
        p.vote = None
    game.round += 1
    game.state = "clue"
    game.deadline = time.time() + CLUE_LIMIT
    return game


def _self_number(game: SoyaGame, tg_id: int | None) -> int:
    if tg_id is None:
        return -1
    p = game.players.get(tg_id)
    return p.number if p else -1


def number_of(game: SoyaGame, tg_id: int) -> int:
    return _self_number(game, tg_id)


def shadow_number(game: SoyaGame) -> int:
    return _self_number(game, game.shadow_id)
