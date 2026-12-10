import os

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://aegis:aegis_local_dev_only@localhost:5433/aegis")


def gemini_key() -> str | None:
    return os.environ.get("GEMINI_API_KEY") or None


def gemini_model() -> str:
    return os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash"
