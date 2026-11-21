# Plan: Smooth 30 FPS on the Ayn Thor (cutscenes and gameplay)

Written 2026-11-02 after re-auditing Runs 067–093. The full audit table is at the bottom of [RUN_LOG.md](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/RUN_LOG.md).

## 1. Where we actually are

| Area | State | Confidence |
| :--- | :--- | :--- |
| Menus / gameplay (Mac) | Mostly 33.3 ms (30 FPS); some 50 ms spikes | Measured |
| Heavy cutscene shots (Mac) | 117–133 ms (7.5–8.5 FPS); other shots 83–100 ms | Measured |
| CP thread | ~13–16 ms of PM4 work plus ~108 ms blocked in `vkWaitForFences` | Measured |
| What the GPU spends ~110 ms on | **Unknown.** No GPU timestamps or Metal trace yet | — |
| Guest game threads (CPU) | **Not instrumented** | — |
| Ayn Thor | **Never run.** No Android build, no `adb` on this Mac | — |

### What the audit changed

1. **Render-pass, dispatch and barrier counts don't drive frame time on the M3.** One window ran at 132 ms and another at 83 ms with near-identical counts, and the faster one had *more* draws. The cost depends on **what** is drawn, not how many commands.
2. **The coalescing "45% win" isn't real.** The 83 ms segment existed before coalescing. Coalescing also has an untested correctness risk: barriers recorded inside a dynamic-rendering instance are restricted by the Vulkan spec. That may be tolerated by MoltenVK but not by Adreno.
3. **Every p50 is a 16.7 ms vblank multiple.** p50 alone is too coarse to compare runs. We need GPU and CPU busy times.
4. **The fast-math override (`MVK_CONFIG_FAST_MATH_ENABLED=0`) is a leftover.** It was ruled out as a wireframe fix in Run 062 but is still forced on, and it may be adding Mac-only shader cost.
5. **Strategy drift.** The 10-28 roadmap said "bring up Android early, stop tuning macOS in the dark." Since then we've done ~30 Mac-only runs. Every remaining decision should use Thor data.

> [!IMPORTANT]
> Leading hypothesis (not proven): the heavy shots are **GPU-shader-bound on specific content** (full-screen post effects, translated Xenos pixel shaders, 2X MSAA passes, shadow pass), not command-overhead-bound. Phase 0 proves or disproves this.

---

## 2. The plan

```mermaid
flowchart LR
  P0["P0 Measure GPU + CPU truth (Mac)"] --> P2["P2 Fix measured bottleneck"]
  P1["P1 Android bring-up on Thor"] --> P2
  P2 --> P3["P3 Frame pacing + stutter"]
  P3 --> P4["P4 Thor validation + thermals"]
```

P0 and P1 run in parallel. P2 doesn't start until both have produced data.

### P0: Measurement foundation (Mac, no visual changes)

| Step | Work | Answers |
| :--- | :--- | :--- |
| 0.1 | **Benchmark segments.** Tag the frame-index ranges for (a) the 133 ms cutscene shot, (b) the 83 ms shot, (c) a gameplay checkpoint from the save. Report per segment: guest frame time, CP busy (`pm4 − wfn`), `wfn` | Matched-scene comparisons (Rule 2) |
| 0.2 | **Metal System Trace** (`xcrun xctrace record --template 'Metal System Trace'`) over the heavy shot | Is the GPU actually busy ~110 ms/frame (confirms A5), or idle while MoltenVK encodes off-thread? |
| 0.3 | **One-frame Metal GPU capture** via MoltenVK (`MVK_CONFIG_AUTO_GPU_CAPTURE_SCOPE`), heavy vs. 83 ms shot | Which passes and shaders own the GPU time |
| 0.4 | **Time Profiler** on all threads | Guest-thread CPU load (A6) |
| 0.5 | **A/B tests, env var or cvar only:** `MVK_CONFIG_FAST_MATH_ENABLED=1`, `vulkan_coalesce_render_passes=false` | Whether either leftover costs or saves anything |
| 0.6 | **Telemetry level cvar.** Gate `[port-res-classify]` and the per-bind mutex tracking off by default | Keeps diagnostics from costing Thor CPU |

**Exit:** a table attributing ≥80% of heavy-shot GPU time to named passes or shaders.

### P1: Android bring-up on the Thor (biggest change)

| Step | Work |
| :--- | :--- |
| 1.1 | Install the Android NDK and platform-tools (`adb`); enable USB debugging on the Thor |
| 1.2 | Add an `android-arm64` preset. It's closest to the existing `linux-arm64` POSIX path; SDL3 supports Android |
| 1.3 | Build the SDK libs plus the game for `arm64-v8a`. **Needs a Rule 6 amendment** (see below) |
| 1.4 | Minimal APK wrapper; game data and user data on device storage with the explicit `--game_data_root` / `--user_data_root` flags |
| 1.5 | Vulkan on the stock Adreno driver. Run validation layers once to catch Mac-tolerated errors (e.g. the coalescing barriers) |
| 1.6 | Pull `toohuman_NNN.log` via `adb` and run the same Rule 5 smoke check |

**Exit:** reaches the opening cutscene on the Thor and logs `[port-perf]` for the P0 segments.

### P2: Fix the measured bottleneck (branch chosen by P0/P1 data)

| If data shows… | Then |
| :--- | :--- |
| Specific full-screen / post shaders dominate | Optimize translated shader output for those shaders; option for reduced-resolution post effects |
| 2X MSAA passes dominate | Setting to run MSAA off (or 1X + cheap AA) on the Thor |
| Resolve, dump or texture-untile work dominates GPU time | Revisit resolves the **correct** way: one compute pass from the RT image straight into `shared_memory_`, preserving aliasing and exp-bias semantics. Not raw image copies |
| Thor is CPU-bound on guest threads | Pin hot threads to the prime/big cores; profile recompiled hot functions; reduce CP-thread overhead |
| GPU is mostly idle (pacing/sync stall) | Fix submission and fence depth, MoltenVK submit mode, swapchain wait |

Each fix follows the usual loop: one change, matched-segment measurement, `RUN_LOG.md` entry. Visual changes are never bundled with perf changes (Rule 3).

### P3: Frame pacing and stutter

- Hypothesis: the game paces itself at 2 vblanks (menus and gameplay lock to 33.3 ms), so 30 FPS is the natural target.
- Present at a fixed 30 Hz cadence: Android Swappy / `AChoreographer`; Mac `CAMetalLayer` display sync.
- Remove first-time shader/pipeline hitches: pre-build from `.xpso` and persist a device `VkPipelineCache` on the Thor.
- Metrics: p99 and 1% lows, not just p50.

### P4: Thor validation

| Segment | Target |
| :--- | :--- |
| Opening cutscene (heavy shot included) | p50 ≤ 33.3 ms, 1% low ≥ 30 FPS |
| Gameplay combat checkpoint | p50 ≤ 33.3 ms, 1% low ≥ 30 FPS |
| 20-minute sustained run | No thermal drop below 30 FPS |

---

## 3. Decisions I need from you

1. **Rule 6 amendment for Android.** Rule 6 forbids recompiling the 479 generated translation units. Android can't run without compiling them, unmodified, for `arm64-v8a`. Proposed wording: "Never *modify* the generated TUs. Compiling them unmodified for a new target platform is allowed."
2. **Thor model and setup.** Which model (base / Pro / Max)? Can you enable USB debugging so I can install builds and pull logs with `adb`?
3. **Run 093 visuals.** Can you confirm the cutscene looks normal again after the revert?
4. **Coalescing default.** I recommend switching `vulkan_coalesce_render_passes` **off** until P0/P1 show a benefit and validation layers show it's legal, since it currently has no measured win and some risk.
