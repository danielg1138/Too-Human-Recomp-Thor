#!/usr/bin/env bash
# Stage the next task card into tasks/active/ and print its path. Usage: bash scripts/cline/stage_card.sh
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
shopt -s nullglob
active=(tasks/active/T-[0-9][0-9][0-9]-*.md)
if [ "${#active[@]}" -gt 1 ]; then echo "stopped: multiple cards in tasks/active/"; exit 1; fi
if [ "${#active[@]}" -eq 1 ]; then echo "CARD: ${active[0]}"; exit 0; fi
for src in /tmp/toohuman-T-[0-9][0-9][0-9]-*.md; do
  case "$src" in *-review.md) continue;; esac
  name=$(basename "$src"); name="${name#toohuman-}"
  if [ -e "tasks/done/$name" ]; then continue; fi
  cp "$src" "tasks/active/$name"
  echo "CARD: tasks/active/$name"
  exit 0
done
echo "stopped: no staged card"
exit 1
