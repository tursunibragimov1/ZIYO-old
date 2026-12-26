"""Root entrypoint for Render and Bot-Hosting.

Supports BOTH launch styles:
  1. ASGI server:  uvicorn main:app --host 0.0.0.0 --port $PORT
  2. Python script: python main.py   (used on Bot-Hosting / Pterodactyl panels)
"""
import os
import sys
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parent / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.main import app  # noqa: E402,F401


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT") or os.getenv("SERVER_PORT") or "8000")
    host = os.getenv("HOST", "0.0.0.0")
    uvicorn.run(app, host=host, port=port, log_level=os.getenv("LOG_LEVEL", "info").lower())
