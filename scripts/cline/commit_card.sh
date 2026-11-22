#!/usr/bin/env bash
# Deterministic commit step for a Plan-approved task card. Usage: bash scripts/cline/commit_card.sh
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
shopt -s nullglob
cards=(tasks/active/T-*.md)
if [ "${#cards[@]}" -ne 1 ]; then echo "stopped: expected one card in tasks/active/ (found ${#cards[@]})"; exit 1; fi
card="${cards[0]}"
id=$(basename "$card" | grep -oE "^T-[0-9]{3}")
review="/tmp/toohuman-${id}-review.md"
if [ ! -f "$review" ] || [ "$(head -n 1 "$review")" != "APPROVED" ]; then echo "stopped: no approval for ${id}"; exit 1; fi
sdk=$(grep -m1 "^sdk_commit:" "$review" | awk "{print \$2}")
msg=$(grep -m1 "^message: " "$review" | sed "s/^message: //")
case "$msg" in "${id}:"*) ;; *) echo "stopped: message must start with ${id}:"; exit 1;; esac
if [ "$sdk" = "yes" ]; then
  git -C sdk/rexglue-sdk add -A
  git -C sdk/rexglue-sdk commit -q -m "$msg"
  git -C sdk/rexglue-sdk diff main > patches/rexglue-runtime-patches.patch
elif [ "$sdk" != "no" ]; then echo "stopped: sdk_commit must be yes or no"; exit 1; fi
printf "\n" >> "$card"
cat "$review" >> "$card"
mv "$card" tasks/done/
git add -A
git commit -q -m "$msg"
echo "${id} committed: sdk=$(git -C sdk/rexglue-sdk rev-parse --short HEAD) project=$(git rev-parse --short HEAD)"
