"""The Claude Desktop extension: the built package's manifest fits the published format, and the
command it holds starts a server that completes the handshake (protocol revision 2025-11-25).

Not covered here: installing the package into Claude Desktop.

Run: ~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests
"""
import copy
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "desktop"))
sys.path.insert(0, str(ROOT / "eval/quality"))

import build  # noqa: E402
from mfl import mcp  # noqa: E402
from test_e2e import E2E  # noqa: E402


class TestPackage(E2E):
    def setUp(self):
        super().setUp()
        out = Path(tempfile.mkdtemp(dir=self.s.root))
        self.package = build.build(Path(sys.executable), out)   # this interpreter can load the index
        with zipfile.ZipFile(self.package) as z:
            self.names = z.namelist()
            self.manifest = json.loads(z.read("manifest.json"))

    def test_the_built_manifest_fits_the_published_format(self):
        self.assertEqual(build.manifest_errors(self.manifest, self.names), [])
        self.assertEqual(self.manifest["manifest_version"], "0.3")
        self.assertEqual(sorted(self.names), ["manifest.json", "server/main.py"])
        self.assertNotIn("__", json.dumps(self.manifest["server"]) + self.manifest["version"])   # nothing left to fill in
        self.assertEqual(self.manifest["version"], mcp.SERVER_INFO["version"])

    def test_the_manifest_lists_the_tools_the_server_serves(self):
        self.assertEqual([t["name"] for t in self.manifest["tools"]], [t["name"] for t in mcp.TOOLS])

    def test_the_command_in_the_manifest_starts_a_server_that_completes_the_handshake(self):
        cfg = self.manifest["server"]["mcp_config"]
        self.assertEqual(cfg["args"], ["-I", str(ROOT / "bin/mfl"), "mcp"])
        for cmd in ([cfg["command"], *cfg["args"]],                                # what Claude Desktop runs
                    [sys.executable, "-I", str(self.unpacked() / "server/main.py")]):   # the declared entry point
            c = self.s.mcp(self.fake.url, cmd=cmd, handshake=False)
            self.addCleanup(c.close)
            res = c.request("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                           "clientInfo": {"name": "claude-desktop-stand-in", "version": "0"}})["result"]
            self.assertEqual((res["protocolVersion"], res["serverInfo"]["name"]), ("2025-11-25", "mem-fusion"))
            c.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            self.assertEqual(len(c.request("tools/list")["result"]["tools"]), 4)
            text, failed = c.call("memory_rules")
            self.assertFalse(failed, text)

    def unpacked(self) -> Path:
        d = Path(tempfile.mkdtemp(dir=self.s.root))
        with zipfile.ZipFile(self.package) as z:
            z.extractall(d)
        return d

    def test_a_manifest_outside_the_format_is_caught(self):
        def broken(change):
            m = copy.deepcopy(self.manifest)
            change(m)
            return build.manifest_errors(m, self.names)
        self.assertIn("manifest: missing server", broken(lambda m: m.pop("server")))
        self.assertIn("manifest: unknown field tool", broken(lambda m: m.update(tool=[])))
        self.assertTrue(broken(lambda m: m["server"].update(type="ruby")))
        self.assertTrue(broken(lambda m: m.update(manifest_version="9.9")))
        self.assertTrue(broken(lambda m: m["author"].update(url="not a url")))
        self.assertTrue(broken(lambda m: m["tools"].append({"description": "nameless"})))
        self.assertTrue(broken(lambda m: m["server"]["mcp_config"].update(args="mcp")))
        self.assertIn("manifest: entry point server/other.py is not in the bundle",
                      broken(lambda m: m["server"].update(entry_point="server/other.py")))
        self.assertIn("manifest: unknown variable ${HOME} in the command",
                      broken(lambda m: m["server"]["mcp_config"].update(command="${HOME}/venv/bin/python")))
        self.assertEqual(broken(lambda m: m["server"]["mcp_config"].update(args=["${__dirname}/server/main.py"])), [])

    def test_a_missing_interpreter_stops_the_build(self):
        with self.assertRaises(SystemExit) as e:
            build.build(self.s.root / "no-such-python", self.s.root / "out")
        self.assertIn("is not a Python interpreter", str(e.exception))
        self.assertFalse((self.s.root / "out").exists())


class TestTheBuiltManifestNamesItsSurface(unittest.TestCase):
    def test_the_server_is_started_with_the_desktop_role(self):
        manifest = build.manifest_for(Path(sys.executable))
        self.assertEqual(manifest["server"]["mcp_config"]["env"], {"MFL_ROLE": "desktop"})
        self.assertEqual(build.manifest_errors(manifest), [])


class TestNothingMachineSpecificIsCommitted(unittest.TestCase):
    def test_the_template_and_instructions_hold_no_paths(self):
        template = json.loads((ROOT / "desktop/manifest.json").read_text())
        self.assertEqual(template["server"]["mcp_config"], {"command": "__PYTHON__", "args": ["-I", "__MFL__", "mcp"],
                                                            "env": {"MFL_ROLE": "desktop"}})
        for name in ("manifest.json", "INSTRUCTIONS.md", "server/main.py"):
            text = (ROOT / "desktop" / name).read_text()
            self.assertNotIn(str(Path.home()), text)
            self.assertNotRegex(text, r"/Users/|/home/")

    def test_the_instructions_are_three_sentences_that_name_the_tools(self):
        text = (ROOT / "desktop/INSTRUCTIONS.md").read_text().strip()
        self.assertEqual(text.count(". ") + text.endswith("."), 3)
        for tool in ("memory_rules", "memory_recall", "memory_record"):
            self.assertIn(f"`{tool}`", text)


if __name__ == "__main__":
    unittest.main()
