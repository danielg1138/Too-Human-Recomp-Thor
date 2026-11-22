---
name: execute-card
description: Act mode only. Execute the next Too Human task card, run its build/verify commands, and fill in its Act report. Nothing else.
---

# Execute card

1. Run exactly: bash scripts/cline/stage_card.sh
   - If it prints a line starting with "stopped:", reply with that line and stop.
   - Otherwise it prints "CARD: <path>". That file is your card. Do not look for other cards.
2. Read ONLY that card and the files it names.
3. Make exactly the edits the card lists. Nothing more.
4. Run the build/verify commands from the card exactly as written. If a command fails twice, stop.
5. Fill in the EXISTING "## Act report" section at the bottom of the card. Replace its empty bullets. Do not add a second Act report.
6. Reply with ONE line: "T-NNN done: success" or "T-NNN stopped: <short error>". No summary.

Never: run git commit, tag, push or reset; edit RUN_LOG.md or memory-bank/; read docs/ or DEVLOG.md; invent card numbers; ask the user what to do instead of running step 1; or start follow-up work.
