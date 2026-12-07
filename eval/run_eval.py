"""Retrieval eval: hybrid vs vector-only vs keyword-only (the grep-like baseline).

Metric per config: recall = expected items injected (top MAX_INJECT) / expected;
precision = injected items that were expected / injected; noise = items injected
on queries that should inject nothing. Labels are hand-written in queries.json.
"""
import json, sys
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mfl import config, embed, search

# Your own labeled queries go in queries.local.json (git-ignored: it describes your private corpus).
_here = Path(__file__).parent
_qfile = _here / "queries.local.json" if (_here / "queries.local.json").exists() else _here / "queries.example.json"
Q = json.loads(_qfile.read_text())


def run(name, min_sim, floor, vector=True, show=False):
    tp = fp = exp = noise = 0
    with mock.patch.object(config, "VEC_MIN_SIM", min_sim), mock.patch.object(config, "VEC_FLOOR_SIM", floor):
        ctx = mock.patch.object(embed, "embed", lambda *a, **k: None) if not vector else mock.patch.object(config, "RRF_K", config.RRF_K)
        with ctx:
            for item in Q:
                hits, _ = search.search(item["q"], timeout=10.0)
                got = [h.key for h in hits[: config.MAX_INJECT]]
                e = set(item["expect"])
                exp += len(e); tp += len(e & set(got)); fp += len(set(got) - e)
                if not e: noise += len(got)
                if show and (set(got) != e):
                    print(f"   {item['q'][:50]:<50} got={got} expect={sorted(e)}")
    inj = tp + fp
    print(f"{name:<34} recall={tp}/{exp}={tp/exp:.0%}  precision={tp}/{inj}={(tp/inj if inj else 0):.0%}  noise_on_negatives={noise}")


if __name__ == "__main__":
    run("keyword-only (grep-like baseline)", 9, 9, vector=False, show="-v" in sys.argv)
    run("vector-only  min_sim=0.62", 0.62, 9.0)
    for ms, fl in [(0.62, 0.52), (0.60, 0.50), (0.65, 0.55)]:
        run(f"hybrid       min={ms} floor={fl}", ms, fl, show="-v" in sys.argv and (ms, fl) == (0.62, 0.52))
