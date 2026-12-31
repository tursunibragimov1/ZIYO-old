"""Presentation editor (images + manual edit) va Xatolar daftari testlari."""
import asyncio
import io
from uuid import uuid4

import httpx
import pytest
from PIL import Image

from app.main import app


def _img_bytes(w=640, h=480, color=(180, 60, 40)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "JPEG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_presentation_edit_and_image_upload(seeded):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver", timeout=30) as client:
        reg = await client.post("/api/v1/auth/register", json={
            "email": f"pres_{uuid4().hex[:6]}@ziyo.uz", "password": "Password123!",
            "full_name": "Slayd Muallifi", "faculty": "general",
        })
        assert reg.status_code == 201
        hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        r = await client.post("/api/v1/services/presentation/generate", headers=hdr, json={
            "topic": "Suvning aylanishi", "slides_count": 4, "template": "aurora", "format": "pptx",
        })
        assert r.status_code == 200, r.text
        task_id = r.json()["id"]
        st = None
        for _ in range(40):
            await asyncio.sleep(0.5)
            st = (await client.get(f"/api/v1/tasks/{task_id}", headers=hdr)).json()
            if st["status"] in ("succeeded", "failed"):
                break
        assert st["status"] == "succeeded", st
        doc_id = st["output_data"]["document_id"]

        g = await client.get(f"/api/v1/studio/presentations/{doc_id}", headers=hdr)
        assert g.status_code == 200, g.text
        data = g.json()
        assert data["template"] == "aurora"
        assert len(data["slides"]) >= 1
        assert "aurora" in [t["id"] for t in (await client.get("/api/v1/studio/bootstrap", headers=hdr)).json()["templates"]]

        up = await client.post(
            f"/api/v1/studio/presentations/{doc_id}/images", headers=hdr,
            files={"file": ("rasm.jpg", _img_bytes(), "image/jpeg")},
        )
        assert up.status_code == 200, up.text
        img = up.json()
        assert img["filename"].endswith(".jpg") and img["data_url"].startswith("data:image/jpeg;base64,")

        slides = data["slides"][:2]
        slides[0]["title"] = "Tahrirlangan sarlavha"
        slides[0]["bullets"] = ["Yangi band 1", "Yangi band 2"]
        slides[0]["image"] = img["filename"]
        slides[0]["layout"] = "left"
        put = await client.put(f"/api/v1/studio/presentations/{doc_id}", headers=hdr, json={
            "title": "Suvning aylanishi — tahrir", "template": "coral",
            "cover_image": img["filename"], "slides": slides,
        })
        assert put.status_code == 200, put.text
        out = put.json()
        assert out["title"].endswith("tahrir") and out["template"] == "coral"
        assert out["cover_image"] == img["filename"]
        assert out["slides"][0]["image"] == img["filename"]
        assert out["slides"][0]["image_url"].startswith("data:image/jpeg;base64,")

        dl = await client.get(f"/api/v1/documents/{doc_id}/download", headers=hdr)
        assert dl.status_code == 200
        assert dl.content[:2] == b"PK" and len(dl.content) > 20000


@pytest.mark.asyncio
async def test_mistakes_notebook_capture_and_resolve(seeded):
    from app.core.security import create_access_token
    from app.services import bot_service

    telegram_id = 777123456
    user = await bot_service.ensure_user(telegram_id, "mistake_user", "Mistake User")
    text = (
        "1. Fotosintez qayerda sodir bo'ladi?\nA. Yadroda\nB. Xloroplastda\nC. Mitoxondriyada\nD. Ribosomada\n"
    ).encode("utf-8")
    exam = await bot_service.process_exam_file(telegram_id, "test.txt", text)
    qs = await bot_service.get_exam_questions(telegram_id, __import__("uuid").UUID(exam["id"]))
    res = await bot_service.submit_exam_answers(telegram_id, __import__("uuid").UUID(exam["id"]), {qs[0]["id"]: "A"})
    assert res["correct"] == 0
    assert res["details"][0].get("question_text")

    tok = create_access_token(str(user.id), user.email, "user", "free")
    hdr = {"Authorization": f"Bearer {tok}"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        lst = await client.get("/api/v1/studio/mistakes", headers=hdr)
        assert lst.status_code == 200
        items = lst.json()
        assert any(i["question_text"].startswith("Fotosintez qayerda") for i in items)
        mid = next(i["id"] for i in items if i["question_text"].startswith("Fotosintez qayerda"))
        boot = await client.get("/api/v1/studio/bootstrap", headers=hdr)
        assert any(m["id"] == mid for m in boot.json()["mistakes"])
        patch = await client.patch(f"/api/v1/studio/mistakes/{mid}", headers=hdr, json={"resolved": True})
        assert patch.status_code == 200 and patch.json()["resolved"] is True
        lst2 = await client.get("/api/v1/studio/mistakes", headers=hdr)
        assert all(i["id"] != mid for i in lst2.json())
