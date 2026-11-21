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
