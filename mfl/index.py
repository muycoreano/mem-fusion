"""Incremental indexer.

Cost is proportional to what changed, not to the corpus:
- one os.scandir pass finds added, edited and removed files (by mtime and size);
- only those files are parsed; the ledger is reparsed only when it changed;
- only records whose content hash changed are re-embedded.

Embedding runs in batches, committed one at a time, under an optional deadline,
so a hook never outlives its timeout and a full rebuild of a large corpus survives
interruption. Anything left unembedded (deadline hit, Ollama down) is still keyword-
searchable and gets its vector on a later run.
"""
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from . import config, db, embed, guard, sources

log = logging.getLogger("mfl.index")

EMBED_BATCH = 64


def _upsert(con, rec, now) -> tuple[int, bool]:
    """Write one record. Returns (rid, changed)."""
    old = con.execute("SELECT rid, content_hash, live FROM items WHERE key=?", (rec.key,)).fetchone()
    h, live = rec.hash, int(rec.live)
    if old and old["content_hash"] == h:
        return old["rid"], False
    triggers = "; ".join(rec.triggers)
    if old:
        rid = old["rid"]
        con.execute("""UPDATE items SET kind=?, title=?, body=?, triggers=?, type=?, status=?, superseded_by=?,
                       as_of=?, source_path=?, content_hash=?, live=?, embedded=0, indexed_at=? WHERE rid=?""",
                    (rec.kind, rec.title, rec.body, triggers, rec.type, rec.status, rec.superseded_by,
                     rec.as_of, rec.source_path, h, live, now, rid))
        con.execute("DELETE FROM vec_items WHERE rowid=?", (rid,))
        con.execute("DELETE FROM fts_items WHERE rowid=?", (rid,))
    else:
        rid = con.execute("""INSERT INTO items(key, kind, title, body, triggers, type, status, superseded_by,
                             as_of, source_path, content_hash, live, embedded, groups_json, origin_node, indexed_at)
                             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,?)""",
                          (rec.key, rec.kind, rec.title, rec.body, triggers, rec.type, rec.status,
                           rec.superseded_by, rec.as_of, rec.source_path, h, live,
                           json.dumps(config.DEFAULT_GROUPS), config.ROLE, now)).lastrowid
    if live:   # dead items stay in `items` for stats, but never in the search tables
        con.execute("INSERT INTO fts_items(rowid, title, body, triggers) VALUES(?,?,?,?)",
                    (rid, rec.title, rec.body, " ".join(rec.triggers)))
    return rid, True


def _delete(con, rid) -> None:
    con.execute("DELETE FROM items WHERE rid=?", (rid,))
    con.execute("DELETE FROM vec_items WHERE rowid=?", (rid,))
    con.execute("DELETE FROM fts_items WHERE rowid=?", (rid,))


def embed_missing(con, deadline: float | None = None, texts: dict | None = None) -> int:
    """Embed live items that have no vector yet, in committed batches, until done or past deadline."""
    done = 0
    while deadline is None or time.monotonic() < deadline:
        rows = con.execute("SELECT rid, key, title, body, triggers, kind FROM items "
                           "WHERE embedded=0 AND live=1 LIMIT ?", (EMBED_BATCH,)).fetchall()
        if not rows:
            break
        docs = [(texts or {}).get(r["key"]) or _embed_text(r) for r in rows]
        left = None if deadline is None else max(deadline - time.monotonic(), 0.5)
        vecs = embed.embed(docs, query=False, timeout=min(config.EMBED_TIMEOUT_INDEX, left or config.EMBED_TIMEOUT_INDEX))
        if vecs is None:
            break   # Ollama down or slow: keyword search still works; retry next run
        for r, v in zip(rows, vecs):
            con.execute("DELETE FROM vec_items WHERE rowid=?", (r["rid"],))
            con.execute("INSERT INTO vec_items(rowid, embedding) VALUES(?, ?)", (r["rid"], db.pack(v)))
            con.execute("UPDATE items SET embedded=1 WHERE rid=?", (r["rid"],))
        con.commit()
        done += len(rows)
    return done


def _embed_text(row) -> str:
    """Rebuild a record's embedding text from its row (used when it wasn't embedded on write)."""
    if row["kind"] == "lesson":
        trig = [t for t in row["triggers"].split("; ") if t]
        title = row["title"].split(" · ", 1)[-1]
        return "\n".join(trig + [title, row["body"]])
    return f"{row['title']}\n{row['body']}"


def run(full: bool = False, records: list | None = None, con=None, deadline: float | None = None,
        state: dict | None = None) -> dict:
    """Bring the index in line with the sources. `records` (tests) bypasses the file scan."""
    if con is None:
        from contextlib import closing
        with closing(db.connect()) as c:
            return run(full, records, c, deadline, state)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if full:
        for t in ("items", "vec_items", "fts_items", "files"):
            con.execute(f"DELETE FROM {t}")

    changed_keys, removed, texts = [], 0, {}
    if records is not None:
        keep = set()
        for rec in records:
            keep.add(rec.key)
            texts[rec.key] = rec.embed_text
            if _upsert(con, rec, now)[1]:
                changed_keys.append(rec.key)
        for r in con.execute("SELECT rid, key FROM items").fetchall():
            if r["key"] not in keep:
                _delete(con, r["rid"]); removed += 1
        guard.write_guards(records)
    else:
        state = sources.scan() if state is None else state
        prior = {r["path"]: (r["mtime_ns"], r["size"]) for r in con.execute("SELECT * FROM files")}
        ledger = str(config.LESSONS_PATH)
        changed = [p for p, v in state.items() if prior.get(p) != v]
        gone = [p for p in prior if p not in state]

        # The guards file is derived from the ledger like the index is; one that is missing is rebuilt.
        if ledger in changed or ledger in gone or not guard.guards_path().exists():
            lessons = sources.read_lessons() if ledger in state else []
            guard.write_guards(lessons)
            keep = {rec.key for rec in lessons}
            for rec in lessons:
                texts[rec.key] = rec.embed_text
                if _upsert(con, rec, now)[1]:
                    changed_keys.append(rec.key)
            for r in con.execute("SELECT rid, key FROM items WHERE kind='lesson'").fetchall():
                if r["key"] not in keep:
                    _delete(con, r["rid"]); removed += 1
        for p in changed:
            if p == ledger:
                continue
            rec = sources.read_memory(Path(p))
            if rec is None:
                continue
            # A file whose frontmatter changed its key: drop the old row for this path.
            for r in con.execute("SELECT rid, key FROM items WHERE source_path=? AND key<>?", (p, rec.key)).fetchall():
                _delete(con, r["rid"]); removed += 1
            texts[rec.key] = rec.embed_text
            if _upsert(con, rec, now)[1]:
                changed_keys.append(rec.key)
        for p in gone:
            if p == ledger:
                continue
            for r in con.execute("SELECT rid FROM items WHERE source_path=?", (p,)).fetchall():
                _delete(con, r["rid"]); removed += 1
            con.execute("DELETE FROM files WHERE path=?", (p,))
        con.executemany("INSERT INTO files(path, mtime_ns, size) VALUES(?,?,?) "
                        "ON CONFLICT(path) DO UPDATE SET mtime_ns=excluded.mtime_ns, size=excluded.size",
                        [(p, *state[p]) for p in changed])
        db.set_meta(con, "signature", sources.signature(state))

    total = con.execute("SELECT COUNT(*) c FROM items").fetchone()["c"]
    db.set_meta(con, "last_index", now)
    db.set_meta(con, "total", total)
    con.commit()   # text and keyword index are durable before any embedding starts

    embedded = embed_missing(con, deadline, texts)
    missing = con.execute("SELECT COUNT(*) c FROM items WHERE embedded=0 AND live=1").fetchone()["c"]
    if changed_keys or removed:
        con.execute("PRAGMA optimize")
        con.commit()
    res = {"total": total, "changed": len(changed_keys), "changed_keys": changed_keys,
           "removed": removed, "embedded": embedded, "missing_vectors": missing}
    log.info("index %s", {k: v for k, v in res.items() if k != "changed_keys"} | {"keys": changed_keys[:10]})
    return res


def is_stale(con, state: dict | None = None) -> bool:
    state = sources.scan() if state is None else state
    return db.get_meta(con, "signature") != sources.signature(state)
