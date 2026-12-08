# Upgrading from mem-fusion v0.x to 1.0

1.0 is a rewrite with no backward compatibility, so an upgrade is three jobs: get your memories out of
Qdrant and into Markdown files, remove v0.x, then install 1.0 with [INSTALL.md](INSTALL.md) and repoint
whatever still calls the old tools.

| | v0.x | 1.0 |
|---|---|---|
| Record | Qdrant collection (the only copy) | Markdown files; the index is derived |
| Search | `search_memory` MCP tool | automatic recall in hooks, `bin/mfl search` |
| Store | `store_memory` MCP tool, `/remember` | write a memory file |
| Services | Qdrant, Ollama, optional Constellation | Ollama only |
| Sharing | groups, connectors, Constellation | none (file sync; replicas planned for 1.1) |
| Hooks | SessionStart, UserPromptSubmit, Stop, PostToolUse | SessionStart, UserPromptSubmit, Stop |

Paths below are the defaults: v0.x data in `~/.local/share/mem-fusion`, collection `cowork_memories`,
Qdrant on `127.0.0.1:6333`. Adjust them if your install differs. **1.0 uses the same data directory**, so
never `rm -rf` it as a shortcut; follow the order below.

## Before you start

- Do steps 1 and 2 while Qdrant is still running. Once it is removed, the JSON dump is your only copy.
- Close other Claude Code sessions and the Claude desktop app, or expect hook and MCP errors in them
  until they restart.
- Check the 1.0 requirements in [INSTALL.md §1](INSTALL.md#1-requirements) now. If your Python can't load
  SQLite extensions, fix that before removing anything.

## Part 1: Pre-install

### 1. Back up Qdrant and your configuration

Keep the archive outside the data directory.

```bash
A=~/.local/share/mem-fusion-v0-archive; D=~/.local/share/mem-fusion
mkdir -p $A && chmod 700 $A
curl -s -X POST 127.0.0.1:6333/collections/cowork_memories/points/scroll \
  -H 'content-type: application/json' \
  -d '{"limit": 1000000, "with_payload": true, "with_vector": true}' > $A/qdrant-dump.json
chmod 600 $A/qdrant-dump.json
python3 -c "import json,sys; print(len(json.load(open(sys.argv[1]))['result']['points']), 'points')" $A/qdrant-dump.json
curl -s 127.0.0.1:6333/collections/cowork_memories | python3 -c "import json,sys; print(json.load(sys.stdin)['result']['points_count'], 'in Qdrant')"

cp -p ~/.claude/settings.json ~/.claude.json ~/CLAUDE.md $A/ 2>/dev/null
cp -p $D/connector*.json $D/qdrant-config.yaml $A/ 2>/dev/null
cp -Rp $D/constellation $D/connectors $A/ 2>/dev/null
cp -p ~/Library/LaunchAgents/*memfusion*.plist $A/ 2>/dev/null     # macOS
```

The two counts must match. The dump holds every payload and vector, so it can be loaded back into a
Qdrant collection if you ever need v0.x again.

### 2. Export the memories to Markdown files

Qdrant held the only copy of most memories. 1.0 indexes files, so each memory becomes one file in
Claude Code's auto-memory directory. Save this as `$A/export_v0.py`:

```python
"""Qdrant dump (mem-fusion v0.x) -> Claude memory files. Dry run unless --write."""
import collections, glob, json, os, re, sys, unicodedata
DUMP, WRITE = sys.argv[1], "--write" in sys.argv
HOME = os.path.expanduser("~")
MEM_DIR = os.environ.get("MFL_MEMORY_DIR", f"{HOME}/.claude/projects/{HOME.replace('/', '-')}/memory")
TYPE_MAP = {"context": "project", "project": "project", "session": "project", "preference": "feedback",
            "feedback": "feedback"}          # decision, fact, error, code and the rest -> reference
OPENING_CHARS, DESC_MAX, SLUG_MAX, ID_CHARS = 80, 150, 40, 8

def squash(t): return re.sub(r"\s+", " ", unicodedata.normalize("NFC", t)).strip().lower()
def quote(s): return '"' + str(s).replace("\\", "/").replace('"', "'").replace("\n", " ") + '"'

points = json.load(open(DUMP))["result"]["points"]
stats = collections.Counter(points=len(points))
groups = collections.defaultdict(list)
for p in points:
    pl = p["payload"]
    if pl.get("chunk_index") not in (None, 0): stats["extra_chunks"] += 1     # chunk 0 holds the full text
    elif not (pl.get("content") or "").strip(): stats["empty"] += 1
    else: groups[squash(pl["content"])].append(p)

existing = "\n".join(squash(open(f, errors="replace").read()) for f in glob.glob(f"{MEM_DIR}/*.md")
                     if not os.path.basename(f).startswith("qd_"))
# A memory with no timestamp gets the oldest date in the export, so freshness ranks it as old, not new.
OLDEST = min((p["payload"].get("timestamp") or "9999")[:10] for p in points)
os.makedirs(MEM_DIR, exist_ok=True)
for text, dupes in groups.items():
    dupes.sort(key=lambda p: (p["payload"].get("importance") or 0, p["payload"].get("timestamp") or ""), reverse=True)
    stats["duplicates_removed"] += len(dupes) - 1
    if text[:OPENING_CHARS] in existing: stats["already_in_a_file"] += 1; continue
    p, pl = dupes[0], dupes[0]["payload"]
    old_type = pl.get("type") or "context"
    first = next((l for l in (re.sub(r"[*#`_>\\]+", "", x).strip(" -:\t") for x in pl["content"].splitlines())
                  if len(l) >= 12), text)
    desc = re.sub(r"\s+", " ", first)[:DESC_MAX]
    slug = re.sub(r"[^a-z0-9]+", "-", desc.lower()).strip("-")[:SLUG_MAX].strip("-") or "memory"
    stem = f"qd_{old_type}_{slug}-{str(p['id'])[:ID_CHARS]}"
    tags = sorted({t for d in dupes for t in (d["payload"].get("tags") or [])})
    project = pl.get("project") or ""
    as_of = (pl.get("timestamp") or "")[:10]
    if not as_of: stats["no_timestamp"] += 1; as_of = OLDEST
    front = ["---", f"name: {stem}",
             f"description: {quote((f'[{project}] ' if project else '') + desc)}", "metadata:",
             f"  type: {TYPE_MAP.get(old_type, 'reference')}", f"  as_of: {as_of}",
             "  source: mem-fusion v0 Qdrant export", f"  v0_id: {p['id']}", f"  v0_type: {old_type}",
             f"  project: {quote(project)}", f"  importance: {pl.get('importance')}",
             f"  tags: {quote(', '.join(tags))}", "---"]
    stats["to_export"] += 1
    if WRITE:
        with open(f"{MEM_DIR}/{stem}.md", "w") as f: f.write("\n".join(front) + "\n\n" + pl["content"].strip() + "\n")
print(json.dumps(stats, indent=1), "\nmode:", "WRITTEN" if WRITE else "dry run", "->", MEM_DIR)
```

```bash
python3 $A/export_v0.py $A/qdrant-dump.json            # dry run: read the counts
python3 $A/export_v0.py $A/qdrant-dump.json --write
```

What it does, and what to check in the dry run:

- **Chunks.** Long memories were stored as several points; only chunk 0 carries the full text, so the
  rest are skipped.
- **Duplicates.** Memories with identical text (ignoring case and whitespace) collapse to one. The copy
  with the highest importance, then the newest, is kept, and tags are merged.
- **Already on file.** A memory whose opening text is already in an existing memory file is skipped.
- **Types.** v0.x types map to `project`, `feedback` or `reference`. The old type, id, project,
  importance and tags are kept in the frontmatter, and `as_of` is the original timestamp, so 1.0's
  freshness ranking treats old memories as old. A memory with no timestamp gets the oldest date in the
  export (counted as `no_timestamp` in the dry run), so it ranks as old rather than as new.
- **Names.** `name` equals the file name, which is what `[[links]]` and the audit expect.
- **Test data.** If you ran the v0.x test suite or dev peers against this collection, add a filter for
  those `origin_node` or connector values before writing.
- **Re-runs are safe.** File names end in the old id, so a second run overwrites instead of duplicating.

Exported files are named `qd_*.md`. Don't list them in `MEMORY.md`: that file is loaded into every
session and should stay a short curated list. Recall finds the rest.

### 3. Prove the files are enough

Before removing anything, pick one or two facts that only Qdrant knew:

```bash
grep -rli "<a distinctive term>" ~/.claude/projects/*/memory/   # before step 2: no file; after: the qd_ file
```

If a fact you can find with `search_memory` is not in any file after the export, stop and find out why.

### 4. Inventory what depends on v0.x

Removing the MCP server breaks every instruction that names its tools. Find them now and fix them in
Part 3:

```bash
P='mcp__mem-fusion|search_memory|store_memory|upsert_memory|search_recent|memory_stats|find_or_create|add_connector_ids|build_connector_envelope|set_connector_cursor|group_push|group_pull|/remember'
grep -rlE "$P" ~/.claude/skills ~/.claude/commands ~/.claude/agents ~/CLAUDE.md ~/.claude/CLAUDE.md 2>/dev/null
grep -rlE "$P|mem-fusion" ~/.local/bin ~/Library/LaunchAgents 2>/dev/null; crontab -l 2>/dev/null | grep -iE "$P|mem-fusion"
grep -l '"mem-fusion"' ~/.claude.json ~/.mcp.json ~/Library/Application\ Support/Claude/claude_desktop_config.json 2>/dev/null
```

Pay most attention to scheduled or headless jobs: nobody is watching when their memory step fails.

### 5. Turn v0.x off and remove it

```bash
# Services (macOS launchd; on Linux stop the equivalent systemd units). Keep Ollama: 1.0 needs it.
for s in qdrant constellation; do
  launchctl unload -w ~/Library/LaunchAgents/com.branchapp.memfusion.$s.plist 2>/dev/null
  rm -f ~/Library/LaunchAgents/com.branchapp.memfusion.$s.plist
done

# MCP server: Claude Code, then the desktop app (remove the "mem-fusion" entry under mcpServers by hand)
claude mcp remove mem-fusion -s user
$EDITOR ~/Library/Application\ Support/Claude/claude_desktop_config.json
pkill -f "$D/mem_fusion.py"

# Hooks: remove every entry whose command points into the v0.x scripts, and nothing else
python3 - <<'EOF'
import json, os
p = os.path.expanduser("~/.claude/settings.json"); d = json.load(open(p))
OLD = "/.local/share/mem-fusion/scripts/"
for event, groups in d.get("hooks", {}).items():
    for g in groups:
        g["hooks"] = [h for h in g["hooks"] if OLD not in h.get("command", "")]
    d["hooks"][event] = [g for g in groups if g["hooks"]]
json.dump(d, open(p, "w"), indent=2)
EOF

# Files. Everything v0.x put in the data directory, but not the directory itself.
cd $D && rm -rf bin qdrant-data qdrant-config.yaml queue scripts connectors constellation constellation.py \
  core.py mem_fusion.py requirements.txt connector.json connector_cursors.json claude_md_snippet.md \
  __pycache__ venv
```

Check: `curl -s -m 2 127.0.0.1:6333` fails, `claude mcp list` shows no `mem-fusion`, and
`grep -c "mem-fusion/scripts" ~/.claude/settings.json` prints 0.

Also remove the v0.x skills (`remember`, `mem-fusion-slack-connector`, and any local override skill
written for connectors) from `~/.claude/skills`, or move them to the archive. They tell Claude to call
tools that no longer exist.

## Part 2: Install 1.0

Follow [INSTALL.md](INSTALL.md) from §2 to §7 as written, with these notes for an upgrade:

- **§2, code.** If you already have a clone, don't clone again: `git fetch origin && git merge --ff-only
  origin/main`. v0.x source leaves the working tree and stays in history under the tag `v0.5-final`.
  Delete leftover untracked files such as `.qdrant-initialized`. If your clone is not at
  `~/code/mem-fusion`, use your path in the hook commands in §6.
- **§2, venv.** Step 5 above removed the old venv; create a fresh one so no v0.x packages remain.
- **§5, index.** The first `bin/mfl index` embeds every exported file, about 16 ms each. Then check
  `bin/mfl stats`: `items` should equal the number of `.md` files in the memory directory minus
  `MEMORY.md`, and `missing_vectors` should be 0.
- **§6, hooks.** Add the three `mfl hook` entries next to any non-mem-fusion hooks you kept.

Then repeat the check from step 3 through the index:

```bash
bin/mfl search "<the fact only Qdrant knew>"
```

## Part 3: Post-install

### 6. Rewrite the instructions Claude reads every session

`~/CLAUDE.md` (or wherever the v0.x installer merged its "Vector Memory System" and "Group Memory"
sections) still tells every session to call `memory_stats()` and `search_memory()`. Replace those
sections with a short description of 1.0: files are the record, hooks recall automatically,
`bin/mfl search` on demand, write a memory file to store, load the `mem-fusion` skill for corrections.
Update any note at the top of `MEMORY.md` that describes the old vector store.

### 7. Update skills and scheduled jobs

For each file found in step 4, replace the v0.x calls:

| v0.x | 1.0 |
|---|---|
| `memory_stats()` | `bin/mfl stats` |
| `search_memory(query=...)` | `bin/mfl search "<query>"`, then read the file it names |
| `search_recent(hours=...)`, tag or `since` filters | list or grep the memory directory by file name; search ranks by meaning and freshness and has no date filter |
| `store_memory(...)` | write a memory file (`name`, `description`, `metadata.type`, `metadata.as_of`) |
| `upsert_memory(...)` | overwrite the same file |
| `delete_memory(...)` | delete the file, or set `status: retired` / `superseded_by:` to keep it out of recall |
| `find_or_create`, `get_related` | search first, then write; link files with `[[name]]` |
| `add_groups`, `group_push`, `group_pull`, connectors, `/remember push` and `pull` | removed; share the memory directory with a file-sync tool |

Things that are easy to miss:

- **Idempotency guards.** A job that asked "is there a memory tagged with today's date?" should now
  check for a file with a predictable name, such as `run_<job>_<date>.md`. A file check is exact; a
  semantic search is not.
- **Tool allowlists.** Remove `mcp__mem-fusion` from `--allowedTools` strings and from `ToolSearch`
  selections in skills, and delete lines that say the tools are "always available, load them".
- **"Last run" lookups.** Runs made before the upgrade are in the `qd_*.md` files, not under the new
  file names. Either look them up by the `tags` line in their frontmatter or accept one cold run.
- **Exact-token lookups.** If a job relies on finding a marker string, use `grep` on the memory
  directory. Hybrid search is for meaning, not for exact markers.
- **Anything that changes the branch of the install clone.** The hooks run from the clone, so it must
  stay on `main`. Use a separate `git worktree` for work on old branches.
- **Posts that carried the v0.x envelope** (the Slack connector) become plain text; there is no
  envelope or cursor.

### 8. Retire what the export made stale

Memories that describe the v0.x setup itself are now wrong. Add `superseded_by: <new-memory-name>` to
their frontmatter (or delete them) so they are not recalled, and write one memory that records where
1.0 lives on this machine.

### 9. Verify

```bash
bin/mfl stats                                                   # items as expected, missing_vectors 0
grep -rlE "search_memory|store_memory|mcp__mem-fusion" ~/.claude/skills ~/CLAUDE.md   # nothing you still use
launchctl list | grep -i memfusion                              # only Ollama, if you start it this way
```

Start a new Claude Code session and confirm the three status lines in
[INSTALL.md §7](INSTALL.md#7-confirm-it-is-running). Then run each scheduled job once by hand, or watch
its first scheduled run, and confirm it saved its memory file.

## Rolling back

Until you delete the archive you can return to v0.x: check out the tag `v0.5-final`, run its installer,
restore the archived `settings.json` hooks and MCP entry, and load `qdrant-dump.json` back into the
collection with Qdrant's `PUT /collections/cowork_memories/points`. The exported `qd_*.md` files can
stay; v0.x ignores them.

## Not migrated

- **Vectors.** 1.0 re-embeds every file with task prefixes that v0.x did not use, so old vectors are
  not reused.
- **Groups, connector cursors and Constellation peers.** There is nothing in 1.0 to map them to.
- **Importance.** It is kept in frontmatter for reference but does not affect ranking; freshness does.
- **Memories that only made sense as chat context**, such as session summaries. They are exported as
  `project` memories and fade with age. Delete the ones you don't want recalled.
