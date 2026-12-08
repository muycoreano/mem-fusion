# Lessons ledger

Source of truth for mistakes, corrections and the rules that prevent them. The mem-fusion index is derived from this file and can be rebuilt from it at any time.

**How to read it.** Before work in a domain, read the `rule` of every lesson for that domain whose status is `active` or `promoted`. `python3 -I <skill>/scripts/audit_memory.py --brief` prints that list. The SessionStart hook injects it automatically.

**How to write it.** One lesson is one block under "## Lessons": a `### L-0000 · domain · title` heading plus its fields, with nothing shared between blocks, because each block is indexed as a single chunk. The field template and the process are in the mem-fusion skill (SKILL.md, "The lessons ledger"). Ids are index keys: never renumber or reuse one.

**Privacy.** No secrets, credentials, account identifiers or sensitive values. Describe the mistake and point to the file that holds the value. This file is injected into sessions and embedded.

Next id: L-0001

## Lessons

## Review log

One row per self-review, copied from the audit's Summary line. Recurring should trend to zero; a rising count means rule homes are not being read at the point of use.

| Date | Kind | Memories | Errors | Warnings | Live lessons | Recurring | Retired | Notes |
|---|---|---:|---:|---:|---:|---:|---:|---|
