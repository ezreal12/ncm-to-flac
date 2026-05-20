#!/bin/bash
# v2 Appendix N: Standard project init script.
set -e
# 1. Verify .claude/ structure
for D in agents state state/specs state/contracts state/observations state/eval-logs state/eval-results state/sessions skills commands hooks rules/always-loaded rules/conditional; do
  [ -d ".claude/$D" ] || { echo "MISSING .claude/$D - run setup-claude-env.sh first"; exit 1; }
done

# 2. Verify essential files
for F in CLAUDE.md .claude/settings.json .claude/state/progress.json; do
  [ -f "$F" ] || { echo "MISSING $F"; exit 1; }
done

# 3. Initialize progress.json if empty
if [ "$(jq -r '.current_sprint' .claude/state/progress.json)" = "null" ]; then
  jq '.current_sprint = "bootstrap"' .claude/state/progress.json > /tmp/prog.tmp
  mv /tmp/prog.tmp .claude/state/progress.json
fi

# 4. Start dev server (project-specific - edit this)
# e.g., npm run dev &

# 5. Initial git commit (NOT done by init.sh - block-init-direct-commit.sh enforces)
echo "init.sh complete. Run /plan to start first sprint."
