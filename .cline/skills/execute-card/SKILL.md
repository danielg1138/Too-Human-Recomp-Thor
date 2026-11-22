---
name: execute-card
description: Act mode only. Execute the next Too Human task card, run its build/verify commands, and fill in its Act report. Nothing else.
---

# Execute card

1. Run: ls tasks/active/
   - Exactly one card: use it.
   - More than one: reply "stopped: multiple cards in tasks/active/" and stop.
   - Empty: run "ls /tmp/toohuman-T-*.md" and "ls tasks/done/". Take the lowest-numbered /tmp card not already in tasks/done/ and copy it without the toohuman- prefix, e.g.
     cp /tmp/toohuman-T-001-cp-wait-split.md tasks/active/T-001-cp-wait-split.md
     If there is none: reply "stopped: no staged card" and stop.
2. Read ONLY that card and the files it names.
3. Make exactly the edits the card lists. Nothing more.
4. Run the build/verify commands from the card exactly as written. If a command fails twice, stop.
5. Fill in the EXISTING "## Act report" section at the bottom of the card. Replace its empty bullets. Do not add a second Act report.
6. Reply with ONE line: "T-NNN done: success" or "T-NNN stopped: <short error>". No summary.

Never: run git commit, tag, push or reset; edit RUN_LOG.md or memory-bank/; read docs/ or DEVLOG.md; invent card numbers; or start follow-up work.
