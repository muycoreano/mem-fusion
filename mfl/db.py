"""SQLite store: items + sqlite-vec (cosine) + FTS5, one file, mode 0600.

The index is derived from the source files, so it never migrates: when the schema
version or the embedding model changes, connect() drops everything and the next
index run rebuilds it. That keeps an install working across years of upgrades.

A memory file longer than config.SECTION_MAX_CHARS is several rows, one per section; `section=1`
selects one row per file.

Only live items (not retired, not superseded) have rows in vec_items and fts_items,
so dead items cost nothing at query time and can't crowd live ones out of the top k.
"""
import os
import sqlite3
import struct

import sqlite_vec

from . import config

SCHEMA_VERSION = 3

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS items (
  rid           INTEGER PRIMARY KEY,
  key           TEXT UNIQUE NOT NULL,      -- lesson:L-0001 | memory:<file stem> | memory:<file stem>#<section>, from 2
  kind          TEXT NOT NULL,             -- lesson | memory
  title         TEXT NOT NULL,
  body          TEXT NOT NULL,             -- what gets injected
  triggers      TEXT NOT NULL DEFAULT '',
  type          TEXT NOT NULL DEFAULT '',  -- memory type or lesson domain
  status        TEXT NOT NULL DEFAULT 'active',
  superseded_by TEXT,
  as_of         TEXT NOT NULL DEFAULT '',
  source_path   TEXT NOT NULL,
  content_hash  TEXT NOT NULL,             -- sha256(NFC(text))
  embed_hash    TEXT NOT NULL DEFAULT '',  -- of the embedded text alone: decides whether the vector is kept
  stem          TEXT NOT NULL DEFAULT '',  -- file stem or lesson id: the same for every section of a file
  section       INTEGER NOT NULL DEFAULT 1,
  sections      INTEGER NOT NULL DEFAULT 1,
  heading       TEXT NOT NULL DEFAULT '',  -- the section's heading path
  head          TEXT NOT NULL DEFAULT '',  -- the file's first line, for a later section
  live          INTEGER NOT NULL DEFAULT 1,
  embedded      INTEGER NOT NULL DEFAULT 0,
  groups_json   TEXT NOT NULL DEFAULT '["personal"]',
  origin_node   TEXT NOT NULL DEFAULT '',
  indexed_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS items_source ON items(source_path);
CREATE INDEX IF NOT EXISTS items_pending_vec ON items(embedded, live);
CREATE INDEX IF NOT EXISTS items_rules ON items(kind, live, as_of);
CREATE TABLE IF NOT EXISTS files (          -- last seen state of each source file
  path     TEXT PRIMARY KEY,
  mtime_ns INTEGER NOT NULL,
  size     INTEGER NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS vec_items USING vec0(
  embedding float[{config.VECTOR_DIM}] distance_metric=cosine
);
CREATE VIRTUAL TABLE IF NOT EXISTS fts_items USING fts5(
  title, body, triggers, tokenize='porter unicode61'
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""

DROP = """
DROP TABLE IF EXISTS items; DROP TABLE IF EXISTS files; DROP TABLE IF EXISTS vec_items;
DROP TABLE IF EXISTS fts_items; DROP TABLE IF EXISTS meta;
"""


def _model_tag() -> str:
    return f"{config.EMBED_MODEL}/{config.VECTOR_DIM}"


def connect(path=None) -> sqlite3.Connection:
    path = path or config.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    con = sqlite3.connect(path, timeout=10.0)
    if new:
        os.chmod(path, 0o600)
    con.enable_load_extension(True)
    sqlite_vec.load(con)
    con.enable_load_extension(False)
    con.row_factory = sqlite3.Row
    # WAL: hooks in several sessions read while one writes; NORMAL is safe in WAL mode.
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA busy_timeout=10000")
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version != SCHEMA_VERSION:
        con.executescript(DROP)
        con.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    con.executescript(SCHEMA)
    if get_meta(con, "model") not in (None, _model_tag()):
        # A new embedding model makes every stored vector meaningless: re-embed all.
        con.execute("DELETE FROM vec_items")
        con.execute("UPDATE items SET embedded=0")
    set_meta(con, "model", _model_tag())
    con.commit()
    return con


def pack(vec: list[float]) -> bytes:
    return struct.pack(f"{len(vec)}f", *vec)


def get_meta(con, k, default=None):
    row = con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return row["v"] if row else default


def set_meta(con, k, v):
    con.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))
