"""The bundle's declared entry point. Claude Desktop starts the server with the command in
manifest.json; a host that runs the entry point instead gets the same process through this file."""
import json
import os
from pathlib import Path

cfg = json.loads((Path(__file__).resolve().parent.parent / "manifest.json").read_text())["server"]["mcp_config"]
os.execv(cfg["command"], [cfg["command"], *cfg["args"]])
