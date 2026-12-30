"""Comprehensive tests for ZIYO+ 2.0: AI fallback/NVIDIA/multi-key, WebApp HMAC auth,
Mini App serving, Faculty AI, Diagrams, Flashcards, Reminders, Viral Duels, Study Packs, and Admin Cockpit.
"""
import hashlib
import hmac
import json
from datetime import datetime, UTC, timedelta
from urllib.parse import urlencode
from uuid import uuid4

import httpx
import pytest

from app.core.config import get_settings
from app.main import app
from app.services.ai import generation as ai_gen
from app.services.ai.http_providers import set_runtime_overrides
from app.services.ai.registry import get_all_providers, provider_statuses, set_runtime_priority


def _build_tg_init_data(bot_token: str, tg_user: dict, start_param: str = "") -> str:
    pairs = {
        "auth_date": str(int(datetime.now(UTC).timestamp())),
        "query_id": "AAEAAAE",
        "user": json.dumps(tg_user, separators=(",", ":")),
    }
    if start_param:
        pairs["start_param"] = start_param
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    sig = hmac.new(secret, dcs.encode("utf-8"), hashlib.sha256).hexdigest()
    pairs["hash"] = sig
    return urlencode(pairs)


def test_ai_config_fixes_and_nvidia_registered():
    s = get_settings()
    assert s.OLLAMA_BASE_URL is None
    assert "8bit" not in s.GROQ_MODEL
    assert s.GROQ_MODEL == "llama-3.3-70b-versatile"
    assert s.GEMINI_MODEL.startswith("gemini-")
    providers = get_all_providers()
    assert "nvidia" in providers
    assert "openai" in providers
    assert "gemini" in providers
    assert "groq" in providers
    assert providers["ollama"].is_configured() is False


@pytest.mark.asyncio
async def test_multi_provider_fallback_gemini_429_to_nvidia(monkeypatch):
    """Gemini 429 + Groq 404 automatically falls back to NVIDIA and hides raw keys."""
    set_runtime_overrides(
        keys={
            "gemini": "AIzaFakeSecretKey1234567890",
            "groq": "gsk_FakeGroqSecretKey1234567890",
            "nvidia": "nvapi-FakeNvidiaSecretKey1234567890",
        }
    )
    set_runtime_priority(["gemini", "groq", "nvidia"])
    ai_gen.clear_cooldowns()

    calls = []

    class FakeResp:
        def __init__(self, status_code: int, payload: dict | str):
            self.status_code = status_code
            self._payload = payload
            self.text = payload if isinstance(payload, str) else json.dumps(payload)

        def json(self):
            return self._payload

    async def fake_post(self, url, **kwargs):
        calls.append(url)
        if "generativelanguage.googleapis.com" in url:
            return FakeResp(429, "Quota exceeded for AIzaFakeSecretKey1234567890")
        if "api.groq.com" in url:
            return FakeResp(404, "model not found")
        if "integrate.api.nvidia.com" in url:
            return FakeResp(200, {
                "choices": [{"message": {"content": "Yurak 4 kameradan iborat."}}],
                "usage": {"total_tokens": 12},
            })
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    try:
        res = await ai_gen.generate_text("Yurak tuzilishi?", system="Tibbiyot")
        assert res.ai_mode == "real"
        assert res.provider == "nvidia"
        assert "Yurak" in res.text
        # Ensure telemetry sanitized the fake key
        telem = ai_gen.get_runtime_telemetry()
        assert "[REDACTED_KEY]" in (telem["gemini"]["last_error"] or "")
        assert "AIzaFakeSecretKey" not in (telem["gemini"]["last_error"] or "")
    finally:
        await ai_gen.flush_telemetry()
        set_runtime_overrides(keys={}, models={})
        set_runtime_priority([])
        ai_gen.clear_cooldowns()


def test_env_comma_lists_and_db_url_normalization(monkeypatch):
    from app.core.config import Settings
    from app.core.database import _normalize_db_url

    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000,https://ziyo.bot-hosting.net")
    monkeypatch.setenv("AI_PROVIDER_PRIORITY", "gemini,groq,nvidia")
    s = Settings()
    assert s.CORS_ORIGINS == ["http://localhost:3000", "https://ziyo.bot-hosting.net"]
    assert s.AI_PROVIDER_PRIORITY == ["gemini", "groq", "nvidia"]
    assert _normalize_db_url("postgres://u:p@host/db") == "postgresql+asyncpg://u:p@host/db"
    assert _normalize_db_url("postgresql://u:p@host/db") == "postgresql+asyncpg://u:p@host/db"
    assert _normalize_db_url("sqlite:///./ziyo.db") == "sqlite+aiosqlite:///./ziyo.db"


@pytest.mark.asyncio
async def test_webapp_hmac_auth_and_end_to_end_studio(seeded, monkeypatch):
    from app.api import auth as auth_api
    from app.services import settings_service

    monkeypatch.setattr(auth_api.settings, "TELEGRAM_BOT_TOKEN", "123456:TEST_BOT_TOKEN_SECRET")
    monkeypatch.setattr(auth_api.settings, "ADMIN_TELEGRAM_ID", "999000111")
    monkeypatch.setattr(settings_service.settings, "TELEGRAM_BOT_USERNAME", "ziyo_test_bot")

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Static Mini App routes work
        r_home = await client.get("/app")
        assert r_home.status_code == 200
        assert "ZIYO+" in r_home.text
        r_js = await client.get("/webapp-assets/app.js")
        assert r_js.status_code == 200
        r_health = await client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["version"] == "2.0.0"

        # 2. Invalid initData rejected
        bad = await client.post("/api/v1/auth/telegram-webapp", json={"init_data": "hash=bad&user={}"})
        assert bad.status_code == 401

        # 3. Valid Telegram WebApp initData creates admin user when ADMIN_TELEGRAM_ID matches
        admin_init = _build_tg_init_data(
            "123456:TEST_BOT_TOKEN_SECRET",
            {"id": 999000111, "first_name": "Admin", "last_name": "User", "username": "admin_ziyo"},
        )
        r_adm = await client.post("/api/v1/auth/telegram-webapp", json={"init_data": admin_init})
        assert r_adm.status_code == 200
        admin_tok = r_adm.json()["access_token"]
        adm_hdr = {"Authorization": f"Bearer {admin_tok}"}

        # 4. Regular student registers via email + Medical faculty
        email1 = f"med_{uuid4().hex[:6]}@ziyo.uz"
        r_reg1 = await client.post("/api/v1/auth/register", json={
            "email": email1, "password": "Password123!", "full_name": "Madina Tibbiyot",
            "faculty": "medical", "university": "TTA",
        })
        assert r_reg1.status_code == 201
        tok1 = r_reg1.json()["access_token"]
        hdr1 = {"Authorization": f"Bearer {tok1}"}

        # Bootstrap
        boot = await client.get("/api/v1/studio/bootstrap", headers=hdr1)
        assert boot.status_code == 200
        bdata = boot.json()
        assert bdata["user"]["faculty"] == "medical"
        assert "medical" in bdata["faculties"] and "law" in bdata["faculties"]

        # Non-admin blocked from /admin/analytics
        r_forbid = await client.get("/api/v1/admin/analytics", headers=hdr1)
        assert r_forbid.status_code == 403

        # Tutor + Visual Diagram + Flashcards + Reminder
        r_tut = await client.post("/api/v1/studio/tutor", headers=hdr1, json={
            "question": "Nefron tuzilishi", "faculty": "medical", "mode": "anatomy",
        })
        assert r_tut.status_code == 200
        assert r_tut.json()["xp"] >= 12
        assert r_tut.json()["streak_days"] >= 1

        r_diag = await client.post("/api/v1/studio/diagrams/generate", headers=hdr1, json={
            "topic": "Yurak qon aylanishi", "faculty": "medical",
        })
        assert r_diag.status_code == 200
        assert len(r_diag.json()["graph"]["nodes"]) >= 3

        r_fc = await client.post("/api/v1/studio/flashcards/generate", headers=hdr1, json={
            "topic": "Kranial nervlar", "faculty": "medical", "count": 4,
        })
        assert r_fc.status_code == 200
        fc_data = r_fc.json()
        assert fc_data["share_code"]
        first_card_id = fc_data["cards"][0]["id"]
        r_rev = await client.post(
            f"/api/v1/studio/flashcards/cards/{first_card_id}/review",
            headers=hdr1, json={"known": True},
        )
        assert r_rev.status_code == 200
        assert r_rev.json()["mastery"] == 1

        # Reminder + cram plan
        exam_dt = (datetime.now(UTC) + timedelta(hours=18)).isoformat()
        r_rem = await client.post("/api/v1/studio/reminders", headers=hdr1, json={
            "title": "Anatomiya kollekviumi", "subject": "Anatomiya", "exam_at": exam_dt,
        })
        assert r_rem.status_code == 200
        assert r_rem.json()["cram_plan"] is not None

        # Viral Duel created by Student 1, played by Student 2 -> both earn bonus credits!
        r_duel = await client.post("/api/v1/studio/duels", headers=hdr1, json={
            "topic": "Jinoyat huquqi", "faculty": "law", "count": 3,
        })
        assert r_duel.status_code == 200
        duel_code = r_duel.json()["code"]
        duel_qs = r_duel.json()["questions"]
        assert len(duel_qs) >= 2

        email2 = f"law_{uuid4().hex[:6]}@ziyo.uz"
        r_reg2 = await client.post("/api/v1/auth/register", json={
            "email": email2, "password": "Password123!", "full_name": "Jasur Yuridik", "faculty": "law",
        })
        tok2 = r_reg2.json()["access_token"]
        hdr2 = {"Authorization": f"Bearer {tok2}"}

        ans_map = {str(i): "A" for i in range(len(duel_qs))}
        r_sub = await client.post(f"/api/v1/studio/duels/{duel_code}/submit", headers=hdr2, json={
            "answers": ans_map, "time_sec": 19,
        })
        assert r_sub.status_code == 200
        assert r_sub.json()["bonus_credits"] > 0
        assert len(r_sub.json()["leaderboard"]) == 1

        # Flashcard viral import
        r_imp = await client.post(f"/api/v1/studio/flashcards/import/{fc_data['share_code']}", headers=hdr2)
        assert r_imp.status_code == 200
        assert r_imp.json()["already_owned"] is False

        # Leaderboard
        r_lb = await client.get("/api/v1/studio/leaderboard", headers=hdr1)
        assert r_lb.status_code == 200
        assert len(r_lb.json()) >= 2

        # Admin Cockpit endpoints
        r_ana = await client.get("/api/v1/admin/analytics", headers=hdradm if False else adm_hdr)
        assert r_ana.status_code == 200
        assert r_ana.json()["total_duels"] >= 1

        r_wurl = await client.post("/api/v1/admin/webapp-config", headers=adm_hdr, json={
            "webapp_url": "https://ziyo.bot-hosting.net",
        })
        assert r_wurl.status_code == 200
        assert settings_service.get_cached_webapp_url() == "https://ziyo.bot-hosting.net"

        r_ai = await client.get("/api/v1/admin/ai-providers", headers=adm_hdr)
        assert r_ai.status_code == 200
        names = [x["provider"] for x in r_ai.json()]
        assert "nvidia" in names and "gemini" in names
