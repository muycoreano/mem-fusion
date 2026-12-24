"""mem-fusion 1.0: local-only lesson and memory index for Claude Code.

sqlite-vec rewrite of mem-fusion v0.5 (no backward compatibility). Files
are the source of truth; this package keeps a derived SQLite index (sqlite-vec
+ FTS5) and the hooks that inject, capture and refresh it.
"""
__version__ = "1.3.10"
