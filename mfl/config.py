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
# The ledger parser ships with the skill in this repo (skills/mem-fusion/scripts/audit_memory.py).
AUDIT_SCRIPT = _p("MFL_AUDIT", Path(__file__).resolve().parent.parent / "skills/mem-fusion/scripts/audit_memory.py")

# Embeddings: local Ollama only. Nothing leaves the machine.
OLLAMA_URL   = os.environ.get("MFL_OLLAMA_URL", "http://127.0.0.1:11434")
EMBED_MODEL  = os.environ.get("MFL_EMBED_MODEL", "nomic-embed-text")
VECTOR_DIM   = 768
KEEP_ALIVE   = "24h"          # keep the model warm: ~88 ms warm vs ~700 ms cold (measured 2026-12-06)
EMBED_TIMEOUT_HOOK  = float(os.environ.get("MFL_EMBED_TIMEOUT", "0.6"))
EMBED_TIMEOUT_INDEX = 60.0     # per batch of 64
DOC_PREFIX   = "search_document: "   # nomic task prefixes; mem-fusion v0.5 omitted them
QUERY_PREFIX = "search_query: "
MAX_EMBED_CHARS = 6000

# Retrieval. Thresholds are cosine similarities of the embedding model, so they don't depend on corpus
# size; MAX_INJECT and the char caps bound what a large store can inject. Check with eval/run_eval.py.
RRF_K          = 60
VEC_MIN_SIM    = float(os.environ.get("MFL_VEC_MIN_SIM", "0.62"))   # inject on vector alone at/above this
VEC_FLOOR_SIM  = float(os.environ.get("MFL_VEC_FLOOR_SIM", "0.52")) # with a keyword hit, inject at/above this
# Ranking is by reciprocal rank, where neighbouring ranks differ by about 1.6% (1/60 against 1/61),
# so the adjustments below are sized in ranks. Check any change with eval/quality/run.py.
VEC_REL_MARGIN = 0.12    # after the gates above, keep only hits within this similarity of the best hit. Real stores hold longer
                         # texts than the test corpus and spread relevant items wider: 0.06 lost a fifth of the expected
                         # items on a private store, 0.12 lost none there
LESSON_BOOST   = 1.01    # a tie-breaker, worth about half a rank: a lesson goes ahead of a memory that ties with it
AGE_FLOOR      = 0.96    # the most that age can cost an item, however old: about two and a half ranks
MAX_INJECT     = 3
MAX_INJECT_CHARS = 1800
SECTION_MAX_CHARS = 700  # a memory file longer than this is indexed as several sections, each a row of its own
MAX_SECTIONS_PER_FILE = 1  # of one file in a recall. Two put fewer distinct sources in a recall than no sections at all
                           # (36 against 38 over 24 queries on a real store); one gave 44. Another section comes on a later prompt
RECALL_ITEM_CHARS = 700  # the most of one item's text a recall shows; a longer one is cut to the part that matched
RECALL_HEAD_CHARS = 120  # of a longer item's first line, kept in front of a part that is not its start
SESSION_START_MAX_CHARS = 6000  # hard cap on rules injected at session start; the rest are recalled per prompt
HOOK_INDEX_BUDGET = {"SessionStart": 9.0, "Stop": 6.0}   # seconds from hook start (timeouts 15 s / 10 s); the rest runs in background

# Creative mode (experimental): distant-memory retrieval, see mfl/far.py and docs/design/be-creative.md.
FAR_K          = int(os.environ.get("MFL_FAR_K", "5"))
FAR_SAMPLE     = int(os.environ.get("MFL_FAR_SAMPLE", "2000"))    # items scored per run: bounds the cost
FAR_BAND       = tuple(float(x) for x in os.environ.get("MFL_FAR_BAND", "0.70,0.95").split(","))
FAR_COOLDOWN_DAYS = float(os.environ.get("MFL_FAR_COOLDOWN_DAYS", "14"))
FAR_MIN_BODY   = 60                                                # skip stubs
FAR_EXCLUDE    = tuple(t for t in os.environ.get("MFL_FAR_EXCLUDE", "").split(",") if t)   # types never served
FAR_COMMAND    = "/mem-fusion creative"   # typed by the user; part of the one mem-fusion skill

# Freshness: volatile memory types lose rank with age; rules don't.
HALF_LIFE_DAYS = {"project": 120, "reference": 365}
LIVE_LESSON_STATUS = ("active", "promoted")

DEFAULT_GROUPS = ["personal"]   # mem-fusion v0.4 schema, kept for future Constellation sync
ROLE = os.environ.get("MFL_ROLE", "claude")   # stored in origin_node: who wrote the item

# Self-reflection that starts itself (docs/design/auto-reflection.md)
REFLECT           = os.environ.get("MFL_REFLECT", "off")   # off | ask | auto: what happens when a run is due
REFLECT_THRESHOLD = int(os.environ.get("MFL_REFLECT_THRESHOLD", "5"))   # new or changed memories and lessons
REFLECT_CMD       = os.environ.get("MFL_REFLECT_CMD",        # the program a run starts
                                   str(Path(__file__).resolve().parent.parent / "skills/mem-fusion/scripts/reflect.sh"))

# Housekeeping, so an install runs for years without growing without bound.
# Concurrent sessions (docs/design/memory-replica.md §5)
COORD_PATH      = _p("MFL_COORD", DATA_DIR / "coord.db")
LEASE_TTL       = float(os.environ.get("MFL_LEASE_TTL", str(20 * 60)))   # seconds; renewed by the PreToolUse heartbeat
HEARTBEAT_EVERY = 60.0          # renew a lease at most this often
GUARD_SUBJECT_MAX = 4000        # characters of a tool call's input that lesson guards are matched against
GUARD_MATCH_SECONDS = 0.05      # all of a call's lesson guards together; a slower expression is cut off
GUARD_BUSY_MS   = 150           # the guard waits this long for a writer, then allows the call
NODE            = os.environ.get("MFL_NODE", "home")   # this machine's name in claims and peer ledgers
BOARD_MAX       = 5             # workstreams shown at SessionStart
# MCP write tools the guard maps to a resource: "<server>__<tool>" or "<tool>" -> (id parameter, doc parameter).
GUARD_TOOLS = {
    "claude-artifacts__edit_version":   ("slug", "path"),
    "claude-artifacts__publish_version": ("slug", None),
    "claude-artifacts__publish_files":  ("slug", None),
    "claude-artifacts__db_str_replace": ("slug", "path"),
    "claude-artifacts__db_write":       ("slug", "path"),
    "claude-artifacts__delete_artifact": ("slug", None),
}


def guard_tools() -> dict:
    """GUARD_TOOLS plus MFL_GUARD_TOOLS, a JSON object of the same shape."""
    extra = os.environ.get("MFL_GUARD_TOOLS")
    if not extra:
        return GUARD_TOOLS
    import json
    try:
        return {**GUARD_TOOLS, **{k: tuple(v) for k, v in json.loads(extra).items()}}
    except (ValueError, TypeError, AttributeError):
        return GUARD_TOOLS

FILE_TIME_SLACK = 0.02        # seconds a file's time may trail the clock: some systems stamp files from a coarser one
SESSION_STATE_DAYS = 30       # per-session state files older than this are deleted
PENDING_KEEP_DAYS = 180       # resolved and dismissed pending entries older than this are dropped
LOG_MAX_BYTES = 1_000_000     # mfl.log rotates at this size, keeping 3 old files
