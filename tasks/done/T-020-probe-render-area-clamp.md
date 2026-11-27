# T-020 (probe P1): clamp guest render-pass render area to the drawn rectangle

**Run:** Run 103ag   **Type:** **probe** (behavior change, cvar-gated, default off; user approved writing it 2026-11-27). Build tag `R103ag-probe-ra`.
**Written by:** Claude Code, 2026-11-27

## Goal
Run 103af: every main-RT (`0x0C84000`, 640×2048 2x) pass is begun with `renderArea = framebuffer->host_extent` (640×2048), but all its draws stay inside 640×720 (scissor union). The driver bins that full area (13 bins, Run 103ad trace) and runs the main geometry pass (2,065 draws, 1.29 M vertices, ~16 ms) in Direct mode.
- **H-RA1:** a render area equal to the drawn rectangle (~640×720) cuts bins per main-RT pass (13 → ~5) and binning time (5.2 ms/f total in Run 103ad).
- **H-DM1b:** with fewer bins the driver runs the ~16 ms geometry pass binned, and it gets cheaper.
This probe measures the ceiling of both. Hypothesis (not measured): it is visually invariant, because Vulkan only touches the render area and every guest draw in the pass is inside it (attachments use LOAD/STORE). That is exactly what the visual check has to show before it could be promoted to a real change (a separate card).

## Files to read
- `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp`: `SubmitBarriersAndEnterRenderTargetCacheRenderPass` (guest overload, `rendering_info.renderArea.extent = framebuffer->host_extent`, ~4180; the code carries `TODO(Triang3l): Actual dirty width / height in the deferred command buffer`), `EndRenderPass` and the two `rt_chg` end sites (T-019 `PortRpSeqEnd` calls), the T-019 draw hook (scissor = `dynamic_scissor_`), `LogRpSeq`.
- `sdk/rexglue-sdk/src/graphics/vulkan/deferred_command_buffer.cpp`: `CmdVkBeginRendering` (writes `ArgsVkBeginRendering`, incl. `render_area`, into `command_stream_`), replay of `kVkBeginRendering` (uses `args.render_area`).

## Exact change
1. **Cvar** in `command_processor.cpp`: `REXCVAR_DEFINE_BOOL(probe_render_area_clamp, false, "GPU/Vulkan", "T-020 probe: shrink a guest render pass's render area to the union of its draws' scissors when the pass ends")`.
2. **Remember where the begin args live** (no header change): in `deferred_command_buffer.cpp`, file-static `std::vector<uintmax_t>* s_port_ra_stream = nullptr; size_t s_port_ra_offset = SIZE_MAX;`. In `DeferredCommandBuffer::CmdVkBeginRendering`, after `WriteCommand`, store `s_port_ra_stream = &command_stream_` and the args' offset in elements from `command_stream_.data()`. In `Reset()`, set the offset to `SIZE_MAX`. Add a free function in the same file, declared `extern` in `command_processor.cpp` like the existing `PortPerfGpu*` hooks:
   `bool PortPatchLastBeginRenderingArea(const VkRect2D& area)`: if the offset is valid, rewrite `ArgsVkBeginRendering::render_area` at that offset; return true. (The vector may reallocate between begin and end, so only the offset is stored.)
3. **Track the drawn rectangle per open guest pass** (`command_processor.cpp`, file-static): `s_ra_open` (bool, set only in the guest overload when it begins a dynamic-rendering pass and the cvar is on), `s_ra_x0/y0/x1/y1`, `s_ra_draws`, the pass's `host_extent`. In the draw hook (same place as T-019), if `s_ra_open`, grow the rectangle with `dynamic_scissor_`. Transfer passes (the other overload) set `s_ra_open = false`, and guest draws that land in a reused transfer pass (`s_port_open_xfer_tag != 0`) are not counted. So transfer passes, and the depth pre-pass inside the reused transfer pass (H-XF1), keep their full area.
4. **Patch at pass end:** at every guest-pass end (`EndRenderPass`, both `rt_chg` ends) when `s_ra_open && s_ra_draws > 0`: clamp the rectangle to `[0, host_extent]`, align x1/y1 up to 32 px (offset stays 0,0), call `PortPatchLastBeginRenderingArea`, then `s_ra_open = false`. Passes with 0 draws keep the full area.
5. **Counters:** `[port-probe-ra] clamp=1 passes=N/f patched=N/f rows_before=… rows_after=…/pass` once per window. Also, T-019 `[port-rp-seq-pass]` `area=` prints the patched area (update the record at patch time).
6. The non-dynamic-rendering path (`VkRenderPass`) is not touched (Android uses dynamic rendering).

## Do not touch
- `port/generated/**`, `port/toohuman_manifest.toml`, `include/rex/**` (no header changes at all).
- Transfer passes, swap pass, scissor or viewport values, attachment load/store ops.

## Measurement plan (Process v3: automated, probe-labeled)
Same build `R103ag-probe-ra`, three launches with `thor_bench.sh` (`--toml` sets the cvar for one launch, restored after):
| Arm | `probe_render_area_clamp` | render-stage property | Purpose |
|---|---|---|---|
| A | false | 0 | clean baseline on this build (expect = Run 103af `toohuman_057`: gpu 47.6) |
| B | true | 0 | clean GPU / frame time; bridge screenshot for the visual check |
| C | true | 1, 10 s trace at idle | bins and Direct/binned mode per pass; compare with the Run 103ad trace (probe off) |

## Sanity expectations (smoke check)
- `[port-build] build_tag=R103ag-probe-ra`.
- Arm A: `[port-probe-ra]` absent or `clamp=0`; `[port-rp-seq-pass]` main-RT `area=640x2048`.
- Arm B/C: main-RT passes print `area=640x736` (720 aligned up to 32); transfer passes still 640×2048 (or their own size); `patched` ≈ guest passes with draws (~60/f in idle).
- Arm C trace: main-RT HW Viz Binning passes show fewer than 13 bins.

## Verdict criteria
- **Ceiling:** idle GPU (Arm B vs A, window medians) and main-RT GPU (`[port-rp-seq]` `main_gpu`); trace bins and the big pass's mode (Arm C vs Run 103ad).
- **Visuals:** Arm B bridge screenshot vs Arm A (same camera; the idle scene animates slightly). Any missing geometry, garbage below row 720, or flicker → the hypothesis of invariance is wrong; note it, don't ship.
- If the gain is real and visuals are identical: a separate card makes it a normal (non-probe) change with its own A/B and a user playtest checkpoint.

## Build / verify (run exactly; stop if a step fails twice)
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
Success = no `error:` lines. Deploy per `.clinerules/20-build-deploy.md`; `adb shell setprop debug.graphics.gpu.profiler.perfetto 0` before Arms A/B.

## Act report
- Files changed (reverted after the run, archived as `docs/history/probes/T-020_probe_render_area_clamp.patch`): `src/graphics/vulkan/command_processor.cpp` (cvar, `s_ra_*` state, `PortRaEnd` at the guest end sites, rectangle in the draw hook, `[port-probe-ra]`), `src/graphics/vulkan/deferred_command_buffer.cpp` (`PortPatchLastBeginRenderingArea`, offset of the last `render_area`), build tag `R103ag-probe-ra`. No header changes.
- Build ok; deployed and `cmp` ok; three automated arms (`toohuman_058`–`060`).
- Unexpected: the driver keeps 13 bins with the smaller render area.

## Review
Probe result in RUN_LOG Run 103ag: H-RA1 rejected, no GPU change, visuals identical. Code reverted; Thor back on `R103af-rpseq`.
