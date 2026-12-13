"""Concurrent sessions: leases, workstreams, the guard (docs/design/memory-replica.md §5, §11).

Run: ~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mfl import config, coord, guard, work  # noqa: E402

A, B = "aaaaaaaa-1111", "bbbbbbbb-2222"


class WorkBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.patches = [
            mock.patch.object(config, "COORD_PATH", self.tmp / "coord.db"),
            mock.patch.object(config, "MEMORY_DIR", self.tmp / "memory"),
            mock.patch.object(config, "LOG_PATH", self.tmp / "mfl.log"),
            mock.patch.object(config, "LEASE_TTL", 1200.0),
        ]
        for p in self.patches:
            p.start()
        (self.tmp / "memory").mkdir()
        self.target = self.tmp / "model.py"
        self.target.write_text("x = 1\n")
        self.con = coord.connect()
        work.new("report-tax", "Add tax projections", ["Model fields", "Port to page", "Strategy card"],
                 resources=[])
        # step 2 touches the target file
        p = config.MEMORY_DIR / "report-tax.md"
        p.write_text(p.read_text().replace("- [ ] 2. Port to page\n  - needs: 1",
                                           f"- [ ] 2. Port to page\n  - needs: 1\n  - touches: path:{self.target}"))

    def tearDown(self):
        self.con.close()
        for p in reversed(self.patches):
            p.stop()

    def edit(self, sid, path):
        return guard.pre_tool_use({"session_id": sid, "tool_name": "Edit", "tool_input": {"file_path": str(path)}})


class TestWorkstream(WorkBase):
    def test_parse_and_roundtrip(self):
        ws = work.load("report-tax")
        self.assertEqual([s.n for s in ws.steps], [1, 2, 3])
        self.assertEqual(ws.step(2).needs, [1])
        self.assertEqual(ws.step(2).touches, [f"path:{self.target}"])
        self.assertIn(coord.norm(f"path:{self.target}"), ws.resources_for(ws.step(2)))
        self.assertEqual(ws.render(), ws.text)   # parsing and rendering lose nothing

    def test_new_is_exclusive(self):
        with self.assertRaises(work.WorkError):
            work.new("report-tax", "again", ["x"])

    def test_next_respects_needs_and_done_closes(self):
        s, _ = work.claim(self.con, "report-tax", A)
        self.assertEqual(s.n, 1)
        with self.assertRaises(work.WorkError):          # step 2 needs 1
            work.claim(self.con, "report-tax", B, 2)
        work.done(self.con, "report-tax", 1, A, "fields added")
        self.assertIn("done: ", (config.MEMORY_DIR / "report-tax.md").read_text())
        for n in (2, 3):
            work.claim(self.con, "report-tax", A, n)
            work.done(self.con, "report-tax", n, A, "ok")
        self.assertEqual(work.load("report-tax").status, "closed")
        self.assertEqual(work.all_open(), [])

    def test_compare_and_swap(self):
        ws = work.load("report-tax")
        (config.MEMORY_DIR / "report-tax.md").write_text(ws.text + "\nedited by hand\n")
        with self.assertRaises(work.WorkError):
            work._write(ws, ws.render())


class TestLeases(WorkBase):
    def test_one_holder(self):
        work.claim(self.con, "report-tax", A, 1)
        with self.assertRaises(work.WorkError) as cm:
            work.claim(self.con, "report-tax", B, 1)
        self.assertIn("aaaaaaaa", str(cm.exception))

    def test_done_by_non_holder_refused(self):
        work.claim(self.con, "report-tax", A, 1)
        with self.assertRaises(work.WorkError):
            work.done(self.con, "report-tax", 1, B, "not mine")

    def test_expiry_takeover_fences_old_holder(self):
        with mock.patch.object(config, "LEASE_TTL", 0.05):
            work.claim(self.con, "report-tax", A, 1)
        time.sleep(0.1)
        work.claim(self.con, "report-tax", B, 1)          # A's lease expired: B takes it
        with self.assertRaises(work.WorkError) as cm:      # A comes back: its done fails
            work.done(self.con, "report-tax", 1, A, "late")
        self.assertIn("bbbbbbbb", str(cm.exception))

    def test_idle_return_revives_own_lease(self):
        work.claim(self.con, "report-tax", A, 1)
        work.done(self.con, "report-tax", 1, A, "ok")
        with mock.patch.object(config, "LEASE_TTL", 0.05):
            work.claim(self.con, "report-tax", A, 2)
        time.sleep(0.1)
        self.assertIsNone(self.edit(A, self.target))        # nobody took it: allowed, and revived
        self.assertTrue(coord.holder_of(self.con, f"path:{self.target}").live)

    def test_release_and_block(self):
        work.claim(self.con, "report-tax", A, 1)
        work.release(self.con, "report-tax", 1, A, "half done, see notes")
        ws = work.load("report-tax")
        self.assertIn("half done", ws.step(1).note)
        self.assertEqual(ws.step(1).claimed, "")
        s, _ = work.claim(self.con, "report-tax", B, 1)
        work.release(self.con, "report-tax", 1, B, "which bracket?", block=True)
        self.assertEqual(work.load("report-tax").step(1).state, "blocked")

    def test_steal(self):
        work.claim(self.con, "report-tax", A, 1)
        work.claim(self.con, "report-tax", B, 1, force=True)
        with self.assertRaises(work.WorkError):
            work.done(self.con, "report-tax", 1, A, "late")
        work.done(self.con, "report-tax", 1, B, "ok")

    def test_covers(self):
        self.assertTrue(coord.covers("path:/a/", "path:/a/b.py"))
        self.assertFalse(coord.covers("path:/a/b", "path:/a/bc"))
        self.assertTrue(coord.covers("artifact:x", "artifact:x#files/index.html"))
        self.assertFalse(coord.covers("artifact:x#a", "artifact:x#b"))


class TestGuard(WorkBase):
    def setUp(self):
        super().setUp()
        work.claim(self.con, "report-tax", A, 1)
        work.done(self.con, "report-tax", 1, A, "ok")
        work.claim(self.con, "report-tax", A, 2)

    def test_denies_other_session_names_holder(self):
        out = self.edit(B, self.target)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("aaaaaaaa", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIn("report-tax step 2", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_allows_holder_and_unheld(self):
        self.assertIsNone(self.edit(A, self.target))
        self.assertIsNone(self.edit(B, self.tmp / "other.py"))

    def test_symlinked_path_matches(self):
        link = self.tmp / "link.py"
        link.symlink_to(self.target)
        self.assertIsNotNone(self.edit(B, link))

    def test_mcp_artifact_mapping(self):
        coord.acquire(self.con, ["artifact:abc"], A, note="page")
        out = guard.pre_tool_use({"session_id": B, "tool_name": "mcp__claude-artifacts__edit_version",
                                  "tool_input": {"slug": "abc", "base_version": "1", "edits": []}})
        self.assertIsNotNone(out)
        out = guard.pre_tool_use({"session_id": B, "tool_name": "mcp__claude-artifacts__db_str_replace",
                                  "tool_input": {"slug": "abc", "path": "files/index.html"}})
        self.assertIsNotNone(out)
        self.assertIsNone(guard.pre_tool_use({"session_id": B, "tool_name": "mcp__claude-artifacts__read_artifact",
                                              "tool_input": {"slug": "abc"}}))

    def test_session_end_releases(self):
        guard.session_end({"session_id": A})
        self.assertIsNone(self.edit(B, self.target))
        self.assertEqual(coord.all_leases(self.con), [])

    def test_heartbeat_extends(self):
        with mock.patch.object(config, "LEASE_TTL", 120.0):
            coord.acquire(self.con, ["res:hb"], A)
            before = coord.holder_of(self.con, "res:hb").expires
            with mock.patch.object(config, "LEASE_TTL", 1200.0):
                self.edit(A, self.tmp / "x.py")
        self.assertGreater(coord.holder_of(self.con, "res:hb").expires, before + 500)

    def test_board(self):
        lines = work.board(self.con, B)
        self.assertEqual(len(lines), 1)
        self.assertIn("step 2 held by session aaaaaaaa", lines[0])
        self.assertIn("step 3 waiting", lines[0])


class TestProcesses(WorkBase):
    """Real processes through bin/mfl, as Claude Code would run them."""

    def run_mfl(self, *args, sid=None, stdin=None):
        env = {**os.environ, "MFL_COORD": str(config.COORD_PATH), "MFL_MEMORY_DIR": str(config.MEMORY_DIR),
               "MFL_DATA_DIR": str(self.tmp), "MFL_LOG": str(self.tmp / "mfl.log")}
        env.pop("CLAUDE_CODE_SESSION_ID", None)
        if sid:
            env["CLAUDE_CODE_SESSION_ID"] = sid
        return subprocess.run([sys.executable, "-I", str(ROOT / "bin/mfl"), *args], env=env, input=stdin,
                              capture_output=True, text=True, timeout=60)

    def test_race_exactly_one_wins(self):
        env = {**os.environ, "MFL_COORD": str(config.COORD_PATH), "MFL_MEMORY_DIR": str(config.MEMORY_DIR),
               "MFL_DATA_DIR": str(self.tmp), "MFL_LOG": str(self.tmp / "mfl.log")}
        procs = []
        for i in range(6):
            e = {**env, "CLAUDE_CODE_SESSION_ID": f"racer-{i}"}
            procs.append(subprocess.Popen([sys.executable, "-I", str(ROOT / "bin/mfl"), "work", "next", "report-tax"],
                                          env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        for p in procs:
            p.communicate(timeout=60)
        codes = [p.returncode for p in procs]
        self.assertEqual(codes.count(0), 1, codes)
        self.assertEqual(len(coord.all_leases(self.con)), 1)

    def test_hook_deny_via_cli_and_speed(self):
        r = self.run_mfl("work", "next", "report-tax", sid=A)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.run_mfl("work", "done", "report-tax", "1", "ok", sid=A)
        self.run_mfl("work", "claim", "report-tax", "2", sid=A)
        evt = json.dumps({"session_id": B, "tool_name": "Write", "tool_input": {"file_path": str(self.target)}})
        t0 = time.perf_counter()
        r = self.run_mfl("hook", "PreToolUse", stdin=evt)
        ms = (time.perf_counter() - t0) * 1000
        out = json.loads(r.stdout)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertLess(ms, 400)   # whole process incl. interpreter start; the in-process budget is 30 ms
        r = self.run_mfl("hook", "PreToolUse", stdin=json.dumps({"session_id": A, "tool_name": "Write",
                                                                 "tool_input": {"file_path": str(self.target)}}))
        self.assertEqual(r.stdout.strip(), "")

    def test_no_session_refused(self):
        r = self.run_mfl("work", "next", "report-tax")
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
