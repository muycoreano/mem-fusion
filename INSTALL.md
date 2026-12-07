# Installing mem-fusion 1.0

About 5 minutes. Everything runs locally; nothing leaves the machine.

## 1. Requirements

| Need | Check |
|---|---|
| macOS or Linux | |
| Python 3.12+ whose `sqlite3` can load extensions (Homebrew or pyenv builds can; Apple's system Python can't) | `python3 -c "import sqlite3; sqlite3.connect(':memory:').enable_load_extension(True); print('ok')"` |
| [Ollama](https://ollama.com), running | `curl -s http://127.0.0.1:11434/api/version` |
| Claude Code | `claude --version` |

## 2. Code, venv and embedding model

```bash
git clone https://github.com/muycoreano/mem-fusion ~/code/mem-fusion
python3 -m venv ~/.local/share/mem-fusion/venv
~/.local/share/mem-fusion/venv/bin/pip install sqlite-vec
ollama pull nomic-embed-text
```

The index is fixed at 768 dimensions (`VECTOR_DIM` in `mfl/config.py`), which matches `nomic-embed-text`. If you switch to a model with a different size, change `VECTOR_DIM` and run `bin/mfl index --full`.

`bin/mfl` re-runs itself under the venv, so you can call it with any `python3`.

## 3. Sources

mem-fusion indexes two kinds of files. It never writes to them.

- **Memory files** (required): Claude Code's auto-memory directory, by default `~/.claude/projects/<home-slug>/memory/*.md`, where `<home-slug>` is your home path with `/` replaced by `-`. Each file has frontmatter with `name`, `description` and `metadata.type`. The optional fields `as_of`, `status: retired` and `superseded_by` control freshness.
- **Lessons ledger** (optional): a markdown ledger of past mistakes, read through a parser that you supply. Running `python3 <parser> --dump-lessons` must print a JSON array with one object per lesson:

  ```json
  [{"id": "L-0001", "domain": "deploy", "title": "…", "status": "active", "as_of": "2026-01-15",
    "date": "2026-01-15", "superseded_by": null, "triggers": ["…"], "rule": "…"}]
  ```

  `status` is `active`, `promoted` or `retired`. Live lessons (`active` and `promoted`) are injected at session start. Point `MFL_LESSONS` at the ledger and `MFL_AUDIT` at the parser. Without them, only memory files are indexed.

## 4. Build the index

```bash
~/code/mem-fusion/bin/mfl index
~/code/mem-fusion/bin/mfl stats      # items > 0, missing_vectors 0
~/code/mem-fusion/bin/mfl search "something you saved a memory about" --all
```

## 5. Hooks

Merge these into `~/.claude/settings.json`, keeping any hooks you already have:

```json
{"hooks": {
  "SessionStart":     [{"hooks": [{"type": "command", "timeout": 15, "command": "~/.local/share/mem-fusion/venv/bin/python -I ~/code/mem-fusion/bin/mfl hook SessionStart"}]}],
  "UserPromptSubmit": [{"hooks": [{"type": "command", "timeout": 5,  "command": "~/.local/share/mem-fusion/venv/bin/python -I ~/code/mem-fusion/bin/mfl hook UserPromptSubmit"}]}],
  "Stop":             [{"hooks": [{"type": "command", "timeout": 10, "command": "~/.local/share/mem-fusion/venv/bin/python -I ~/code/mem-fusion/bin/mfl hook Stop"}]}]
}}
```

Check the JSON, then try one hook by hand:

```bash
jq -e '.hooks | keys' ~/.claude/settings.json
echo '{"session_id":"install-check"}' | ~/.local/share/mem-fusion/venv/bin/python -I ~/code/mem-fusion/bin/mfl hook SessionStart
```

The second command prints JSON whose `systemMessage` reads `mem-fusion ▸ active · N items indexed · …`.

## 6. Confirm it is running

Start a new Claude Code session, or open `/hooks` in the current one to reload. You should see:

- **At session start:** `mem-fusion ▸ active · N items indexed · R rules loaded · 0 pending correction(s) · vectors ok`
- **On every prompt:** `recalled …`, `searched N items · no new match`, or `correction detected → record this turn`
- **At the end of every turn:** `stored N update(s)` or `nothing new to store`

`ERROR in <hook>` points to `~/.local/share/mem-fusion/logs/mfl.log`. A hook never blocks Claude Code: when one fails, you see the error and the session carries on.

## 7. Configuration

Every path and threshold is in `mfl/config.py`, and each can be overridden with an environment variable. To set one for the hooks, use the `env` block in `~/.claude/settings.json`.

| Variable | Default |
|---|---|
| `MFL_DATA_DIR` | `~/.local/share/mem-fusion` (index, pending queue, sessions, logs) |
| `MFL_DB`, `MFL_PENDING`, `MFL_SESSIONS_DIR`, `MFL_LOG` | under `MFL_DATA_DIR` |
| `MFL_MEMORY_DIR` | `~/.claude/projects/<home-slug>/memory` |
| `MFL_LESSONS`, `MFL_AUDIT` | the lessons ledger and its parser |
| `MFL_OLLAMA_URL` | `http://127.0.0.1:11434` |
| `MFL_EMBED_MODEL` | `nomic-embed-text` |
| `MFL_EMBED_TIMEOUT` | `0.6` s in hooks; on timeout, keyword search is used instead |
| `MFL_VEC_MIN_SIM` / `MFL_VEC_FLOOR_SIM` | `0.62` / `0.52` (relevance gate) |

## 8. Contributors: privacy gate

This repo is public. Before committing, install the pre-commit gate and give it a list of private terms (one extended regex per line). The list lives inside `.git`, so it is never committed:

```bash
cd ~/code/mem-fusion
ln -s ../../scripts/privacy_scan.sh .git/hooks/pre-commit
$EDITOR .git/info/privacy-terms
```

Any staged line that matches a term blocks the commit. The gate also blocks when no term list exists. Tests: `~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests` (hermetic, no Ollama needed).

## Troubleshooting

| Symptom | Fix |
|---|---|
| `vectors ok` is missing, or `missing_vectors` > 0 | Ollama isn't running or the model isn't pulled. Run `ollama pull nomic-embed-text`, then `bin/mfl index`. Recall falls back to keyword search in the meantime |
| `enable_load_extension` AttributeError | Your Python was built without extension loading. Rebuild the venv with Homebrew's or pyenv's `python3` |
| No status lines at all | The hooks aren't loaded. Check `jq` on `settings.json`, then open `/hooks` or restart Claude Code |
| `0 rules loaded` | No lessons parser configured (`MFL_LESSONS` and `MFL_AUDIT`). Expected if you only use memory files |
| First prompt of the day is slow (~0.7 s) | Ollama is loading the model. Later embeddings take about 90 ms; the model stays loaded for 24 h |

## Uninstall

Remove the three `mfl hook` entries from `~/.claude/settings.json`, then `rm -rf ~/.local/share/mem-fusion ~/code/mem-fusion`. Optionally run `ollama rm nomic-embed-text`. Your memory files and ledger are never modified.
