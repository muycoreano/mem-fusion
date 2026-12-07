"""SQLite store: items + sqlite-vec (cosine) + FTS5, one file, mode 0600."""
import os
import sqlite3
import struct

import sqlite_vec

from . import config

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS items (
  rid           INTEGER PRIMARY KEY,
  key           TEXT UNIQUE NOT NULL,      -- lesson:L-0001 | memory:<name>
  kind          TEXT NOT NULL,             -- lesson | memory
  title         TEXT NOT NULL,
  body          TEXT NOT NULL,             -- what gets injected
  triggers      TEXT NOT NULL DEFAULT '',
  type          TEXT NOT NULL DEFAULT '',  -- memory type or lesson domain
  status        TEXT NOT NULL DEFAULT 'active',
  superseded_by TEXT,
  as_of         TEXT NOT NULL DEFAULT '',
  source_path   TEXT NOT NULL,
  content_hash  TEXT NOT NULL,             -- mem-fusion v0.5 spec: sha256(NFC(text))
  embedded      INTEGER NOT NULL DEFAULT 0,
  groups_json   TEXT NOT NULL DEFAULT '["personal"]',
  origin_node   TEXT NOT NULL DEFAULT '',
  indexed_at    TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS vec_items USING vec0(
  embedding float[{config.VECTOR_DIM}] distance_metric=cosine
);
CREATE VIRTUAL TABLE IF NOT EXISTS fts_items USING fts5(
  title, body, triggers, tokenize='porter unicode61'
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


def connect(path=None) -> sqlite3.Connection:
    path = path or config.DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    con = sqlite3.connect(path, timeout=2.0)
    if new:
        os.chmod(path, 0o600)
    con.enable_load_extension(True)
    sqlite_vec.load(con)
    con.enable_load_extension(False)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def pack(vec: list[float]) -> bytes:
    return struct.pack(f"{len(vec)}f", *vec)


def get_meta(con, k, default=None):
    row = con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return row["v"] if row else default


def set_meta(con, k, v):
    con.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))
