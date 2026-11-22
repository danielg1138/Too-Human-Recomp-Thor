# Workflow: Orchestrator (Plan mode) + Coder (Act mode)

Plan mode runs a strong model (Claude). Act mode runs a local model (Qwen) with a small context window.
The handoff between them is a **task card** in `tasks/active/`.

## If you are in PLAN MODE (orchestrator)
1. At the start of a session, read every file in `memory-bank/`, then the last 2 run sections of `RUN_LOG.md`.
2. Decide the next single step. Respect the plan in `docs/PLAN_THOR_30FPS_V2.md` and the evidence rules.
3. Write one task card: copy `tasks/TEMPLATE.md` to `tasks/active/T-NNN-short-name.md`. The card must be self-contained:
   - exact file paths and function names, with line numbers where useful
   - the exact change (snippets or diff-style if it's subtle)
   - the exact build/verify commands, and what output means success
   - a list of things NOT to touch
   Keep each card under ~150 lines and to one subsystem. Split big work into several cards.
4. Tell the user to switch to Act mode and say "Execute tasks/active/T-NNN-….md".
5. After Act finishes, review the diff (`git -C sdk/rexglue-sdk diff`). Check it against the card and the hard constraints.
6. After a test run, write the `RUN_LOG.md` entry (Hypothesis → Measurement → Result → Verdict, quoting log lines), update `memory-bank/activeContext.md` and `progress.md`, and move the card to `tasks/done/`.

## If you are in ACT MODE (coder)
1. Read **only** the task card you were given and the files it names. Don't read `RUN_LOG.md`, `DEVLOG.md`, or `docs/` unless the card says to.
2. Do exactly what the card says. No extra refactors, renames, formatting changes, or "improvements".
3. Run the build/verify commands from the card. If a command fails twice, **stop**. Report the exact error and don't improvise.
4. Never touch anything in the card's "Do not touch" list, or anything listed as NEVER in `00-project-core.md`.
5. When done, fill in the card's "Act report" section: files changed, commands run, and their last lines of output. Then stop.
6. Don't commit, tag, or write `RUN_LOG.md`. Plan mode does that after review.

## Git checkpoints (Plan mode, after a card is reviewed and verified)
- SDK: `git -C sdk/rexglue-sdk add -A && git -C sdk/rexglue-sdk commit -m "T-NNN: …"`
- Project: `git add -A && git commit -m "T-NNN: …"`
- After each completed **run**, tag both repos: `run-NNN`.
- Then regenerate the patch: `git -C sdk/rexglue-sdk diff main > patches/rexglue-runtime-patches.patch`
- To undo a bad card: `git -C sdk/rexglue-sdk checkout -- .` (uncommitted) or `git -C sdk/rexglue-sdk reset --hard <last-good-tag>`.

## Card handoff protocol (replaces Plan steps 3-4 above, and the file/git parts of step 6 and "Git checkpoints")
Plan mode cannot write project files or run git. So:
- **Plan stages cards** at `/tmp/toohuman-T-NNN-short-name.md` (extra staged files also use the `/tmp/toohuman-` prefix).
- **Act runs `/execute-card` in a new task.** Do not toggle to Act inside a long Plan conversation: that loads the whole Plan history into the small context of Act. The skill copies the card into `tasks/active/`, executes it, and fills in its Act report.
- **Only one card in `tasks/active/` at a time.**
- **Plan reviews** the Act report of the card plus `git diff`. If approved, Plan writes `/tmp/toohuman-T-NNN-review.md`: first line `APPROVED`, then `sdk_commit: yes|no`, then `message: T-NNN: ...`, then review notes.
- **Act runs `/commit-card`**: commits the SDK (if requested), regenerates `patches/`, appends the review to the card, moves it to `tasks/done/`, and commits the project repo.
- Run tags (`run-NNN`) and `RUN_LOG.md` / `memory-bank/` updates are staged by Plan as their own small cards.
- `/tmp` is cleared on reboot: execute staged cards the same day, or ask Plan to re-stage them.

## Session breaks (Plan mode)
Long conversations get more expensive with every message, so Plan mode works in short sessions and stops at natural break points.

**Prompt the user with "Good time to start a new Plan conversation"** when any of these is true:
1. A run is fully documented: `RUN_LOG.md` entry, `memory-bank/` updated, card in `tasks/done/`, both repos tagged.
2. A card has been reviewed and committed, and the next card needs reading a part of the code not yet explored in this session.
3. The session has done a lot of code or log reading (rough guide: 15+ read/search calls), or earlier output has started to need re-reading.

**Do not suggest a break** while Act is running a card, while a diff is waiting for review or commit, or while findings exist only in the chat.

**Before prompting, do the handoff:**
1. Make sure every finding not yet in the repo is saved under `## Session handoff notes` in `memory-bank/activeContext.md`, marked Hypothesis or Confirmed per the evidence rules (stage this as a small card).
2. State in a few lines: the last committed card or tag, the next card, and whether the Thor is needed next.
3. Give the user an opening message for the new session, e.g. "Plan mode: resume. Read memory-bank/, tasks/active/, and the latest RUN_LOG.md run section. Next: write T-00N."

**At the start of a new session**, delete handoff notes that are now covered by a `RUN_LOG.md` entry or a card, so `activeContext.md` stays short.
