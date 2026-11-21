# Audit of Runs 050–061 & Roadmap to 60 FPS on Ayn Thor

## Part 1: Audit

### The main problem: how we've been measuring
Most of my earlier conclusions came from **one metric: guest `VdSwap` counts per 2-second window**, compared across runs that covered **different scenes and lengths** (Run 059: 27 min; Run 060: about 6 min; Run 061: cutscene + about 4 min of gameplay). That metric:
- averages away the hitches you're actually feeling (a 2 s window can't show a 150 ms stall),
- can't tell **CPU-bound** (the guest game thread is slow) from **GPU-bound** (host GPU work is slow),
- isn't controlled, so "Run X avg > Run Y avg" mostly reflects *where you were in the game*.

So several of my "root causes" were plausible guesses presented as facts. Here's how each one holds up.

| # | Earlier conclusion | Verdict | Notes |
|---|---|---|---|
| 1 | Audio Worker suspension caused combat audio dropouts | ✅ **Holds** | Clear before/after in the logs (9 underruns → 0). Keep. |
| 2 | Async pipeline placeholders removed the 150 ms combat freezes | ✅ **Mostly holds** | Mechanism confirmed in code. Trade-off: objects are briefly invisible while their shaders compile. |
| 3 | Restoring `vulkan_submit_on_primary_buffer_end=true` fixed the 30 s texture delay | ✅ **Holds (empirically)** | Turning it off broke streaming; turning it back on fixed it. My "streaming runs per engine tick" explanation was **speculation**. |
| 4 | Ring-buffer 5 ms sleep capped FPS at 18–19.5 | ⚠️ **Plausible, unmeasured** | It's a reasonable change, but I never measured how much command-processor idle time it removed. |
| 5 | **MemExport readback causes the character close-up slowdown** | ❌ **Overstated / likely wrong** | (a) The default is the *fast* double-buffered path; the full GPU stall only happens on fallback. (b) I never confirmed these draws happen at all: there's no memexport logging. (c) **Cutscenes still ran at 7–11 FPS after I disabled it**, so it doesn't explain the problem. The 16.9→21.6 FPS "gain" came from comparing different scenes. (d) Disabling it can break correctness if the CPU reads that data. **Action:** add counters; keep it off only if it never triggers or proves harmless. |
| 6 | Cutscenes are slow because of DoF / motion blur on TBDR | ❌ **Speculation** | There's no evidence for this in any log. The cause of cutscene slowness is **unknown**. |
| 7 | Wireframe = authored cybernetic art | ❌ **Wrong** | Your second screenshot settles it: the lines trace triangle edges on hair, collar and face. You were right. |
| 8 | Wireframe = depth-prepass precision seams | ⚠️ **Partially right, new lead** | It's still a strong candidate, but two facts refine it. First, the shader translator *already* marks vertex position as `Invariant` in SPIR-V (`spirv_translator.cpp:1769`), which is meant to prevent exactly this. Second, the Run 055 float24-depth experiment did **not** fix it. **New leading hypothesis:** MoltenVK/Metal **fast-math** ignores that invariance guarantee, so the depth pass and the color pass compute slightly different positions. If so, **this is a Metal-specific bug and may not reproduce on Adreno at all.** Cheap test: launch with `MVK_CONFIG_FAST_MATH_ENABLED=0`. |
| 9 | "kMaxFramesInFlight=3 adds 80–110 ms input lag" | ❌ **Mischaracterized** | That constant limits GPU submission frames in flight; it isn't the swapchain. The latency figure was never measured. Also, the log shows `presentation mode 0` (IMMEDIATE) even with `vsync = true`. That needs checking for pacing/tearing. |
| 10 | Android relevance: "100% critical, zero waste" | ⚠️ **Overclaimed** | **Transfers:** kernel/threading fixes, async pipelines, submission and command-processor fixes, the shader-cache approach. **Doesn't transfer:** MoltenVK quirks (fast math, no geometry shaders, Metal pipeline compile cost) and probably the wireframe. **Adreno has its own quirks** we haven't touched: geometry shaders that are supported but slow, no fragment-shader interlock on the Qualcomm driver, Turnip vs. stock driver differences. And the **Snapdragon 8 Gen 2 CPU is much weaker per core than the M3**, so ~27 FPS on Mac likely means noticeably less on the Thor. |
| 11 | Shared `.xpso` cache = zero stutter on any device | ⚠️ **Mostly holds** | The `.xpso` stores pipeline *descriptions*, not GPU binaries, so it is portable (same render path) and Android can pre-build from it. Caveats: (a) building ~2,000 pipelines at boot on a phone could take a long time, so we'd also persist a `VkPipelineCache` blob; (b) descriptions that fail the device-requirements check are skipped. |

Things I checked tonight that are **fine**: the guest presentation-throttle hook never fired in Run 061, and the job-wait bypass hook fired fewer than 500 times. Neither is limiting frame rate.

### Where we actually are
- **Stable:** no crashes in 30+ min, audio clean, texture streaming normal.
- **Gameplay:** ~22 FPS average, 27–28 FPS in calm stretches, dips during combat and shader discovery.
- **Cutscenes:** 7–11 FPS, **cause unknown**.
- **Wireframe:** present; leading hypothesis is Metal fast-math.
- **Biggest gap:** we don't know whether we're CPU- or GPU-bound in any scene, and we've never run on the Thor.

---

## Part 2: Roadmap to 60 FPS on the Ayn Thor

**Strategy change:** we should stop tuning macOS in the dark. First build real instrumentation, then **bring up Android early**, because every decision should be based on Adreno and Snapdragon numbers. macOS stays as the fast debug loop.

> [!IMPORTANT]
> Please confirm your exact model (Thor base / Pro / Max) and its chip. I'm assuming **Snapdragon 8 Gen 2 / Adreno 740**. CPU headroom for 60 FPS depends heavily on this.

```mermaid
flowchart LR
  P0["P0 Instrumentation and repeatable benchmark"] --> P1["P1 Correctness: wireframe, memexport"]
  P0 --> P2["P2 Android bring-up on Thor"]
  P1 --> P3["P3 Bottleneck work: CPU path and GPU path"]
  P2 --> P3
  P3 --> P4["P4 Locked 30 with clean pacing"]
  P4 --> P5["P5 Unlock 60"]
  P3 --> P6["P6 Shipped shader cache"]
```

### P0: Instrumentation & benchmark (do first)
- **Per-frame timing**, not 2 s counts: guest frame time (`VdSwap` to `VdSwap`), command-processor busy vs. idle per frame, host present interval, and GPU time via Vulkan timestamp queries. Output a 1%-low / 0.1%-low / max frame-time summary every 2 s plus a CSV.
- **Per-thread CPU usage** for the guest main/render thread, the command processor, pipeline workers and audio.
- **Event counters:** memexport draws (fast vs. full path), full-pipeline waits, render-target transfer copies, EDRAM resolves, texture uploads (bytes), placeholder draws skipped.
- **Repeatable benchmark:** a fixed save that loads straight into (a) the opening cutscene and (b) a set combat area. Every change gets compared on the same scene.
- Tooling: Instruments plus Xcode Metal capture on Mac; Perfetto plus Snapdragon Profiler / RenderDoc on Android.
- **Exit criterion:** for each benchmark scene we can say "CPU-bound in X" or "GPU-bound in Y".

### P1: Correctness
1. **Wireframe:** A/B test `MVK_CONFIG_FAST_MATH_ENABLED=0`. If that fixes it, keep fast math off for Mac and verify Adreno doesn't need anything. If not, capture one frame in Xcode and inspect the depth-prepass vs. color-pass depth compare op and depth values along an edge.
2. **MemExport:** use the P0 counters. If readback never triggers, the setting is irrelevant; if it does, check visuals with it on vs. off.
3. Fix the `presentation mode 0` (IMMEDIATE) vs. `vsync=true` mismatch.

### P2: Android bring-up (start in parallel with P1)
- Cross-compile the recompiled translation units and runtime for `arm64-v8a` (NDK), with Vulkan on the stock Adreno driver; keep Turnip as an option for comparison.
- Handle the device differences: geometry-shader paths (supported on Adreno but often slow, so prefer the vertex-shader expansion fallbacks already used on Mac), FBO render-target path (no interlock), depth formats, swapchain/`AChoreographer` pacing.
- Port the input, audio (AAudio) and filesystem layers; handle the game data location.
- Pin guest main/render threads to the prime/big cores; check thermals.
- **Exit criterion:** boots on the Thor, plays the benchmark scenes, and P0 metrics are captured there.

### P3: Bottleneck work (driven by P0 data on the Thor)
**If CPU-bound (my expectation for the Thor):**
- Profile the hottest recompiled functions and runtime imports: locks, MMIO/register access, memory barriers, the `global_critical_region` lock, page-watch exception handling (access violations on texture/vertex memory are expensive on Linux).
- Reduce kernel-emulation overhead (event waits, `KeDelayExecutionThread`, spin-yield loops).
- Overlap the command processor with the guest thread; remove remaining synchronous waits.

**If GPU-bound:**
- Render-target cache transfers and EDRAM resolve copies (usually the biggest GPU cost in Xenia-style renderers on tile-based GPUs).
- MSAA: compare native 2x vs. off on Adreno.
- Resolution scaling options (720p native first; dynamic resolution as a fallback).
- Batch submissions to avoid tile-memory flushes.

**Cutscenes:** find out with P0 data what's actually different (draw count, render-target switches, memexport, CPU-side Matinee/animation) before choosing a fix.

### P4: Locked 30 with clean pacing
- Use FIFO present mode with a 30 Hz cadence (Android: Swappy / `AChoreographer`; Mac: `CAMetalLayer` display sync).
- Remove frame-time spikes over 33 ms in the benchmark (target 99th percentile under 33.3 ms).
- Measure input-to-photon latency (e.g., high-speed phone video) before tuning frame queue depth.
- **Exit criterion:** benchmark scenes hold 30.0 FPS on the Thor, with 1% lows of at least 30.

### P5: Unlock 60
- Find the game's frame cap (presentation interval / `VdSwap` cadence, or the engine's fixed-tick settings) and patch it in `hooks.cpp`.
- Check for logic tied to frame rate: physics, animation, Matinee timing, AI, UI, audio sync. UE3 is mostly delta-time based, but Too Human's custom systems need testing.
- 60 FPS halves the budget to 16.7 ms on both CPU and GPU, so it is only feasible if P3 leaves at least 2x headroom. Fallback: 40 FPS on a 120 Hz panel, if the Thor's display supports it.

### P6: Shipped shader cache
- Accumulate a complete `.xsh` + `.xpso` set by playing through the game, and persist a device `VkPipelineCache` blob so Android boots don't rebuild every pipeline.
- Precompile during a first-run loading screen with a progress bar, rather than silently at boot.

---

## Proposed next concrete step
Implement **P0** (frame-time instrumentation, counters, benchmark save) and run the quick **`MVK_CONFIG_FAST_MATH_ENABLED=0` wireframe A/B**. Neither changes gameplay behavior, and both give us data to make the rest of the plan concrete.

---

## Part 3: Session Progress Log (Runs 062–065) & Handoff State

### 1. Save File Status: 100% Intact
- **Why the save appeared missing in Run 065:** In [`rex_app.cpp:108-159`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/out/install/mac-arm64/share/rexglue/rex_app.cpp#L108-L159), `ReXApp::SetupEnvironment()` resolves `REXCVAR_GET(game_data_root)`, `REXCVAR_GET(user_data_root)`, and `REXCVAR_GET(cache_root)` at lines 109–137 *before* calling `rex::cvar::LoadConfig(config_path_)` (`toohuman.toml`) at line 158.
- Because Run 065 was launched without `--user_data_root` on the command line (relying on `toohuman.toml`), `SetupEnvironment()` defaulted `user_data_root_` to `~/.local/share/toohuman` instead of the workspace `user/` folder.
- **Your save files were never overwritten or deleted.** Both the character save and user profile remain intact on disk:
  - [`port/out/build/mac-arm64-release/user/B13EBABEBABEBABE/4D5307DE/00000001/TH1_SaveGame0/savegame.txt`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/user/B13EBABEBABEBABE/4D5307DE/00000001/TH1_SaveGame0/savegame.txt) (6,144 bytes)
  - [`port/out/build/mac-arm64-release/user/B13EBABEBABEBABE/4D5307DE/00000001/TH1_UserProfile/savegame.txt`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/user/B13EBABEBABEBABE/4D5307DE/00000001/TH1_UserProfile/savegame.txt) (2,048 bytes)
- **Fix for next session:** Always pass `--game_data_root="/Users/dangualtieri/Documents/Code Projects/too-human/extracted" --user_data_root="/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release/user"` on the CLI (and move `LoadConfig` ahead of path resolution in `rex_app.cpp`).

### 2. Why Run 065 Looked Identical to Run 064 (`librexgpu-xenos.dylib` Deployment Discovery)
- `toohuman` loads the Xenos Vulkan plugin dynamically at runtime via `dlopen` from its executable directory ([`port/out/build/mac-arm64-release/librexgpu-xenos.dylib`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/librexgpu-xenos.dylib)).
- Re-linking `toohuman` with Ninja does **not** copy `librexgpu-xenos.dylib` from `sdk/rexglue-sdk/out/mac-arm64/Release/` into `port/out/build/mac-arm64-release/`.
- As a result, Run 065 ([`toohuman_073.log`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/logs/toohuman_073.log)) actually loaded the previous `00:36` build of `librexgpu-xenos.dylib` from Run 064! The reduced texture pop-in in Run 065 was simply because Run 064 still had the `vs_interpolator_mask` mismatch (which broke shader locations), whereas the newly compiled `librexgpu-xenos.dylib` with the fix and fast paths had not yet been copied into `port/out/build/mac-arm64-release/`.
- **Resolved now:** The newly built `librexgpu-xenos.dylib` (5,108,616 bytes) has now been copied into [`port/out/build/mac-arm64-release/librexgpu-xenos.dylib`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/librexgpu-xenos.dylib) and [`patches/rexglue-runtime-patches.patch`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/patches/rexglue-runtime-patches.patch) is fully synchronized.

### 3. What P0 Telemetry Proved in Runs 062–064
We instrumented [`VulkanCommandProcessor`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp) with sub-phase microsecond timers (`[port-perf]`) across `IssueDraw`:
1. **Cutscene & Gameplay Bottleneck Confirmed:**
   - The bottleneck is **100% CPU-side inside the Command Processor thread (`IssueDraw`)**, not the guest CPU threads (`cp_idle=0.0ms` throughout the entire cutscene; guest threads are blocked waiting for the CP ring buffer).
   - Opening cutscene frames issue **2,200 to 2,520 draw calls per frame** (`draws/f=2200..2520`) with `memexport=0` and `submit=1.0/f`.
   - At ~2,400 draws/frame, spending ~42 µs of CPU time per `IssueDraw` totals **~98–103 ms per frame (~9.7–10.2 FPS)**.
2. **Sub-Phase Breakdown of `IssueDraw` (Run 063 vs. Run 064):**
   - **Constant & Texture/Sampler Descriptor Binding (`const_ms` + `tex_ms`):**
     - Originally required ~4,800–7,200 `vkUpdateDescriptorSets` calls per frame (`desc_upd/f=4894`).
     - We switched the 4 uniform buffer bindings (`FloatFetch`, `FloatVertex`, `FloatPixel`, `BoolLoop`) to `VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER_DYNAMIC` + `vkCmdBindDescriptorSets` dynamic offsets, and added adjacent-draw descriptor set reuse for textures and samplers when their `XXH3_64bits` hashes match.
     - **Result:** `vkUpdateDescriptorSets` dropped by **84%–98%** (`desc_upd/f` fell from `4,894/frame` to `101–790/frame`), cutting `const_ms` from `8.5 ms` → `2.2 ms/frame` and reducing `tex_ms` from `17.9 ms` → `11.1 ms/frame`.
   - **Remaining CPU Hotspots in `IssueDraw` (Targeted by Staged Code Ready for Next Run):**
     - `rt_ms` (`UpdateRenderTargets`: `27.7 ms/frame` in Run 064): Even when consecutive draws use identical EDRAM color/depth targets, `RenderTargetCache::Update` re-ran `std::sort`, `GetOrCreateRenderTarget`, and `ChangeOwnership` on every draw.
     - `tex_ms` (`11.1 ms/frame` in Run 064): Sampler extraction (`GetSamplerBindings` + `FindOrCreateSampler`) still ran on every draw even when `kConstantBufferFetch` hadn't changed.
     - `vtx_ms` (`8.9 ms/frame`) + `other_ms` (`27.6 ms/frame`, mostly `UpdateBindings` pipeline lookup and SPIR-V vertex fetch loops).
3. **Wireframe Investigation Progress:**
   - Tested `MVK_CONFIG_FAST_MATH_ENABLED=0` (Run 062): **Ruled out** — wireframe seams persisted on character meshes.
   - Tested `vs_interpolator_mask` location compacting (Run 064): Caused severe texture pop-in/corruption because Xenos pixel shaders index interpolators by semantic register index `0..15`, so skipping unused VS outputs shifted PS `DecorationLocation` bindings. **Reverted** in the staged build.
   - Inspecting `[port-draw-dump]` in [`toohuman_072.log`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/logs/toohuman_072.log) revealed that Draws `d=1..221` at the start of the frame were `prim=6` (`kRectangleList` 4-vertex screen/tile clears and resolves with `zfunc=7` `ALWAYS`), and the actual 3D character mesh passes happen later in the 2,400-draw frame.

### 4. Staged Changes Ready in `port/out/build/mac-arm64-release/librexgpu-xenos.dylib` for Next Session
1. **[`command_processor.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp):**
   - Reverted `vs_interpolator_mask` back to `interpolator_mask` (fixes the Run 064 texture pop-in regression while keeping the 84%–98% `vkUpdateDescriptorSets` reduction).
   - Added adjacent-draw sampler caching (`s_cached_sampler_vs` / `s_cached_sampler_ps`) when `kConstantBufferFetch` is up to date.
   - Armed `[port-draw-dump]` (`s_cutscene_draw_dump_armed`) to capture all draws `d=1..2500` of a full cutscene frame (including `rt_c0`, `rt_z`, and `vf0`) so we can see the exact character mesh passes (`prim=4` triangle lists) and see why polygon edges appear on character models.
2. **[`pipeline/render_target/cache.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/pipeline/render_target/cache.cpp) & [`vulkan/render_target_cache.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/vulkan/render_target_cache.cpp):**
   - Added `s_rt_fast_path_valid` adjacent-draw fast path in `RenderTargetCache::Update` and barrier skip check in `VulkanRenderTargetCache::Update` to eliminate redundant EDRAM target sorting/ownership scanning across consecutive draws to the same render targets (targeting the `27.7 ms/frame` `rt_ms` hotspot).

---

### 5. Run 066 Automated Smoke Check & Full Cutscene Frame Anatomy ([`toohuman_074.log`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/logs/toohuman_074.log))
Following **Rule 4 & Rule 5** of [`AGENTS.md`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/AGENTS.md), we verified binary sync (`cmp -s`), launched `toohuman` with explicit `--game_data_root` and `--user_data_root` CLI flags, captured a complete cutscene frame draw dump (`f=1055`, `d=1..1516`) in [`toohuman_074.log`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/logs/toohuman_074.log), and cleanly stopped the process.

#### A. Confirmed Facts from [`toohuman_074.log`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/logs/toohuman_074.log)
| Metric / Check | Observation in `toohuman_074.log` | Verdict |
| :--- | :--- | :--- |
| **Deployment & Paths** | Zero `Failed to open` errors; `librexgpu-xenos.dylib` loaded new `[port-draw-dump]` format (`rt_c0`, `rt_z`, `vf0`). | ✅ **Confirmed Live** |
| **Cutscene Frame Time** | At `draws/f ≈ 1,558` (`38,950 draws / 25 frames`), `p50 = 83.3–83.7 ms` (`12.0–12.5 FPS`), `cp_idle = 1 ms`, `resolves/f = 26.0`, `submits/f = 1.0`. | ✅ **Confirmed CPU-bound in CP** (`~53 µs/draw` incl. 26 resolves/frame) |
| **Full Frame Structure (`f=1055`, `1,516` draws)** | `1,073` triangle-list draws (`prim=4`) + `443` rectangle-list draws (`prim=6`), split into **two half-frame passes** (`d=66..841` and `d=842..1460`) due to 2x MSAA EDRAM tiling (`msaa=1`, `rt_c0=00030000`, `rt_z=000102E0`). | ✅ **Confirmed** |
| **Depth Prepass vs. Color Pass State** | Pass 1 (`d=66..336`, `d=842..955`): `edram=5`, `cmask=0`, `z_en=1, z_wr=1, zfunc=6` (`VK_COMPARE_OP_GREATER_OR_EQUAL`, reversed-Z), `vs=D729ADD26F26A26B`, `ps=0`.<br>Pass 2 (`d=337..597`, `d=956..1216`): `edram=4`, `cmask=F`, **`z_en=1, z_wr=1, zfunc=6` (`GREATER_OR_EQUAL`)**, `poly_off=0/0/0`, `vs=9C5C45F0ACC8444B`. | ✅ **Confirmed Fact** |

#### B. Two Major Insights from Frame 1055 (`[port-draw-dump]`)
1. **Why Depth Prepass vs. Color Pass `EQUAL` Rejection Is NOT the Cause of the Wireframe:**
   - Look at `d=337..597` and `d=956..1216`: the opaque material pass uses **`zfunc=6` (`GREATER_OR_EQUAL`) with `z_wr=1`**, *not* `EQUAL` (`zfunc=3`)!
   - Furthermore, look at the vertex counts (`vtx=22032` repeated 4 times in `d=338..341`, `vtx=12` repeated 16 times in `d=342..357`, `vtx=999` repeated 25 times in `d=1352..1376` with identical `vs`, `ps`, and `vf0`): the game is issuing multi-part/instanced or sub-mesh draws, plus decal/overlay passes (`d=772..791` and `d=1391..1410` with `z_wr=0, zfunc=6, blend0=01060106 / 07060706` writing to `rt_c0=000C0000`).
2. **Why `draws/f` and `resolves/f` Are Doubly High (`26 resolves/frame`):**
   - Because `msaa=1` (2x MSAA in `RB_SURFACE_INFO`) makes a 1280×720 color + depth target exceed the 2,048-tile Xenos EDRAM capacity, the guest engine renders the 1280×720 frame in **two vertical/horizontal EDRAM tiles**:
     - Tile 1: Depth prepass (`d=66..336`) → Base color (`d=337..597`) → 130 screen-space tile ops (`d=598..727`) → Secondary color (`d=728..791`) → 48 tile clears/resolves (`d=792..841`).
     - Tile 2: Depth prepass (`d=842..955`) → Base color (`d=956..1216`) → 130 screen-space tile ops (`d=1217..1346`) → Secondary color (`d=1347..1410`) → 48 tile clears/resolves (`d=1411..1460`).

---

### 6. Immediate Next Steps for the Next Session / Model Handoff (100% Focus on Framerate & Smoothness)

> [!NOTE]
> **Known Bug (Deferred): Polygon-Edge Wireframe Artifact on Character Models**
> - **Status:** Deprioritized by design to focus 100% on framerate, frame-time consistency, and smoothness (and because it may be a MoltenVK/Metal-specific rendering quirk that does not reproduce on Qualcomm Adreno).
> - **Preserved Findings for Later:** Frame `f=1055` (`toohuman_074.log`) mapped all 3D character passes (`d=337..597` base opaque, `d=598..727` screen-space tile ops with `z_wr=1`, `d=728..771` secondary character pass, and `d=772..791` alpha-blended overlay pass) and ruled out `MVK_CONFIG_FAST_MATH_ENABLED=0` and `EQUAL` depth rejection (`zfunc=6` `GREATER_OR_EQUAL` is used). Do not touch shader translation or pipeline state for wireframe experiments while executing the performance roadmap.

1. **Step 1 — Add Sub-Phase Microsecond Timers to `ExecutePacketType3_XE_SWAP` ([`command_processor.cpp:1055`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/command_processor.cpp#L1055)):**
   - Measure exact per-frame CPU milliseconds inside the Command Processor thread across:
     - `prim_ms`: `PrimitiveProcessor::Process` (index buffer endianness conversion / primitive expansion).
     - `tex_ms`: `texture_cache_->RequestTextures` + sampler acquisition.
     - `rt_ms`: `render_target_cache_->Update` + `s_rt_fast_path` hit/miss counters.
     - `pipe_ms`: `pipeline_cache_->ConfigurePipeline` (pipeline description building + hash lookup).
     - `bind_ms`: `UpdateBindings` + vertex buffer residency checks.
     - `resolve_ms`: `IssueCopy` (26 EDRAM resolves per frame due to 2x MSAA tiling).
2. **Step 2 — Optimize the Top Measured CPU Hotspots in `IssueDraw` & `IssueCopy`:**
   - Eliminate redundant per-draw work in the largest measured buckets (e.g., skipping `RequestTextures` when `kConstantBufferFetch` and `used_texture_mask` are unchanged, caching adjacent-draw `ConfigurePipeline` lookups, extending the render target fast path into `VulkanRenderTargetCache::Update`, and optimizing the 26 per-frame EDRAM resolves).
   - Verify every optimization via automated 90-second cutscene smoke tests (`toohuman_NNN.log` `[port-perf]`) before asking the user to playtest.
