"""Paths and tunables. Every path can be overridden by env var (tests use this)."""
import os
from pathlib import Path

HOME = Path.home()


def _p(env: str, default: Path) -> Path:
    return Path(os.environ.get(env, str(default))).expanduser()


DATA_DIR     = _p("MFL_DATA_DIR", HOME / ".local/share/mem-fusion")
DB_PATH      = _p("MFL_DB", DATA_DIR / "index.db")
PENDING_PATH = _p("MFL_PENDING", DATA_DIR / "pending.jsonl")
SESSIONS_DIR = _p("MFL_SESSIONS_DIR", DATA_DIR / "sessions")
LOG_PATH     = _p("MFL_LOG", DATA_DIR / "logs/mfl.log")

# Sources of truth. The index is derived from these and can be rebuilt any time.
# Claude Code auto-memory for sessions started in $HOME: ~/.claude/projects/<home path with / -> ->/memory
MEMORY_DIR   = _p("MFL_MEMORY_DIR", HOME / ".claude/projects" / str(HOME).replace("/", "-") / "memory")
LESSONS_PATH = _p("MFL_LESSONS", HOME / ".claude/mem-fusion/lessons.md")
# The ledger parser ships with the skill in this repo (skill/scripts/audit_memory.py).
AUDIT_SCRIPT = _p("MFL_AUDIT", Path(__file__).resolve().parent.parent / "skill/scripts/audit_memory.py")

# Embeddings: local Ollama only. Nothing leaves the machine.
OLLAMA_URL   = os.environ.get("MFL_OLLAMA_URL", "http://127.0.0.1:11434")
EMBED_MODEL  = os.environ.get("MFL_EMBED_MODEL", "nomic-embed-text")
VECTOR_DIM   = 768
KEEP_ALIVE   = "24h"          # keep the model warm: ~88 ms warm vs ~700 ms cold (measured 2026-12-06)
EMBED_TIMEOUT_HOOK  = float(os.environ.get("MFL_EMBED_TIMEOUT", "0.6"))
EMBED_TIMEOUT_INDEX = 30.0
DOC_PREFIX   = "search_document: "   # nomic task prefixes; mem-fusion v0.5 omitted them
QUERY_PREFIX = "search_query: "
MAX_EMBED_CHARS = 6000

# Retrieval. Thresholds chosen with eval/run_eval.py on 20 labeled queries (2026-12-06): see README.
RRF_K          = 60
VEC_MIN_SIM    = float(os.environ.get("MFL_VEC_MIN_SIM", "0.62"))   # inject on vector alone at/above this
VEC_FLOOR_SIM  = float(os.environ.get("MFL_VEC_FLOOR_SIM", "0.52")) # with a keyword hit, inject at/above this
MAX_INJECT     = 3
MAX_INJECT_CHARS = 1800
SESSION_START_MAX_CHARS = 3000

# Freshness: volatile memory types lose rank with age; rules don't.
HALF_LIFE_DAYS = {"project": 120, "reference": 365}
LIVE_LESSON_STATUS = ("active", "promoted")

DEFAULT_GROUPS = ["personal"]   # mem-fusion v0.4 schema, kept for future Constellation sync
