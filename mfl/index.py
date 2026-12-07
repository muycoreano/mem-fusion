"""Incremental indexer. Re-embeds only records whose content hash changed.

If Ollama is down, records are still written (keyword search works) with
embedded=0, and the next run retries their vectors.
"""
import json
import logging
import socket
from datetime import datetime, timezone

from . import config, db, embed, sources

log = logging.getLogger("mfl.index")


def run(full: bool = False, records: list | None = None, con=None) -> dict:
    if con is None:
        from contextlib import closing
        with closing(db.connect()) as c:
            return run(full, records, c)
    records = sources.read_all() if records is None else records
    if full:
        con.execute("DELETE FROM items"); con.execute("DELETE FROM vec_items"); con.execute("DELETE FROM fts_items")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    node = socket.gethostname().split(".")[0]
    existing = {r["key"]: r for r in con.execute("SELECT rid, key, content_hash, embedded FROM items")}
    seen, changed, to_embed, changed_keys = set(), 0, [], []

    for rec in records:
        seen.add(rec.key)
        h = rec.hash
        old = existing.get(rec.key)
        if old and old["content_hash"] == h:
            if not old["embedded"]:
                to_embed.append((old["rid"], rec))
            continue
        changed += 1
        changed_keys.append(rec.key)
        if old:
            rid = old["rid"]
            con.execute("""UPDATE items SET kind=?, title=?, body=?, triggers=?, type=?, status=?,
                           superseded_by=?, as_of=?, source_path=?, content_hash=?, embedded=0,
                           indexed_at=? WHERE rid=?""",
                        (rec.kind, rec.title, rec.body, "; ".join(rec.triggers), rec.type, rec.status,
                         rec.superseded_by, rec.as_of, rec.source_path, h, now, rid))
            con.execute("DELETE FROM vec_items WHERE rowid=?", (rid,))
            con.execute("DELETE FROM fts_items WHERE rowid=?", (rid,))
        else:
            cur = con.execute("""INSERT INTO items(key, kind, title, body, triggers, type, status,
                                 superseded_by, as_of, source_path, content_hash, embedded,
                                 groups_json, origin_node, indexed_at)
                                 VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?,?,?)""",
                              (rec.key, rec.kind, rec.title, rec.body, "; ".join(rec.triggers), rec.type,
                               rec.status, rec.superseded_by, rec.as_of, rec.source_path, h,
                               json.dumps(config.DEFAULT_GROUPS), node, now))
            rid = cur.lastrowid
        con.execute("INSERT INTO fts_items(rowid, title, body, triggers) VALUES(?,?,?,?)",
                    (rid, rec.title, rec.body, " ".join(rec.triggers)))
        to_embed.append((rid, rec))

    removed = [k for k in existing if k not in seen]
    for k in removed:
        rid = existing[k]["rid"]
        con.execute("DELETE FROM items WHERE rid=?", (rid,))
        con.execute("DELETE FROM vec_items WHERE rowid=?", (rid,))
        con.execute("DELETE FROM fts_items WHERE rowid=?", (rid,))

    embedded = 0
    if to_embed:
        vecs = embed.embed([r.embed_text for _, r in to_embed], query=False,
                           timeout=config.EMBED_TIMEOUT_INDEX)
        if vecs is not None:
            for (rid, _), v in zip(to_embed, vecs):
                con.execute("DELETE FROM vec_items WHERE rowid=?", (rid,))
                con.execute("INSERT INTO vec_items(rowid, embedding) VALUES(?, ?)", (rid, db.pack(v)))
                con.execute("UPDATE items SET embedded=1 WHERE rid=?", (rid,))
            embedded = len(vecs)

    db.set_meta(con, "last_index", now)
    db.set_meta(con, "source_mtime", sources.source_mtimes())
    con.commit()
    total = con.execute("SELECT COUNT(*) c FROM items").fetchone()["c"]
    pending_vec = con.execute("SELECT COUNT(*) c FROM items WHERE embedded=0").fetchone()["c"]
    res = {"total": total, "changed": changed, "changed_keys": changed_keys, "removed": len(removed),
           "embedded": embedded, "missing_vectors": pending_vec}
    log.info("index %s", res)
    return res


def is_stale(con) -> bool:
    try:
        return float(db.get_meta(con, "source_mtime", 0)) < sources.source_mtimes()
    except (TypeError, ValueError):
        return True
