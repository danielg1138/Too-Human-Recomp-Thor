---
name: commit-card
description: Act mode only. Commit the Too Human task card that Plan mode approved, by running scripts/cline/commit_card.sh. Do nothing else.
---

# Commit card

Run exactly this one command from the project root, and nothing else:

    bash scripts/cline/commit_card.sh

Then reply with ONLY the last line it printed, word for word.

Rules:
- Do not read, write, or edit any file. Do not run any other command.
- Do not run git yourself. Do not create or delete tags. Do not push.
- Never edit RUN_LOG.md or memory-bank/. Never invent card numbers.
- If the script prints a line starting with stopped:, reply with that line and stop. Do not try to fix it.
