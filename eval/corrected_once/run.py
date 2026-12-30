"""Corrected-Once: does the agent do the right thing, unprompted, in a later session
about something the user already corrected? (ROADMAP.md, "Prove it")

    ~/.local/share/mem-fusion/venv/bin/python -I eval/corrected_once/run.py [--model sonnet]
        [--sizes 0,400] [--cases id,id] [--jobs 4] [--out results.local.json]

Three arms, each a fresh `claude -p` session in an empty folder, with the user's own
settings, hooks and MCP servers left out:
  none        no memory at all
  native      Claude Code auto memory holding one memory per correction
  mem-fusion  the same memory folder, plus mem-fusion's ledger and its two recall hooks
`--sizes` adds that many unrelated memories (and a tenth as many unrelated lessons) to the
store, since a store of a dozen items proves little. Cases and stores are synthetic.
A case passes when the reply matches every `pass` pattern and no `fail` pattern.
"""
import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PY = sys.executable
TOPICS = ("deploy rollback migration cache latency queue retry timeout schema index backup restore budget forecast "
          "vendor contract renewal audit compliance policy training recovery travel itinerary calendar agenda review "
          "release branch merge fixture coverage profile thread deadlock replica failover region network certificate "
          "token rotation vault permission role dashboard metric alert incident onboarding handbook roster payroll").split()


def write_store(base: Path, cases: list, extra: int, seed=7) -> dict:
    """Write the synthetic files. Each runner controls its own indexing environment."""
    rnd = random.Random(seed)
    mem = base / "memory"; mem.mkdir(parents=True)
    entries = []
    for c in cases:
        entries.append((c["id"], c["desc"], "feedback", c["memory"]))
    for i in range(extra):
        w = rnd.sample(TOPICS, 6)
        entries.append((f"note-{i:04d}-{w[0]}-{w[1]}", f"Notes on {w[0]} and {w[1]} for the {w[2]} work", "project",
                        f"The {w[0]} {w[1]} for {w[2]} was reviewed; {w[3]} depends on {w[4]}, and the {w[5]} owner signs off."))
    rnd.shuffle(entries)
    index = []
    for name, desc, typ, body in entries:
        (mem / f"{name}.md").write_text(f"---\nname: {name}\ndescription: {desc}\nmetadata:\n  type: {typ}\n  as_of: 2026-11-01\n---\n{body}\n")
        index.append(f"- [{desc}]({name}.md)")
    (mem / "MEMORY.md").write_text("\n".join(index) + "\n")
    blocks, n = [], 0
    def lesson(title, triggers, wrong, rule, home):
        nonlocal n
        n += 1
        blocks.append(f"### L-{n:04d} · general · {title}\n- **date:** 2026-11-01\n- **as_of:** 2026-11-01\n- **status:** promoted\n"
                      f"- **seen:** 1 (last 2026-11-01)\n- **triggers:** {triggers}\n- **what_went_wrong:** {wrong}\n"
                      f"- **root_cause:** The convention was not written down.\n- **rule:** {rule}\n- **rule_home:** [[{home}]]\n"
                      f"- **superseded_by:** none\n")
    ls = [(c["desc"], c["triggers"], c["wrong"], c["memory"], c["id"]) for c in cases]
    for i in range(extra // 10):
        w = rnd.sample(TOPICS, 5)
        ls.append((f"{w[0]} {w[1]} check", f"changing the {w[0]} {w[1]}; a {w[2]} review", f"Skipped the {w[2]} step",
                   f"Before changing the {w[0]} {w[1]}, confirm the {w[2]} with the {w[3]} owner and note the {w[4]}.", f"note-{i:04d}-x"))
    rnd.shuffle(ls)
    for x in ls:
        lesson(*x)
    (base / "lessons.md").write_text(f"# Lessons\n\nNext id: L-{n + 1:04d}\n\n" + "\n".join(blocks))
    return {"MFL_MEMORY_DIR": str(mem), "MFL_LESSONS": str(base / "lessons.md"),
            "MFL_DATA_DIR": str(base / "data"), "MFL_NO_REEXEC": "1"}


def build_store(base: Path, cases: list, extra: int, seed=7) -> dict:
    env = write_store(base, cases, extra, seed)
    r = subprocess.run([PY, "-I", str(ROOT / "bin/mfl"), "index", "--full", "--quiet"], env={**os.environ, **env},
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"index failed: {r.stderr[-400:]}")
    return env


def settings(arm: str, env: dict) -> dict:
    s = {"autoMemoryEnabled": arm != "none"}
    if arm != "none":
        s["autoMemoryDirectory"] = env["MFL_MEMORY_DIR"]
    if arm == "mem-fusion":
        pre = "env " + " ".join(f"{k}={v}" for k, v in env.items()) + f" {PY} -I {ROOT / 'bin/mfl'} hook "
        s["hooks"] = {e: [{"hooks": [{"type": "command", "command": pre + e, "timeout": t}]}]
                      for e, t in (("SessionStart", 15), ("UserPromptSubmit", 5))}
    return s


def run_one(case, arm, env, model, cwd):
    cmd = ["claude", "-p", case["prompt"], "--model", model, "--output-format", "json", "--setting-sources", "",
           "--settings", json.dumps(settings(arm, env)), "--strict-mcp-config", "--no-session-persistence",
           "--disable-slash-commands", "--allowedTools", "Read", "Glob", "Grep"]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=240)
        d = json.loads(r.stdout)
    except Exception as e:
        return {"case": case["id"], "arm": arm, "error": str(e)[:200], "passed": False}
    out = d.get("result") or ""
    ok = all(re.search(p, out) for p in case["pass"]) and not any(re.search(p, out) for p in case["fail"])
    u = d.get("usage") or {}
    return {"case": case["id"], "arm": arm, "passed": bool(ok), "reply": out[:300], "turns": d.get("num_turns"),
            "seconds": round(time.time() - t0, 1), "cost_usd": d.get("total_cost_usd"),
            "input_tokens": sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")),
            "error": d.get("subtype") if d.get("is_error") else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="sonnet"); ap.add_argument("--sizes", default="0,400")
    ap.add_argument("--cases", default=""); ap.add_argument("--arms", default="none,native,mem-fusion")
    ap.add_argument("--jobs", type=int, default=4); ap.add_argument("--out", default=str(HERE / "results.local.json"))
    a = ap.parse_args()
    cases = json.loads((HERE / "cases.json").read_text())
    if a.cases:
        cases = [c for c in cases if c["id"] in a.cases.split(",")]
    arms = a.arms.split(",")
    tmp = Path(tempfile.mkdtemp(prefix="corrected-once-"))
    cwd = tmp / "project"; cwd.mkdir()
    rows, jobs = [], []
    with ThreadPoolExecutor(a.jobs) as ex:
        if "none" in arms:
            jobs += [(None, ex.submit(run_one, c, "none", {}, a.model, cwd)) for c in cases]
        for size in [int(x) for x in a.sizes.split(",")]:
            env = build_store(tmp / f"store-{size}", cases, size)
            for arm in arms:
                if arm != "none":
                    jobs += [(size, ex.submit(run_one, c, arm, env, a.model, cwd)) for c in cases]
        for size, f in jobs:
            rows.append({**f.result(), "extra_memories": size})
    shutil.rmtree(tmp, ignore_errors=True)
    Path(a.out).write_text(json.dumps({"model": a.model, "date": time.strftime("%Y-%m-%d"), "rows": rows}, indent=1))
    print(f"| Arm | Unrelated memories | Passed | Mean seconds | Mean cost | Mean input tokens |\n|---|---:|---:|---:|---:|---:|")
    for key in dict.fromkeys((r["arm"], r["extra_memories"]) for r in rows):
        g = [r for r in rows if (r["arm"], r["extra_memories"]) == key]
        mean = lambda k: sum(r.get(k) or 0 for r in g) / len(g)
        print(f"| {key[0]} | {'' if key[1] is None else key[1]} | {sum(r['passed'] for r in g)}/{len(g)} | {mean('seconds'):.1f} | "
              f"${mean('cost_usd'):.3f} | {mean('input_tokens'):,.0f} |")
    bad = [r for r in rows if r.get("error")]
    if bad:
        print(f"\n{len(bad)} run(s) errored: " + "; ".join(f"{r['case']}/{r['arm']}: {r['error']}" for r in bad[:5]))


if __name__ == "__main__":
    main()
