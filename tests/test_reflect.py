"""Self-reflection that starts itself (docs/design/auto-reflection.md §6).

Every run here is a stand-in script that records that it ran. No test starts a model. Runs are
started only by real `bin/mfl` processes on a temporary store, never in this process, because a
run started here would inherit the developer's environment.
"""
import json
import shlex
import subprocess
import sys
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval/quality"))
sys.path.insert(0, str(ROOT / "tests"))

import corpus  # noqa: E402
import harness  # noqa: E402
from mfl import config, hooks, reflect, work  # noqa: E402
from test_e2e import E2E  # noqa: E402

STAND_IN = '''
import os, sys, time
from pathlib import Path
here = Path(__file__).parent
with open(here / "runs.log", "a") as f:
    f.write(os.environ.get("MFL_REFLECT_RUNNING", "unset") + "\\n")
if (here / "slow").exists():
    time.sleep(float((here / "slow").read_text()))
if (here / "change").exists():   # a run improves memories: its own edits must not count next time
    for i in range(int((here / "change").read_text())):
        p = Path(os.environ["MFL_MEMORY_DIR"]) / f"improved-{i}.md"
        p.write_text(f"---\\nname: improved-{i}\\ndescription: A memory the run rewrote, number {i}\\nmetadata:\\n"
                     f"  type: feedback\\n---\\n\\nRewritten at {time.time()}.\\n")
sys.exit(int((here / "fail").read_text()) if (here / "fail").exists() else 0)
'''


class Reflect(E2E):
    memories = corpus.MEMORIES[:3]
    lessons = corpus.LESSONS[:2]
    mode = "auto"

    def setUp(self):
        super().setUp()
        self.kit = self.s.root / "kit"
        self.kit.mkdir()
        (self.kit / "run.py").write_text(STAND_IN)
        self.s.extra_env = {"MFL_REFLECT": self.mode, "MFL_REFLECT_THRESHOLD": "5",
                            "MFL_REFLECT_CMD": f"{shlex.quote(sys.executable)} -I {shlex.quote(str(self.kit / 'run.py'))}"}
        self.mfl("index")
        self.end()                       # a first install: this check saves the baseline
        self.assertEqual(self.runs(), 0)

    # what the store learned
    def learn(self, n: int, tag: str = "fact") -> None:
        for i in range(n):
            self.s.write_memory(f"{tag}-{i}", "feedback", "2026-11-01", f"A new {tag}, number {i}", f"The {tag} number {i} is {time.time()}.")
        self.mfl("index")

    # the hooks, as real processes
    def end(self, sid="s", **env) -> str:
        return self.hook_with("SessionEnd", sid, env)[0]

    def start(self, sid="s", **env) -> tuple[str, str]:
        return self.hook_with("SessionStart", sid, env)

    def hook_with(self, event, sid, env):
        old = dict(self.s.extra_env)
        self.s.extra_env.update(env)
        try:
            return self.hook(event, {"session_id": sid})
        finally:
            self.s.extra_env = old

    # what happened
    def runs(self) -> int:
        log = self.kit / "runs.log"
        return len(log.read_text().splitlines()) if log.exists() else 0

    def state(self) -> dict:
        return json.loads((self.s.data / "reflect.json").read_text())

    def settle(self) -> dict:
        """Wait for a started run to finish; the state it left."""
        deadline = time.time() + 30
        while time.time() < deadline:
            st = self.state()
            if st.get("last_result") != "running" and not (self.s.data / "reflect.lock").exists():
                return st
            time.sleep(0.05)
        self.fail(f"the run did not finish: {self.state()}")

    def status(self) -> str:
        r = self.mfl("reflect", "--status")
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def count(self) -> int:
        return json.loads(self.mfl("stats").stdout)["reflect_new"]

    def a_day_passes(self, days: int = 1) -> None:
        st = self.state()
        st["last_start"] = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
        (self.s.data / "reflect.json").write_text(json.dumps(st))


class TestWhenARunStarts(Reflect):
    def test_first_install_saves_a_baseline_and_starts_nothing(self):
        st = self.state()                                       # setUp made the first check
        self.assertEqual(len(st["baseline"]), 5)                # three memories and two lessons
        self.assertIsNone(st["last_start"])
        self.assertEqual(self.count(), 0)

    def test_below_the_threshold_nothing_starts(self):
        self.learn(4)
        self.assertEqual(self.count(), 4)
        self.assertEqual(self.end(), "")
        self.assertNotIn("self-reflection", self.start()[0])
        self.assertEqual(self.runs(), 0)
        self.assertFalse((self.s.data / "reflect.lock").exists())

    def test_at_the_threshold_session_end_starts_one_run_and_says_so(self):
        self.learn(5)
        self.assertEqual(self.end(), "mem-fusion ▸ self-reflection started (5 new or changed)")
        st = self.settle()
        self.assertEqual((self.runs(), st["last_result"]), (1, "ok"))
        self.assertEqual(st["last_start"][:10], datetime.now().date().isoformat())
        self.assertEqual((self.kit / "runs.log").read_text(), "1\n")   # the run's session sees MFL_REFLECT_RUNNING
        self.assertEqual(self.count(), 0)

    def test_session_start_starts_it_for_a_session_that_was_never_closed(self):
        self.learn(6)
        status, _ = self.start()
        self.assertTrue(status.endswith(" · self-reflection started (6 new or changed)"), status)
        self.settle()
        self.assertEqual(self.runs(), 1)

    def test_eight_sessions_ending_together_start_exactly_one_run(self):
        self.learn(5)
        (self.kit / "slow").write_text("0.3")
        for fast in (False, True):                              # a run that outlasts the hooks, then one that does not
            if fast:
                (self.kit / "slow").unlink()
                self.a_day_passes()
                self.learn(5, tag="later")
            before = self.runs()
            # wait=False writes stdin, when given, and closes it, so each session id goes in at the start
            # and the output is collected with finish(), not communicate()
            procs = [self.s.mfl("hook", "SessionEnd", ollama_url=self.fake.url, wait=False,
                                stdin=json.dumps({"session_id": f"s{i}"})) for i in range(8)]
            said = [out for _, out, _ in harness.finish(procs, timeout=60)]
            self.assertEqual([p.returncode for p in procs], [0] * 8)
            self.settle()
            time.sleep(0.3)                                     # a late starter would show up here
            self.settle()
            self.assertEqual(self.runs() - before, 1, said)
            self.assertEqual(sum("self-reflection started" in s for s in said), 1, said)

    def test_once_a_day_whatever_is_learned_afterwards(self):
        self.learn(5)
        self.end()
        self.settle()
        self.learn(9, tag="more")
        self.assertEqual(self.count(), 9)
        self.assertEqual(self.end(), "")
        self.assertNotIn("self-reflection", self.start()[0])
        self.assertEqual(self.runs(), 1)
        self.a_day_passes()
        self.assertIn("self-reflection started (9 new or changed)", self.end())
        self.settle()
        self.assertEqual(self.runs(), 2)

    def test_the_runs_own_edits_do_not_count(self):
        (self.kit / "change").write_text("10")
        self.learn(5)
        self.end()
        self.settle()
        self.assertEqual(len(list(self.s.memory.glob("improved-*.md"))), 10)
        self.assertEqual(self.count(), 0)
        self.assertEqual(len(self.state()["baseline"]), 5 + 5 + 10)

    def test_an_item_changed_many_times_counts_once(self):
        for _ in range(3):
            self.learn(2)                                       # the same two files, rewritten
        self.assertEqual(self.count(), 2)

    def test_a_lesson_that_recurred_counts_through_its_as_of(self):
        ledger = self.s.ledger_path.read_text()
        self.assertIn("- **seen:** 1", ledger)
        self.s.ledger_path.write_text(ledger.replace("- **seen:** 1", "- **seen:** 2", 1))
        self.mfl("index")
        self.assertEqual(self.count(), 0)    # the number alone is not in the hash: counting it would re-embed
        ledger = self.s.ledger_path.read_text()
        first = ledger.index("- **as_of:** ")
        self.s.ledger_path.write_text(ledger[:first] + "- **as_of:** 2026-12-01" + ledger[ledger.index("\n", first):])
        self.mfl("index")
        self.assertEqual(self.count(), 1)    # what the skill does on a recurrence: raise seen, move as_of

    def test_twenty_workstream_claims_leave_the_count_unchanged(self):
        self.learn(2)
        self.assertEqual(self.mfl("work", "new", "port-report", "Port the report", "Read it", "Write it").returncode, 0)
        for i in range(20):
            for args in (("claim", "port-report", "1"), ("release", "port-report", "1", f"pass {i}")):
                r = self.mfl("work", "--session", f"session-{i:04d}", *args)
                self.assertEqual(r.returncode, 0, r.stderr)
            self.mfl("index")
        self.assertIn("pass 19", (self.s.memory / "port-report.md").read_text())
        self.assertEqual(self.count(), 2)
        self.assertNotIn("memory:port-report", self.status())
        self.mfl("work", "--session", "session-0000", "claim", "port-report", "1")
        self.mfl("work", "--session", "session-0000", "done", "port-report", "1", "read")
        self.mfl("work", "--session", "session-0000", "claim", "port-report", "2")
        self.mfl("work", "--session", "session-0000", "done", "port-report", "2", "written")   # now closed
        self.mfl("index")
        self.assertIn("work: closed", (self.s.memory / "port-report.md").read_text())
        self.assertEqual(self.count(), 2)

    def test_a_thousand_prompts_and_thirty_days_with_nothing_learned_start_nothing(self):
        self.learn(5)
        self.end()
        self.settle()
        self.a_day_passes(30)
        for i in range(1000):                                   # in this process, on the same store
            hooks.prompt_submit({"session_id": f"quiet-{i % 40}", "prompt": f"what is the plan for step {i} of the export job"})
        self.mfl("index")
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.end(), "")
        self.assertNotIn("self-reflection", self.start()[0])
        self.assertEqual(self.runs(), 1)

    def test_a_hook_inside_a_run_starts_nothing(self):
        self.learn(8)
        self.assertEqual(self.end(MFL_REFLECT_RUNNING="1"), "")
        self.assertNotIn("self-reflection", self.start(MFL_REFLECT_RUNNING="1")[0])
        self.assertEqual(self.runs(), 0)
        self.assertIsNone(self.state()["last_start"])

    def test_a_failed_run_is_not_retried_that_day_and_is_due_again_the_next(self):
        (self.kit / "fail").write_text("3")
        self.learn(5)
        self.end()
        st = self.settle()
        self.assertEqual(st["last_result"], "exit 3")
        self.assertEqual(self.count(), 5)                       # the baseline was not saved
        self.assertEqual(self.end(), "")
        self.assertEqual(self.runs(), 1)
        self.a_day_passes()
        (self.kit / "fail").unlink()
        self.assertIn("self-reflection started (5 new or changed)", self.end())
        self.assertEqual(self.settle()["last_result"], "ok")
        self.assertEqual((self.runs(), self.count()), (2, 0))

    def test_a_command_that_cannot_be_run_is_recorded_and_the_lock_released(self):
        self.learn(5)
        self.end(MFL_REFLECT_CMD=str(self.kit / "no-such-program"))
        st = self.settle()
        self.assertIn("could not run", st["last_result"])
        self.assertEqual(self.count(), 5)

    def test_a_live_lock_holds_a_start_back_and_a_dead_one_does_not(self):
        self.learn(5)
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        lock = self.s.data / "reflect.lock"
        lock.write_text(str(sleeper.pid))
        self.assertEqual(self.end(), "")
        self.assertIn("A run is going now.", self.status())
        r = self.mfl("reflect")
        self.assertEqual(r.returncode, 1)
        self.assertIn("already going", r.stderr)
        self.assertEqual(self.runs(), 0)
        sleeper.kill()
        sleeper.wait()                                          # the process is gone: the lock is stale
        self.assertIn("self-reflection started", self.end())
        self.settle()
        self.assertEqual(self.runs(), 1)

    def test_a_lock_older_than_two_hours_is_ignored(self):
        self.learn(5)
        lock = self.s.data / "reflect.lock"
        lock.write_text(str(subprocess.os.getpid()))            # a live process, but far too old to be a run
        old = time.time() - reflect.LOCK_STALE_SECONDS - 60
        subprocess.os.utime(lock, (old, old))
        self.assertIn("self-reflection started", self.end())
        self.settle()

    def test_with_no_index_nothing_is_due_and_the_hook_answers(self):
        self.learn(5)
        (self.s.data / "index.db").write_text("not a database")
        self.assertEqual(self.end(), "")
        self.assertEqual(self.runs(), 0)


class TestByHand(Reflect):
    mode = "off"

    def test_mode_off_checks_nothing(self):
        self.assertFalse((self.s.data / "reflect.json").exists())      # not even the baseline
        self.learn(9)
        self.assertEqual(self.end(), "")
        self.assertNotIn("self-reflection", self.start()[0])
        self.assertEqual(self.runs(), 0)
        self.assertIn("count: no baseline yet", self.status())
        self.assertIsNone(self.count())

    def test_mfl_reflect_runs_at_count_zero_in_mode_off(self):
        r = self.mfl("reflect")
        self.assertEqual(r.returncode, 0, r.stderr)
        st = self.state()
        self.assertEqual((self.runs(), st["last_result"]), (1, "ok"))
        self.assertEqual(len(st["baseline"]), 5)
        self.assertFalse((self.s.data / "reflect.lock").exists())
        status = self.status()
        self.assertIn("mode: off", status)
        self.assertIn("count: 0 new or changed, threshold 5", status)
        self.assertIn(f"last start: {datetime.now().date().isoformat()}", status)
        self.assertIn("last result: ok", status)

    def test_its_exit_code_is_the_runs_and_an_automatic_run_does_not_follow_it_that_day(self):
        (self.kit / "fail").write_text("4")
        self.assertEqual(self.mfl("reflect").returncode, 4)
        (self.kit / "fail").unlink()
        self.learn(6)
        self.assertEqual(self.end(MFL_REFLECT="auto"), "")
        self.assertEqual(self.runs(), 1)

    def test_status_lists_what_counts(self):
        self.mfl("reflect")
        self.learn(2)
        status = self.status()
        self.assertIn("count: 2 new or changed, threshold 5", status)
        self.assertIn("  memory:fact-0\n  memory:fact-1\n", status)


class TestAsk(Reflect):
    mode = "ask"

    def test_session_start_tells_the_assistant_and_nothing_starts(self):
        self.learn(4)
        self.assertNotIn("Self-reflection is due", self.start()[1])
        self.learn(5, tag="more")
        status, ctx = self.start()
        self.assertIn("Self-reflection is due: 9 memories and lessons are new or changed since the last run.", ctx)
        self.assertIn("bin/mfl reflect", ctx)
        self.assertNotIn("self-reflection", status)
        self.assertEqual(self.end(), "")
        self.assertEqual(self.runs(), 0)
        self.assertEqual(self.mfl("reflect").returncode, 0)     # on the user's word
        self.assertNotIn("Self-reflection is due", self.start()[1])


class TestTheDefaultCostsNothing(unittest.TestCase):
    def test_mode_off_returns_before_reading_anything(self):
        with mock.patch.object(config, "REFLECT", "off"), \
                mock.patch.object(reflect, "load_state", side_effect=AssertionError("read the state")), \
                mock.patch.object(reflect, "live_hashes", side_effect=AssertionError("read the index")):
            t = time.perf_counter()
            for event in ("SessionStart", "SessionEnd"):
                self.assertIsNone(reflect.check(event))
            self.assertLess((time.perf_counter() - t) * 1000, 5)

    def test_a_check_that_breaks_starts_nothing_and_does_not_raise(self):
        with mock.patch.object(config, "REFLECT", "auto"), \
                mock.patch.object(reflect, "load_state", side_effect=RuntimeError("broken")), \
                mock.patch.object(reflect, "start_detached", side_effect=AssertionError("started")), \
                self.assertLogs("mfl.reflect", "ERROR"):
            self.assertIsNone(reflect.check("SessionEnd"))

    def test_a_start_that_cannot_be_made_is_recorded_and_the_lock_released(self):
        import tempfile
        d = Path(tempfile.mkdtemp())
        with mock.patch.object(config, "DATA_DIR", d), mock.patch.object(config, "LOG_PATH", d / "mfl.log"), \
                mock.patch.object(reflect.subprocess, "Popen", side_effect=OSError("no process")):
            reflect.save_state({"baseline": {}, "last_start": None, "last_result": None})
            with self.assertRaises(OSError):
                reflect.start_detached()
            st = reflect.load_state()
            self.assertEqual(st["last_result"], "could not start")
            self.assertTrue(reflect.started_today(st))          # not retried all day
            self.assertFalse(reflect.lock_path().exists())

    def test_forty_processes_racing_for_the_lock_one_wins(self):
        # A lock that exists before its owner's id is in it gets removed as dead by the next caller.
        import tempfile
        d = Path(tempfile.mkdtemp())
        code = ("import sys, time; sys.path.insert(0, sys.argv[1]); from pathlib import Path\n"
                "from mfl import config, reflect\nconfig.DATA_DIR = Path(sys.argv[2])\n"
                "while time.time() < float(sys.argv[3]): pass\n"
                "print(int(reflect.take_lock()), flush=True)\n"
                "sys.stdin.read()\n")   # stay alive until every process has answered: a winner that has
        #                                  exited leaves a dead lock, which a late starter rightly takes
        for _ in range(3):
            go = str(time.time() + 1.0)
            procs = [subprocess.Popen([sys.executable, "-I", "-c", code, str(ROOT), str(d), go], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, text=True) for _ in range(40)]
            wins = sum(int(p.stdout.readline()) for p in procs)
            for p in procs:
                p.communicate(timeout=30)
            self.assertEqual(wins, 1)
            (d / "reflect.lock").unlink()
            self.assertEqual(list(d.glob("reflect.lock.*")), [])

    def test_an_unknown_mode_is_off(self):
        with mock.patch.object(config, "REFLECT", "always"), \
                mock.patch.object(reflect, "live_hashes", side_effect=AssertionError("read the index")):
            self.assertIsNone(reflect.check("SessionEnd"))

    def test_a_workstream_is_recognised_open_or_closed_and_wherever_the_key_sits(self):
        import tempfile
        d = Path(tempfile.mkdtemp())
        for name, front in (("a", "work: open"), ("b", "work: closed"), ("c", "metadata:\n  type: project\n  work: open"),
                            ("d", "metadata:\n  type: project")):
            (d / f"{name}.md").write_text(f"---\nname: {name}\ndescription: x\n{front}\n---\nwork: open is only text here\n")
        self.assertEqual([work.is_workstream(str(d / f"{n}.md")) for n in "abcd"] + [work.is_workstream(str(d / "none.md"))],
                         [True, True, True, False, False])


if __name__ == "__main__":
    unittest.main()
