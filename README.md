# Too Human — Xbox 360 Static Recompilation (Android / Ayn Thor)

*Forked from the upstream Too Human ReXGlue recompilation project (preserved in git history through `b79034b`). All work on `main` from `snapshot-run102` onward targets macOS bring-up and Android / Ayn Thor Max (Adreno 740).*

Start here: `memory-bank/activeContext.md` (current state) · rules: `.clinerules/` and `AGENTS.md` · run history: `RUN_LOG.md` · plan: `docs/PLAN_THOR_30FPS_V5.md` · milestone tag: **`m3-thor-30-20fps`** (`R103cn-pace30`)

## Current Status (2026-12-29 — Checkpoint `m3-thor-30-20fps`, Audited)
Playable natively on **Ayn Thor Max** (Snapdragon 8 Gen 2 / Adreno 740, Android `arm64-v8a`). M3 targets are **partly met** (see [docs/AUDIT_2026_12_29.md](docs/AUDIT_2026_12_29.md)): quiet corridors hold 30 FPS with zero 60↔30 judder and thermals stay cool (`< 70 °C` overlay, `680 MHz` GPU, `0 VK_ERROR`), while pooled exploration is 86.5% `<= 34 ms` (bar: ≥ 95%) and active heavy combat in the 10.5K-draw tram room drops below 20 FPS (worst 10 s: `17.5 fps`).

Measured in a **27-minute sustained Smart-fan playtest** (`Run 103co`, `R103cn-pace30`, 41,809 3D frames, `0 VK_ERROR`, GPU `680 MHz`, warm boot ~16 s):

| Area / Category | Draw Load | GPU Time | Pooled Frame Share / Rate | CP `busy` | Notes |
| :--- | ---: | ---: | :---: | ---: | :--- |
| **Quiet Corridors** | 3,000–4,000 d/f | 28.0–32.7 ms | **93.2–96.8% `<= 34 ms`** (`29.1–29.4 fps`) | 22.1–23.6 ms | Locked 30 FPS (`0.0% <= 17 ms`) |
| **Exploration (`<= 5.5K d/f`)** | 25,570 frames | 33.5 ms med | **86.5% `<= 34 ms`** (`28.0 fps`) | 22.7 ms | Includes some ~4.5K bridge combat |
| **Cyberspace** *(Run 103cl)* | ~1,750 d/f | 25.0 ms | `p50/p90 = 32.7 / 33.9 ms` | 12.7 ms | Measured in `toohuman_172.log` |
| **Boss Arena** | ~8,100 d/f | 44.9 ms | `p50/p90 = 49.7 / 50.5 ms` | 30.9 ms | Steady 20 FPS |
| **Active Tram Combat** | 10,335–10,500+ d/f | 43.7–53.5 ms | **81.6% `<= 50 ms`** (`20.1 fps`, worst 10 s `17.5 fps`) | 31.8–37.9 ms | Excludes 77 parked camera windows |
| **All 3D Gameplay** | 41,809 frames | — | `69.7% <= 34 ms`, `97.9% <= 50 ms` | — | `0.0% <= 17 ms` judder |

### Active Investigation (`docs/AUDIT_2026_12_29.md`)
- **2-tile duplicated geometry (`T-062` / `T-063`):** The game submits the full scene twice per frame (two 640×720 EDRAM tiles) while `EVENT_WRITE_EXT` stubs full-screen bounds (`0..8192`). Instrumenting predicated-tiling packets next (`H-TILE1`) before probing real bounds.
- **Next levers:** hazard-free vertex upload hoisting (`T-065`), targeted 4-resolve direct host resolve (`T-066`), then re-validating M3 under pooled/worst-10s criteria.

### Key Optimizations Shipped (Default On in `R103cn-pace30`)
- **Present & CPU/VFS (`Run 103`):** persistent swapchain paint pipeline (T-004), dedicated present queue (T-006), VFS missing-file directory cache (T-010), async sys sampler (T-013), persisted `VkPipelineCache` (T-017: 2:48 → 0:16 warm boot), skip eager `.xpso` pre-creation (T-051: ~9 GB `kgsl` RAM saved), upstream `#757` lock-free shared-memory fast path (T-053), upstream `#763` bulk Type-0 register writes (T-054), per-draw timer gating (T-055: −4.8 ms bridge / ~−9 ms boss CP).
- **GPU & Shaders:** non-uniform shared-memory indexing (T-044: −2.0 ms), PS texture-fetch sign specialization (T-050: −3.1 ms), VS+PS fast multiply + native `OpDot` (T-052: −5.8 ms), cross-aspect EDRAM transfer skip (T-060: −2.4 ms bridge / ~−5 ms boss), phase-locked 30 FPS swap pacer (T-061: eliminates 60↔30 FPS judder).
- **Cumulative SDK patch:** all SDK changes are synced in `patches/rexglue-runtime-patches.patch`.

### Optional Future Work (Deferred Past M3)
- Hitch reduction (upstream `#788` async pipeline pre-warm / `#753` sparse binding) and Chapter 2+ manifest thunks as playthrough progresses further.
- Targeted direct host resolve (`Step 3.4` in `PLAN_THOR_30FPS_V5.md`) if pushing heavy combat closer to 30 FPS later.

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
| Roll back to the M3 validated milestone | `git reset --hard m3-thor-30-20fps` and `git -C sdk/rexglue-sdk reset --hard m3-thor-30-20fps` |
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
