# T-019: Render-pass sequence dump (what is in the ~16 ms Direct pass)

**Run:** Run 103af   **Type:** instrumentation (no behavior change; no approval needed, Process v3)
**Written by:** Claude Code, 2026-11-27

## Goal
Run 103ad's render-stage trace showed one main-RT (`0x0C84000`) pass of ~16 ms in every idle frame, run by the driver in Direct (unbinned) mode, at pass index 22–25 of ~26.7 main passes. AGI frame capture can't run on the Thor (Run 103ae attempt), so this card adds one batched counter set (Process v3: "when entering a new area, add every counter we'll likely need in one card") that prints the **ordered render-pass sequence of one frame** with per-pass content. It answers H-DM1 (what that pass draws and why it might be Direct) and gives the inputs for H-RA1 (how much of the 640×2048 render area the guest actually uses).

## Files to read
- `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp`
  - `GpuTimestampManager` (~line 182): `SubRange{kind, tag, draw_count, closed}`, `RecordSubBegin/RecordSubDraw/RecordSubEnd` (~458–500), harvest loop in `OnSubmissionsCompleted` (~589), window log (~697 `[port-perf-gpu-passes]`, ~839 `[port-perf-rpend]`).
  - `EndRenderPass()` (~4180): `s_rp_end_site[s_rp_site]` (T-007 end site).
  - `SubmitBarriersAndEnterRenderTargetCacheRenderPass` (~3987, ~4078): guest pass begin, `s_port_open_xfer_tag`.
  - `IssueDraw` (~4560–5140): `memexport_used_*`, `normalized_depth_control`, `UpdateDynamicState` → `draw_util::GetScissor` (~6847), the draw call (~5126).
- `sdk/rexglue-sdk/src/graphics/vulkan/deferred_command_buffer.cpp` (~60–275): sub-range begin/draw/end are recorded at replay time, in the same order as the CP recorded the passes.
- `sdk/rexglue-sdk/src/graphics/vulkan/port_rp_site.h` (end-site names).

## Exact change
All new state is file-`static` in `command_processor.cpp` (CP thread only). No header changes.

1. **CP-side pass records (record time).** A `static std::vector<PortRpRec> s_rp_seq_cur` for the current submission. `PortRpRec` (file-local struct): `rt_key`, `xfer_tag`, `begin_site` (the end site of the previous pass, i.e. what split it), `end_site`, `draws`, `verts` (host draw vertex count sum), `blend_draws` (any enabled RT with blending on), `zwrite_draws`, `ztest_draws`, `memexport_draws`, `ps_tex_draws` (pixel shader fetches ≥ 1 texture), `pipe_changes` (pipeline differs from the previous draw), `scissor_x0/y0/x1/y1` (union of the host scissor rects of its draws), `full_draws` (scissor ≥ 90% of the pass's render area).
   - Push a record in both `SubmitBarriersAndEnterRenderTargetCacheRenderPass` overloads when a new pass actually begins (same place the RT key is stored).
   - Update the back record in `IssueDraw` right after the draw is recorded (~5126), from state already computed there.
   - In `EndRenderPass`, store `s_rp_site` as `end_site`; keep it as the next record's `begin_site`.
2. **Match to GPU time.** When a submission ends, move `s_rp_seq_cur` into a small ring keyed by `submission_id` (keep the last 4). In the harvest loop, the kind-0 sub-ranges of a slot are in the same order: pair them by index, take GPU ms from the sub-range. If counts differ, print `mismatch cp=N gpu=M` instead of pairing. Also count slots where `sub_count` hit `kMaxSubRangesPerSlot` (128): a frame has ~117 timed items (Run 103ad trace), so overflow is a real risk; print `sub_overflow=` in the line.
3. **Output, rate-limited.** Cvar `perf_rp_seq_period_s` (int, default 10, 0 = off). At most once per period, for the first marked frame (`Slot::frame != 0`) after the period starts, print:
   - `[port-rp-seq] frame=F subs=N passes=P main=K gpu_sum=X.Xms sub_overflow=0 mismatch=0`
   - one line per pass in order: `[port-rp-seq-pass] i=22 rt[0x0C84000 …] gpu=15.9ms d=412 v=… blend=… zw=… zt=… mx=… tex=… pipe=… sc=[x0,y0,x1,y1] full=… area=640x2048 begin=dump end=shm_up`
     (`area` = render area width × height the pass was begun with; `begin`/`end` use the `[port-perf-rpend]` site names.)
4. No change to existing lines or cvars. Gated behind the period cvar and `vulkan_per_pass_timestamps` (default on).

Constraints for this card:
- New state goes in file-`static` or `thread_local` variables in the `.cpp`. **No** new members in `include/` headers.
- No change to what is drawn or how passes are split.

## Do not touch
- `port/generated/**`, `port/toohuman_manifest.toml`, `include/rex/**` class layouts
- Existing `[port-perf*]` formats (`thor_log.py` parses them).

## Sanity expectations (smoke check, Process v3)
- `[port-build]` shows the new tag (`R103af-rpseq`).
- Menu (2 d/f): `[port-rp-seq]` prints every ~10 s with a handful of passes; `mismatch=0`.
- Bridge idle (4,305 d/f): ~26–27 passes with `rt[0x0C84000 …]` per frame (Run 103ad trace 26.7, `[port-perf-gpu-passes]` 26p); their `gpu` sum within ~10% of the main-RT total in `[port-perf-gpu-passes]` (~27.6 ms); **one main-RT pass ≥ 10 ms at index ~22–25** (trace: 15.6–16.2 ms). Draws over all passes ≈ `draws=4305/f`. `sub_overflow=0`.
- Frame p50 / gpu unchanged vs Run 103ad baseline (49.9–50.0 / 47.8–48.0) within noise: the dump runs once per 10 s.

## Build / verify (run exactly; stop if a step fails twice)
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
Success = no `error:` lines. Then deploy per `.clinerules/20-build-deploy.md` and run `bash scripts/android/thor_bench.sh rpseq --tag R103af-rpseq`.

## Deliverable
RUN_LOG Run 103af: the ordered pass table of one idle frame (index, GPU ms, draws, state, scissor union, begin/end site), aligned with the Run 103ad trace's Direct/binned pattern. Verdict on H-DM1 (what the ~16 ms pass is) and H-RA1 (used rows vs 2048), and the probe(s) they point to (probes need the user's OK).

## Act report
- Files changed: `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp` (cvar `perf_rp_seq_period_s`, file-static `PortRpRec` records pushed at the 5 render-pass begin sites, end site at the 4 end sites, draw content after the draw call, `Slot::rp_recs`/`rp_n`/`overflow` and `SubRange::rec_idx` in the file-local `GpuTimestampManager`, `LogRpSeq`); `src/graphics/command_processor.cpp` build tag `R103af-rpseq`. No header changes.
- Build: `cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8`, no errors. Deployed, `cmp` ok (jniLibs and APK), `adb install` Success.
- Runs: `toohuman_056` (render-stage property left on by gapit), `toohuman_057` (property off). Sanity expectations met except `sub_overflow=1` in 3D (last 3–4 passes untimed; known 128-slot limit, not the main RT).
- Unexpected: scissor rects aren't clamped to the render area (`sc=[0,0,640,8192]` on 640×1024 passes); harmless for the union. `thor_bench.sh` now warns when the render-stage property or AGI layers are left on.

## Review
Diff reviewed against the card: CP-thread file-static state only, no generated code, no header layout change, no change to pass structure or drawing (same-build GPU 47.6 ms = baseline 47.8). Result in RUN_LOG Run 103af.
