"""A long memory file is indexed by section, and recall returns the section that matched (issue #44)."""
import json
import re
import sys
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval/quality"))
sys.path.insert(0, str(ROOT / "tests"))

import corpus  # noqa: E402
from mfl import config, db, embed, far, hooks, index, reflect, search, sources  # noqa: E402
from test_mcp import Mcp  # noqa: E402
from test_recall_window import FILL, SHELF, WORDS  # noqa: E402

LIMIT = config.SECTION_MAX_CHARS
TOPICS = ["orchard", "lantern", "harbour", "quarry", "meadow", "foundry", "vineyard", "glacier", "pasture", "estuary",
          "thicket", "plateau"]


def para(word: str, n: int = 0) -> str:
    return (f"The {word} notes, part {n}. Everything about the {word} is written here so that the next reader can find "
            f"it without asking. The {word} was last walked in spring and nothing about the {word} has changed since. "
            f"Whoever visits the {word} next should bring the long ladder and both of the grey buckets.")


LAST = (f"{para('zeppelin')} The zeppelin hangar key is kept under the third flowerpot. Ask at the zeppelin shed for "
        "the spare, and sign the zeppelin hangar book on the way out, every time, with the date and the hour.")


def long_file(words=TOPICS) -> str:
    """About 9,000 characters: a paragraph per topic, repeated in rounds, and one sentence only at the end."""
    paras = [para(w, n) for n in range(3) for w in words]
    return "\n\n".join(paras) + "\n\n" + LAST


class TestSplitting(unittest.TestCase):
    def split(self, body):
        parts = sources.split_sections(body)
        self.assertEqual(parts, sources.split_sections(body))       # the same text, the same sections
        return parts

    def test_a_body_within_the_limit_is_one_section_unchanged(self):
        body = "# Title\n\n" + "x" * (LIMIT - 9)
        self.assertEqual(self.split(body), [("", body)])

    def test_headings_split_first_and_give_each_section_its_path(self):
        body = (f"Opening line.\n\n# Plan\n\n{para('orchard')}\n\n## Steps\n\n{para('lantern')}\n\n### Later\n\n"
                f"{para('harbour')}\n\n## Risks ##\n\n{para('quarry')}\n\n# Notes\n\n{para('meadow')}")
        self.assertEqual([h for h, _ in self.split(body)],
                         ["", "Plan", "Plan > Steps", "Plan > Steps > Later", "Plan > Risks", "Notes"])
        self.assertEqual(self.split(body)[2][1], para("lantern"))

    def test_a_long_part_packs_whole_paragraphs_up_to_the_limit(self):
        paras = [para(w) for w in TOPICS[:6]]
        parts = self.split("# Field notes\n\n" + "\n\n".join(paras))
        self.assertGreater(len(parts), 2)
        self.assertEqual("\n\n".join(t for _, t in parts), "\n\n".join(paras))    # nothing lost, nothing cut
        for heading, text in parts:
            self.assertEqual(heading, "Field notes")
            self.assertLessEqual(len(text), LIMIT)
            self.assertTrue(all(p in paras for p in text.split("\n\n")))

    def test_one_long_paragraph_splits_at_lines_then_at_sentence_ends(self):
        parts = self.split(SHELF)                                    # a list: no blank line anywhere
        self.assertGreater(len(parts), 2)
        for _, text in parts:
            self.assertLessEqual(len(text), LIMIT)
            self.assertTrue(text.endswith("opens up.") or text.startswith("Workshop shelf list"), text[-30:])
        run_on = " ".join(para(w) for w in TOPICS[:5])               # one line, many sentences
        parts = self.split(run_on)
        self.assertGreater(len(parts), 2)
        self.assertEqual(" ".join(t for _, t in parts), run_on)
        self.assertTrue(all(len(t) <= LIMIT and t.endswith(".") for _, t in parts))

    def test_a_fenced_block_and_a_table_over_the_limit_are_each_one_section(self):
        code = "```python\n" + "\n\n".join(f"def step_{i}():\n    return {i}  # has a blank line above. And a full stop."
                                           for i in range(30)) + "\n```"
        table = "| item | place |\n|---|---|\n" + "\n".join(f"| thing {i} | shelf {i}. Second row text. |" for i in range(40))
        self.assertGreater(min(len(code), len(table)), LIMIT)
        parts = self.split(f"Intro line.\n\n{para('orchard')}\n\n{code}\n\n{para('lantern')}\n\n{table}\n\n{para('quarry')}")
        texts = [t for _, t in parts]
        self.assertIn(code, texts)
        self.assertIn(table, texts)

    def test_a_heading_inside_a_fence_is_not_a_heading(self):
        body = f"# Real\n\n{para('orchard')}\n\n```\n# not a heading\n```\n\n{para('lantern')}\n\n{para('quarry')}"
        self.assertEqual({h for h, _ in self.split(body)}, {"Real"})

    def test_file_key_drops_the_section_number_only(self):
        self.assertEqual([sources.file_key(k) for k in ("memory:plan", "memory:plan/3", "lesson:L-0004", "memory:plan#3")],
                         ["memory:plan", "memory:plan", "lesson:L-0004", "memory:plan#3"])


class Sections(Mcp):
    """A temporary store, indexed in this process with the stand-in embedder."""
    memories = [("shelf-list", "reference", "2026-11-01", "Workshop shelf list of eight numbered items", SHELF),
                ("standup-format", "feedback", "2026-11-01", "How the weekly standup notes are laid out",
                 "Standup notes list blockers first, then the three items in progress.")]
    lessons = corpus.LESSONS[:2]

    def setUp(self):
        super().setUp()
        self.sent = []
        real = embed.embed
        p = mock.patch.object(embed, "embed", lambda texts, **kw: (kw.get("query") or self.sent.extend(texts)) and None
                              or real(texts, **kw))
        p.start()
        self.addCleanup(p.stop)

    def run_index(self) -> dict:
        self.sent.clear()
        return index.run()

    def rows(self, stem: str) -> list:
        with closing(db.connect()) as con:
            return con.execute("SELECT * FROM items WHERE stem=? ORDER BY section", (stem,)).fetchall()

    def write(self, name: str, body: str, desc: str = "Field notes on twelve places", as_of: str = "2026-11-01") -> None:
        self.s.write_memory(name, "reference", as_of, desc, body)


class TestIndexing(Sections):
    def test_a_short_file_is_one_row_with_the_plain_key_and_todays_output(self):
        self.run_index()
        (row,) = self.rows("standup-format")
        self.assertEqual((row["key"], row["section"], row["sections"], row["heading"], row["head"]),
                         ("memory:standup-format", 1, 1, "", ""))
        hits, _ = search.search("how are the weekly standup notes laid out")
        (tag,) = [t for t in hooks.recall_lines(hits) if "standup-format" in t]
        self.assertEqual(tag, f'<memory name="standup-format" type="feedback" as_of="2026-11-01" '
                              f'src="{hooks._esc(hooks._home(str(self.s.memory / "standup-format.md")))}">'
                              "Standup notes list blockers first, then the three items in progress.</memory>")

    def test_a_long_file_is_one_row_per_section_each_with_what_the_file_is_about(self):
        self.run_index()
        rows = self.rows("shelf-list")
        self.assertGreater(len(rows), 2)
        self.assertEqual([r["key"] for r in rows], ["memory:shelf-list"] + [f"memory:shelf-list/{n}" for n in range(2, len(rows) + 1)])
        self.assertEqual({(r["sections"], r["title"], r["head"], r["embedded"]) for r in rows},
                         {(len(rows), "Workshop shelf list of eight numbered items", "Workshop shelf list, eight numbered items.", 1)})
        self.assertEqual("\n".join(r["body"] for r in rows), SHELF)
        self.assertTrue(all(t.startswith("Workshop shelf list of eight numbered items\n") for t in self.sent if "item number" in t))

    def test_the_end_of_a_nine_thousand_character_file_has_its_own_embedded_row_and_is_found(self):
        body = long_file()
        self.assertGreater(len(body), 9000)
        self.assertGreater(len(body), config.MAX_EMBED_CHARS)       # past what one embedding covered
        self.write("field-notes", body)
        self.run_index()
        (row,) = [r for r in self.rows("field-notes") if "zeppelin" in r["body"]]
        self.assertEqual((row["embedded"], row["section"]), (1, row["sections"]))
        for keyword_only in (False, True):
            with mock.patch.object(embed, "embed", lambda *a, **k: None) if keyword_only else mock.patch.object(config, "MAX_INJECT", 3):
                hits, info = search.search("where is the zeppelin hangar key")
            self.assertEqual(info["vector"], not keyword_only)
            self.assertEqual(hits[0].key, row["key"])
        tag = hooks.recall_lines(hits[:1], "where is the zeppelin hangar key")[0]
        self.assertIn(f'<memory name="field-notes" section="{row["section"]}/{row["sections"]}" type="reference"', tag)
        self.assertIn(f">{body[:config.RECALL_HEAD_CHARS]} … The zeppelin notes", tag)
        self.assertIn("The zeppelin hangar key is kept under the third flowerpot.", tag)

    def test_a_heading_is_in_the_row_and_in_the_tag_once(self):
        self.write("site-plan", f"Site plan for the north field.\n\n# Access\n\n{para('orchard')}\n\n## Gates\n\n{para('turnstile')} "
                                f"The turnstile code is on the blue tag.\n\n# Drainage\n\n{para('quarry')}\n\n{para('meadow')}")
        self.run_index()
        (row,) = [r for r in self.rows("site-plan") if "turnstile" in r["body"]]
        self.assertEqual(row["heading"], "Access > Gates")
        self.assertTrue(row["body"].startswith("Access > Gates\nThe turnstile notes"))
        hits, _ = search.search("what is the turnstile code")
        tag = hooks.recall_lines(hits[:1])[0]
        self.assertIn(f'section="{row["section"]}/{row["sections"]}" heading="Access &gt; Gates" ', tag)
        self.assertIn(">Site plan for the north field. … The turnstile notes", tag)
        self.assertEqual(tag.count("Gates"), 1)

    def test_editing_one_paragraph_embeds_only_that_section_again(self):
        paras = [para(w) for w in TOPICS]
        self.write("field-notes", "\n\n".join(paras))
        self.run_index()
        before = {r["embed_hash"]: r["rid"] for r in self.rows("field-notes")}
        with closing(db.connect()) as con:
            vec = lambda rid: con.execute("SELECT embedding FROM vec_items WHERE rowid=?", (rid,)).fetchone()[0]
            old_vecs = {eh: vec(rid) for eh, rid in before.items()}
        self.assertEqual(sum("notes, part" in t for t in self.sent), len(before))

        paras[6] = paras[6].replace("grey buckets", "green buckets")
        self.write("field-notes", "\n\n".join(paras))
        res = self.run_index()
        (sent,) = self.sent
        self.assertIn("green buckets", sent)
        self.assertEqual((res["embedded"], res["missing_vectors"], len(res["changed_keys"])), (1, 0, 1))
        with closing(db.connect()) as con:
            vec = lambda rid: con.execute("SELECT embedding FROM vec_items WHERE rowid=?", (rid,)).fetchone()[0]
            for r in self.rows("field-notes"):
                self.assertEqual(r["embedded"], 1)
                if r["embed_hash"] in old_vecs:
                    self.assertEqual(vec(r["rid"]), old_vecs[r["embed_hash"]])

    def test_sections_that_move_keep_their_vectors_and_a_new_date_embeds_nothing(self):
        paras = [para(w) for w in TOPICS]
        self.write("field-notes", "\n\n".join(paras))
        self.run_index()
        n = len(self.rows("field-notes"))
        self.write("field-notes", "\n\n".join(paras), as_of="2026-11-20")           # only the date
        res = self.run_index()
        self.assertEqual((self.sent, res["embedded"], len(res["changed_keys"])), ([], 0, n))
        self.assertEqual({r["as_of"] for r in self.rows("field-notes")}, {"2026-11-20"})

        new = [para("zeppelin"), para("turnstile")]                                 # a new first section: the rest move down
        self.write("field-notes", "\n\n".join(new + paras), as_of="2026-11-20")
        res = self.run_index()
        self.assertEqual(len(self.sent), 1, self.sent)
        self.assertIn("zeppelin", self.sent[0])
        rows = self.rows("field-notes")
        self.assertEqual((len(rows), {r["embedded"] for r in rows}, res["missing_vectors"]), (n + 1, {1}, 0))
        hits, _ = search.search("who should bring the ladder to the estuary")
        self.assertIn("estuary", hits[0].body)

    def test_removing_the_last_paragraph_removes_its_row_and_deleting_the_file_removes_them_all(self):
        self.write("field-notes", long_file())
        self.run_index()
        n = len(self.rows("field-notes"))
        self.write("field-notes", long_file().rsplit("\n\n", 1)[0])
        res = self.run_index()
        rows = self.rows("field-notes")
        self.assertEqual((len(rows), res["removed"], self.sent), (n - 1, 1, []))
        self.assertFalse(any("zeppelin" in r["body"] for r in rows))
        self.assertEqual(search.search("where is the zeppelin hangar key", gate=False)[0][:0], [])
        with closing(db.connect()) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM fts_items WHERE fts_items MATCH 'zeppelin'").fetchone()[0], 0)
        (self.s.memory / "field-notes.md").unlink()
        res = self.run_index()
        self.assertEqual((self.rows("field-notes"), res["removed"]), ([], n - 1))
        with closing(db.connect()) as con:
            live = con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
            self.assertEqual(con.execute("SELECT COUNT(*) FROM vec_items").fetchone()[0], live)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM fts_items").fetchone()[0], live)

    def test_a_file_that_shrinks_under_the_limit_is_one_row_again(self):
        self.write("field-notes", long_file())
        self.run_index()
        self.write("field-notes", para("orchard"))
        self.run_index()
        (row,) = self.rows("field-notes")
        self.assertEqual((row["key"], row["sections"], row["head"], row["body"]), ("memory:field-notes", 1, "", para("orchard")))

    def test_a_retired_long_file_has_no_search_rows(self):
        self.s.write_memory("field-notes", "reference", "2026-11-01", "Field notes on twelve places", long_file(), "retired")
        self.run_index()
        self.assertEqual({r["live"] for r in self.rows("field-notes")}, {0})
        self.assertEqual([h for h in search.search("zeppelin hangar key", gate=False)[0] if h.stem == "field-notes"], [])

    def test_counts_are_per_file_with_sections_beside_them(self):
        self.write("field-notes", long_file())
        self.mfl("index")
        stats = json.loads(self.mfl("stats").stdout)
        rows = len(self.rows("field-notes")) + len(self.rows("shelf-list")) + 1
        self.assertEqual((stats["items"], stats["memories_live"], stats["memory_sections_live"]), (5, 3, rows))
        status, ctx = self.hook("SessionStart", {"session_id": "count"})
        self.assertIn("5 items indexed", status)
        self.assertIn('<mem-fusion index="5 items"', ctx)
        self.write("field-notes", long_file().replace("grey buckets", "green buckets"))    # every section changes
        log = self.s.transcript("count", ("Edit", {"file_path": str(self.s.memory / "field-notes.md"), "old_string": "", "new_string": "x"}))
        status, _ = self.hook("Stop", {"session_id": "count", "transcript_path": log})
        self.assertIn("stored 1 update(s): field-notes ", status + " ")


class TestRecall(Sections):
    def setUp(self):
        super().setUp()
        body = "\n\n".join(para(w) for w in TOPICS[:3] + ["orchard", "orchard", "orchard"])
        self.write("field-notes", body.replace("part 0", "part 0, about ladders", 1))
        self.write("orchard-gate", "The orchard gate sticks in wet weather; lift it by the latch side.", desc="The orchard gate")
        self.run_index()

    def test_at_most_two_sections_of_one_file_and_the_short_file_is_still_there(self):
        hits, _ = search.search("orchard", gate=False, per_file=False)
        self.assertGreaterEqual(sum(h.stem == "field-notes" for h in hits), 3)
        hits, _ = search.search("orchard", gate=False)
        self.assertEqual(sum(h.stem == "field-notes" for h in hits), config.MAX_SECTIONS_PER_FILE)
        self.assertIn("memory:orchard-gate", [h.key for h in hits])
        answer, failed = self.client().call("memory_recall", query="what do the notes say about the orchard")
        self.assertFalse(failed)
        self.assertLessEqual(answer.count('<memory name="field-notes"'), 2)

    def test_the_tag_for_item_seven_holds_the_item_and_the_first_line_here_and_through_the_server(self):
        query = "which shelf item is the gasket"
        hits, _ = search.search(query)
        self.assertEqual(hits[0].stem, "shelf-list")
        tag = hooks.recall_lines(hits[:1], query)[0]
        self.assertIn(f"7. The {WORDS[6]} is item number 7. {FILL}", tag)
        self.assertRegex(tag, r'<memory name="shelf-list" section="\d/\d" type="reference"[^>]*>Workshop shelf list, eight numbered items\. … ')
        answer, failed = self.client().call("memory_recall", query=query)
        self.assertFalse(failed)
        self.assertIn(tag, answer)
        _, ctx = self.hook("UserPromptSubmit", {"session_id": "one", "prompt": query})
        self.assertEqual(ctx, answer)

    def test_a_session_is_shown_each_section_once_and_other_sections_later(self):
        shown = []
        for _ in range(4):
            status, ctx = self.hook("UserPromptSubmit", {"session_id": "same", "prompt": "what do the notes say about the orchard"})
            got = re.findall(r'<memory name="field-notes" section="(\d+)/', ctx)
            self.assertLessEqual(len(got), 2)
            shown += got
        self.assertEqual(len(shown), len(set(shown)))               # never the same section twice
        self.assertGreater(len(set(shown)), 2)                      # and the cap does not hide the rest for good

    def test_a_workstream_board_is_added_once_for_two_sections_of_its_file(self):
        self.assertEqual(self.mfl("work", "new", "walk-places", "Walk every place in the field notes",
                                  *[f"Walk the {w} and note the ladder and the buckets" for w in TOPICS]).returncode, 0)
        p = self.s.memory / "walk-places.md"
        p.write_text(p.read_text() + "\n" + "\n\n".join(para(w) for w in TOPICS[:6]) + "\n")
        self.mfl("index")
        self.assertGreater(len(self.rows("walk-places")), 2)
        _, ctx = self.hook("UserPromptSubmit", {"session_id": "w", "prompt": "walk-places: who walks the harbour with the ladder"})
        self.assertGreaterEqual(ctx.count('<memory name="walk-places"'), 1)
        self.assertEqual(ctx.count("<mem-fusion-work>"), 1)
        self.assertEqual(ctx.count("walk-places (0/12 done)"), 1)


class TestFollowUps(Sections):
    """Issue #48: one long file must not fill the fetch, and no file name can look like a section."""

    def test_thirty_sections_matching_one_word_do_not_keep_five_short_files_out(self):
        # Thirty short sections that say the word often rank ahead of five long notes that say it once.
        self.write("almanac", "The almanac of field places, with one entry for each visit.\n\n" + "\n\n".join(
            f"## Almanac entry {n}\n\nAlmanac visit {n}: the almanac records the {TOPICS[n % 12]}, and the almanac was signed."
            for n in range(30)) + "\n\n" + para("orchard"), desc="The almanac of field places")
        for i, w in enumerate(TOPICS[3:8]):
            self.write(f"note-{i}", f"{para(w)} {para(w, 1)} It is in the almanac.", desc=f"A note on the {w}")
        self.run_index()
        self.assertGreaterEqual(len(self.rows("almanac")), 30)
        want = {f"memory:note-{i}" for i in range(5)}
        for keyword_only in (True, False):
            with mock.patch.object(embed, "embed", lambda *a, **k: None) if keyword_only else mock.patch.object(config, "MAX_INJECT", 3):
                hits, info = search.search("almanac", gate=False)
            keys = [h.key for h in hits]
            self.assertEqual(info["vector"], not keyword_only)
            self.assertLessEqual(want, set(keys), keys)
            self.assertEqual(sum(h.stem == "almanac" for h in hits), config.MAX_SECTIONS_PER_FILE)
            everything, _ = search.search("almanac", gate=False, per_file=False)
            self.assertGreaterEqual(sum(h.stem == "almanac" for h in everything), 20)

    def test_a_fetch_stops_at_the_row_that_brings_the_last_file_wanted(self):
        self.write("almanac", "\n\n".join(para(w, n) for n in range(70) for w in TOPICS[:3]))
        self.run_index()
        asked = []
        with closing(db.connect()) as con:
            fetch = lambda where: search._fetch(con, 2, lambda n: asked.append(n) or con.execute(
                f"SELECT rid AS rowid FROM items WHERE {where} ORDER BY stem, section LIMIT ?", (n,)).fetchall())
            self.assertEqual(len(fetch("kind='lesson'")), 2)                         # two files in the first two rows
            self.assertEqual(len(fetch("stem='shelf-list'")), len(self.rows("shelf-list")))   # one file: every row it has
            self.assertEqual(len(fetch("stem='almanac'")), 2 * search.FETCH_GROWTH)   # and never more than this
            rows = fetch("stem IN ('shelf-list', 'standup-format')")                 # the second file comes after the first's rows
            self.assertEqual(len(rows), len(self.rows("shelf-list")) + 1)
        self.assertEqual(asked, [2 * search.FETCH_GROWTH] * 4)                       # one query each

    def test_a_file_named_like_a_section_is_its_own_file(self):
        self.write("plan", long_file(), desc="The plan for the field places")
        self.write("plan#2", "The second plan is only about the windmill and its sails.", desc="The windmill plan")
        self.write("plan#3", long_file(TOPICS[:6]).replace("zeppelin", "dirigible"), desc="A third plan, long as well")
        for _ in range(2):                                           # nothing is overwritten at the next run
            res = self.run_index()
            (short,) = self.rows("plan#2")
            self.assertEqual((short["key"], short["sections"]), ("memory:plan#2", 1))
            plan, third = self.rows("plan"), self.rows("plan#3")
            self.assertEqual([r["key"] for r in plan[:3]], ["memory:plan", "memory:plan/2", "memory:plan/3"])
            self.assertEqual([r["key"] for r in third[:2]], ["memory:plan#3", "memory:plan#3/2"])
            self.assertEqual({r["source_path"] for r in plan}, {str(self.s.memory / "plan.md")})
            self.assertEqual("\n\n".join(r["body"] for r in plan), long_file())
        self.assertEqual((res["changed"], res["removed"], self.sent), (0, 0, []))
        self.assertEqual(search.search("the windmill and its sails")[0][0].key, "memory:plan#2")
        self.assertEqual(search.search("where is the zeppelin hangar key")[0][0].stem, "plan")
        self.assertEqual(search.search("where is the dirigible hangar key")[0][0].stem, "plan#3")
        stats = json.loads(self.mfl("stats").stdout)
        self.assertEqual((stats["memories_live"], stats["memory_sections_live"]),
                         (5, len(plan) + len(third) + 1 + len(self.rows("shelf-list")) + 1))
        live = reflect.live_hashes()
        self.assertEqual([k for k in reflect.changed({}, live) if "plan" in k], ["memory:plan", "memory:plan#2", "memory:plan#3"])
        self.assertEqual(sources.file_key("memory:plan#3/2"), "memory:plan#3")


class TestPerFile(Sections):
    def test_reflection_counts_a_file_once_however_many_sections_changed(self):
        self.write("field-notes", long_file())
        self.run_index()
        live = reflect.live_hashes()
        baseline = {k: h for k, (h, _) in live.items()}
        self.assertEqual(reflect.changed(baseline, live), [])
        self.assertEqual(reflect.changed({}, live), ["lesson:L-0001", "lesson:L-0002", "memory:field-notes",
                                                     "memory:shelf-list", "memory:standup-format"])
        self.write("field-notes", long_file().replace("part 0", "part zero").replace("part 2", "part two"))
        self.run_index()
        now = reflect.live_hashes()
        self.assertGreater(sum(baseline.get(k) != h for k, (h, _) in now.items()), 2)
        self.assertEqual(reflect.changed(baseline, now), ["memory:field-notes"])

    def test_the_creative_pool_offers_a_file_once(self):
        for i, w in enumerate(TOPICS[:6]):
            self.write(f"notes-{i}", "\n\n".join(para(w, n) for n in range(8)), desc=f"Notes on the {w}")
        self.run_index()
        for seed in range(1, 9):
            with closing(db.connect()) as con:
                picks, _ = far.far("how should the release checklist be ordered", con=con, k=6, seed=seed, exclude=())
            self.assertTrue(picks)
            self.assertEqual([p.key for p in picks if "/" in p.key], [])
            self.assertEqual(len({p.key for p in picks}), len(picks))


if __name__ == "__main__":
    unittest.main()
