"""Hybrid retrieval: vector (cosine) + FTS5 keyword, fused by reciprocal rank.

A keyword hit is judged on its real similarity even when it ranks below the vector
top-k. Only live items are eligible: retired or superseded entries are never returned.
Volatile memory types lose a little rank with age, enough to put the newer of two
items on one topic first. A relevance gate keeps junk out of the prompt: an item
needs high vector similarity, or a keyword hit plus moderate similarity, and must
then be about as similar as the best hit (or, when vectors are unavailable, be a
top keyword hit).
"""
import re
from dataclasses import dataclass
from datetime import date

from . import config, db, embed

STOP = set("""a an and are as at be but by can could did do does for from had has have how i if in
into is it its just me my no not of on or our so than that the their them then there these they
this to too up us was we were what when where which who why will with would you your about any
all also been being get got im ive let lets like make need please should some want""".split())


@dataclass
class Hit:
    key: str
    kind: str
    title: str
    body: str
    type: str
    as_of: str
    source_path: str
    sim: float | None
    keyword: bool
    score: float
    stem: str = ""       # the file's stem or the lesson's id
    section: int = 1     # which section of a long memory file this is
    sections: int = 1
    heading: str = ""
    head: str = ""       # the file's first line


def cap_per_file(hits: list, limit: int | None = None) -> list:
    """At most `limit` sections of one file, best-ranked first; the order is kept."""
    limit = config.MAX_SECTIONS_PER_FILE if limit is None else limit
    out, taken = [], {}
    for h in hits:
        file = (h.kind, h.stem or h.key)
        if taken.get(file, 0) < limit:
            taken[file] = taken.get(file, 0) + 1
            out.append(h)
    return out


FETCH_GROWTH = 8   # rows read for each file wanted: 160 for the usual 20


def _fetch(con, k: int, rows_for) -> list:
    """The best rows from `rows_for(limit)`, up to the row that brings the `k`-th distinct file.
    Every section of a long file carries the file's description, so its sections can take all of
    the first `k` rows and keep other files out. So more rows are read, in one query (a second
    one would scan the vectors again), and the list is cut where `k` files are held. When the
    first `k` rows are `k` files, the result is those rows, as before."""
    rows = rows_for(k * FETCH_GROWTH)
    rids = [r["rowid"] for r in rows]
    files = {}
    for i in range(0, len(rids), 500):
        chunk = rids[i:i + 500]
        files.update({r["rid"]: (r["kind"], r["stem"] or r["rid"]) for r in con.execute(
            f"SELECT rid, kind, stem FROM items WHERE rid IN ({','.join('?' * len(chunk))})", chunk)})
    held, out = set(), []
    for r in rows:
        held.add(files.get(r["rowid"], r["rowid"]))
        out.append(r)
        if len(held) == k:
            break
    return out


WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-]{2,}")


def terms(text: str) -> list[str]:
    """The words a query is searched by: lower case, stop words dropped, each once, at most 24."""
    toks = [t for t in WORD.findall(text.lower()) if t not in STOP]
    return list(dict.fromkeys(toks))[:24]


def _fts_query(text: str) -> str | None:
    toks = terms(text)
    return " OR ".join(f'"{t}"' for t in toks) if toks else None


def _age_factor(mtype: str, as_of: str, today: date) -> float:
    hl = config.HALF_LIFE_DAYS.get(mtype)
    if not hl or not as_of:
        return 1.0
    try:
        age = (today - date.fromisoformat(as_of[:10])).days
    except ValueError:
        return 1.0
    # Bounded: age decides between items of about equal relevance, never buries an on-topic one.
    return config.AGE_FLOOR + (1.0 - config.AGE_FLOOR) * 0.5 ** (max(age, 0) / hl)


def search(query: str, *, con=None, k: int = 20, timeout: float | None = None,
           gate: bool = True, today: date | None = None, per_file: bool = True) -> tuple[list[Hit], dict]:
    """`per_file=False` returns every matching section; the caller then applies cap_per_file itself
    (the prompt hook does, after leaving out what the session was already shown)."""
    if con is None:
        from contextlib import closing
        with closing(db.connect()) as c:
            return search(query, con=c, k=k, timeout=timeout, gate=gate, today=today, per_file=per_file)
    today = today or date.today()
    info = {"vector": False}

    vec_rank, sims = {}, {}
    qv = embed.embed([query], query=True,
                     timeout=timeout if timeout is not None else config.EMBED_TIMEOUT_HOOK)
    if qv:
        info["vector"] = True
        rows = _fetch(con, k, lambda n: con.execute(
            "SELECT rowid, distance FROM vec_items WHERE embedding MATCH ? AND k = ? ORDER BY distance",
            (db.pack(qv[0]), n)).fetchall())
        # An all-zero vector has no cosine distance (NULL): leave that item out of the vector
        # ranking, as if it had no vector, so one bad row can't break every search.
        for i, r in enumerate(r for r in rows if r["distance"] is not None):
            vec_rank[r["rowid"]] = i
            sims[r["rowid"]] = 1.0 - r["distance"]

    kw_rank = {}
    fq = _fts_query(query)
    if fq:
        rows = _fetch(con, k, lambda n: con.execute(
            "SELECT rowid FROM fts_items WHERE fts_items MATCH ? ORDER BY bm25(fts_items) LIMIT ?", (fq, n)).fetchall())
        kw_rank = {r["rowid"]: i for i, r in enumerate(rows)}

    # A keyword hit outside the vector top-k has no similarity yet, and the gate needs one. On a
    # large store near neighbours push the wanted item out of the top-k, so read its similarity
    # directly. Its vector rank is the place that similarity would take in the top-k: the first
    # rank past the list when it is below them all. Scored on its keyword rank alone it lost
    # every slot to three neighbours that had only a vector rank.
    late = [rid for rid in kw_rank if rid not in sims] if qv else []
    if late:
        rows = con.execute("SELECT rowid, vec_distance_cosine(embedding, ?) AS distance FROM vec_items "
                           f"WHERE rowid IN ({','.join('?' * len(late))})", (db.pack(qv[0]), *late)).fetchall()
        top = list(sims.values())
        for r in rows:
            if r["distance"] is not None:
                sims[r["rowid"]] = sim = 1.0 - r["distance"]
                vec_rank[r["rowid"]] = sum(s > sim for s in top)

    rids = set(vec_rank) | set(kw_rank)
    if not rids:
        return [], info
    qmarks = ",".join("?" * len(rids))
    items = {r["rid"]: r for r in con.execute(f"SELECT * FROM items WHERE rid IN ({qmarks}) AND live=1", tuple(rids))}

    hits = []
    for rid, it in items.items():
        sim = sims.get(rid)
        kw = rid in kw_rank
        if gate:
            if info["vector"]:
                ok = (sim is not None and sim >= config.VEC_MIN_SIM) or \
                     (kw and sim is not None and sim >= config.VEC_FLOOR_SIM)
            else:
                ok = kw and kw_rank[rid] < 3   # degraded mode: top keyword hits only
            if not ok:
                continue
        rrf = sum(1.0 / (config.RRF_K + r[rid]) for r in (vec_rank, kw_rank) if rid in r)
        if it["kind"] == "lesson":
            rrf *= config.LESSON_BOOST   # mistakes outrank background facts at equal relevance
        rrf *= _age_factor(it["type"], it["as_of"], today)
        hits.append(Hit(it["key"], it["kind"], it["title"], it["body"], it["type"], it["as_of"],
                        it["source_path"], sim, kw, rrf, it["stem"], it["section"], it["sections"],
                        it["heading"], it["head"]))
    if gate and info["vector"] and hits:
        # Relative gate: on a store with many short texts on neighbouring topics, weak matches clear
        # the absolute thresholds and fill the slots a strong match leaves. Every hit here has a
        # similarity (the absolute gate requires one), so a keyword match gets no exemption.
        best = max(h.sim for h in hits)
        hits = [h for h in hits if h.sim >= best - config.VEC_REL_MARGIN]
    hits.sort(key=lambda h: h.score, reverse=True)
    return (cap_per_file(hits) if per_file else hits), info
