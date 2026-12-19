"""Settings. Everything comes from .env; nothing secret lives in code."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

HINDSIGHT_BASE_URL = os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io")
HINDSIGHT_API_KEY = os.getenv("HINDSIGHT_API_KEY") or None
GROQ_API_KEY = os.getenv("GROQ_API_KEY") or None
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
BANK_PREFIX = os.getenv("BANK_PREFIX", "secondread2")
DB_PATH = os.getenv("DB_PATH", str(ROOT / "secondread_v2.db"))
CASES_PATH = ROOT / "data" / "cases.json"


def choose(name: str, live: str, ready: bool) -> str:
    """auto = live service if its key exists, else local rehearsal. Never switches mid-run."""
    value = os.getenv(name, "auto")
    if value not in ("auto", live, "rehearsal"):
        raise ValueError(f"{name} must be auto, {live} or rehearsal, got {value!r}")
    return (live if ready else "rehearsal") if value == "auto" else value


# A self-hosted Hindsight server needs no key: set MEMORY_BACKEND=hindsight explicitly for that.
MEMORY_BACKEND = choose("MEMORY_BACKEND", "hindsight", bool(HINDSIGHT_API_KEY))
LLM_BACKEND = choose("LLM_BACKEND", "groq", bool(GROQ_API_KEY))
REHEARSAL = MEMORY_BACKEND == "rehearsal" or LLM_BACKEND == "rehearsal"

# Each stage is its own memory bank. 5/20/40 are read-only snapshots used by the benchmark.
# LIVE starts as a copy of 40 and is the one people may teach.
SNAPSHOTS = (5, 20, 40)
FRESH, LIVE = 0, 41
STAGES = (FRESH, *SNAPSHOTS, LIVE)
WRITABLE = (FRESH, LIVE)

ACTIONS = {"RELEASE": "Release bill", "HOLD": "Hold for desk check", "SITE_VISIT": "Hold and send crew"}

# Money assumptions, shown in the UI. Change them to your own numbers.
COMPLAINT_COST = 2500   # handling one wrong bill: complaint, reversal, rebill
VISIT_COST = 1200       # one needless crew visit
