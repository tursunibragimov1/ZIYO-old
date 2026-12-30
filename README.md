# ZIYO+ 2.0
ZIYO+ — Oʻzbekiston talabalari, abituriyentlari va oʻqituvchilari uchun yagona AI taʼlim ekotizimi (Telegram Bot + Telegram Mini App + Admin Cockpit).
Shior: **Bilim. Imkoniyat. Kelajak.**

## Arxitektura (bitta server — Bot-Hosting / Render)

- **FastAPI + Mini App** (`backend/app/main.py`, `backend/app/static/webapp/`) — Veb API (`/api/v1/...`), Telegram Mini App (`/app`), Admin Cockpit (`/admin`) va `/health`.
- **Telegram Bot** (`backend/app/services/telegram_bot.py`) — FastAPI `lifespan` ichida parallel polling + imtihon eslatmalari (`24h / 3h / 30m`).
- **Root entrypoint (`main.py`)** — ikkala ishga tushirish usulini qoʻllab-quvvatlaydi:
  - `python main.py` (Bot-Hosting / Pterodactyl panellari uchun)
  - `uvicorn main:app --host 0.0.0.0 --port $PORT` yoki `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT` (Render uchun)
- Alohida bot jarayoni ham mumkin: `telegram-bot/bot/main.py`.

## AI Provayderlar & Fallback Zanjiri

Barcha kalitlar ixtiyoriy (vergul bilan bir nechta kalit kiritish ham mumkin). Ustuvorlik zanjiri:
`gemini → groq → nvidia → openrouter → openai → huggingface → deepseek → ollama`

- **Gemini:** `GEMINI_API_KEY` (yoki `GOOGLE_API_KEY`) — `gemini-3.8-flash` (model avtomatik topiladi) + Vision rasm tahlili
- **Groq:** `GROQ_API_KEY` — `llama-3.3-70b-versatile` + Llama-4 Vision
- **NVIDIA NIM:** `NVIDIA_API_KEY` (yoki `NVAPI_KEY`) — `meta/llama-3.3-70b-instruct`
- **OpenRouter:** `OPENROUTER_API_KEY` — bepul modellar fallback
- **OpenAI (ChatGPT):** `OPENAI_API_KEY` — `gpt-4o-mini` + Vision
- **HuggingFace:** `HUGGINGFACE_API_KEY` (yoki `HF_TOKEN`) — `router.huggingface.co`
- **DeepSeek:** `DEEPSEEK_API_KEY`

Biror provayder 429/limit yoki xato bersa, tizim qisqa cooldown ga qoʻyib avtomatik keyingi provayderga oʻtadi. Admin panelda (`🤖 AI Matrix`) barcha provayderlarni jonli testlash (`ms`) va kalitlarni qayta ishga tushirmasdan yangilash mumkin.

## Telegram Mini App ni ulash

1. Hostingda `WEBAPP_URL=https://sizning-domeningiz` kiriting (yoki botda `/admin` → `🌐 Mini App URL sozlash` tugmasidan kiriting).
2. Bot avtomatik ravishda pastki chap `🚀 ZIYO+` menyu tugmasi va `/start` inline tugmasini yoqadi.
3. Admin panelga kirish uchun `ADMIN_TELEGRAM_ID` ga Telegram raqamli ID ingizni kiriting.

## Mahalliy ishga tushirish

```bash
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env
uvicorn app.main:app --reload --port 8000
```

## Testlar

```bash
cd backend
pip install -r requirements-dev.txt
pytest tests/ -q
```
