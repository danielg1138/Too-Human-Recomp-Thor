# T-000: Card handoff setup (skills + workflow rules)

**Run:** none   **Type:** build/infra
**Written by:** Plan mode, 2026-11-21

## Goal
Install two Cline skills (/execute-card, /commit-card) and append the card-handoff and session-break rules to .clinerules/10-workflow-roles.md. All contents are already staged in /tmp. This card only copies them. No SDK or game code changes.

## Files to read
- None besides this card.

## Exact change (run from the project root, in this order)
1. ls -l /tmp/toohuman-skill-execute-card.md /tmp/toohuman-skill-commit-card.md /tmp/toohuman-rules-append.md
   All 3 must exist. Otherwise STOP and reply: stopped: staged file missing
2. mkdir -p .cline/skills/execute-card .cline/skills/commit-card
3. cp /tmp/toohuman-skill-execute-card.md .cline/skills/execute-card/SKILL.md
4. cp /tmp/toohuman-skill-commit-card.md .cline/skills/commit-card/SKILL.md
5. cat /tmp/toohuman-rules-append.md >> .clinerules/10-workflow-roles.md
   (append with >> only, never overwrite with a single >)

## Do not touch
- sdk/**, port/**, extracted/**, RUN_LOG.md, memory-bank/**, AGENTS.md
- Any existing line of .clinerules/10-workflow-roles.md (append only)
- Do not commit

## Build / verify (run exactly)
1. cmp /tmp/toohuman-skill-execute-card.md .cline/skills/execute-card/SKILL.md && echo SKILL1_OK
2. cmp /tmp/toohuman-skill-commit-card.md .cline/skills/commit-card/SKILL.md && echo SKILL2_OK
3. grep -c "^## " .clinerules/10-workflow-roles.md
4. grep -n "Card handoff protocol" .clinerules/10-workflow-roles.md
5. grep -n "Session breaks" .clinerules/10-workflow-roles.md
6. git status --short

Success = SKILL1_OK and SKILL2_OK are printed; step 3 prints 5; steps 4 and 5 each print exactly one line; git status shows only .clinerules/10-workflow-roles.md (modified), .cline/ (new) and tasks/active/T-000-handoff-setup.md (new).

## Act report (filled in by Act mode)
- Files changed:
- Commands run + last lines of output:
- Anything unexpected:
## Act report (filled in by Act mode)
- Files changed:
  - .cline/skills/execute-card/SKILL.md (copied from /tmp/)
  - .cline/skills/commit-card/SKILL.md (copied from /tmp/)
  - .clinerules/10-workflow-roles.md (appended new sections)
  - tasks/active/T-000-handoff-setup.md (copied from /tmp/)
- Commands run + last lines of output:
  - `cmp ... && echo SKILL1_OK` → SKILL1_OK
  - `cmp ... && echo SKILL2_OK` → SKILL2_OK
  - `grep -c "^## " .clinerules/10-workflow-roles.md` → 5
  - `grep -n "Card handoff protocol" ...` → line 34
  - `grep -n "Session breaks" ...` → line 44
  - `git status --short` → M .clinerules/10-workflow-roles.md, ?? .cline/, ?? tasks/active/T-000-handoff-setup.md
- Anything unexpected: None. All verification checks passed as expected.

APPROVED
sdk_commit: no
message: T-000: card handoff skills, commit_card.sh, and session-break rules

## Plan review (2026-11-22)
- SKILL.md files byte-identical to staged copies; rules file: +27 lines append-only, 5 sections.
- First /commit-card run (Qwen) went off-script: invented T-064, tagged run-103 in both repos, edited RUN_LOG.md and memory-bank. Reverted by /tmp/toohuman-recover-T-000.sh (soft reset of da6aa4d, tags deleted, edits discarded).
- Fix: commit-card is now a deterministic script (scripts/cline/commit_card.sh); both skills tightened.
