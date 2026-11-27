# T-018: AGI GPU capture of bridge idle (Process v3 step 3)

**Run:** Run 103ad (capture, no code change)   **Type:** build/infra + measurement (behavior unchanged; no approval needed)
**Written by:** Claude Code, 2026-11-27

## Goal
Take one Android GPU Inspector (AGI) capture of bridge idle (4,305 d/f) on build `R103ac2-pcache` to answer:
1. **Why is the main 2x RT `0x0C84000` split into 26 passes in idle (55 in combat)?** What sits between consecutive passes (buffer copies from `shm_up`, barriers, EDRAM dumps, texture loads), and what each break costs in load/store traffic on the tiler.
2. **Ranking of GPU levers (48 ms in idle, need ≤ 30 ms):** per-pass GPU time, load/store ops, binning vs. rendering time, shader-ALU vs. texture vs. memory bound, for the main RT, `xfer` (4.9 ms), resolves/dumps, the depth pass `0x06842E0` (2.7 ms), post-processing.

Our counters (`[port-perf-gpu-passes]`, `[port-perf-rpend]`) stay the A/B reference. AGI is for the "why".

## What is known going in (from logs)
- Run 103s idle: `[port-perf-rpend] sum=81.0/f | shm_up=37.0 … dump=16.0 … rt_bar=13.0 rt_chg=10.0`; main RT `27.69ms(26p/3231d)`.
- Run 103s combat: `shm_up=75.5`, main RT `36.39ms(55p/3403d)`.
- Device: `graphics.gpu.profiler.support=true`, Android 13 (API 33), Adreno 740, driver 512.676 (`0x802A4035`, build Dec 2023, updatable package `com.qualcomm.qti.gpudrivers.kalama.api33`). APK is `DEBUGGABLE`.
- Renderer: Vulkan 1.3, `VK_KHR_dynamic_rendering` on by default (`vulkan_dynamic_rendering = true`); device extensions `EXT_robustness2`, `EXT_custom_border_color`, `EXT_shader_stencil_export`; instance `EXT_debug_utils`.

## Procedure
**User (Mac):** install AGI from https://developer.android.com/agi (latest release, macOS build), open it, pick the Thor (`3767dd3c`), let it run its device validation.

**Capture A — System Profiler (Perfetto trace, lower risk, do first):**
1. Agent: `bash scripts/android/thor_bench.sh agi_sys --tag R103ac2-pcache --no-launch --idle 600`
2. User in AGI: Capture System Profile → app `com.toohuman.recomp` (activity `org.libsdl.app.SDLActivity`), GPU counters on (default set), GPU render stages on, duration 10 s, trigger manual. Start the app from AGI.
3. Agent's script drives intro skip → attract → Continue Campaign, and prints `bridge idle from …`. User then starts the 10 s trace. When done, stop the app from AGI (the script sees it exit, pulls the log and restores the save).

**Capture B — Frame Profiler (one frame, full API stream):** same as A with `--idle 900`, but Capture Vulkan frame, start frame **manual**, 1 frame. On bridge idle, trigger the capture; AGI then replays it for the profile (can take minutes; the 512 MB shared-memory buffer is in the state).

## Sanity expectations (smoke check)
- `[port-build] build_tag=R103ac2-pcache` in the new log; `[port-pso-cache] load=… ok` (cache still used under AGI's layer). If AGI adds driver overhead, pipeline creation may be slower; record it.
- Log `draws=…(4305/f)` windows before the capture; p50 near 50 ms without the trace running (AGI layer cost shows up as gpu/CP delta; record it).
- System trace: GPU render stages show ~80 render passes per frame (our `rp_beg` 81–82); about 26 of them on a 2x-MSAA target matching `0x0C84000`'s size.
- Frame capture: ~4,300 draw calls and ~80 `vkCmdBeginRendering` in the captured frame.

## Risks
- Hypothesis: AGI's frame capture may not support dynamic rendering or `EXT_custom_border_color` / `EXT_robustness2` on this version. Symptoms: crash at startup under the layer, missing render stages, or a broken replay. Fallback for B only: `--toml "vulkan_dynamic_rendering = false"` (changes pass objects but not pass boundaries; note it in the RUN_LOG). Capture A should not depend on this.
- The bench script holds bridge idle up to `--idle` seconds, then force-stops; long replays happen on the Mac after capture, so that's fine.

## Deliverable
RUN_LOG Run 103ad: a table per capture (pass, GPU time, draws, load/store, binning/render, bound-by), the list of what separates consecutive `0x0C84000` passes, and a ranked lever list (Hypotheses to test with Process v3 step 6 probes).

## Act report
- Files changed: `scripts/android/thor_bench.sh` (new `--no-launch` mode: wait for an external launch, hold idle until exit or `--idle` s). `bash -n` ok; not yet run on the device.
- Run 2026-11-27 (Run 103ad): AGI System Profile failed 5× (`traced_probes` crash-loop on the Thor's kernel; see RUN_LOG). Workaround: driver render stages via `setprop debug.graphics.gpu.profiler.perfetto 1` + our own `perfetto` config (`scripts/android/perfetto/`), queried with `gapit perfetto -mode interactive`. Sanity expectations met: `[port-build] build_tag=R103ac2-pcache`, `[port-pso-cache] load=… ok`, ~26.7 main-RT passes/frame in the trace vs 26 in `[port-perf-gpu-passes]`, 190 frames in 10 s.
- Not done: AGI Frame Profiler capture (single frame, API stream); combat capture.

## Review
Measurement card; deliverable (per-pass table, what splits the main RT, ranked levers) is in RUN_LOG Run 103ad. Main finding: one Direct-mode main-RT pass ≈ 16 ms in every frame (H-DM1).
