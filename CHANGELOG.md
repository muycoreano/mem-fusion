# Changelog

All notable changes to mem-fusion will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.0.1] — 2026-12-07

### Added
- The mem-fusion skill ships in the repo (`skill/`): correction protocol, lessons ledger format, claim-sourcing rules, memory hygiene, and the read-only audit that doubles as the ledger parser. It is generic, with no user-, machine- or domain-specific content. It is installed as a symlink at `~/.claude/skills/mem-fusion`.
- `skill/lessons.template.md`: an empty ledger to start from.
- `INSTALL.md` §3 covers the skill and ledger setup.

### Changed
- The ledger's default location is now `~/.claude/mem-fusion/lessons.md`, outside the repo. `MFL_AUDIT` defaults to the bundled parser, so mem-fusion no longer depends on a separately installed skill.
- Hook text names the mem-fusion skill and shows paths with `~`.

### Removed
- `MFL_SKILL_DIR`.

---

## [1.0.0] — 2026-12-07

Rewrite on sqlite-vec. **Breaking, with no migration path.** v0.x memories in Qdrant are not imported; the sources are now markdown files (Claude Code memory files and a lessons ledger).

### Added
- One SQLite index: sqlite-vec (768-d cosine) + FTS5, fused by reciprocal rank. It's derived from source files, updated incrementally by content hash, and rebuildable.
- nomic-embed-text with `search_query:` / `search_document:` prefixes. The model is kept warm (`keep_alive` 24h).
- Freshness: retired and superseded items are never returned; `project`/`reference` memories decay by half-life; every injected item carries `as_of`.
- Correction capture: detection on the user's typed text only, a this-turn nudge, a pending queue for corrections not recorded, and `mfl backfill` over past transcripts.
- A visible `mem-fusion ▸` status line from every hook (`systemMessage`).
- `mfl` CLI (index, search, stats, pending, backfill), labeled retrieval eval, 18 hermetic tests, `scripts/privacy_scan.sh` pre-commit gate.

### Removed
- Qdrant, Constellation P2P, connectors (Slack), the MCP server and `/remember` skill, launchd services, `install.sh` and fix scripts, the PostToolUse file-capture hook.

### Fixed (relative to v0.5 behavior)
- The Stop hook never captured anything: it read `~/.claude/sessions/*.jsonl` (no such files) and a top-level `role` key (absent in Claude Code transcripts).
- The UserPromptSubmit hook spliced the prompt into Python source. Prompts are now parsed from stdin JSON.

---

v0.x history (Qdrant, Constellation, connectors) is in the git tag `v0.5-final`.
