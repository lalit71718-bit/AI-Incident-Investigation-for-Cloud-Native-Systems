import os
from pathlib import Path


def _load_dotenv() -> None:
    """Reads aegis/.env (git-ignored) into the environment without overriding real variables and without printing anything."""
    f = Path(__file__).resolve().parent.parent.parent / ".env"
    try:
        for line in f.read_text(encoding="utf8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
    except OSError:
        pass


_load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://aegis:aegis_local_dev_only@localhost:5433/aegis")


def gemini_key() -> str | None:
    return os.environ.get("GEMINI_API_KEY") or None


def gemini_model() -> str:
    return os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
