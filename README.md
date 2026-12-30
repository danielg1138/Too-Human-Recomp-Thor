# Too Human — Xbox 360 Static Recompilation (Android / Ayn Thor)

*Forked from the upstream Too Human ReXGlue recompilation project (preserved in git history through `b79034b`). All work on `main` from `snapshot-run102` onward targets macOS bring-up and Android / Ayn Thor Max (Adreno 740).*

Start here: `memory-bank/activeContext.md` (current state) · rules: `.clinerules/` and `AGENTS.md` · run history: `RUN_LOG.md` · plan: `docs/PLAN_THOR_30FPS_V5.md` · milestone tag: **`m3-thor-validated`** (`R103cw-m3-final`)

## Current Status (2026-12-29 — Milestone `m3-thor-validated` Achieved)
Playable natively on **Ayn Thor Max** (Snapdragon 8 Gen 2 / Adreno 740, Android `arm64-v8a`). **Every M3 target from [docs/AUDIT_2026_12_29.md](docs/AUDIT_2026_12_29.md) §7 is met and verified** in sustained Smart-fan gameplay (`0 VK_ERROR`, GPU `680 MHz`, warm boot ~16 s, `0.0% <= 17 ms` judder):

- **Exploration (`<= 5.5K d/f`):** **`98.6% <= 34 ms`** (bar: `≥ 95%`, 4,738 pooled active frames in Run 103cv)
- **Heavy Combat / Tram (`> 5.5K d/f`):** **`98.2% <= 50 ms`** (bar: `≥ 98%`, 3,904 pooled active frames — with **`62.3%` running at full 30 FPS `<= 34 ms`**)
- **Worst 10 s active 3D stretch:** **`21.4 fps`** (bar: `≥ 20.0 fps`; up from `16.8 fps` in Run 103co)

| Area / Scene | Draw Load | GPU Time | Frame Pacing / Rate | Notes |
| :--- | ---: | ---: | :---: | :--- |
| **Bridge Idle** *(Run 103cw default)* | 3,227 d/f | **29.0 ms** | **`p50/p90/1%_low = 33.3/33.3/33.4 ms`** | Down −4.5 ms GPU from Run 103co (`33.5 ms`), `#39` RPs |
| **Aesir City Hub** *(Run 103cs)* | ~3,500 d/f | **30.8 ms** | **Locked 30.0 FPS** (`p50/p90 = 33.3/33.4 ms`) | Measured with T-064 v1 (before T-065 −1.5 ms win) |
| **GRNDL-1 Boss** *(Run 103cv)* | 2,344–2,629 d/f | **25.9–28.6 ms** | **Locked 30.0 FPS** (`p50/p90 = 33.3/33.3 ms`) | Smooth 30 FPS boss encounter |
| **Cyberspace** *(Run 103cl)* | ~1,750 d/f | **25.0 ms** | **Locked 30.0 FPS** (`p50/p90 = 32.7/33.9 ms`) | Measured in `toohuman_172.log` |
| **Tram Room (Heavy)** *(Run 103cv)* | 6,444–7,191 d/f | **38.5–39.3 ms** | **`98.2% <= 50 ms`, `62.3% <= 34 ms`** | Worst 10 s active **`21.4 fps`** (`#39` RPs, `4,097 d/f` tile-culled) |

### Key Optimizations Shipped (Default On in `R103cw-m3-final`)
- **Present & CPU/VFS:** persistent swapchain paint pipeline (T-004), dedicated present queue (T-006), VFS missing-file directory cache (T-010), async sys sampler (T-013), persisted `VkPipelineCache` (T-017: 2:48 → 0:16 warm boot), skip eager `.xpso` pre-creation (T-051: ~9 GB `kgsl` RAM saved), upstream `#757` lock-free shared-memory fast path (T-053), upstream `#763` bulk Type-0 register writes (T-054), per-draw timer gating (T-055: −4.8 ms bridge / ~−9 ms boss CP).
- **GPU, Shaders & Tiling:** non-uniform shared-memory indexing (T-044: −2.0 ms), PS texture-fetch sign specialization (T-050: −3.1 ms), VS+PS fast multiply + native `OpDot` (T-052: −5.8 ms), cross-aspect EDRAM transfer skip (T-060: −2.4 ms bridge / ~−5 ms boss), phase-locked 30 FPS swap pacer (T-061: eliminates 60↔30 FPS judder), **self-verifying CPU screen-bounds tile culling (`vulkan_tile_bounds_mode = 1`, T-064: −3.1 ms bridge GPU, −1,076 to −4,097 draws/f)**, and **hazard-free vertex/index upload hoisting (`vulkan_hoist_shm_uploads = true`, T-065: −1.5 ms bridge GPU, −1.94 ms `def_exec`, `#79 → #39` render passes/f)**.
- **Cumulative SDK patch:** all SDK changes are synced in `patches/rexglue-runtime-patches.patch`.

### Known Minor Visual Quirks & Optional Future Work
- **Cutscenes (minor, gameplay unaffected):** Occasional right-half dark-grey overlay flicker during camera takeovers/cutscenes (associated with `vulkan_tile_bounds_mode = 1`), and a brief black blob around GRNDL-1 as it rises from the floor in its intro cutscene.
- **Optional future work:** Targeted direct host resolve (`T-066`) if pushing heavy scenes even closer to locked 30 FPS, hitch reduction (upstream `#788` / `#753`), and Chapter 2+ manifest thunks as playthrough progresses further.

## Layout
| Path | Contents |
|---|---|
| `.clinerules/` | Always-loaded agent rules (core constraints, Plan/Act workflow, build commands) |
| `memory-bank/` | Project brief, tech context, architecture, active context, progress |
| `tasks/` | Task cards: `TEMPLATE.md`, `active/`, `done/` |
| `sdk/rexglue-sdk/` | ReXGlue SDK. **Separate git repo**, branch `too-human` (ignored by this repo) |
| `port/` | Recompiled game project: `src/` (hand-written), `generated/` (DO NOT EDIT, ignored), `android/` (APK project), `out/` (builds, ignored) |
| `patches/` | Cumulative SDK diff, plus the SDL3 submodule diff |
| `scripts/` | Android link/profiling scripts, Mac diagnostics |
| `docs/` | Plans, handoffs. `docs/history/` = earlier Antigravity artifacts, screenshots, save backups |
| `extracted/`, `*.iso` | Game data (ignored, never edit) |

## Cline setup
1. Open this folder as the VS Code workspace root (Cline reads `.clinerules/` from there).
2. Cline settings → enable **"Use different models for Plan and Act modes"**.
   - Plan: OpenRouter → Claude.
   - Act: your local Qwen 3.5 (Ollama or LM Studio provider).
3. Give Qwen a big enough context window. Set its context length to **at least 32k, ideally 64k**, in Ollama/LM Studio, and match it in Cline's model settings. Cline's system prompt plus `.clinerules` takes a good chunk of that.
4. If Cline's rules panel also lists `AGENTS.md` as a rule file, you can turn it off: `.clinerules/` already holds the condensed version, which saves Qwen's context.
5. Loop: **Plan** ("Read the memory bank and write the next task card") → switch to **Act** ("Execute tasks/active/T-001-….md") → back to **Plan** ("Review the result, commit, update the memory bank").

## Restore points
| Need | Command |
|---|---|
| Undo uncommitted SDK edits | `git -C sdk/rexglue-sdk checkout -- . && git -C sdk/rexglue-sdk clean -fd` |
| Roll back to the M3 validated milestone | `git reset --hard m3-thor-validated` and `git -C sdk/rexglue-sdk reset --hard m3-thor-validated` |
| Roll the SDK back to the handoff state | `git -C sdk/rexglue-sdk reset --hard snapshot-run102` |
| Roll the project docs/src back | `git reset --hard snapshot-run102` |
| Rebuild + redeploy after a rollback | `.clinerules/20-build-deploy.md` |
| Total restore (binaries, saves, build trees, everything) | Copy from `~/Snapshots/too-human-2026-11-21-run102/` (`project/` = this folder before the reorganization, `antigravity-brain-0f3ee659/` = the old SDK location + artifacts) |

To restore everything from the frozen copy (APFS clone, near-instant):
```bash
cd "/Users/dangualtieri/Documents/Code Projects"
mv too-human too-human.broken
cp -cRp /Users/dangualtieri/Snapshots/too-human-2026-11-21-run102/project too-human
# The old SDK location is now a symlink into too-human.broken. Swap it back for the original:
OLD=/Users/dangualtieri/.gemini/antigravity/brain/0f3ee659-61f1-4679-a890-b51958562b3e/scratch/rexglue-sdk
rm "$OLD"   # removes the symlink only
cp -cRp /Users/dangualtieri/Snapshots/too-human-2026-11-21-run102/antigravity-brain-0f3ee659/scratch/rexglue-sdk "$OLD"
```
This puts back the exact pre-handoff layout (the SDK under the old Antigravity path, no git, no `.clinerules`).
