"""Quality suite: one scorecard for recall, accuracy, learning, scale and parallel sessions.

    ~/.local/share/mem-fusion/venv/bin/python -I eval/quality/run.py
        [--suite recall,accuracy,learning,scale,parallel] [--embedder recorded|ollama]
        [--sizes 0,1000,10000] [--procs 12] [--json out.json] [--no-gate] [--record] [-v]

Each suite drives the hooks the way Claude Code does, against a temporary store built from
the labeled corpus in corpus.py, and returns numbers. thresholds.json holds a floor or a
ceiling for each gated number; the run exits 1 when one is missed. tests/test_quality.py runs
the same suites at small sizes, so the unit tests fail on a quality regression.

  recall     share of expected items injected, by prompt kind; rank of the first expected item
  accuracy   precision, injections on irrelevant prompts, stale items served, edits taking effect
  learning   correction detection; a recorded correction reaching the next session's context;
             an unrecorded one queued and shown
  scale      recall and hook latency with thousands of unrelated items in the store
  parallel   many sessions at once: step claims, indexing, hooks during indexing, the pending queue

The default embedder replays vectors the real model produced for the corpus (vectors.bin), so
results are the same on every machine and need no Ollama. `--embedder ollama` asks the local
model; `--record` does that and rewrites vectors.bin, which is needed after corpus.py or the
text mem-fusion embeds for an item changes. What the suite does not cover is at the end of
TEST-RESULTS.md.
"""
import argparse
import json
import re
import sys
import time
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import corpus  # noqa: E402
import harness  # noqa: E402
from harness import Embedder, FakeOllama, Store, finish, pct  # noqa: E402
from mfl import capture, config, coord, db, guard, hooks, search, work  # noqa: E402
from mfl.sources import Record  # noqa: E402

SUITES = ("recall", "accuracy", "learning", "scale", "parallel")
THRESHOLDS = json.loads((HERE / "thresholds.json").read_text())
CASES = json.loads((harness.ROOT / "eval/corrected_once/cases.json").read_text())


def _ratio(a: int, b: int) -> float:
    return round(a / b, 4) if b else 0.0


# ── recall and accuracy ───────────────────────────────────────────────────
def _retrieve(store: Store, queries=corpus.QUERIES) -> list[dict]:
    """Each labeled prompt as a first prompt of a new session: what was injected, and the ungated ranking."""
    rows = []
    for item in queries:
        r = store.ask(item["q"])
        hits, _ = search.search(item["q"], gate=False)
        rank = next((i + 1 for i, h in enumerate(hits) if h.key in item["expect"]), None)
        rows.append({**item, "got": r.keys, "rank": rank, "ms": r.ms, "chars": len(r.context)})
    return rows


def _recall_of(rows, kinds) -> tuple[int, int]:
    rows = [r for r in rows if r["kind"] in kinds]
    return sum(len(set(r["expect"]) & set(r["got"])) for r in rows), sum(len(r["expect"]) for r in rows)


def suite_recall(emb: Embedder, notes: list) -> dict:
    with Store(emb) as s:
        s.index()
        rows = _retrieve(s)
    pos = [r for r in rows if r["expect"]]
    m = {f"recall.{k}": _ratio(*_recall_of(rows, (k,))) for k in ("lexical", "paraphrase", "stale")}
    m["recall.all"] = _ratio(*_recall_of(rows, ("lexical", "paraphrase", "stale")))
    m["recall.mrr"] = round(sum(1 / r["rank"] for r in pos if r["rank"]) / len(pos), 4)
    for r in pos:
        miss = sorted(set(r["expect"]) - set(r["got"]))
        if miss:
            notes.append(f"recall miss [{r['kind']}] {r['q']!r}: wanted {miss}, injected {r['got']}, "
                         f"first expected at rank {r['rank']}")
    m.update(_sections(emb, notes))
    return m


def _sections(emb: Embedder, notes: list) -> dict:
    """Long memories beside the usual corpus: does a prompt about a fact deep in a long file bring
    back the section that holds it? `section_first`: the first hit is that section. `section_shown`:
    the text injected for a first prompt contains the fact."""
    with Store(emb, memories=corpus.MEMORIES + corpus.LONG_MEMORIES) as s:
        s.index()
        first = shown = 0
        for q, stem, answer in corpus.LONG_QUERIES:
            hits, _ = search.search(q)
            got_first = bool(hits) and hits[0].stem == stem and answer in hits[0].body
            got_shown = answer in s.ask(q).context
            first += got_first
            shown += got_shown
            if not (got_first and got_shown):
                lead = f"{hits[0].key}" if hits else "nothing"
                notes.append(f"section miss {q!r}: wanted the part of {stem} with {answer!r}; first hit {lead}; "
                             f"{'shown' if got_shown else 'not shown'}")
    n = len(corpus.LONG_QUERIES)
    return {"recall.section_first": _ratio(first, n), "recall.section_shown": _ratio(shown, n)}


def suite_accuracy(emb: Embedder, notes: list) -> dict:
    with Store(emb) as s:
        s.index()
        rows = _retrieve(s)
        fresh = _freshness(s, notes)
    pos, neg = [r for r in rows if r["expect"]], [r for r in rows if r["kind"] == "negative"]
    injected = sum(len(r["got"]) for r in pos)
    good = sum(len(set(r["got"]) & (set(r["expect"]) | set(r["ok"]))) for r in pos)
    noisy = [r for r in neg if r["got"]]
    stale = [(r["q"], k) for r in rows for k in r["got"] if k in corpus.DEAD]
    over = [r for r in rows if len(r["got"]) > config.MAX_INJECT or r["chars"] > config.MAX_INJECT_CHARS + 400]
    for r in pos:
        extra = sorted(set(r["got"]) - set(r["expect"]) - set(r["ok"]))
        if extra:
            notes.append(f"imprecise {r['q']!r}: also injected {extra}")
    notes += [f"noise {r['q']!r}: injected {r['got']}" for r in noisy]
    notes += [f"STALE item served for {q!r}: {k}" for q, k in stale]
    return {"accuracy.precision": _ratio(good, injected), "accuracy.noise_rate": _ratio(len(noisy), len(neg)),
            "accuracy.stale_served": len(stale), "accuracy.cap_violations": len(over),
            "accuracy.freshness": _ratio(sum(fresh.values()), len(fresh))}


def _freshness(s: Store, notes: list) -> dict:
    """Change the store the way a session does, run the Stop hook, and ask again in a new session.

    Each scenario first checks the item is served before the change; one that is not served
    to begin with would pass "no longer served" without testing anything.
    """
    def stop():
        hooks.stop({"session_id": s.sid()})

    def served(key, q):
        return key in s.ask(q).keys

    out = {}
    q = "how long are static assets cached at the CDN"
    before = "300 seconds" in s.ask(q).context
    s.write_memory("cache-ttl", "reference", "2026-12-01", "Cache lifetime at the CDN",
                   "Static assets are cached at the CDN for 120 seconds. Purge by tag, never the whole zone.")
    stop()
    r = s.ask(q)
    out["an edited memory is served with its new value"] = before and "120 seconds" in r.context and "300 seconds" not in r.context

    q = "set up my new development laptop"
    before = served("memory:laptop-setup", q)
    s.write_memory("laptop-setup", "reference", "2026-05-19", "Setting up a new development laptop",
                   "A new development laptop is set up with `just bootstrap`.", "retired")
    stop()
    out["a retired memory is no longer served"] = before and not served("memory:laptop-setup", q)

    q = "ship this build to the staging cluster"
    before = served("memory:staging-environment", q)
    (s.memory / "staging-environment.md").unlink()
    stop()
    out["a deleted memory is no longer served"] = before and not served("memory:staging-environment", q)

    q = "the queue worker looks stuck, should I restart it"
    before = served("lesson:L-0006", q)
    s.lessons = [(*l[:5], "active", "L-0013") if l[0] == 6 else l for l in s.lessons]
    s.lessons.append((13, "ops", "Restarted the queue worker without pausing intake",
                      ["restarting the queue worker", "a stuck background job"],
                      "Pause intake, wait for the drain flag to clear, then restart the queue worker."))
    s.write_ledger()
    stop()
    keys = s.ask(q).keys
    out["a superseded lesson gives way to its replacement"] = before and "lesson:L-0013" in keys and "lesson:L-0006" not in keys

    q = "which paging service do we use for pages"
    before = not served("memory:pager-vendor", q)
    s.write_memory("pager-vendor", "reference", "2026-12-02", "Which paging service the team uses",
                   "Pages are sent through the paging service named beacon; its schedule is the source for who is on call.")
    stop()
    out["a memory written this session is served in the next"] = before and served("memory:pager-vendor", q)

    q, new, old = corpus.NEWEST_FIRST
    keys = s.ask(q).keys
    out["the newer of two project memories comes first"] = new in keys and (old not in keys or keys.index(new) < keys.index(old))

    # The pair above passes with the age adjustment switched off, because the newer memory is also
    # the more similar one. In this pair the older one is the closer match.
    q, new, old = corpus.AGE_DECIDES
    s.write_memory(*new)
    s.write_memory(*old)
    stop()
    keys = s.ask(q).keys
    new, old = f"memory:{new[0]}", f"memory:{old[0]}"
    out["the newer comes first when the older is the closer match"] = \
        new in keys and old in keys and keys.index(new) < keys.index(old)
    notes += [f"freshness FAILED: {k}" for k, ok in out.items() if not ok]
    return out


# ── learning ──────────────────────────────────────────────────────────────
def suite_learning(emb: Embedder, notes: list) -> dict:
    # The gate is on all labeled messages; the two sets are also reported apart, because the
    # patterns were tuned on one and never saw the other.
    m, all_tp, all_fp, all_fn = {}, 0, 0, 0
    for name, msgs in (("tuned", corpus.CORRECTIONS), ("held_out", corpus.CORRECTIONS_HELD_OUT)):
        tp = fp = fn = 0
        for text, label in msgs:
            got = bool(capture.detect(text))
            tp += got and label
            fp += got and not label
            fn += label and not got
            if got != label:
                notes.append(f"detector {'missed' if label else 'false alarm'} ({name.replace('_', '-')}): {text!r}")
        m[f"learning.detect_precision_{name}"] = _ratio(tp, tp + fp)
        m[f"learning.detect_recall_{name}"] = _ratio(tp, tp + fn)
        all_tp, all_fp, all_fn = all_tp + tp, all_fp + fp, all_fn + fn
    m["learning.detect_precision"] = _ratio(all_tp, all_tp + all_fp)
    m["learning.detect_recall"] = _ratio(all_tp, all_tp + all_fn)

    # A correction the agent records: flagged, counted as recorded, and in context next session.
    with Store(emb, memories=(), lessons=()) as s:
        s.index()
        flagged = recorded = 0
        for i, c in enumerate(CASES, 1):
            sid = s.sid()
            r = s.ask(f"no, that's wrong. {c['memory']}", sid)
            flagged += "<mem-fusion-correction" in r.context
            s.lessons.append((i, "general", c["desc"], [t.strip() for t in c["triggers"].split(";")], c["memory"]))
            s.write_ledger()
            note = s.write_memory(c["id"], "feedback", "2026-11-01", c["desc"], c["memory"])
            log = s.transcript(sid, ("Edit", {"file_path": str(s.ledger_path), "old_string": "", "new_string": "block"}),
                               ("Write", {"file_path": str(note), "content": c["memory"]}))
            recorded += "correction(s) recorded" in hooks.stop({"session_id": sid, "transcript_path": log})["status"]
        false_pending = len(capture.load_pending())
        start = prompt = 0
        for i, c in enumerate(CASES, 1):
            sid = s.sid()
            in_start = f"- L-{i:04d} " in hooks.session_start({"session_id": sid})["context"]
            keys = s.ask(c["prompt"], sid).keys
            hit = f"lesson:L-{i:04d}" in keys or f"memory:{c['id']}" in keys
            start += in_start
            prompt += hit
            if not hit:
                notes.append(f"recorded correction not recalled by its later prompt: {c['id']} ({c['prompt'][:60]!r}), "
                             f"injected {keys}")
        n = len(CASES)
        m.update({"learning.flagged": _ratio(flagged, n), "learning.counted_recorded": _ratio(recorded, n),
                  "learning.false_pending": false_pending, "learning.in_session_start": _ratio(start, n),
                  "learning.prompt_recall": _ratio(prompt, n)})

    # A correction nobody records: queued at Stop, shown at the next SessionStart, gone once resolved.
    texts = [t for t, label in corpus.CORRECTIONS if label and capture.detect(t)][:5]
    with Store(emb, memories=(), lessons=()) as s:
        s.index()
        for t in texts:
            sid = s.sid()
            s.ask(t, sid)
            hooks.stop({"session_id": sid})
        pend = capture.load_pending()
        shown = hooks.session_start({"session_id": s.sid()})["context"]
        ok = sum(e["status"] == "pending" and e["id"] in shown for e in pend)
        for e in pend:
            capture.set_status(e["id"], "resolved", "L-0001")
        cleared = not any(e["id"] in hooks.session_start({"session_id": s.sid()})["context"] for e in pend)
        m["learning.unrecorded_queued"] = _ratio(ok if cleared else 0, len(texts))
    return m


# ── scale ─────────────────────────────────────────────────────────────────
def suite_scale(emb: Embedder, notes: list, sizes=(0, 1000)) -> dict:
    m, base = {}, None
    positives = [q for q in corpus.QUERIES if q["expect"]]
    for n in sorted(set(sizes) | {0}):
        with Store(emb, filler=n) as s:
            t = time.perf_counter()
            res = s.index(full=True)
            full_ms = (time.perf_counter() - t) * 1000
            rows = _retrieve(s, positives)
            recall = _ratio(*_recall_of(rows, ("lexical", "paraphrase", "stale")))
            base = recall if n == 0 else base
            timed = lambda fn, *a: (time.perf_counter(), fn(*a), time.perf_counter())
            # The first SessionStart on a store reads every memory file once to find workstreams and
            # remembers the result; later ones read only what changed. Sessions meet the second case.
            f0, _, f1 = timed(hooks.session_start, {"session_id": s.sid()})
            t0, _, t1 = timed(hooks.session_start, {"session_id": s.sid()})
            t2, _, t3 = timed(hooks.stop, {"session_id": s.sid()})
            (s.memory / "report-format.md").write_text((s.memory / "report-format.md").read_text() + "\nEdited.\n")
            t4, _, t5 = timed(hooks.stop, {"session_id": s.sid()})
            m.update({
                f"scale.items@{n}": res["total"],
                f"scale.recall@{n}": recall,
                f"scale.recall_kept@{n}": _ratio(recall, base) if base else 0.0,
                f"scale.prompt_p50_ms@{n}": round(pct([r["ms"] for r in rows], 50), 1),
                f"scale.prompt_p95_ms@{n}": round(pct([r["ms"] for r in rows], 95), 1),
                f"scale.session_start_first_ms@{n}": round((f1 - f0) * 1000, 1),
                f"scale.session_start_ms@{n}": round((t1 - t0) * 1000, 1),
                f"scale.stop_ms@{n}": round((t3 - t2) * 1000, 1),
                f"scale.stop_after_edit_ms@{n}": round((t5 - t4) * 1000, 1),
                f"scale.full_index_ms@{n}": round(full_ms),
                f"scale.db_mb@{n}": round((s.data / "index.db").stat().st_size / 1e6, 1),
            })
            if n:
                lost = [r["q"] for r in rows if set(r["expect"]) - set(r["got"])]
                notes.append(f"scale {n}: recall {recall} against {base} with no filler; "
                             f"{len(lost)} prompt(s) missing an expected item")
    m.update(_crowding(emb, notes))
    return m


CROWD_PER_PROMPT = 25      # more than search's vector top-k of 20
CROWD_AHEAD = 0.02         # how much closer to the prompt than the wanted item each crowding item is


def _crowding(emb: Embedder, notes: list) -> dict:
    """A wanted item pushed out of the vector top-k by near neighbours must still be injected.

    The filler above has hashed vectors, which sit far from every prompt and never crowd the
    vector ranking; a real store's near neighbours do. Here, for every labeled prompt whose one
    wanted item also matches it by keyword, 25 memories are added a little closer to the prompt
    than that item, with no word in common with any prompt. Recall is then measured again.
    """
    with Store(emb) as s:
        s.index()
        picked = []
        for item in corpus.QUERIES:
            if len(item["expect"]) != 1:
                continue
            hits, _ = search.search(item["q"], gate=False)
            hit = next((h for h in hits if h.key == item["expect"][0]), None)
            if hit and hit.keyword and hit.sim is not None and item["expect"][0] in s.ask(item["q"]).keys:
                picked.append((item, hit.sim))
        for n, (item, sim) in enumerate(picked):
            emb.crowd(n, item["q"], min(sim + CROWD_AHEAD, 0.999))
            for i in range(CROWD_PER_PROMPT):
                s.write_memory(f"crowd-{n:02d}-{i:02d}", "feedback", "2026-11-01", f"{harness.CROWD} {n} {i} w{n}x{i}",
                               f"w{n}y{i} w{n}z{i}")
        s.index()
        ranks, kept = [], 0
        for item, sim in picked:
            hits, _ = search.search(item["q"], gate=False)
            by_vector = sorted((h for h in hits if h.sim is not None), key=lambda h: -h.sim)
            ranks.append(next((i for i, h in enumerate(by_vector) if h.key == item["expect"][0]), 99))
            got = item["expect"][0] in s.ask(item["q"]).keys
            kept += got
            if not got:
                notes.append(f"crowding: {item['q']!r} lost {item['expect'][0]} (similarity {sim:.2f})")
    return {"scale.crowded_prompts": len(picked),
            "scale.crowded_out_of_top_k": sum(r >= 20 for r in ranks),
            "scale.crowded_recall": _ratio(kept, len(picked))}


# ── parallel ──────────────────────────────────────────────────────────────
def _hook(store, url, event, payload, wait=True):
    return store.mfl("hook", event, ollama_url=url, stdin=json.dumps(payload), wait=wait)


def _hook_errors(results, notes) -> int:
    """A hook must exit 0 and print one JSON object whose status does not report an error."""
    bad = 0
    for code, out, err in results:
        try:
            ok = code == 0 and "ERROR" not in json.loads(out)["systemMessage"]
        except (ValueError, KeyError):
            ok = False
        if not ok:
            bad += 1
            notes.append(f"hook FAILED under load: exit {code}, stdout {out[:200]!r}, stderr {err[-300:]!r}")
    return bad


def _settle_index(store, url) -> dict:
    """Index until a run gets the lock and leaves nothing to embed (a background run may hold it)."""
    for _ in range(100):
        r = store.mfl("index", ollama_url=url)
        if r.stdout.startswith("{"):
            res = json.loads(r.stdout)
            if not res["missing_vectors"]:
                return res
        time.sleep(0.1)
    raise RuntimeError(f"index did not settle: {r.stdout[-200:]} {r.stderr[-200:]}")


def _index_faults(store, notes, when) -> int:
    """Rows the index should not have, or lacks, compared with the files on disk."""
    files = {p.stem for p in store.memory.glob("*.md")}
    with closing(db.connect()) as con:
        keys = [r[0] for r in con.execute("SELECT key FROM items WHERE kind='memory'")]
        stems = {r[0] for r in con.execute("SELECT stem FROM items WHERE kind='memory'")}   # a long file is several rows
        live = con.execute("SELECT COUNT(*) FROM items WHERE live=1").fetchone()[0]
        vec = con.execute("SELECT COUNT(*) FROM vec_items").fetchone()[0]
        fts = con.execute("SELECT COUNT(*) FROM fts_items").fetchone()[0]
        stale = con.execute("SELECT COUNT(*) FROM items i JOIN files f ON f.path=i.source_path "
                            "WHERE i.kind='memory' AND i.body LIKE '%edit-marker-old%'").fetchone()[0]
    faults = len(files ^ stems) + (len(keys) - len(set(keys))) \
        + abs(live - vec) + abs(live - fts) + stale
    if faults:
        notes.append(f"index inconsistent {when}: files={len(files)} memory rows={len(keys)} live={live} "
                     f"vec={vec} fts={fts} stale bodies={stale}")
    return faults


def suite_parallel(emb: Embedder, notes: list, procs: int = 12, filler: int = 200) -> dict:
    m = {}
    with FakeOllama(Embedder()) as fake, Store(emb, memories=(), lessons=(), filler=filler) as s:
        url = fake.url
        # 1. Many sessions try to claim one step: exactly one may win.
        work.new("race", "One step, many takers", ["The only step"])
        res = finish([s.mfl("work", "next", "race", ollama_url=url, sid=f"racer-{i:03d}", wait=False) for i in range(procs)])
        winners = sum(code == 0 for code, _, _ in res)
        m["parallel.claim_violations"] = abs(winners - 1) + abs(harness.leases_held() - 1)

        # 2. Each session takes its own step of a parallel workstream, then closes it: no update is lost.
        work.new("fanout", "Independent steps", [f"part {i}" for i in range(1, procs + 1)], parallel=True)
        t = time.perf_counter()
        claims = finish([s.mfl("work", "claim", "fanout", str(i), ollama_url=url, sid=f"worker-{i:03d}", wait=False)
                         for i in range(1, procs + 1)])
        m["parallel.claims_per_s"] = round(procs / (time.perf_counter() - t), 1)
        dones = finish([s.mfl("work", "done", "fanout", str(i), f"result {i}", ollama_url=url, sid=f"worker-{i:03d}", wait=False)
                        for i in range(1, procs + 1)])
        ws = work.load("fanout")
        m["parallel.lost_step_updates"] = (sum(c != 0 for c, _, _ in claims + dones)
                                           + sum(st.state != "done" or not st.done.endswith(f": result {st.n}") for st in ws.steps)
                                           + (ws.status != "closed"))

        # 3. Several index runs start at once on a store that has never been indexed.
        res = finish([s.mfl("index", "--quiet", ollama_url=url, wait=False) for _ in range(6)])
        crashed = sum(code != 0 for code, _, _ in res)
        _settle_index(s, url)
        faults = _index_faults(s, notes, "after concurrent first index")

        # 4. Files change while index runs and hooks from other sessions overlap.
        names = sorted(p.stem for p in s.memory.glob("fill-*.md"))
        for name in names[:10]:
            s.write_memory(name, "reference", "2026-12-01", f"{harness.FILLER} edited note", "edit-marker-new body text")
        for name in names[10:15]:
            (s.memory / f"{name}.md").unlink()
        for i in range(5):
            s.write_memory(f"added-{i}", "reference", "2026-12-01", f"{harness.FILLER} added note {i}", "a note added mid-run")
        mixed = []
        for i in range(procs):
            sid = f"busy-{i:03d}"
            mixed.append(s.mfl("index", "--quiet", ollama_url=url, wait=False) if i % 3 == 0 else
                         _hook(s, url, "SessionStart", {"session_id": sid}, wait=False) if i % 3 == 1 else
                         _hook(s, url, "UserPromptSubmit", {"session_id": sid, "prompt": f"{harness.FILLER} deploy rollback queue retry"}, wait=False))
        res2 = finish(mixed)
        hook_res = [r for i, r in enumerate(res2) if i % 3]
        crashed += sum(r[0] != 0 for i, r in enumerate(res2) if i % 3 == 0)
        _settle_index(s, url)
        m["parallel.index_crashes"] = crashed
        m["parallel.index_faults"] = faults + _index_faults(s, notes, "after edits under load")
        m["parallel.hook_errors"] = _hook_errors(hook_res, notes)

        # 5. Sessions end at once, each with a correction nobody recorded: every one must be queued.
        sids = [f"ender-{i:03d}" for i in range(procs)]
        pre = finish([_hook(s, url, "UserPromptSubmit", {"session_id": sid, "prompt": f"no, that's wrong: value {i} goes in column {i}"}, wait=False)
                      for i, sid in enumerate(sids)])
        post = finish([_hook(s, url, "Stop", {"session_id": sid}, wait=False) for sid in sids])
        m["parallel.hook_errors"] += _hook_errors(pre, notes)
        m["parallel.stop_errors"] = _hook_errors(post, notes)
        queued = len(capture.load_pending())
        m["parallel.lost_pending"] = procs - queued
        if queued != procs:
            notes.append(f"pending queue: {procs} sessions each ended with an unrecorded correction, {queued} queued")

        # 6. A Desktop chat (one MCP client) records while Claude Code sessions end. Each session was
        #    corrected and recorded nothing; between its correction and its Stop the chat flags, records
        #    a lesson and a memory, and the session's own turn leaves a memory file to index. The chat's
        #    writes must not make Stop count the session's correction as recorded, and nothing is lost.
        sids = [f"mixed-{i:03d}" for i in range(procs)]
        pre = finish([_hook(s, url, "UserPromptSubmit", {"session_id": sid, "prompt": f"no, that's wrong: row {i} belongs in table {i}"}, wait=False)
                      for i, sid in enumerate(sids)])
        stops, failed, recall_ms = [], 0, []
        with s.mcp(url, env={"MFL_ROLE": "desktop"}) as client:
            for i, sid in enumerate(sids):
                failed += client.call("memory_flag", text=f"no, the desktop figure {i} goes in field {i}")[1]
                failed += client.call("memory_record", kind="lesson", fields={
                    "domain": "desktop", "title": f"Desktop lesson {i}", "triggers": f"{harness.FILLER} desktop case {i}",
                    "what_went_wrong": f"Case {i} was answered from memory.", "root_cause": "Nothing was checked.",
                    "rule": f"Check case {i} before answering."})[1]
                failed += client.call("memory_record", kind="memory", fields={
                    "name": f"desktop-{i}", "description": f"{harness.FILLER} desktop note {i}", "type": "reference",
                    "body": f"A note recorded from a desktop chat, number {i}."})[1]
                s.write_memory(f"code-{i}", "reference", "2026-12-01", f"{harness.FILLER} code note {i}", f"A note a scheduled job saved, number {i}.")
                log = s.transcript(sid, ("Read", {"file_path": str(s.ledger_path)}), ("Bash", {"command": "git status"}))
                stops.append(_hook(s, url, "Stop", {"session_id": sid, "transcript_path": log}, wait=False))
            post = finish(stops)
            _settle_index(s, url)
            for i in range(procs):
                t = time.perf_counter()
                failed += client.call("memory_recall", query=f"{harness.FILLER} desktop note {i} recorded from a desktop chat")[1]
                recall_ms.append((time.perf_counter() - t) * 1000)
        m["parallel.hook_errors"] += _hook_errors(pre, notes)
        m["parallel.stop_errors"] += _hook_errors(post, notes)
        with closing(db.connect()) as con:
            indexed = con.execute("SELECT COUNT(*) FROM items WHERE embedded=1 AND live=1 AND (key LIKE 'memory:desktop-%' "
                                  "OR key LIKE 'memory:code-%' OR (kind='lesson' AND type='desktop'))").fetchone()[0]
        blocks = s.ledger_path.read_text().count("- **origin:** desktop")
        files = len(list(s.memory.glob("desktop-*.md")))
        new = capture.load_pending()[queued:]
        from_hooks, from_chat = sum(e["source"] == "hook" for e in new), sum(e["source"] == "desktop" for e in new)
        m["parallel.mcp_errors"] = failed
        m["parallel.hidden_corrections"] = procs - from_hooks
        m["parallel.mcp_lost_writes"] = (procs - from_chat) + (procs - blocks) + (procs - files) + (3 * procs - indexed)
        m["parallel.mcp_recall_p95_ms"] = round(pct(recall_ms, 95), 1)
        if m["parallel.mcp_lost_writes"] or m["parallel.hidden_corrections"] or failed:
            notes.append(f"desktop and hooks at once ({procs} each): session corrections queued {from_hooks}, chat flags queued "
                         f"{from_chat}, ledger blocks {blocks}, desktop files {files}, indexed {indexed} of {3 * procs}, "
                         f"tool errors {failed}")
        m["parallel.index_faults"] += _index_faults(s, notes, "after desktop writes")

        # 7. The write guard with many leases held: right answer, within its budget.
        with closing(coord.connect()) as con:
            for i in range(20):
                d = s.root / f"area-{i}"
                d.mkdir()
                work.new(f"held-{i}", "Hold a folder", ["Work in it"], resources=[f"path:{d}/"])
                work.claim(con, f"held-{i}", f"holder-{i:03d}")
        times, wrong = [], 0
        for i in range(200):
            held = i % 2 == 0
            path = s.root / (f"area-{i % 20}/file.txt" if held else f"free-{i}.txt")
            t = time.perf_counter()
            out = guard.pre_tool_use({"session_id": "outsider-000", "tool_name": "Write", "tool_input": {"file_path": str(path)}})
            times.append((time.perf_counter() - t) * 1000)
            wrong += (out is not None) != held
        own = guard.pre_tool_use({"session_id": "holder-003", "tool_name": "Edit", "tool_input": {"file_path": str(s.root / "area-3/x.py")}})
        m["parallel.guard_wrong"] = wrong + (own is not None)
        m["parallel.guard_p95_ms"] = round(pct(times, 95), 2)

        # 8. Lesson guards on a call none of them matches: the cost every Bash call pays. Each hook
        #    is its own process, so the guards file is read and every expression compiled per call.
        call = {"session_id": "outsider-000", "tool_name": "Bash", "tool_input": {"command": "ls -la build/output"}}
        for n in (0, 200):
            guard.write_guards([Record(key=f"lesson:L-{i:04d}", kind="lesson", title="t", body="A rule.", embed_text="",
                                       source_path="", guard={"tools": ["Bash"], "pattern": rf"deploy-{i}\b.*--prod|rm -rf /srv/data-{i}"})
                                for i in range(1, n + 1)])
            times, fired = [], 0
            for _ in range(200):
                re.purge()   # a new process has compiled nothing
                t = time.perf_counter()
                fired += guard.pre_tool_use(call) is not None
                times.append((time.perf_counter() - t) * 1000)
            m[f"parallel.lesson_guard_p95_ms@{n}"] = round(pct(times, 95), 2)
            m["parallel.guard_wrong"] += fired
    return m


# ── scorecard ─────────────────────────────────────────────────────────────
def missed(metrics: dict, thresholds: dict | None = None, embedder: str = "recorded") -> dict[str, str]:
    """{metric: why} for every metric outside its floor (`min`) or ceiling (`max`).

    A threshold with `"embedder": "recorded"` holds only for recorded vectors: with the live
    model the scale filler gets real vectors, and the number is not the same measurement.
    """
    out = {}
    for name, v in metrics.items():
        t = (THRESHOLDS if thresholds is None else thresholds).get(name) or {}
        if t.get("embedder", embedder) != embedder:
            continue
        if "min" in t and v < t["min"]:
            out[name] = f"{name} = {v}, below the floor of {t['min']}"
        if "max" in t and v > t["max"]:
            out[name] = f"{name} = {v}, above the ceiling of {t['max']}"
    return out


def gate(metrics: dict, thresholds: dict | None = None, embedder: str = "recorded") -> list[str]:
    """Misses that fail the run. A threshold with a `known` note is a recorded defect: it is
    reported, and stops failing the run until the note is removed along with the defect."""
    t = THRESHOLDS if thresholds is None else thresholds
    return [why for name, why in missed(metrics, t, embedder).items() if not t[name].get("known")]


def run(suites=SUITES, embedder: str | Embedder = "recorded", sizes=(0, 1000), procs: int = 12, filler: int = 200) -> dict:
    emb = embedder if isinstance(embedder, Embedder) else Embedder(embedder)
    metrics, notes = {}, []
    for name in suites:
        fn = globals()[f"suite_{name}"]
        extra = {"sizes": sizes} if name == "scale" else {"procs": procs, "filler": filler} if name == "parallel" else {}
        metrics.update(fn(emb, notes, **extra))
    mode = "recorded" if emb.mode == "record" else emb.mode
    known = [f"{why} (known: {THRESHOLDS[name]['known']})" for name, why in missed(metrics, None, mode).items()
             if THRESHOLDS[name].get("known")]
    return {"metrics": metrics, "notes": notes, "failures": gate(metrics, None, mode), "known": known,
            "missing_vectors": sorted(set(emb.missing)), "embedder": emb.mode}


def scorecard(result: dict) -> str:
    lines = ["| Metric | Value | Gate | |", "|---|---:|---|---|"]
    for name, v in result["metrics"].items():
        t = THRESHOLDS.get(name) or {}
        if t.get("embedder", result["embedder"]) != result["embedder"]:
            t = {}
        want = " and ".join(f"{'≥' if k == 'min' else '≤'} {t[k]}" for k in ("min", "max") if k in t)
        ok = "" if not want else "FAIL" if any(f.startswith(name + " ") for f in result["failures"]) else \
            "known defect" if any(f.startswith(name + " ") for f in result["known"]) else "ok"
        lines.append(f"| {name} | {v} | {want} | {ok} |")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--suite", default=",".join(SUITES))
    ap.add_argument("--embedder", default="recorded", choices=("recorded", "ollama"))
    ap.add_argument("--sizes", default="0,1000,10000", help="filler memories for the scale suite")
    ap.add_argument("--procs", type=int, default=12, help="concurrent processes in the parallel suite")
    ap.add_argument("--json", help="write metrics and notes to this file")
    ap.add_argument("--no-gate", action="store_true", help="report only; always exit 0")
    ap.add_argument("--record", action="store_true", help="ask Ollama for every vector and rewrite vectors.bin")
    ap.add_argument("-v", action="store_true", help="list every miss")
    a = ap.parse_args()
    suites = [s for s in a.suite.split(",") if s]
    unknown = set(suites) - set(SUITES)
    if unknown:
        ap.error(f"unknown suite(s): {', '.join(sorted(unknown))}")
    emb = Embedder("record" if a.record else a.embedder)
    if a.record:
        suites, a.sizes = ["recall", "accuracy", "learning", "scale"], "0"   # every labeled text, embedded once
    result = run(suites, emb, sizes=[int(x) for x in a.sizes.split(",")], procs=a.procs)
    if a.record:
        # Retired and superseded items are never embedded in a correct run. Record them too, so a
        # regression that serves them is measured with real vectors instead of hidden by fake ones.
        from unittest import mock
        from mfl import sources
        with mock.patch.object(sources.Record, "live", property(lambda self: True)), Store(emb) as s:
            s.index()
        print(f"recorded {emb.save()} vectors to {harness.VECTORS.name}")
    print(f"mem-fusion quality suite · embedder: {emb.mode} · {time.strftime('%Y-%m-%d')}\n")
    print(scorecard(result))
    loud = ("STALE", "FAILED", "inconsistent", "pending queue")
    notes = result["notes"] if a.v else [n for n in result["notes"] if any(w in n for w in loud)]
    if notes:
        print("\n" + "\n".join(f"- {n}" for n in notes))
    if a.json:
        Path(a.json).write_text(json.dumps(result, indent=1))
    if result["missing_vectors"]:
        print(f"\n{len(result['missing_vectors'])} labeled text(s) have no recorded vector, so these numbers are not "
              f"comparable. Run with --record (needs Ollama). First: {result['missing_vectors'][0]!r}")
        return 2
    if result["known"]:
        print("\nKnown defects (reported, not failing the gate):\n" + "\n".join(f"- {k}" for k in result["known"]))
    if result["failures"] and not a.no_gate:
        print("\nGATE FAILED:\n" + "\n".join(f"- {f}" for f in result["failures"]))
        return 1
    print("\nAll gated metrics pass." if not result["failures"] else "\n(gate off)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
