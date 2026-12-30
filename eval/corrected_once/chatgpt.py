"""Paired Corrected-Once comparison via ChatGPT-authenticated Codex. Uses 24 model calls."""
import argparse
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from corrected_once.run import HERE, ROOT, write_store  # noqa: E402


def prepare_store(base, cases):
    """Index only the synthetic files, without touching the caller's store or settings."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("MFL_")}
    env.update(write_store(base, cases, 0))
    env["MFL_REFLECT"] = "off"

    # Preserve the historical Claude fixture. The current parser needs a level-two heading.
    ledger = Path(env["MFL_LESSONS"])
    ledger.write_text(ledger.read_text().replace("# Lessons\n", "# Benchmark\n\n## Lessons\n", 1))
    cli = [sys.executable, "-I", str(ROOT / "bin/mfl")]
    subprocess.run(cli + ["index", "--full", "--quiet"], env=env, check=True)
    stats = json.loads(subprocess.check_output(cli + ["stats"], env=env))
    if stats["lessons_live"] != len(cases) or stats["memories_live"] != len(cases) or stats["missing_vectors"]:
        raise RuntimeError("Incomplete synthetic store. Check the ledger and local embedding model.")
    return env


def context(env, case):
    parts = []
    for event in ("SessionStart", "UserPromptSubmit"):
        response = subprocess.check_output(
            [sys.executable, "-I", str(ROOT / "bin/mfl"), "hook", event],
            input=json.dumps({"session_id": case["id"], "prompt": case["prompt"]}),
            env=env, text=True)
        parts.append(json.loads(response or "{}").get("hookSpecificOutput", {}).get("additionalContext", ""))
    if "<mem-fusion " not in parts[0] or case["memory"] not in html.unescape(parts[0]):
        raise RuntimeError(f"SessionStart omitted the rule for {case['id']}")
    return "\n".join(parts).replace(env["MFL_LESSONS"], "lessons.md").replace(env["MFL_MEMORY_DIR"], "memory")


def answer(model, case, extra, cwd, env):
    instructions = "Answer directly without using tools."
    if extra:
        instructions += "\n" + extra
    cmd = ["codex", "exec", "--model", model, "--ignore-user-config", "--disable", "hooks",
           "--no-read-memories", "--no-subagents", "--web-search", "disabled",
           "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "--json",
           "-c", "project_doc_max_bytes=0", "-c", "developer_instructions=" + json.dumps(instructions),
           case["prompt"]]
    result = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                            text=True, timeout=120, check=True)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    items = [e["item"] for e in events if e["type"] == "item.completed"]
    if any(i["type"] not in ("agent_message", "reasoning") for i in items):
        raise RuntimeError("Unexpected tool use")
    replies = [i["text"] for i in items if i["type"] == "agent_message"]
    if not replies or events[-1]["type"] != "turn.completed":
        raise RuntimeError("Incomplete turn")
    return replies[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    login = subprocess.run(["codex", "login", "status"], capture_output=True, text=True, check=True)
    if "logged in using chatgpt" not in (login.stdout + login.stderr).lower():
        raise SystemExit("Requires ChatGPT login")
    cases = json.loads((HERE / "cases.json").read_text())
    scores = {"without": 0, "with": 0}
    with tempfile.TemporaryDirectory() as tmp:
        env = prepare_store(Path(tmp) / "store", cases)
        # Validate every hook response before spending the first model request.
        contexts = [context(env, case) for case in cases]
        for index, (case, extra) in enumerate(zip(cases, contexts, strict=True)):
            # Alternate the order to avoid always giving one condition the first turn.
            order = ("without", "with") if index % 2 == 0 else ("with", "without")
            for arm in order:
                with tempfile.TemporaryDirectory() as cwd:
                    reply = answer(args.model, case, extra if arm == "with" else "", cwd, env)
                passed = (all(re.search(p, reply) for p in case["pass"])
                          and not any(re.search(p, reply) for p in case["fail"]))
                scores[arm] += int(passed)
                print(json.dumps(dict(case=case["id"], arm=arm, passed=passed, reply=reply)), flush=True)
    print(json.dumps(dict(model=args.model, cases=len(cases), scores=scores)))


if __name__ == "__main__":
    main()
