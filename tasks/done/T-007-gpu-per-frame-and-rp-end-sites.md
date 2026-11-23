# T-007: Per-frame GPU time on spike frames (H-PC1) + forced render-pass ends by call site (Run 103(b))

**Run:** Run 103s (instrumentation only, its own run)   **Type:** instrumentation
**Written by:** Claude Code, 2026-11-22   **Build tag:** `R103s-gpuframe`

## Goal
Two measurements in one instrumentation-only build. Neither changes rendering, and neither changes behavior: only GPU timestamp results we already read, plus counters.

**A. H-PC1 (per-frame GPU time).** After T-006 the idle segment still has isolated 67 ms guest frames, ~1 per 1.7 s (`[port-spike] dt=67.1–67.3ms`, `pso_new=0`, `io_reads` 0–2; `toohuman_021.log` 22:27:38–22:28:05). The user still sees "a hitch every few seconds".
- **Hypothesis H-PC1:** these frames are GPU-caused. Idle GPU averages 48.1 ms per frame against the 50 ms (3-vblank) budget, so a single frame whose GPU time goes over 50 ms slips to 4 vblanks.
- **Alternative H-PC1b:** GPU time is normal on those frames, but the submission reaches the GPU late (CP/guest side), seen as an idle gap on the GPU before the frame starts.
- **Alternative H-PC1c:** neither GPU time nor the gap changes; the slip comes from vblank/interrupt phase. Measured only by elimination here.
- **Measurement:** today `[port-perf] gpu=` is a 2 s average. One submission per frame (`sub=41(1.0/f)` in idle), so each submission's timestamp pair *is* that frame's GPU time. Tag each submission with its guest frame number and `dt`, and when its timestamps are read back:
  - log a `[port-spike-gpu]` line for frames with `dt > 60 ms`, giving GPU time for that frame and the two before it (the CP waits on earlier fences, so the cause may be frame −1 or −2), the GPU idle gap before each, and the frame's pass breakdown;
  - log a window line `[port-perf-gpuf]` with a per-frame GPU-time histogram and mean/max GPU time, previous-frame GPU time, and gap, split by `dt` band (≤55 / 55–75 / >75 ms).

**B. Run 103(b) forced render-pass ends by call site** (plan `docs/PLAN_THOR_30FPS_V2.md` row 103, audit item C2). `[port-perf-vk]` idle: `rp_end=82[barr=72 chg=10 oth=0]`. Run 102 combat: `ends=128 [force=110 unforced=17]`, `shmem=90`. We know how many ends happen, but not which code asks for them. Run 106 needs the top call site.
- **Measurement:** a thread-local "site" tag set in a tight scope around each of the ~25 `SubmitBarriers(true)` / `EndRenderPass()` / `SubmitBarriers(false)` call sites. `EndRenderPass()` counts each *actual* end (only when a render pass is open) under the current tag. The two direct render-target-change ends are counted as `rt_chg`. Log `[port-perf-rpend]` per frame. The site total must equal `rp_end` in `[port-perf-vk]` (cross-check).

## Files to read (only these ranges)
- `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp`: 145–184 (`GpuTimestampManager` members), 287–300 (`RecordBegin`), 368–445 (`OnSubmissionsCompleted`), 506–508 (statics), 563–574 (free functions), 3601–3672 (`SubmitBarriers`), 3700–3725 and 3776–3800 (`SubmitBarriersAndEnterRenderTargetCacheRenderPass` ×2), 3871–3891 (`EndRenderPass`), and every call site in the table below
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: 110–113 (extern decls), 422 (build tag), 1370–1378 (swap `dt_ms`), 1516 (`PortPerfLogGpuPasses` call)
- Call-site files: `vulkan/shared_memory.cpp`, `vulkan/texture_cache.cpp`, `vulkan/render_target_cache.cpp`, `vulkan/primitive_processor.cpp` (lines in the table)

Edit each file **from the bottom up** so the line numbers stay valid.

## Exact change A: per-frame GPU time (`librexgpu-xenos`)
A1. `vulkan/command_processor.cpp`, `GpuTimestampManager`:
- `Slot` gains `uint64_t frame = 0; float dt_ms = 0.0f;` (file-local struct in an anonymous namespace, not a header).
- New members: `uint64_t pending_frame = 0; float pending_dt_ms = 0.0f;`, `bool has_prev_end = false; uint64_t prev_end_tick = 0;` (separate from the span anchor, which resets each window), a 3-entry ring of the last harvested frame records, and the window accumulators below.
- `struct FrameRec { uint64_t frame; float dt, gpu, gap, rp, xfer, dump, cpy, tex; uint32_t subs; };`
A2. `RecordBegin` (~299): after `sub_count = 0;`, copy `pending_frame` / `pending_dt_ms` into the slot and set `pending_frame = 0`. The first submission after a swap mark is that frame's swap submission (`IssueSwap` → `EndSubmission(true)` runs right after the mark, with no draws in between). Mid-frame submissions stay unmarked (`frame=0`) and are counted as `unmarked`.
A3. `OnSubmissionsCompleted`, inside the existing `dur_ns` valid branch (~394): compute `gap` = GPU idle between the previous harvested submission's end (`prev_end_tick`) and this one's start, wraparound-safe the same way as the span code; 0 if they overlap. Then set `prev_end_tick = t1`. In the existing sub-range loop (~420–440), also add each sub-range's ms into `rec` (kind 0 → `rp`, plus `xfer` when `tag == 0xFFFFFFFE`; kind 1 `dump`, 2 `cpy`, 4 `tex`). `rec.subs = s.sub_count`. After the loop: if `s.frame != 0`, call `HarvestFrame(rec)`, else `++unmarked`.
A4. `HarvestFrame(rec)`: push into the 3-entry ring. Band `b = dt<=55 ? 0 : dt<=75 ? 1 : 2`. Accumulate per band: `n`, `gpu_sum`, `gpu_max`, `gap_sum`, and `prev_sum`/`prev_n` (GPU time of frame −1, only if the ring holds frame `rec.frame-1`). GPU histogram bins: ≤34, ≤45, ≤48, ≤50, ≤55, ≤67, >67 ms. If `dt > 60` and fewer than 10 spike lines were logged this window, log (a neighbor not in the ring prints `-1.0`):
```
[port-spike-gpu] frame={} dt={:.1f}ms | gpu[-2]={:.1f} gpu[-1]={:.1f} gpu[0]={:.1f}ms | gap[-1]={:.1f} gap[0]={:.1f}ms | f0: rp={:.1f} xfer={:.1f} dump={:.1f} cpy={:.1f} tex={:.1f} subs={}
```
otherwise `++suppressed`.
A5. New free functions next to `PortPerfLogGpuPasses` (~563–574):
- `void PortPerfGpuFrameMark(uint64_t frame, float dt_ms)` → sets `pending_frame`/`pending_dt_ms`.
- `void PortPerfLogGpuFrames()` → logs, then resets all window accumulators (band means = sum/n; 0.0 when n=0):
```
[port-perf-gpuf] frames={} unmarked={} | gpu<=34={} <=45={} <=48={} <=50={} <=55={} <=67={} >67={} | dt<=55 n={} gpu={:.1f} max={:.1f} prev={:.1f} gap={:.1f} | dt55-75 n={} gpu={:.1f} max={:.1f} prev={:.1f} gap={:.1f} | dt>75 n={} gpu={:.1f} max={:.1f} prev={:.1f} gap={:.1f} | spike_lines={} suppressed={}
```
Both no-ops if `!supported`.
A6. `src/graphics/command_processor.cpp`: declare both next to `PortPerfLogGpuPasses` (~112). Call `PortPerfGpuFrameMark(total_swap_count, dt_ms);` on the line after `frame_ms.push_back(dt_ms);` (~1377). Call `PortPerfLogGpuFrames();` on the line after `PortPerfLogGpuPasses(f_count);` (~1516).

Thread note (code reading, to check during review): the swap handler, `EndSubmission`/`RecordBegin`, `OnSubmissionsCompleted` and the window log all run on the CP thread, so plain members are enough, like the existing `kind_ns_sum`.

## Exact change B: render-pass ends by call site (`librexgpu-xenos`)
B1. New private header `src/graphics/vulkan/port_rp_site.h` (under `src/`, not `include/`; not shared with `toohuman`): an enum `PortRpSite : uint8_t` with the sites below plus `kRpSiteCount`, `uint8_t PortRpSiteExchange(uint8_t site);`, and an RAII `PortRpSiteScope` (constructor exchanges in the site, destructor restores the previous one, so nesting is safe).
B2. `vulkan/command_processor.cpp`: `static thread_local uint8_t s_rp_site = 0;` next to `s_render_pass_end_reason` (~508), `std::atomic<uint64_t> s_rp_end_site[kRpSiteCount]`, the `PortRpSiteExchange` definition, and `void PortPerfLogRpEndSites(float f_count)`. In `EndRenderPass()` (~3876), after the `!in_render_pass_` early return, add `s_rp_end_site[s_rp_site].fetch_add(1, relaxed)`. At both `++g_port_perf_vk_rp_end_change;` lines (~3719, ~3797), also add one to `s_rp_end_site[kRpSiteRtChange]`.
B3. Wrap each call site in its own braces so the tag covers only that call: `{ PortRpSiteScope port_rp_site(kRpSiteX); SubmitBarriers(true); }`.

| Site name (log key) | Call sites |
|---|---|
| `shm_up` | `shared_memory.cpp:283` (`UploadRanges`) |
| `tex_load` | `texture_cache.cpp:1623, 1725, 1759` (`LoadTextureDataFromResidentMemoryImpl`) |
| `tex_bsub` | `texture_cache.cpp:516` (`BeginSubmission`) |
| `res_cpy` | `render_target_cache.cpp:1537` (`Resolve`, copy) |
| `res_clr` | `render_target_cache.cpp:1599, 1621` (`Resolve`, depth/color clear) |
| `xfer_dst` | `render_target_cache.cpp:4929` (`PerformTransfersAndResolveClears`, host depth store) |
| `dump` | `render_target_cache.cpp:6384` (`DumpRenderTargets`) |
| `dma_idx` | `command_processor.cpp:4751` (`IssueDraw`, guest-DMA index snapshot) |
| `memexp` | `command_processor.cpp:4932, 5057` (memexport readback paths) |
| `rb_res` | `command_processor.cpp:5307, 5365` (`IssueCopy_ReadbackResolvePath`) |
| `swap` | `command_processor.cpp:3111, 3169, 3234, 3387` (`IssueSwap`) |
| `occl` | `command_processor.cpp:5579, 5604` (occlusion query begin/end) |
| `end_sub` | `command_processor.cpp:6093, 6153` (`EndSubmission`) |
| `prim_bsub` | `primitive_processor.cpp:117` (`BeginSubmission`) |
| `rt_bar` | `command_processor.cpp:3702, 3780` (`SubmitBarriers(false)` in `SubmitBarriersAndEnterRenderTargetCacheRenderPass`; these are the "unforced" ends) |
| `rt_chg` | the two direct change ends (B2) |
| `oth` | anything untagged (should be 0; if not, a site is missing) |

B4. `src/graphics/command_processor.cpp`: declare `PortPerfLogRpEndSites` (~112) and call it on the line after the new `PortPerfLogGpuFrames();`. Log, per frame (float, one decimal, so small counts don't round to 0):
```
[port-perf-rpend] sum={:.1f}/f | shm_up={:.1f} tex_load={:.1f} tex_bsub={:.1f} res_cpy={:.1f} res_clr={:.1f} xfer_dst={:.1f} dump={:.1f} dma_idx={:.1f} memexp={:.1f} rb_res={:.1f} swap={:.1f} occl={:.1f} end_sub={:.1f} prim_bsub={:.1f} rt_bar={:.1f} rt_chg={:.1f} oth={:.1f}
```
B5. Build tag line 422: `R103r-presentq` → `R103s-gpuframe`.

Constraints:
- New state only in file-`static` / `thread_local` variables or the file-local `GpuTimestampManager`. No change to anything under `include/`.
- No cvar, no change to barriers, render passes or submissions. Scoped tags and counters only.

## Do not touch
- `port/generated/**`, `port/toohuman_manifest.toml`, anything under `sdk/rexglue-sdk/include/`
- `kMaxSubRangesPerSlot` (see known limit), the existing `[port-perf]`, `[port-perf-vk]`, `[port-perf-barr]`, `[port-perf-gpu-passes]` lines (kept for comparison with earlier runs)

## Known limit (stated up front)
`kMaxSubRangesPerSlot = 128`. Idle already uses ~126 sub-ranges per frame (`rp#78 dump#17 cpy#16 tex#14 oth#1`), and combat has more render passes, so the pass breakdown (`f0: rp= … tex=`) can be truncated. `subs=128` in a spike line flags that. The frame-level `gpu[...]` and `gap[...]` values use the slot's begin/end timestamps and are not affected. Raising the cap would change the existing `[port-perf-gpu-passes]` numbers, so that is a separate card if needed.

## Build / verify
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -c "port-spike-gpu\|port-perf-gpuf\|port-perf-rpend\|R103s-gpuframe"   # expect 4
git -C sdk/rexglue-sdk diff --stat   # only src/graphics/** files plus the new header
```
Then deploy per `.clinerules/20-build-deploy.md` (copy, `cmp`, Gradle, `adb install -r`, check the APK libs).

**Smoke check (menus):** `[port-build] build_tag=R103s-gpuframe`; `[port-perf-gpuf]` prints with `unmarked=0` and band-0 `gpu` within ~0.5 ms of `[port-perf] gpu=` (both are per-frame GPU time); `[port-perf-rpend] sum` equals `rp_end` from `[port-perf-vk]` for the same window, `oth=0.0`; no `Failed to open`, no `VK_ERROR`.

## Run 103s benchmark and how to read it
Same save and segments as Run 103r (cutscene, bridge idle 4,305 d/f, combat). Matched-scene check: idle p50/gpu within 1 ms of Run 103r (49.9 / 48.1).

| Result in idle (`[port-perf-gpuf]` + `[port-spike-gpu]`) | Verdict | Next |
|---|---|---|
| 67 ms frames have `gpu[0]` or `gpu[-1]` > 50 ms, while ≤55 ms frames stay < 50 ms | **H-PC1 confirmed** | GPU margin: Run 105 (`xfer`) / 106 (render passes, using B's top site) |
| `gpu` on 67 ms frames ≈ the ≤55 band (< 50 ms) but `gap[0]` > ~10 ms | H-PC1 rejected, **H-PC1b**: submission arrives late | CP/guest timeline on spike frames (new card) |
| Neither GPU time nor gap differs | H-PC1 and H-PC1b rejected; H-PC1c (vblank/interrupt phase) is what's left | Interrupt/vblank timing card |
| The pass breakdown on spike frames shows one component growing (e.g. `xfer` or `rp`) | Names the GPU sub-target | Feeds 105 vs 106 order |

For B: rank the sites by count per frame in idle and combat. Combat is expected to differ from idle (Run 102: `shmem=90` in combat). If `sum` ≠ `rp_end` or `oth` > 0, a call site was missed. Fix the tagging before using the numbers.

## Act report (filled in after the edit)
- Files changed:
- Commands run + last lines of output:
- Anything unexpected:

### Filled in (Claude Code, 2026-11-22)
- Files changed: `src/graphics/command_processor.cpp` (decls, frame mark, two log calls, build tag), `src/graphics/vulkan/command_processor.cpp` (GpuTimestampManager frame records + logs, site statics/counters, `EndRenderPass` count, 2 `rt_chg` + 2 `rt_bar` sites, 13 call sites), new `src/graphics/vulkan/port_rp_site.h`, and call sites in `shared_memory.cpp` (1), `render_target_cache.cpp` (5), `texture_cache.cpp` (4), `primitive_processor.cpp` (1). 25 tagged call sites in total.
- Build: `cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8` linked `librexgpu-xenos.so` with no errors; `strings | grep -c` for the 4 markers = 4.
- Review: every call site is wrapped as `{ PortRpSiteScope …; <same statement>; }`, which is still one statement inside unbraced `if`s. Nothing under `include/` changed. The unmarked count covers only valid timestamp pairs. Not yet run on the device.
- Unexpected: none. SDK commit `ad7e186`.

## Review
APPROVED. Matches the card; instrumentation only. Deploy and smoke check are Run 103s.
