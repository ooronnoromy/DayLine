"""Read settings from environment variables, and from a .env file if there is one."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def load_env_file(path=BASE_DIR / ".env"):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            os.environ.setdefault(name.strip(), value.strip().strip("'\""))


def text(name, default=""):
    return os.environ.get(name, default)


def flag(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def contact(value):
    """Push services want an address like mailto:you@example.com. A plain email works too."""
    value = value.strip()
    return f"mailto:{value}" if "@" in value and ":" not in value else value


def items(name):
    return [part.strip() for part in os.environ.get(name, "").split(",") if part.strip()]
