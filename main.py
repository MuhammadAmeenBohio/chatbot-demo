"""Entrypoint for hosts that look for a FastAPI `app` in a root file (Vercel).

Locally you can still run:  uv run uvicorn app.web:app --port 8000
"""

from app.web import app  # noqa: F401
