#!/bin/zsh
# Self-reflection: one unattended Claude Code run that reviews the day's work and the
# whole memory store, improves the rules, and measures yesterday's improvements.
# Started by `mfl reflect`, or by the hooks when enough was learned (references/reflect.md). Configuration, all optional:
#   SR_HOME     working folder: PROMPT.md, log.md, logs/       (~/.local/share/mem-fusion/self-reflection)
#   SR_TARGETS  files under ~/.claude the run may change, besides the ledger and memory ("CLAUDE.md")
#   SR_EDIT     extra paths outside ~/.claude it may edit, as permission globs, space-separated
#   SR_TOOLS    extra tools to allow (e.g. a docs connector to publish to), space-separated
# Unattended runs can't write under ~/.claude, so Claude edits staged copies; this script
# audits them, backs up the originals and installs what changed. A staged set with audit
# errors is not installed.
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
SKILL=${0:A:h:h}; REPO=${SKILL:h:h}; C=$HOME/.claude
SR=${SR_HOME:-$HOME/.local/share/mem-fusion/self-reflection}; mkdir -p $SR/logs; cd $SR
[[ -f PROMPT.md ]] || cp $SKILL/templates/reflect-prompt.md PROMPT.md
[[ -f log.md ]] || cp $SKILL/templates/reflect-log.md log.md
AUDIT=$REPO/skills/mem-fusion/scripts/audit_memory.py
DAY=$(date +%Y-%m-%d); LOG=$SR/logs/$DAY.log; BAK=$SR/logs/backup-$DAY
TARGETS=(${=SR_TARGETS:-CLAUDE.md})
rm -rf $SR/stage; mkdir -p stage/claude stage/memory
for t in $TARGETS; do [[ -f $C/$t ]] && { mkdir -p stage/claude/${t:h}; cp $C/$t stage/claude/$t; }; done
LEDGER=${MFL_LESSONS:-$C/mem-fusion/lessons.md}; cp $LEDGER stage/lessons.md
for d in $C/projects/*/memory(N/); do m=($d/*.md(N)); (( $#m )) && cp -R $d stage/memory/${d:h:t}; done
EDIT=("Edit(/$SR/log.md)" "Edit(/$SR/PROMPT.md)" "Edit(/$SR/stage/**)"); for e in ${=SR_EDIT}; do EDIT+=("Edit(/$e)"); done
export MFL_REFLECT_RUNNING=1   # the run's own session must not start another run from its hooks
PROMPT=$(sed -e "s#{{SR_HOME}}#$SR#g" -e "s#{{REPO}}#$REPO#g" PROMPT.md)
claude -p "$PROMPT" --allowedTools "ToolSearch" "Skill" "Read" "Grep" "Glob" "${EDIT[@]}" \
  "Bash(python3 -I $SKILL/scripts/digest.py:*)" "Bash(python3 -I $AUDIT:*)" "Bash($REPO/bin/mfl pending list:*)" "Bash(date:*)" \
  ${=SR_TOOLS} >> "$LOG" 2>&1
STATUS=$?
install() {   # install <staged> <live>: back up the live file, then copy over it if it changed
  cmp -s $1 $2 && return
  mkdir -p $BAK${2:h}; [[ -e $2 ]] && cp $2 $BAK$2; cp $1 $2; echo "installed: $2" >> "$LOG"
}
OK=1
for d in stage/memory/*(N/); do
  python3 -I $AUDIT --strict --memory-dir $d --lessons stage/lessons.md > $d.audit.txt 2>&1 || { OK=0; echo "NOT installed: audit errors ($SR/$d.audit.txt)" >> "$LOG"; }
done
if (( OK )); then
  install stage/lessons.md $LEDGER
  for t in $TARGETS; do [[ -f stage/claude/$t ]] && install stage/claude/$t $C/$t; done
  for d in stage/memory/*(N/); do for f in $d/*.md(N); do install $f $C/projects/${d:t}/memory/${f:t}; done; done
else STATUS=2; fi
LAST=$(grep -v '^\s*$' "$LOG" | grep -vE '^(installed|NOT installed):' | tail -1)
if [[ $OSTYPE == darwin* ]]; then osascript -e "display notification \"${LAST//\"/}\" with title \"Self-reflection (exit $STATUS)\"" 2>/dev/null
else command -v notify-send >/dev/null && notify-send "Self-reflection (exit $STATUS)" "$LAST"; fi
exit $STATUS
