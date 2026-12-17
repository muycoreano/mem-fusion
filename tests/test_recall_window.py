"""A recalled item longer than the per-item limit shows the part that matched (issue #44)."""
import re
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval/quality"))
sys.path.insert(0, str(ROOT / "tests"))

from mfl import config, hooks  # noqa: E402
from mfl.search import Hit  # noqa: E402
from test_mcp import Mcp  # noqa: E402

WORDS = ["anchor", "bellows", "compass", "dynamo", "easel", "flange", "gasket", "harness"]
FILL = ("It is kept on the second shelf of the workshop, beside the door to the yard, and is checked on the first "
        "Monday of every month by whoever opens up.")
SHELF = "Workshop shelf list, eight numbered items.\n" + "\n".join(
    f"{i}. The {w} is item number {i}. {FILL}" for i, w in enumerate(WORDS, 1))


def hit(body: str, kind: str = "memory") -> Hit:
    return Hit(key=f"{kind}:{'L-0001' if kind == 'lesson' else 'shelf-list'}", kind=kind, title="Shelf list", body=body,
               type="reference", as_of="2026-11-01", source_path="/tmp/store/shelf-list.md", sim=None, keyword=True, score=1.0)


def text(body: str, query: str = "", kind: str = "memory") -> str:
    (tag,) = hooks.recall_lines([hit(body, kind)], query)
    return re.fullmatch(r"<(memory|lesson) [^>]*>(.*)</\1>", tag, re.S).group(2)


class TestTheWindow(unittest.TestCase):
    def test_a_match_past_the_cut_is_shown_behind_the_first_line(self):
        self.assertGreater(len(SHELF), 1400)
        self.assertNotIn("gasket", SHELF[:config.RECALL_ITEM_CHARS])
        out = text(SHELF, "where does the gasket go")
        self.assertTrue(out.startswith("Workshop shelf list, eight numbered items. … "), out)
        self.assertIn("\n7. The gasket is item number 7.", out)
        self.assertNotIn("1. The anchor", out)
        self.assertLessEqual(len(out), config.RECALL_ITEM_CHARS + config.RECALL_HEAD_CHARS + 6)

    def test_without_a_query_or_a_matching_word_the_output_is_as_before(self):
        before = SHELF[:700] + " …"
        for query in ("", "the and of", "where does the sextant go", "gaskets"):
            self.assertEqual(text(SHELF, query), before, query)
        self.assertEqual(hooks.recall_lines([hit(SHELF)]), hooks.recall_lines([hit(SHELF)], ""))

    def test_a_short_body_is_returned_whole(self):
        short = SHELF[:config.RECALL_ITEM_CHARS]
        self.assertEqual(text(short, "flange"), short)

    def test_a_match_in_the_first_part_keeps_the_start(self):
        self.assertEqual(text(SHELF, "the Compass, please"), SHELF[:700] + " …")

    def test_the_window_with_the_most_distinct_words_wins_and_ties_go_to_the_earliest(self):
        out = text(SHELF, "anchor gasket harness")          # one word at the top, two together further down
        self.assertIn("7. The gasket", out)
        self.assertIn("8. The harness", out)
        self.assertEqual(text(SHELF, "anchor harness"), SHELF[:700] + " …")   # one each: the earliest
        repeated = SHELF.replace("7. The gasket", "7. The anchor anchor anchor")
        self.assertEqual(text(repeated, "anchor"), repeated[:700] + " …")     # a repeated word counts once

    def test_a_common_word_ahead_of_the_rare_one_does_not_push_it_to_the_edge(self):
        out = text(SHELF, "which shelf item is the gasket")     # shelf and item are on every line
        self.assertIn("7. The gasket is item number 7. " + FILL, out)
        self.assertNotIn("3. The compass", out)

    def test_a_trimmed_end_is_marked_and_the_true_end_is_not(self):
        out = text(SHELF, "easel")
        self.assertTrue(out.endswith(" …") and " … 5. The easel" in out, out)
        out = text(SHELF, "harness")
        self.assertTrue(out.endswith("opens up."), out[-40:])
        self.assertIn("7. The gasket", out)                 # room left at the end shows the lines before

    def test_a_body_with_no_line_breaks_opens_on_a_word(self):
        flat = SHELF.replace("\n", " ")
        out = text(flat, "gasket")
        opening, _, window = out.partition(" … ")
        self.assertEqual(opening, flat[:config.RECALL_HEAD_CHARS].rstrip())
        self.assertIn("gasket", window)
        at = flat.index(window[:60])
        self.assertTrue(flat[at - 1].isspace())

    def test_a_lesson_is_cut_the_same_way(self):
        out = text(SHELF, "gasket", kind="lesson")
        self.assertTrue(out.startswith("Shelf list: Workshop shelf list, eight numbered items. … "), out[:90])
        self.assertIn("7. The gasket", out)

    def test_markup_at_the_edges_is_escaped_after_cutting(self):
        body = SHELF.replace("7. The gasket", '7. <b>"R&D"</b> gasket').replace("opens up.\n8.", 'opens up & <locks> "it".\n8.')
        body = '<Shelf & "list">' + body
        for query in ("gasket", "harness", "flange gasket harness"):
            out = text(body, query)
            self.assertIn("gasket", out)
            self.assertTrue(out.startswith("&lt;Shelf &amp; &quot;list&quot;&gt;Workshop"), out[:60])
            self.assertNotRegex(out, r'[<>"]')
            self.assertEqual(re.sub(r"&(amp|lt|gt|quot);", "", out).count("&"), 0, out)
        self.assertIn("7. &lt;b&gt;&quot;R&amp;D&quot;&lt;/b&gt; gasket", text(body, "gasket"))

    def test_three_long_items_still_fit_the_block(self):
        lines = hooks.recall_lines([hit(SHELF)] * 3, "gasket")
        self.assertEqual(len(lines), 2)
        self.assertLessEqual(sum(map(len, lines)), config.MAX_INJECT_CHARS)

    def test_a_very_long_body_and_a_long_query_stay_fast_and_linear(self):
        def cost(n: int) -> float:
            body = "\n".join(f"line {i} mentions term{i % 60} and term{(i * 7) % 60} among other things" for i in range(n))
            query = " ".join(f"term{i}" for i in range(40))
            best = 1.0
            for _ in range(5):
                t = time.perf_counter()
                hooks._shown(body, query)
                best = min(best, time.perf_counter() - t)
            return best
        small, big = cost(400), cost(3200)                  # about 20,000 and 160,000 characters
        self.assertLess(small * 1000, 20)
        self.assertLess(big, small * 8 * 3)                 # eight times the text, not sixty-four times the work


class TestThroughTheServerAndTheHook(Mcp):
    memories = [("shelf-list", "reference", "2026-11-01", "Workshop shelf list of eight numbered items", SHELF),
                ("standup-format", "feedback", "2026-11-01", "How the weekly standup notes are laid out",
                 "Standup notes list blockers first, then the three items in progress.")]
    lessons = []

    def test_memory_recall_and_the_prompt_hook_show_the_matched_item(self):
        self.mfl("index")
        query = "which shelf item is the gasket"
        answer, failed = self.client().call("memory_recall", query=query)
        self.assertFalse(failed)
        _, ctx = self.hook("UserPromptSubmit", {"session_id": "one", "prompt": query})
        self.assertEqual(answer, ctx)
        self.assertIn('<memory name="shelf-list"', answer)
        self.assertIn("7. The gasket is item number 7.", answer)
        self.assertIn("eight numbered items. … ", answer)
        first = answer.split("<memory ", 2)[1]              # the file is indexed by section: the one with item 7 leads
        self.assertIn("7. The gasket is item number 7.", first)
        self.assertNotIn("2. The bellows", first)


if __name__ == "__main__":
    unittest.main()
