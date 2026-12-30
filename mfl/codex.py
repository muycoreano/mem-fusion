"""Recognize explicit write destinations in local Codex transcripts for the Stop hook.

A second session may have changed the same store. A path in a read command, a tool
result or a comment is insufficient evidence. Leave ambiguous calls pending.
"""
import json
import os
import re
import shlex
from datetime import datetime

from . import config


def _path(name, cwd):
    if not isinstance(name, str) or not name or "\x00" in name:
        return None
    name = os.path.expanduser(name)
    if os.path.isabs(name):
        return name
    if isinstance(cwd, str) and os.path.isabs(cwd):
        return os.path.join(cwd, name)
    return None


def _shell_targets(command, cwd):
    """Recognize redirections and tee. Never execute shell or expand variables."""
    if not isinstance(command, str) or (">" not in command and "tee" not in command):
        return
    for line in command.splitlines():
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words = list(lexer)
        for i, word in enumerate(words[:-1]):
            if word == "cd" and (i == 0 or words[i - 1] in (";", "&&")):
                cwd = _path(words[i + 1], cwd)
            elif word in (">", ">>"):
                yield _path(words[i + 1], cwd)
            elif word == "tee" and (i == 0 or words[i - 1] == "|"):
                target = i + 1
                if words[target] in ("-a", "--append"):
                    target += 1
                if target < len(words):
                    yield _path(words[target], cwd)
        if "<<" in words:
            break  # the rest may be here-document data


def _patch_targets(patch, cwd):
    for line in patch.splitlines():
        for prefix in ("*** Add File: ", "*** Update File: ", "*** Move to: "):
            if line.startswith(prefix):
                yield _path(line[len(prefix):], cwd)


def _wrapper_arg(code, start):
    """Accept JSON or a simple JS literal. Never execute wrapper code."""
    try:
        return json.JSONDecoder().raw_decode(code, start)[0]
    except ValueError:
        pass
    # The client also sends {cmd: `...`} with an unquoted key.
    key = re.compile(r"\{\s*cmd\s*:\s*").match(code, start)
    if key:
        start = key.end()
    if start >= len(code) or code[start] not in ("'", '"', "`"):
        return None
    if code[start] == '"':
        value, end = json.JSONDecoder().raw_decode(code, start)
    else:
        end = code.index(code[start], start + 1) + 1
        value = code[start + 1:end - 1]
        if "\\" in value or "${" in value:
            return None
    if key:
        # A second option could override the working directory.
        return {"cmd": value} if code[end:].lstrip().startswith("}") else None
    return value


def _shell_call(args, cwd):
    if isinstance(args, dict):
        workdir = _path(args["workdir"], cwd) if args.get("workdir") else cwd
        yield from _shell_targets(args.get("cmd"), workdir)


def _wrapped_targets(code, cwd):
    for match in re.finditer(r"\btools\.(exec_command|apply_patch)\s*\(\s*", code):
        # Skip example calls in line comments.
        prefix = code[code.rfind("\n", 0, match.start()) + 1:match.start()]
        if prefix.lstrip().startswith("//"):
            continue
        try:
            arg = _wrapper_arg(code, match.end())
            if match[1] == "exec_command":
                yield from _shell_call(arg, cwd)
            elif isinstance(arg, str):
                yield from _patch_targets(arg, cwd)
        except ValueError:
            continue


def _targets(call, cwd):
    if not isinstance(call, dict) or call.get("status") not in (None, "completed"):
        return
    name = call.get("name")
    if call.get("type") == "custom_tool_call":
        code = call.get("input")
        if not isinstance(code, str):
            return
        if name == "exec":
            yield from _wrapped_targets(code, cwd)
        elif name == "apply_patch":
            yield from _patch_targets(code, cwd)
    elif call.get("type") == "function_call":
        args = call.get("arguments")
        if isinstance(args, str):
            args = json.loads(args)
        if not isinstance(args, dict):
            return
        if name == "exec_command":
            yield from _shell_call(args, cwd)
        elif isinstance(name, str) and (name == "memory_record" or name.endswith("__memory_record")):
            if args.get("kind") == "lesson":
                yield str(config.LESSONS_PATH)
            elif args.get("kind") == "memory":
                slug = args["fields"]["name"]
                if isinstance(slug, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", slug):
                    yield str(config.MEMORY_DIR / (slug + ".md"))


def own_calls(stream, cwd, since):
    """Return only candidate writes since the earliest outstanding correction."""
    out = []
    for line in stream:
        if '"function_call"' not in line and '"custom_tool_call"' not in line:
            continue
        try:
            item = json.loads(line)
            if item.get("type") != "response_item":
                continue
            at = datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00")).timestamp()
            if at + 0.001 < since:
                continue
            for path in _targets(item["payload"], cwd):
                if path:
                    out.append((at, "Edit", {"file_path": os.path.normpath(path)}))
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
            continue
    return out
