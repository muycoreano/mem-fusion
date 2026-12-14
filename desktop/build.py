#!/usr/bin/env python3
"""Build the Claude Desktop extension: desktop/dist/mem-fusion.mcpb.

    python3 desktop/build.py [--python PATH] [--out DIR]

A Desktop Extension is a zip with a manifest.json at its root (github.com/modelcontextprotocol/mcpb,
MANIFEST.md). This one holds no code of its own: its manifest tells Claude Desktop to run
`<venv python> -I <this checkout>/bin/mfl mcp`. Those two paths differ on every machine, so they
are filled in here, at build time, and the built file is not committed. The manifest format has no
variable for the home folder in a command (only ${__dirname} and ${user_config.*}), and asking
for the paths at install would make the user type what this script already knows.

The manifest is checked against the published schema for manifest version 0.3, a copy of
schemas/mcpb-manifest-v0.3.schema.json from that repository, and against the two file rules of
its validator (`mcpb validate`, which needs Node): the entry point exists and every ${...} in the
command is one the format defines. Standard library only.
"""
import argparse
import json
import os
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VENV_PY = Path.home() / ".local/share/mem-fusion/venv/bin/python"   # where INSTALL.md puts it
SCHEMA = HERE / "mcpb-manifest-v0.3.schema.json"
FILES = ("server/main.py",)                                          # everything in the bundle but the manifest
VARIABLE = re.compile(r"\$\{([^}]+)\}")
KNOWN_VARIABLE = re.compile(r"__dirname|pathSeparator|/|user_config\..+")
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "number": (int, float)}


def schema_errors(value, schema: dict, root: dict | None = None, at: str = "manifest") -> list[str]:
    """Why `value` does not fit a JSON Schema, for the keywords the manifest schema uses."""
    root = root or schema
    if "$ref" in schema:
        node = root
        for part in schema["$ref"].lstrip("#/").split("/"):
            node = node[part]
        return schema_errors(value, node, root, at)
    if "anyOf" in schema:
        tries = [schema_errors(value, s, root, at) for s in schema["anyOf"]]
        return [] if any(not t for t in tries) else [f"{at}: fits none of the allowed forms"]
    t = schema.get("type")
    if t and (not isinstance(value, TYPES[t]) or (t == "number" and isinstance(value, bool))):
        return [f"{at}: expected {t}"]
    out = []
    if "const" in schema and value != schema["const"]:
        out.append(f"{at}: must be {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{at}: must be one of {', '.join(map(str, schema['enum']))}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            out.append(f"{at}: too short")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            out.append(f"{at}: does not match {schema['pattern']}")
        if schema.get("format") == "uri" and not re.match(r"[a-z][a-z0-9+.-]*://\S+$", value):
            out.append(f"{at}: not a URL")
    if isinstance(value, list) and "items" in schema:
        for i, v in enumerate(value):
            out += schema_errors(v, schema["items"], root, f"{at}[{i}]")
    if isinstance(value, dict):
        props, extra = schema.get("properties", {}), schema.get("additionalProperties", True)
        out += [f"{at}: missing {k}" for k in schema.get("required", []) if k not in value]
        for k, v in value.items():
            if k in props:
                out += schema_errors(v, props[k], root, f"{at}.{k}")
            elif extra is False:
                out.append(f"{at}: unknown field {k}")
            elif isinstance(extra, dict):
                out += schema_errors(v, extra, root, f"{at}.{k}")
    return out


def manifest_errors(manifest: dict, files=FILES) -> list[str]:
    """Schema errors, plus the validator's rules that a schema cannot say."""
    out = schema_errors(manifest, json.loads(SCHEMA.read_text()))
    if out:
        return out
    if not (manifest.get("manifest_version") or manifest.get("dxt_version")):
        out.append("manifest: missing manifest_version")
    if manifest["server"]["entry_point"] not in files:
        out.append(f"manifest: entry point {manifest['server']['entry_point']} is not in the bundle")
    cfg = manifest["server"]["mcp_config"]
    for text in [cfg["command"], *cfg.get("args", []), *cfg.get("env", {}).values()]:
        out += [f"manifest: unknown variable ${{{v}}} in the command" for v in VARIABLE.findall(text)
                if not KNOWN_VARIABLE.fullmatch(v)]
    return out


def manifest_for(python: Path) -> dict:
    """The committed template with this machine's paths and the package version filled in."""
    version = re.search(r'^__version__ = "([^"]+)"', (ROOT / "mfl/__init__.py").read_text(), re.M).group(1)
    filled = {"__PYTHON__": str(python), "__MFL__": str(ROOT / "bin/mfl"), "__VERSION__": version}

    def fill(v):
        if isinstance(v, dict):
            return {k: fill(x) for k, x in v.items()}
        if isinstance(v, list):
            return [fill(x) for x in v]
        return filled.get(v, v) if isinstance(v, str) else v

    return fill(json.loads((HERE / "manifest.json").read_text()))


def build(python: Path = VENV_PY, out: Path = HERE / "dist") -> Path:
    manifest = manifest_for(python)
    errors = manifest_errors(manifest)
    if not (python.is_file() and os.access(python, os.X_OK)):
        errors.append(f"{python} is not a Python interpreter; create the venv first (INSTALL.md, step 2) or pass --python")
    if errors:
        raise SystemExit("not built:\n  " + "\n  ".join(errors))
    out.mkdir(parents=True, exist_ok=True)
    target = out / "mem-fusion.mcpb"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
        for name in FILES:
            z.write(HERE / name, name)
    return target


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Build desktop/dist/mem-fusion.mcpb for this machine.")
    ap.add_argument("--python", type=Path, default=VENV_PY, help=f"interpreter that runs the server (default {VENV_PY})")
    ap.add_argument("--out", type=Path, default=HERE / "dist", help="folder for the built file")
    a = ap.parse_args()
    built = build(a.python.expanduser().absolute(), a.out)
    print(f"built {built}\nOpen it with Claude Desktop to install, then paste desktop/INSTRUCTIONS.md into "
          "Settings > Instructions for Claude (INSTALL.md, \"Claude Desktop\").")
