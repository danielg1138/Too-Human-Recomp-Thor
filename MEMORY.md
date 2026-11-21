# Project Memory — Too Human (Xbox 360) Static Recompilation (Android / Ayn Thor Max)

## Project Overview & Objectives
- **Target Game**: Too Human (Xbox 360, USA, Title ID `4D5307DE`, XEX2 retail executable ~20.1 MB).
- **Target Hardware**: Ayn Thor Max (Snapdragon 8 Gen 2 / Adreno 740 / 16 GB RAM Android handheld).
- **Host Development & Bringup Environment**: macOS (Darwin arm64, Apple Silicon M3).
- **Core Technology**: ReXGlue SDK (Xbox 360 ahead-of-time PowerPC to C++ static recompiler and runtime derived from Xenia).

---

## Operating Rules & Constraints (See also `AGENTS.md`)
1. **Strictly Separate Hypothesis from Confirmed Fact**: Never label a code-inspection theory as "Confirmed" or "Root Cause" until proven by a counter, log trace, or A/B test.
2. **Instrument & Measure Before Optimizing ("Telemetry First")**: Measure sub-phase frame times (`[port-perf]`) on controlled, matching scenes before writing optimizations.
3. **Never Bundle Speculative Visual/Shader Edits with Performance Changes**: Keep visually invariant performance changes separate from shader/pipeline experiments. Inspect `[port-draw-dump]` before altering shader translation or pipeline state.
4. **Mandatory Pre-Launch Deployment & Environment Checklist**:
   - Copy freshly built `librexgpu-xenos.dylib` and `librexruntime.dylib` from `sdk/rexglue-sdk/out/mac-arm64/Release/` into `port/out/build/mac-arm64-release/` and verify with `cmp -s`.
   - Always pass `--game_data_root="/Users/dangualtieri/Documents/Code Projects/too-human/extracted"` and `--user_data_root="/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release/user"` on the command line.
   - Verify `port/out/build/mac-arm64-release/user/B13EBABEBABEBABE/4D5307DE/00000001/TH1_SaveGame0/savegame.txt` is intact.
   - Synchronize `patches/rexglue-runtime-patches.patch` with `sdk/rexglue-sdk`.
5. **Automated Smoke Check Before Asking User to Playtest**: Check `logs/toohuman_NNN.log` right after launch to confirm the updated dylib is loaded, paths resolved cleanly, and telemetry reflects the change.
6. **Hard ABI & Repo Constraints**:
   - Never commit ISO, XEX, extracted assets, or generated C++ files.
   - Never modify/recompile `port/generated/default/toohuman_recomp.*.cpp` or `toohuman_pch.h`.
   - Never alter class memory layouts in shared SDK headers; use file-static or `thread_local` variables in `.cpp` files.
7. **Mandatory Run Log Documentation**: Always document findings in `RUN_LOG.md` (summary table + Hypothesis → Measurement → Result → Verdict) immediately after analyzing each run before beginning the next task.

---

## Key Directories & Paths
- **Host Project Root**: `/Users/dangualtieri/Documents/Code Projects/too-human`
- **Extracted Game Data**: `/Users/dangualtieri/Documents/Code Projects/too-human/extracted` (28,026 files, 6.6 GB)
- **Recompiled Port Sources**: `/Users/dangualtieri/Documents/Code Projects/too-human/port`
- **Port Build / Binaries**: `/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release`
- **User Save Game**: `/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release/user/B13EBABEBABEBABE/4D5307DE/00000001/TH1_SaveGame0/savegame.txt`
- **ReXGlue SDK Source**: `/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk`
- **ReXGlue SDK Build Output**: `/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/out/mac-arm64/Release`
- **SDK Patches**: `/Users/dangualtieri/Documents/Code Projects/too-human/patches/rexglue-runtime-patches.patch`
