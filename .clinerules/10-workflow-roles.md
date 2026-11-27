# Workflow (Claude Code, since 2026-11-22)

The primary agent is Claude Code in the Claude desktop app. It plans, edits, builds, deploys to the Thor, commits and documents runs itself.
The older Cline split (OpenRouter Claude as Plan, local Qwen as Act) is optional and described at the end.

## Session start
1. Read every file in `memory-bank/`, the files in `.clinerules/`, and the latest run section of `RUN_LOG.md`.
2. Check `tasks/active/` and `git status` in both repos (project root and `sdk/rexglue-sdk`, branch `too-human`) for unfinished work.
3. At the start of a new session, delete handoff notes in `memory-bank/activeContext.md` that a `RUN_LOG.md` entry or a card now covers.

## Per change (a "card")
1. Pick the next single step from `docs/PLAN_THOR_30FPS_V2.md` and the evidence rules. One subsystem, one change per run; performance and visual changes never in the same run.
2. For anything bigger than a few lines, write the plan as a card first (`tasks/TEMPLATE.md` → `tasks/active/T-NNN-short-name.md`) and get the user's OK on it before editing. Small fixes can skip the card; say so in the commit message.
3. Make the edit, run the card's build/verify commands, and review the diff against the card and the hard constraints in `00-project-core.md` (no generated code, no header layout changes, file-static state only).
4. Commit, in this order:
   - SDK: `git -C sdk/rexglue-sdk add -A && git -C sdk/rexglue-sdk commit -m "T-NNN: …"`
   - Regenerate the patch: `git -C sdk/rexglue-sdk diff main > patches/rexglue-runtime-patches.patch`
   - Append a short review to the card, move it to `tasks/done/`, then commit the project repo with the same message.
   - Commit after every reviewed card. Pushing needs the user's OK.

## Per run on the Thor
0. Device snapshot before the run: `bash scripts/android/thor_snapshot.sh run_NNN` (settings, CPU caps, cpusets, `core_ctl`, WALT tunables, `top`). If the digest's session check says SLOW, snapshot again before rebooting the Thor (Run 103z-2: a reboot restored the fast rate).
1. Deploy with `20-build-deploy.md` (copy `.so` files, `cmp`, Gradle with `JAVA_HOME`, `adb install -r`, check the libs inside the APK).
2. Smoke check within ~30 s of launch, then again after boot: `python3 scripts/android/thor_log.py pull --expect-tag <tag>`. Never read a raw log into context. After the shader compile, wait ~30 s for the 2-draw menu windows and read the digest's `== session check`: if the menu row says SLOW, take a snapshot, force-stop, reboot the Thor, and relaunch before the user plays.
3. The user plays the benchmark segments and reports when done, with rough times per segment and what they saw.
4. As soon as the user reports done: pull the log, then `adb shell am force-stop com.toohuman.recomp` without asking (thermals).
5. Analyze on matched segments (`digest --all --from/--to`, `window`), then write the `RUN_LOG.md` entry (Hypothesis → Measurement → Result → Verdict, quoting `window` lines), record the user's visual observation, update `memory-bank/activeContext.md` and `progress.md`, commit, and tag both repos `run-NNN`.

## Session breaks
Claude Code caches the prompt and compacts long contexts, so sessions don't need to be short. Suggest **"Good time to start a new session"** at a documented run boundary (RUN_LOG entry, memory-bank, tags done), or when the next step needs a large unexplored area of code. Never suggest a break while a diff is uncommitted or findings exist only in the chat. Before suggesting it, make sure every finding is in the repo (`activeContext.md` handoff notes, marked Hypothesis or Confirmed), and give the user an opening message for the next session.

## Optional: Cline split (Plan = OpenRouter Claude, Act = local Qwen)
Still usable for cheap coding of well-specified cards:
- Plan stages a card at `/tmp/toohuman-T-NNN-short-name.md`; Act runs `/execute-card` in a **new** task (the `.cline/skills/execute-card` skill, `scripts/cline/stage_card.sh`). Only one card in `tasks/active/` at a time.
- Act reads only the card and the files it names, does exactly what it says, runs its verify commands, stops after two failures of the same step, fills in the Act report, and never commits or edits `RUN_LOG.md`.
- Plan reviews and writes `/tmp/toohuman-T-NNN-review.md` (`APPROVED` / `sdk_commit: yes|no` / `message: T-NNN: …` / notes); Act runs `/commit-card` (`scripts/cline/commit_card.sh`).
- Lessons: Qwen goes off-script when it has to decide, and turned "add X after Y" into "replace Y with X" (T-002). Give exact line ranges and say "keep line Y; insert X on the next line". Always review the diff before committing.
