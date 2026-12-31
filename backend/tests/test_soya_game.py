"""SOYA anonim o'yini mantiqiy testlari."""
import pytest

from app.services import soya_game


def _lobby(n: int = 4) -> soya_game.SoyaGame:
    soya_game.reset_games()
    game = soya_game.create_game(1001, "Host")
    for i in range(2, n + 1):
        soya_game.join_game(game.code, 1000 + i, f"P{i}")
    return game


def test_lobby_join_and_start():
    game = _lobby(4)
    assert len(game.players) == 4
    assert game.players[1001].number == 1
    assert game.players[1004].number == 4
    # Takroriy qo'shilish yangi o'yinchi ochmaydi
    _, joined = soya_game.join_game(game.code, 1002, "P2")
    assert joined is False
    assert len(game.players) == 4
    # Faqat egasi boshlaydi
    with pytest.raises(soya_game.SoyaError):
        soya_game.start_game(game.code, 1002)
    with pytest.raises(soya_game.SoyaError):
        soya_game.start_game(game.code, 9999)
    soya_game.start_game(game.code, 1001)
    assert game.state == "clue" and game.round == 1
    words = {p.word for p in game.players.values()}
    assert len(words) == 2
    shadow = game.players[game.shadow_id]
    assert shadow.word == game.shadow_word
    assert all(
        p.word == game.civil_word
        for p in game.players.values() if p.tg_id != game.shadow_id
    )


def test_min_players_required():
    game = _lobby(3)
    with pytest.raises(soya_game.SoyaError):
        soya_game.start_game(game.code, 1001)


def test_max_players_limit():
    game = _lobby(soya_game.MAX_PLAYERS)
    with pytest.raises(soya_game.SoyaError):
        soya_game.join_game(game.code, 5555, "Ortiqcha")


def test_clue_validation_and_turn_phase():
    game = _lobby(4)
    soya_game.start_game(game.code, 1001)
    assert soya_game.find_clue_game(1001) is not None
    with pytest.raises(soya_game.SoyaError):
        soya_game.submit_clue(game.code, 1001, "   ")
    game, done = soya_game.submit_clue(game.code, 1001, "qizil olma")
    assert done is False
    with pytest.raises(soya_game.SoyaError):
        soya_game.submit_clue(game.code, 1001, "yana")
    # O'yinda bo'lmagan odam ishora yozolmaydi
    with pytest.raises(soya_game.SoyaError):
        soya_game.submit_clue(game.code, 5555, "salom")
    for p in game.players.values():
        if p.tg_id != 1001:
            _, done = soya_game.submit_clue(game.code, p.tg_id, f"ishora{p.number}")
    assert done is True
    soya_game.close_clue(game.code)
    assert game.state == "vote"
    assert soya_game.find_clue_game(1001) is None


def test_vote_validation_and_civil_win():
    game = _lobby(4)
    soya_game.start_game(game.code, 1001)
    shadow_num = soya_game.shadow_number(game)
    for p in game.players.values():
        soya_game.submit_clue(game.code, p.tg_id, "ishora")
    soya_game.close_clue(game.code)
    with pytest.raises(soya_game.SoyaError):
        soya_game.submit_vote(game.code, 1001, 1)  # o'ziga ovoz yo'q
    with pytest.raises(soya_game.SoyaError):
        soya_game.submit_vote(game.code, 1001, 99)  # yo'q raqam
    done = False
    for p in game.players.values():
        target = shadow_num if p.number != shadow_num else (1 if shadow_num != 1 else 2)
        _, done = soya_game.submit_vote(game.code, p.tg_id, target)
    assert done is True
    soya_game.close_vote(game.code)
    assert game.state == "ended"
    assert game.winner == "civil"
    assert game.last_eliminated == shadow_num
    assert game.players[game.shadow_id].active is False


def test_shadow_wins_after_two_civilians_out():
    game = _lobby(4)
    soya_game.start_game(game.code, 1001)
    for round_no in (1, 2):
        active = soya_game.active_players(game)
        civilian = next(p for p in active if p.tg_id != game.shadow_id)
        for p in active:
            soya_game.submit_clue(game.code, p.tg_id, "ishora")
        soya_game.close_clue(game.code)
        for p in active:
            if p.tg_id == civilian.tg_id:
                target = next(t.number for t in active if t.tg_id != p.tg_id)
            else:
                target = civilian.number
            soya_game.submit_vote(game.code, p.tg_id, target)
        soya_game.close_vote(game.code)
        if round_no == 1:
            assert game.state == "clue" and game.round == 2
    assert game.state == "ended"
    assert game.winner == "shadow"
    assert game.players[game.shadow_id].active is True


def test_leave_lobby_transfers_host():
    game = _lobby(2)
    updated = soya_game.leave_lobby(game.code, 1001)
    assert updated is not None
    assert updated.host_id == 1002
    assert len(updated.players) == 1
