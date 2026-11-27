# T-022 (probe P3): what bounds the ~16 ms geometry pass (fragment vs vertex/draw)

**Run:** Run 103ai   **Type:** **probe** (behavior change, cvar-gated, default off; breaks visuals on purpose; never shipped). Build tag `R103ai-probe-geo`.
**Written by:** Claude Code, 2026-11-27 (user: "Plan P3")

## Goal
The main geometry pass (main RT `0x0C84000`, ~2,065 draws, 1.29 M vertices, 382–405 pipeline changes, depth test/write, scissor 640×720) costs ~15.5 ms per idle frame and runs in the driver's Direct mode, whatever the render area or bin count (Runs 103ag/103ah). Split its cost:
- **P3a, no fragments:** set an empty scissor (0×0) on every draw of that pass. The vertex shader, primitive assembly and per-draw/state cost remain; rasterized fragments drop to zero. Hypothesis: if the pass drops to ≪ 15.5 ms, it is fragment-bound (2x MSAA fill, pixel shader, depth/color bandwidth in Direct mode); if it stays near 15.5 ms, it is vertex/draw-bound.
- **P3b, half the draws:** skip every other draw of that pass (odd draw index within the pass). Hypothesis: time scales ~linearly with the work removed; comparing with P3a separates the per-draw/vertex share from the fragment share.
The visuals are wrong in both arms (missing or no geometry); only the per-pass GPU time is read.

## Identifying the pass at record time
At each submission end (when `GpuTimestampManager::RecordBegin` takes `s_rp_seq_cur`, T-019), find the main-RT (`0x0C84000`, non-transfer) pass with the most draws and store its **ordinal among main-RT guest passes** of that submission (`s_geo_target_ord`) plus its draw count. During the next submission, count main-RT guest passes as they begin (guest overload of `SubmitBarriersAndEnterRenderTargetCacheRenderPass`); when the count equals `s_geo_target_ord`, mark that pass as the target (`s_geo_target_open = true` until the pass ends). This needs `perf_rp_seq_period_s > 0` (records exist every submission when it's on; default 10).

## Exact change (all in `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp`, file-static state)
1. Cvar `REXCVAR_DEFINE_INT32(probe_geom_pass, 0, "GPU/Vulkan", "T-022 probe on the largest main-RT pass: 0 off, 1 empty scissor on its draws, 2 skip its odd draws")`.
2. Target selection as above (in `RecordBegin`, before `rp_recs.swap`), target marking at guest-pass begin, cleared at every pass end (the T-019/T-020 end sites).
3. In `IssueDraw`, after `UpdateDynamicState` and before the draw is recorded, if `s_geo_target_open`:
   - mode 1: `SetScissor({{0, 0}, {0, 0}})` (the next draw's `UpdateDynamicState` restores the real scissor through the existing compare).
   - mode 2: on odd draw indices within the pass, skip recording `CmdVkDraw` / `CmdVkDrawIndexed` (everything else in `IssueDraw` runs normally: bindings, memexport invalidation, counters).
4. Counter once per window: `[port-probe-geo] mode=… target_ord=… prev_draws=… applied=…/f skipped=…/f`.
5. T-019 lines keep working: `[port-rp-seq-pass]` for the target shows its GPU time (and `sc=[0,0,0,0]` in mode 1).

## Do not touch
- `port/generated/**`, `port/toohuman_manifest.toml`, `include/rex/**`.
- Any pass other than the target; transfer passes; the default path (cvar 0 = identical to `R103af-rpseq`).

## Measurement plan (automated, `thor_bench.sh --attract 10`, render-stage property 0)
| Arm | `probe_geom_pass` | Read |
|---|---|---|
| A | 0 | geometry pass GPU (expect 15.4–15.9 ms), idle gpu (expect ≈ 47.4) |
| B | 1 (empty scissor) | geometry pass GPU = vertex + draw cost |
| C | 2 (skip odd draws) | geometry pass GPU with half the draws/vertices |
Optional Arm D (only if B is surprising): mode 1 with the render-stage property and a 10 s trace, to see whether the pass stays Direct.

## Sanity expectations (smoke check)
- `[port-build] build_tag=R103ai-probe-geo`.
- A: `[port-probe-geo] mode=0` absent or `applied=0`.
- B/C: `target_ord` stable across windows; `prev_draws=2065` in bridge idle; `applied≈2065/f` (B) / `skipped≈1032/f` (C); the target pass in `[port-rp-seq-pass]` is the one with `d=2065` (C: `d=2065` still counted at record time; GPU time is what changes).
- No crash / `VK_ERROR`. Later passes may get cheaper or costlier (depth buffer not written), so read the **target pass** time, not only frame GPU.

## Verdict criteria
- Fragment share ≈ A − B; vertex/draw share ≈ B. Linear check: C ≈ (A + B)/2 if cost is per draw.
- Lever pointed to: fragment-bound → MSAA / pixel-shader / depth-bandwidth options (visual trade-offs are separate runs per the user's priorities); vertex/draw-bound → draw batching, pipeline-change cost, vertex-shader translation cost.

## Build / verify (run exactly; stop if a step fails twice)
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
Success = no `error:` lines. Deploy per `.clinerules/20-build-deploy.md`; check `debug.graphics.gpu.profiler.perfetto` = 0 before each arm.

## Act report
- Files changed (reverted after the run, archived as `docs/history/probes/T-022_probe_geometry_pass.patch`): `src/graphics/vulkan/command_processor.cpp` (cvar, target pick in `RecordBegin`, target mark at guest-pass begin, empty scissor / skipped draw in `IssueDraw`, `[port-probe-geo]`), build tag `R103ai-probe-geo`.
- Build ok; deployed; arms `toohuman_065`–`067`, all FAST.
- Unexpected: the largest pass's ordinal among main-RT passes shifts between frames, so the probe hit it only in some frames (B ~17%, C ~38% of draws). Menus flickered from a stale target (user report).

## Review
Partial result in RUN_LOG Run 103ai: cost ∝ draws (n=3), fragment share ~13% (n=1). Needs a rerun with robust targeting, ideally as an in-launch A/B. Code reverted; Thor on `R103af-rpseq`.
