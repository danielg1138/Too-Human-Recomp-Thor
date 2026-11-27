# Too Human (Xbox 360 Recompilation) — Agent Operating Rules

These rules govern all development, debugging, optimization, and testing in this workspace.

## Rule 1: Strictly Separate "Hypothesis" from "Confirmed Fact"
- **Never** label a theory as a "Root Cause" or "Confirmed" in chat or artifacts until a counter, log trace, debugger breakpoint, or A/B test has proven it.
- Read-only code inspection only ever produces a **Hypothesis**. Frame it explicitly as: *"Hypothesis: X may be happening. Measurement to prove/disprove: Y."*
- Trust the user's visual and gameplay observations over theoretical expectations. If a fix was expected to solve an issue and the user still observes the issue, either the hypothesis or the deployment is wrong.

## Rule 2: Instrument & Measure Before Optimizing ("Telemetry First")
- Do not write an optimization for a suspected bottleneck until a counter or timer proves that code path accounts for a meaningful share of frame time.
- Compare performance numbers **only on matching scenes** (e.g., the opening cutscene where `draws/f ≈ 2200–2500`, or the same saved gameplay checkpoint) using `[port-perf]` frame-time breakdowns (`cp_busy`, `cp_idle`, `const_ms`, `tex_ms`, `rt_ms`, `vtx_ms`, `other_ms`).

## Rule 3: Never Bundle Speculative Visual/Shader Edits with Performance Changes
- **Exception (Process v3, 2026-11-27):** labeled `probe` builds may break visuals to measure a lever's ceiling. They are never shipped, never combined with a real change, and say `probe` in the build tag and RUN_LOG. See `docs/PROCESS_V3.md`.
- Keep **performance optimizations** (which must be visually invariant) strictly separate from **visual/shader experiments** (which alter rendering or SPIR-V generation).
- Never modify Xenos shader translation or pipeline state without first inspecting the actual draw call state (`[port-draw-dump]`) of the affected geometry pass.

## Rule 4: Mandatory Pre-Launch Deployment & Environment Checklist
Before launching `toohuman` for a test run, verify every item on this checklist:
1. **Binary Sync Check (`dlopen` & `@rpath` dylibs):**
   - `toohuman` loads `librexgpu-xenos.dylib` via `dlopen` from its executable directory (`port/out/build/mac-arm64-release/librexgpu-xenos.dylib`) and links `librexruntime.dylib` from `port/out/build/mac-arm64-release/librexruntime.dylib`.
   - Linking `toohuman` via Ninja does **not** copy updated SDK dylibs into `port/out/build/mac-arm64-release/`.
   - Always copy freshly built dylibs from `sdk/rexglue-sdk/out/mac-arm64/Release/*.dylib` to both `sdk/rexglue-sdk/out/install/mac-arm64/lib/` and `port/out/build/mac-arm64-release/`, and verify with `cmp -s` or `ls -l` before launching.
2. **Explicit CLI Path Flags:**
   - Always pass explicit CLI flags when launching `toohuman`:
     `--game_data_root="/Users/dangualtieri/Documents/Code Projects/too-human/extracted" --user_data_root="/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release/user"`
3. **Save Game Sanity Check:**
   - Confirm `port/out/build/mac-arm64-release/user/B13EBABEBABEBABE/4D5307DE/00000001/TH1_SaveGame0/savegame.txt` exists and is intact before launching.
4. **Patch Synchronization:**
   - Keep `patches/rexglue-runtime-patches.patch` synchronized with `git -C sdk/rexglue-sdk diff main` after any SDK edit (the SDK changes are now committed on branch `too-human`, so diff against `main`).
5. **Android (primary target):** follow the Android section of `.clinerules/20-build-deploy.md`. Rebuild the `.so` files, `cmp` them against `port/android/app/src/main/jniLibs/arm64-v8a/`, install the APK, and confirm the new `[port-build]` line in the new log.

## Rule 5: Automated Smoke Check Before Asking the User to Playtest
- Routine non-combat runs are automated (`docs/PROCESS_V3.md` §3.1); the user playtests at checkpoints. The smoke check includes the `thor_log.py` session check and one sanity expectation per new counter.
- Within the first 5–20 seconds of launching `toohuman`, inspect the new `port/out/build/mac-arm64-release/logs/toohuman_NNN.log` to verify:
  1. No sandbox path errors (`Failed to open ...` on `~/.local/share/toohuman`) occurred.
  2. Any new log markers or telemetry formats are actively printing (confirming the new binary is loaded).
  3. Shaders/pipelines compiled without regressions and `[port-perf]` metrics reflect the expected change.
- If the wrong binary or path is loaded, or a regression is obvious in the log, abort immediately rather than asking the user to playtest.

## Rule 6: Concise, Evidence-Backed Documentation & Hard ABI Constraints
- Keep artifacts short and table-driven: **Hypothesis → Measurement → Result → Verdict**. No speculative diagrams or premature victory claims.
- **Hard ABI / Build Constraints:**
  - **NEVER** modify the 479 generated C++ translation units (`port/generated/default/toohuman_recomp.*.cpp`) or `toohuman_pch.h`. Compiling them unmodified for a new target platform (e.g. Android `arm64-v8a`) is explicitly permitted.
  - **NEVER** alter class memory layouts (adding/removing member variables or virtual functions) in SDK headers shared with `toohuman`. Always use `static` or `thread_local` variables inside `.cpp` files.

## Rule 7: Mandatory Run Log Documentation
- After completing the analysis of each test run (automated smoke check or playtest), **always** update the centralized Run Log ([`RUN_LOG.md`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/RUN_LOG.md)):
  1. Update the **Run Summary Table** with: Run #, commit/target, scene, metric (`p50`), primary bottleneck identified, and status/verdict.
  2. Add the detailed section following the strict format: **Hypothesis → Measurement → Result → Verdict**, quoting exact log lines (`[port-perf]`, `[port-perf-pkts]`).
- **Never** proceed to the next optimization or experiment without first documenting the previous run's findings in `RUN_LOG.md`.

## Rule 8: Git Checkpoints
- Both the project root and `sdk/rexglue-sdk` (branch `too-human`) are git repos. Commit after every reviewed task card, and tag both repos `run-NNN` after every documented run.
- `snapshot-run102` is the known-good handoff state (2026-11-21). A full frozen copy is at `~/Snapshots/too-human-2026-11-21-run102/`. Never modify it.
- The workflow (session start, cards, Thor runs, session breaks) is defined in `.clinerules/10-workflow-roles.md`. Claude Code is the primary agent since 2026-11-22; the Cline Plan/Act split is optional.
- **At the start of every session, read `memory-bank/` and all of `.clinerules/`** (core rules, workflow, exact build/deploy/ADB commands). They are not loaded automatically.
