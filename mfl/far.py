"""Distant-memory retrieval for creative mode, `/mem-fusion creative` (experimental).

Normal recall returns the memories closest to a prompt. far() returns live items that are
far from it but substantial, and far from each other, as stimuli for forced connections:

1. sample up to FAR_SAMPLE live items at random (cost stays flat as the store grows);
2. drop the problem's lexical neighbors (FTS hits): a shared keyword makes the link too easy;
3. rank the sample by cosine distance and keep the FAR_BAND percentile band; the extreme
   tail is mostly empty or generic items;
4. spread the picks by farthest-point sampling, at most one per (kind, type);
5. rotate: items served within FAR_COOLDOWN_DAYS are used only if nothing else is left.

Without vectors it falls back to random non-lexical items spread by type.
"""
import random
import time
from dataclasses import dataclass

from . import config, db, embed
from .search import _fts_query

FAR_SPREAD_MAX = 200
SCHEMA = "CREATE TABLE IF NOT EXISTS far_used (key TEXT PRIMARY KEY, ts REAL NOT NULL)"


@dataclass
class Far:
    key: str
    kind: str
    title: str
    body: str
    type: str
    distance: float | None


def far(problem: str, *, con, k: int | None = None, seed: int | None = None,
        exclude: tuple[str, ...] | None = None, timeout: float | None = None) -> tuple[list[Far], dict]:
    k = k or config.FAR_K
    seed = seed if seed is not None else random.randrange(1, 100_000)
    rng = random.Random(seed)
    exclude = tuple(exclude if exclude is not None else config.FAR_EXCLUDE)
    con.execute(SCHEMA)
    info = {"seed": seed, "vector": False, "sampled": 0, "band": "%.2f-%.2f" % config.FAR_BAND}

    ex_sql = f" AND type NOT IN ({','.join('?' * len(exclude))})" if exclude else ""
    # Draw random rids and keep the live, substantial ones: O(sample), not O(store).
    # rids are dense (INTEGER PRIMARY KEY), so a 3x draw covers deletions; a sparse table
    # (or a small one) falls back to listing every id.
    top = con.execute("SELECT max(rid) FROM items").fetchone()[0] or 0
    want = config.FAR_SAMPLE * 2
    ids = []
    if top > want * 3:
        draw = rng.sample(range(1, top + 1), want * 3)
        for i in range(0, len(draw), 900):
            chunk = draw[i:i + 900]
            ok = {r[0] for r in con.execute(
                f"SELECT rid FROM items WHERE rid IN ({','.join('?' * len(chunk))}) AND live=1 AND section=1 "
                f"AND length(body) >= ?{ex_sql}", (*chunk, config.FAR_MIN_BODY, *exclude))}
            ids += [j for j in chunk if j in ok]
    if len(ids) < want:
        ids = [r[0] for r in con.execute(f"SELECT rid FROM items WHERE live=1 AND section=1 AND length(body) >= ?{ex_sql} "
                                         "ORDER BY rid", (config.FAR_MIN_BODY, *exclude))]
    # Then filter the sample, not the store.
    ids = rng.sample(ids, min(len(ids), want))
    fq = _fts_query(problem)
    if fq:
        near = {r[0] for r in con.execute("SELECT rowid FROM fts_items WHERE fts_items MATCH ?", (fq,))}
        ids = [i for i in ids if i not in near]
    cutoff = time.time() - config.FAR_COOLDOWN_DAYS * 86400
    recent = {r[0] for r in con.execute(
        "SELECT i.rid FROM far_used f JOIN items i ON i.key = f.key WHERE f.ts >= ?", (cutoff,))}
    fresh = [i for i in ids if i not in recent]
    if len(fresh) >= k:
        ids = fresh
    ids = ids[: config.FAR_SAMPLE]
    default = set(config.DEFAULT_GROUPS)
    pool = []
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        got = {r["rid"]: r for r in con.execute(
            "SELECT rid, key, kind, title, body, type, groups_json, embedded FROM items "
            f"WHERE rid IN ({','.join('?' * len(chunk))})", chunk)}
        pool += [got[j] for j in chunk if j in got and _in_groups(got[j]["groups_json"], default)]
    info["sampled"] = len(pool)

    qv = embed.embed([problem], query=True, timeout=timeout if timeout is not None else config.EMBED_TIMEOUT_HOOK)
    withvec = [r for r in pool if r["embedded"]]
    if qv and len(withvec) >= k:
        info["vector"] = True
        dist = _distances(con, db.pack(qv[0]), [r["rid"] for r in withvec])
        ranked = sorted(withvec, key=lambda r: dist.get(r["rid"], 0.0))   # nearest first
        if len(ranked) >= 30:
            lo, hi = config.FAR_BAND
            band = ranked[int(lo * len(ranked)): max(int(hi * len(ranked)), int(lo * len(ranked)) + k)]
        else:
            band = ranked
        if len(band) > FAR_SPREAD_MAX:     # spreading is O(band x k): cap it
            band = rng.sample(band, FAR_SPREAD_MAX)
        picks = _spread(con, band, dist, k, rng)
    else:
        dist, picks, seen = {}, [], set()
        for r in pool:                     # degraded: random, one per (kind, type) first
            if (r["kind"], r["type"]) not in seen:
                picks.append(r); seen.add((r["kind"], r["type"]))
            if len(picks) == k:
                break
        picks += [r for r in pool if r not in picks][: k - len(picks)]

    now = time.time()
    con.executemany("INSERT INTO far_used(key, ts) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET ts=excluded.ts",
                    [(r["key"], now) for r in picks])
    con.commit()
    return [Far(r["key"], r["kind"], r["title"], r["body"], r["type"], dist.get(r["rid"])) for r in picks], info


def _in_groups(groups_json: str, default: set) -> bool:
    import json
    try:
        return bool(set(json.loads(groups_json or "[]")) & default)
    except ValueError:
        return False


def _distances(con, qblob: bytes, rids: list[int]) -> dict[int, float]:
    out = {}
    for i in range(0, len(rids), 500):
        chunk = rids[i:i + 500]
        q = f"SELECT rowid, vec_distance_cosine(embedding, ?) d FROM vec_items WHERE rowid IN ({','.join('?' * len(chunk))})"
        out.update({r[0]: r[1] for r in con.execute(q, (qblob, *chunk))})
    return out


def _spread(con, band: list, dist: dict, k: int, rng: random.Random) -> list:
    """Farthest-point sampling over the band, at most one item per (kind, type) while possible."""
    if not band:
        return []
    picks = [rng.choice(band)]
    nearest = {r["rid"]: float("inf") for r in band}   # distance to the closest pick so far
    while len(picks) < k and len(picks) < len(band):
        blob = con.execute("SELECT embedding FROM vec_items WHERE rowid=?", (picks[-1]["rid"],)).fetchone()[0]
        d = _distances(con, blob, [r["rid"] for r in band])
        for rid, v in d.items():
            nearest[rid] = min(nearest[rid], v)
        taken = {(p["kind"], p["type"]) for p in picks}
        cands = [r for r in band if r not in picks]
        fresh = [r for r in cands if (r["kind"], r["type"]) not in taken] or cands
        picks.append(max(fresh, key=lambda r: nearest[r["rid"]]))
    return picks
