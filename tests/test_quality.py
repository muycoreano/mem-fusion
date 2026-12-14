"""The quality suite as unit tests: recall, accuracy, learning, scale and parallel sessions
must stay within eval/quality/thresholds.json. Hermetic: recorded vectors, temporary stores.

Run: ~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests
"""
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval/quality"))

import corpus  # noqa: E402
import harness  # noqa: E402
import run as quality  # noqa: E402
from mfl import capture, config, embed, search, sources  # noqa: E402


class TestGate(unittest.TestCase):
    """One run of every suite, at sizes small enough for a unit test."""

    @classmethod
    def setUpClass(cls):
        cls.result = quality.run(quality.SUITES, sizes=(0, 1000), procs=8, filler=60)

    def test_every_labeled_text_has_a_recorded_vector(self):
        self.assertEqual(self.result["missing_vectors"], [],
                         "corpus or embedded text changed: rerun eval/quality/run.py --record (needs Ollama)")

    def test_all_gated_metrics_pass(self):
        self.assertEqual(self.result["failures"], [], "\n" + quality.scorecard(self.result))

    def test_every_suite_reports_and_every_threshold_is_measured(self):
        names = set(self.result["metrics"])
        for suite in quality.SUITES:
            self.assertTrue(any(n.startswith(suite + ".") for n in names), suite)
        unmeasured = {t for t in quality.THRESHOLDS if t not in names and "@10000" not in t}
        self.assertEqual(unmeasured, set(), "a threshold names a metric no suite produces")

    def test_nothing_touched_the_real_store(self):
        self.assertNotIn("mfl quality", str(config.MEMORY_DIR))   # patches are undone after a run
        self.assertIs(embed.embed, harness._real_embed)


class TestGateCanFail(unittest.TestCase):
    """A gate that cannot fail proves nothing: break one behavior at a time and expect a miss."""

    def failed(self, suite) -> str:
        return "\n".join(quality.run((suite,))["failures"])

    def test_lost_recall_is_caught(self):
        with mock.patch.object(search, "search", lambda *a, **k: ([], {"vector": True})):
            out = self.failed("recall")
        for name in ("recall.lexical", "recall.paraphrase", "recall.mrr"):
            self.assertIn(name, out)

    def test_an_open_relevance_gate_is_caught(self):
        with mock.patch.object(config, "VEC_MIN_SIM", -1.0), mock.patch.object(config, "VEC_FLOOR_SIM", -1.0):
            out = self.failed("accuracy")
        self.assertIn("accuracy.noise_rate", out)

    def test_a_missing_relative_gate_is_caught(self):
        with mock.patch.object(config, "VEC_REL_MARGIN", 1.0):
            self.assertIn("accuracy.precision", self.failed("accuracy"))

    def test_a_switched_off_age_adjustment_is_caught(self):
        with mock.patch.object(config, "AGE_FLOOR", 1.0):
            self.assertIn("accuracy.freshness", self.failed("accuracy"))

    def test_out_of_scale_rank_adjustments_are_caught(self):
        with mock.patch.object(config, "LESSON_BOOST", 1.15), mock.patch.object(config, "AGE_FLOOR", 0.0):
            self.assertIn("recall.mrr", self.failed("recall"))

    def test_serving_dead_items_is_caught(self):
        with mock.patch.object(sources.Record, "live", property(lambda self: True)), \
             mock.patch.object(search, "_age_factor", lambda *a: 1.0):
            out = self.failed("accuracy")
        self.assertIn("accuracy.stale_served", out)
        self.assertIn("accuracy.freshness", out)

    def test_a_blind_detector_is_caught(self):
        with mock.patch.object(capture, "detect", lambda text: []):
            out = self.failed("learning")
        for name in ("learning.detect_recall", "learning.flagged", "learning.unrecorded_queued"):
            self.assertIn(name, out)

    def test_an_index_that_ignores_edits_is_caught(self):
        from mfl import index
        with mock.patch.object(index, "is_stale", lambda con, state=None: False):
            self.assertIn("accuracy.freshness", self.failed("accuracy"))

    def test_thresholds_floor_ceiling_and_known_defects(self):
        t = {"a": {"min": 0.5}, "b": {"max": 0}, "c": {"max": 0, "known": "tracked"}}
        self.assertEqual(quality.gate({"a": 0.5, "b": 0, "c": 0}, t), [])
        fails = quality.gate({"a": 0.49, "b": 1, "c": 3, "unlisted": 9}, t)
        self.assertEqual(len(fails), 2)                       # the known defect does not fail the run
        self.assertIn("c", quality.missed({"c": 3}, t))       # but it is still reported
        t = {"d": {"min": 0.9, "embedder": "recorded"}}       # a floor that holds for recorded vectors only
        self.assertEqual(len(quality.gate({"d": 0.5}, t)), 1)
        self.assertEqual(quality.gate({"d": 0.5}, t, "ollama"), [])


class TestHarness(unittest.TestCase):
    def test_vectors_survive_the_file_format(self):
        vecs = {"k1": harness.token_vec("alpha beta gamma"), "k2": harness.token_vec("delta")}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "v.bin"
            harness.save_vectors(vecs, p)
            back = harness.load_vectors(p)
        self.assertEqual(sorted(back), ["k1", "k2"])
        cos = sum(a * b for a, b in zip(vecs["k1"], back["k1"]))
        self.assertTrue(math.isclose(cos, 1.0, abs_tol=1e-3))   # float16 on disk

    def test_recorded_embedder_reports_unknown_text_and_exempts_filler(self):
        emb = harness.Embedder()
        emb([f"{harness.FILLER} generated note"], query=False)
        self.assertEqual(emb.missing, [])
        emb(["a sentence that was never recorded"], query=True)
        self.assertEqual(len(emb.missing), 1)
        emb([corpus.QUERIES[0]["q"]], query=True)
        self.assertEqual(len(emb.missing), 1)

    def test_fake_ollama_speaks_the_embed_api(self):
        with harness.FakeOllama(harness.Embedder()) as fake, mock.patch.object(config, "OLLAMA_URL", fake.url):
            vecs = embed.embed([f"{harness.FILLER} one", f"{harness.FILLER} two"], query=False, timeout=5.0)
        self.assertEqual([len(v) for v in vecs], [config.VECTOR_DIM] * 2)

    def test_store_is_isolated_and_cleaned_up(self):
        outer = config.MEMORY_DIR
        with harness.Store(harness.Embedder(), memories=corpus.MEMORIES[:2], lessons=()) as s:
            self.assertEqual(config.MEMORY_DIR, s.memory)
            env = s.env("http://127.0.0.1:1")
            self.assertTrue(all(str(s.root) in env[k] for k in ("MFL_MEMORY_DIR", "MFL_LESSONS", "MFL_DATA_DIR", "MFL_COORD")))
            self.assertNotIn("CLAUDE_CODE_SESSION_ID", env)
            root = s.root
        self.assertEqual(config.MEMORY_DIR, outer)
        self.assertFalse(root.exists())

    def test_labels_are_well_formed(self):
        keys = {f"memory:{m[0]}" for m in corpus.MEMORIES} | {f"lesson:L-{l[0]:04d}" for l in corpus.LESSONS}
        for q in corpus.QUERIES:
            self.assertLessEqual(set(q["expect"]) | set(q["ok"]) | set(q["never"]), keys, q["q"])
            self.assertFalse(set(q["expect"]) & set(corpus.DEAD), q["q"])
            self.assertEqual(bool(q["expect"]), q["kind"] != "negative", q["q"])
        self.assertLessEqual(set(corpus.DEAD), keys)
        self.assertEqual(len({q["q"] for q in corpus.QUERIES}), len(corpus.QUERIES))


if __name__ == "__main__":
    unittest.main()
