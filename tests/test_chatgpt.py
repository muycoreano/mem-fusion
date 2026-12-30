"""Check the paired benchmark without running Codex or contacting a model."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
from corrected_once import chatgpt  # noqa: E402


class TestChatGPTBenchmark(unittest.TestCase):
    def test_fixture_is_isolated_and_indexed_once(self):
        cases = json.loads((chatgpt.HERE / "cases.json").read_text())
        stats = {"lessons_live": len(cases), "memories_live": len(cases), "missing_vectors": 0}
        with (tempfile.TemporaryDirectory() as tmp,
              mock.patch.dict(os.environ, MFL_DB="outside.db", MFL_REFLECT="auto"),
              mock.patch.object(chatgpt.subprocess, "run") as run,
              mock.patch.object(chatgpt.subprocess, "check_output", return_value=json.dumps(stats))):
            env = chatgpt.prepare_store(Path(tmp), cases)
            run.assert_called_once()
            self.assertNotIn("MFL_DB", run.call_args.kwargs["env"])
            self.assertEqual(os.environ["MFL_DB"], "outside.db")
            self.assertEqual(env["MFL_REFLECT"], "off")
            self.assertIn("\n## Lessons\n", Path(env["MFL_LESSONS"]).read_text())

    def test_missing_rule_stops_the_run(self):
        reply = json.dumps({"hookSpecificOutput": {"additionalContext": "<mem-fusion index='0'/>"}})
        with mock.patch.object(chatgpt.subprocess, "check_output", return_value=reply):
            with self.assertRaisesRegex(RuntimeError, "omitted the rule"):
                chatgpt.context({}, {"id": "example", "prompt": "example", "memory": "a convention"})

    def test_tool_use_invalidates_the_comparison(self):
        events = [{"type": "item.completed", "item": {"type": "command_execution"}},
                  {"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}},
                  {"type": "turn.completed"}]
        with mock.patch.object(chatgpt.subprocess, "run") as run:
            run.return_value.stdout = "\n".join(map(json.dumps, events))
            with self.assertRaisesRegex(RuntimeError, "tool use"):
                chatgpt.answer("example", {"prompt": "example"}, "", ".", {})
