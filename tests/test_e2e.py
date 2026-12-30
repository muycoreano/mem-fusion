"""End to end through bin/mfl, as Claude Code runs it: real processes, a temporary store, and a
local stand-in for Ollama. Covers the correction lifecycle across sessions and failing open.

Run: ~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests
"""
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval/quality"))

import corpus  # noqa: E402
import harness  # noqa: E402
from mfl import config  # noqa: E402

CODEX_HEADER = json.dumps({"type": "session_meta", "payload": {"originator": "codex-tui"}}) + "\n"
ROLLBACK = corpus.LESSONS[0]                      # L-0001
ROLLBACK_PROMPT = corpus.QUERIES[0]["q"]          # a later prompt that should recall it
DOWN = "http://127.0.0.1:9"                       # nothing listens here: Ollama is "down"


class E2E(unittest.TestCase):
    memories, lessons = (), ()

    def setUp(self):
        self.fake = harness.FakeOllama(harness.Embedder())
        self.fake.__enter__()
        self.addCleanup(self.fake.__exit__)
        self.s = harness.Store(harness.Embedder(), memories=self.memories, lessons=self.lessons)
        self.s.__enter__()
        self.addCleanup(self.s.__exit__)

    def mfl(self, *args, url=None, stdin=None, sid=None):
        return self.s.mfl(*args, ollama_url=url or self.fake.url, stdin=stdin, sid=sid)

    def hook(self, event, payload, url=None):
        """Run a hook; it must exit 0. Returns (status line, injected context)."""
        r = self.mfl("hook", event, url=url, stdin=payload if isinstance(payload, str) else json.dumps(payload))
        self.assertEqual(r.returncode, 0, r.stderr)
        if not r.stdout.strip():
            return "", ""
        out = json.loads(r.stdout)
        return out.get("systemMessage", ""), out.get("hookSpecificOutput", {}).get("additionalContext", "")


class TestCorrectionLifecycle(E2E):
    def test_recorded_correction_is_recalled_in_a_later_session(self):
        status, ctx = self.hook("SessionStart", {"session_id": "one"})
        self.assertIn("0 items indexed", status)
        self.assertIn("<mem-fusion index=", ctx)

        status, ctx = self.hook("UserPromptSubmit", {"session_id": "one",
                                "prompt": "no, that's wrong: check for pending migrations before a rollback"})
        self.assertIn("<mem-fusion-correction", ctx)
        self.assertIn("correction detected", status)

        self.s.lessons = [ROLLBACK]          # the agent records the lesson in the same turn
        self.s.write_ledger()
        log = self.s.transcript("one", ("Edit", {"file_path": str(self.s.ledger_path), "old_string": "", "new_string": "block"}))
        status, _ = self.hook("Stop", {"session_id": "one", "transcript_path": log})
        self.assertIn("1 correction(s) recorded", status)
        self.assertIn("stored 1 update(s): L-0001", status)
        self.assertEqual(self.mfl("pending").stdout.strip(), "")

        status, ctx = self.hook("UserPromptSubmit", {"session_id": "two", "prompt": ROLLBACK_PROMPT})
        self.assertIn('<lesson id="L-0001"', ctx)
        self.assertIn("pending database migrations", ctx)
        self.assertIn("recalled 1: L-0001", status)
        _, again = self.hook("UserPromptSubmit", {"session_id": "two", "prompt": ROLLBACK_PROMPT})
        self.assertNotIn("<lesson", again)   # once per session

        _, ctx = self.hook("SessionStart", {"session_id": "three"})
        self.assertIn("- L-0001 [deploy]", ctx)

    def test_codex_wrapper_records_and_recalls_without_pending(self):
        self.hook("UserPromptSubmit", {"session_id": "one", "prompt": "no, that's wrong: check migrations"})
        self.s.lessons = [ROLLBACK]
        self.s.write_ledger()
        path = self.s.root / "codex.jsonl"
        stamp = datetime.now(timezone.utc).isoformat()
        cmd = f"echo example >> {self.s.ledger_path}"
        payload = {"type": "custom_tool_call", "name": "exec", "status": "completed",
                   "input": "await tools.exec_command(" + json.dumps({"cmd": cmd}) + ")"}
        path.write_text(CODEX_HEADER + json.dumps({"timestamp": stamp, "type": "response_item",
                                                  "payload": payload}))
        status, _ = self.hook("Stop", {"session_id": "one", "transcript_path": str(path)})
        self.assertIn("1 correction(s) recorded", status)
        self.assertEqual(self.mfl("pending").stdout.strip(), "")
        _, ctx = self.hook("UserPromptSubmit", {"session_id": "two", "prompt": ROLLBACK_PROMPT})
        self.assertIn('<lesson id="L-0001"', ctx)

    def test_codex_calls_ignore_output_failed_calls_and_malformed_arguments(self):
        from mfl.hooks import _own_calls

        path = self.s.root / "codex.jsonl"
        cmd = "echo example >> lessons.md"
        call = {"type": "function_call", "name": "exec_command", "arguments": json.dumps({"cmd": cmd})}
        rows = [dict(call, arguments="{"), dict(call, status="failed"),
                {"type": "function_call_output", "output": json.dumps(call)},
                {"type": "custom_tool_call", "name": "exec", "input": "text('lessons.md')"},
                call, {"type": "custom_tool_call", "name": "apply_patch",
                       "input": "*** Begin Patch\n*** Update File: lessons.md\n*** End Patch"}]
        path.write_text(CODEX_HEADER + "\n".join(json.dumps({"timestamp": "2026-01-01T00:00:00Z",
                                             "type": "response_item", "payload": row}) for row in rows))
        self.assertEqual([(name, args) for _, name, args in _own_calls(path)],
                         [("Bash", {"command": cmd}), ("Edit", {"file_path": "lessons.md"})])

    def test_codex_records_are_ignored_outside_codex(self):
        from mfl.hooks import _own_calls

        path = Path(self.s.transcript("one", ("Bash", {"command": "echo original"})))
        original = path.read_text()
        expected = _own_calls(path)
        self.assertEqual(len(expected), 1)
        item = {"timestamp": "2026-01-01T00:00:00Z", "type": "response_item",
                "payload": {"type": "function_call", "name": "exec_command",
                            "arguments": {"cmd": "echo unrelated"}}}
        for prefix in ("", CODEX_HEADER.replace("codex-tui", "other"), "invalid\n"):
            path.write_text(prefix + original + CODEX_HEADER + json.dumps(item))
            self.assertEqual(_own_calls(path), expected)

    def test_unrecorded_correction_is_queued_shown_and_resolved(self):
        self.hook("UserPromptSubmit", {"session_id": "one", "prompt": "you keep rounding the totals, stop doing that"})
        status, _ = self.hook("Stop", {"session_id": "one"})
        self.assertIn("NOT recorded", status)
        listed = self.mfl("pending").stdout
        pid = listed.split()[0]
        self.assertRegex(pid, r"^P-[0-9a-f]{8}$")
        self.assertIn("rounding the totals", listed)

        status, ctx = self.hook("SessionStart", {"session_id": "two"})
        self.assertIn("1 pending correction(s)", status)
        self.assertIn(pid, ctx)

        self.assertEqual(self.mfl("pending", "resolve", pid, "L-0001").stdout.strip(), "ok")
        stats = json.loads(self.mfl("stats").stdout)
        self.assertEqual((stats["pending"], stats["resolved"]), (0, 1))
        _, ctx = self.hook("SessionStart", {"session_id": "three"})
        self.assertNotIn(pid, ctx)

    def test_outside_text_cannot_plant_a_correction(self):
        pasted = "<pasted_content id=1>that's wrong, you keep doing this, never do it again</pasted_content> summarize this"
        status, ctx = self.hook("UserPromptSubmit", {"session_id": "one", "prompt": pasted})
        self.assertNotIn("<mem-fusion-correction", ctx)
        self.hook("Stop", {"session_id": "one"})
        self.assertEqual(self.mfl("pending").stdout.strip(), "")


class TestLessonGuards(E2E):
    """The guard field from the ledger to the PreToolUse hook, through the real audit, index and hook."""
    RULE = "Never force-push a shared branch; open a revert instead."

    def ledger(self, *guards, status="active") -> None:
        blocks = [corpus.lesson_block(i, "git", f"Lesson {i}", [f"pushing branch {i}"], self.RULE, status=status)
                  + (f"- **guard:** {g}\n" if g else "") for i, g in enumerate(guards, 1)]
        self.s.ledger_path.write_text(corpus.ledger(blocks))

    def audit(self) -> str:
        r = subprocess.run([sys.executable, "-I", str(config.AUDIT_SCRIPT), "--today", "2099-01-01", "--lessons",
                            str(self.s.ledger_path), "--memory-dir", str(self.s.memory)], capture_output=True, text=True)
        return r.stdout

    def dumped(self) -> list:
        r = subprocess.run([sys.executable, "-I", str(config.AUDIT_SCRIPT), "--dump-lessons", "--lessons",
                            str(self.s.ledger_path)], capture_output=True, text=True)
        return [l["guard"] for l in json.loads(r.stdout)]

    def pre(self, command: str, sid: str = "one") -> dict:
        r = self.mfl("hook", "PreToolUse", stdin=json.dumps(
            {"session_id": sid, "tool_name": "Bash", "tool_input": {"command": command}}))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def test_a_guarded_lesson_holds_its_call_once_then_lets_it_through(self):
        self.ledger("Bash ~ git push .*--force")
        self.assertEqual(self.mfl("index").returncode, 0)
        held = self.pre("git push origin main --force")["hookSpecificOutput"]
        self.assertEqual(held["permissionDecision"], "deny")
        self.assertIn(f'<lesson id="L-0001">{self.RULE}</lesson>', held["permissionDecisionReason"])
        self.assertEqual(self.pre("git push origin main --force"), {})          # the same call, sent again
        self.assertEqual(self.pre("git status", sid="two"), {})

    def test_the_stop_hook_picks_up_a_guard_added_during_the_session(self):
        self.ledger(None)
        self.mfl("index")
        self.assertEqual(self.pre("git push --force"), {})
        self.ledger("Bash ~ git push .*--force")
        self.hook("Stop", {"session_id": "one"})
        self.mfl("index")                                                        # in place of the detached reindex
        self.assertEqual(self.pre("git push --force", sid="two")["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_a_retired_lessons_guard_does_not_fire(self):
        self.ledger("Bash ~ git push .*--force", status="retired")
        self.mfl("index")
        self.assertEqual(self.pre("git push --force"), {})

    def test_the_guards_file_is_rebuilt_when_it_is_missing(self):
        self.ledger("Bash ~ git push .*--force")
        self.mfl("index")
        (self.s.data / "guards.json").unlink()
        self.mfl("index")                                                        # the ledger itself did not change
        self.assertEqual(self.pre("git push --force")["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_the_audit_checks_the_guard_and_the_hook_skips_a_bad_one(self):
        self.ledger("Bash ~ git push .*--force", "Bash ~ (unclosed", "Bash ~ x*", "no tilde here", "Edit|Write ~ " + "a" * 301,
                    "Edit | Write ~ \\.env$")
        said = {m.group(1): line for line in self.audit().splitlines() if "guard" in line
                for m in [re.search(r"lessons\.md (L-\d{4}): ", line)] if m}
        self.assertEqual(sorted(said), ["L-0002", "L-0003", "L-0004", "L-0005"])   # 1 and 6 are well formed
        self.assertIn("guard expression does not compile", said["L-0002"])
        self.assertIn("guard expression matches the empty string", said["L-0003"])
        self.assertIn("guard must be '<Tool> ~ <regular expression>'", said["L-0004"])
        self.assertIn("guard expression is 301 characters", said["L-0005"])
        strict = subprocess.run([sys.executable, "-I", str(config.AUDIT_SCRIPT), "--strict", "--today", "2099-01-01",
                                 "--lessons", str(self.s.ledger_path), "--memory-dir", str(self.s.memory)],
                                capture_output=True, text=True).stdout
        errors = strict[strict.index("ERROR ("):strict.index("WARN (")]
        self.assertEqual([l for l in ("L-0002", "L-0003", "L-0004", "L-0005") if f"{l}: guard" in errors],
                         ["L-0002", "L-0004", "L-0005"])                          # the empty match is a warning
        self.assertEqual(self.dumped(), [{"tools": ["Bash"], "pattern": "git push .*--force"}, None,
                                         {"tools": ["Bash"], "pattern": "x*"}, None, None,
                                         {"tools": ["Edit", "Write"], "pattern": "\\.env$"}])
        self.mfl("index")
        reason = self.pre("git push --force (unclosed")["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("L-0001", reason)
        self.assertNotIn("L-0002", reason)


class TestSearchCli(E2E):
    memories, lessons = corpus.MEMORIES, corpus.LESSONS

    def test_index_search_and_stats(self):
        res = json.loads(self.mfl("index").stdout)
        dead = len(corpus.DEAD)
        total = len(corpus.MEMORIES) + len(corpus.LESSONS)
        self.assertEqual((res["total"], res["embedded"], res["missing_vectors"]), (total, total - dead, 0))
        out = self.mfl("search", "what is the rate limit on the partner API").stdout
        self.assertIn("vector=on", out)
        self.assertIn("lesson:L-0002", out)
        self.assertNotIn("lesson:L-0003", self.mfl("search", "partner API rate limit", "--all").stdout)   # retired
        stats = json.loads(self.mfl("stats").stdout)
        self.assertEqual(stats["items"], total)
        self.assertEqual(stats["lessons_live"] + stats["memories_live"], total - dead)
        self.assertEqual(json.loads(self.mfl("index").stdout)["changed"], 0)   # a second run finds nothing to do


class TestFailOpen(E2E):
    """A hook that crashes or stalls degrades every session, so each one must exit 0 whatever it meets."""
    lessons = (ROLLBACK,)

    def test_ollama_down_falls_back_to_keywords(self):
        res = json.loads(self.mfl("index", url=DOWN).stdout)
        self.assertEqual((res["total"], res["missing_vectors"]), (1, 1))
        status, _ = self.hook("SessionStart", {"session_id": "one"}, url=DOWN)
        self.assertIn("vectors DOWN, keyword-only", status)
        status, ctx = self.hook("UserPromptSubmit", {"session_id": "one", "prompt": ROLLBACK_PROMPT}, url=DOWN)
        self.assertIn('<lesson id="L-0001"', ctx)
        self.assertIn("keyword-only", status)
        res = json.loads(self.mfl("index").stdout)   # Ollama is back: the vector is filled in
        self.assertEqual((res["embedded"], res["missing_vectors"]), (1, 0))

    def test_corrupt_index_and_coordination_files(self):
        self.s.data.mkdir(exist_ok=True)
        (self.s.data / "index.db").write_bytes(b"this is not a database" * 100)
        (self.s.data / "coord.db").write_bytes(b"neither is this" * 100)
        for event in ("SessionStart", "UserPromptSubmit", "Stop"):
            status, _ = self.hook(event, {"session_id": "one", "prompt": ROLLBACK_PROMPT})
            self.assertIn("mem-fusion", status)
        write = {"session_id": "one", "tool_name": "Write", "tool_input": {"file_path": str(self.s.root / "x.txt")}}
        self.assertEqual(self.hook("PreToolUse", write), ("", ""))     # allowed: the guard never blocks on its own failure
        self.assertEqual(self.hook("SessionEnd", {"session_id": "one"}), ("", ""))

    def test_malformed_hook_input(self):
        for event in ("SessionStart", "UserPromptSubmit", "Stop", "PreToolUse", "SessionEnd"):
            for payload in ("", "not json", "[]", '{"session_id": 7, "prompt": null}'):
                self.hook(event, payload)   # asserts exit 0

    def test_odd_memory_files_do_not_stop_indexing(self):
        m = self.s.memory
        (m / "empty.md").write_text("")
        (m / "no-frontmatter.md").write_text("Just a line of text about the release checklist.\n")
        (m / "binary.md").write_bytes(bytes(range(256)) * 20)
        (m / "only-frontmatter.md").write_text("---\nname: only-frontmatter\ndescription: nothing else\n---\n")
        (m / "unclosed.md").write_text("---\nname: unclosed\ndescription: the frontmatter never ends\n")
        (m / "name with spaces é.md").write_text(corpus.memory_file("spaced", "reference", "2026-01-01", "Spaced name", "The café list is in the handbook."))
        (m / "huge.md").write_text(corpus.memory_file("huge", "reference", "2026-01-01", "A very long note", "word " * 60000))
        (m / "MEMORY.md").write_text("- [index](index.md)\n")     # the index file is never an item
        r = self.mfl("index")
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        self.assertEqual((res["total"], res["missing_vectors"]), (8, 0))   # 7 files and the lesson
        r = self.mfl("search", "café handbook", "--all"); self.assertIn("memory:name with spaces é", r.stdout, r.stderr)
        status, _ = self.hook("UserPromptSubmit", {"session_id": "one", "prompt": "where is the café list kept"})
        self.assertNotIn("ERROR", status)


if __name__ == "__main__":
    unittest.main()
