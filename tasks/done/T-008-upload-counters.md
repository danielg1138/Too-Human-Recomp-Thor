# T-008: Shared-memory upload and index-conversion counters (Run 103(c))

**Run:** Run 103t (instrumentation only, its own run)   **Type:** instrumentation
**Written by:** Claude Code, 2026-11-22   **Build tag:** `R103t-upload`

## Goal
Run 103s located three problems that all point at the same CP code. This card times that code and splits blocked time from on-CPU time.
1. **Attract → main-menu stutter** (`toohuman_022.log` 22:55:02–22:55:11): frames 566–882 ms with the GPU idle (gap 663 ms). CP `busy=512.9` ms/frame, mostly `bind` 224.8 + `prim` 153.9 + `res` 81.0, yet the `GPU Commands` thread was only 24.1% CPU in that window. The ~30 following frames (130–320 ms) read 0.4–1.5 MB of files each.
2. **Combat long frames** (>75 ms, 33 of 1,009): GPU time normal, GPU idle gap 55 ms, so the CP submits late (H-P2').
3. **Top render-pass end site** is `shm_up` (`VulkanSharedMemory::UploadRanges`): 38 of 82 ends/frame idle, 55 of 107 combat.

**What `bind` and `prim` contain (code reading):** `prim` wraps `PrimitiveProcessor::Process`, which converts indices for fans/loops/quads (`primitive_processor.cpp` ~641–905, with a per-frame `CacheTransaction`) and calls `SharedMemory::RequestRange` for guest-DMA index buffers (~914). `bind` wraps viewport/constant setup, `UpdateBindings` and `RequestRange` for each vertex fetch not yet in sync (`vulkan/command_processor.cpp` ~4903). `RequestRanges` (`shared_memory.cpp` 340–468) takes `global_critical_region_`. That is one process-wide `std::recursive_mutex` (`src/core/mutex.cpp:16`, used by 23 source files including the kernel HLE). When pages are invalid, it calls `UploadRanges`. That gets upload buffers (`RequestPartial`), copies the pages (`memcpy`), and calls `MakeRangeValid`, which takes the global lock again and calls `Memory::EnablePhysicalMemoryAccessCallbacks`, which re-protects host pages (`xmemory.cpp` ~2113, under the global lock again).

**Hypotheses (one measurement separates them):**
- *H-UP1:* the CP is blocked waiting for `global_critical_region` while guest threads hold it (file I/O, memory callbacks).
- *H-UP2:* the CP is blocked in the page re-protect call inside `EnablePhysicalMemoryAccessCallbacks` (syscall / kernel mm lock), not on our mutex.
- *H-UP3:* `RequestPartial` waits for or allocates upload buffers.
- *H-UP4:* real CPU work: large `memcpy` uploads or index conversion. This would show `cp_cpu ≈ dt` on spike frames, which the 24% figure argues against.
- If none of these covers `bind` + `prim`, the time is elsewhere in `bind` (for example `UpdateBindings`), and the next card splits `bind`.

## Files to read (only these ranges)
- `sdk/rexglue-sdk/src/graphics/shared_memory.cpp`: 283–312 (`MakeRangeValid`), 340–475 (`RequestRanges`, `RequestRange`)
- `sdk/rexglue-sdk/src/graphics/vulkan/shared_memory.cpp`: 271–337 (`UploadRanges`)
- `sdk/rexglue-sdk/src/graphics/primitive_processor.cpp`: 636–925 (conversion + index `RequestRange`)
- `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp`: ~4895–4940 (vertex / memexport `RequestRange`)
- `sdk/rexglue-sdk/src/graphics/pipeline/texture/cache.cpp`: 576, 895 (texture `RequestRanges`)
- `sdk/rexglue-sdk/src/graphics/vulkan/render_target_cache.cpp`: 1473 (resolve destination `RequestRange`)
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: ~112 (decls), 422 (build tag), 1370–1410 (swap handler, `[port-spike]`), ~1518 (window log calls)

Edit each file from the bottom up.

## Exact change
1. **New private header `src/graphics/port_upload_stats.h`** (under `src/`, not `include/`):
   - `enum PortShmCaller : uint8_t { kShmCallerOther = 0, kShmCallerIndex, kShmCallerVertex, kShmCallerTexture, kShmCallerMemexport, kShmCallerResolve, kShmCallerCount };`
   - `uint8_t PortShmCallerExchange(uint8_t)` and an RAII `PortShmCallerScope`, the same pattern as `port_rp_site.h`.
   - `struct PortUploadStats` holding relaxed `std::atomic<uint64_t>` counters (below), and `extern PortUploadStats g_port_up;`.
   - `inline uint64_t PortNowNs()` (steady_clock) and `inline uint64_t PortThreadCpuNs()` (`clock_gettime(CLOCK_THREAD_CPUTIME_ID)`; returns 0 where unavailable).
2. **Define** `g_port_up` and the caller `thread_local` in `src/graphics/shared_memory.cpp`.
3. **`SharedMemory::RequestRanges`** (all timing only when `gpu_coarse_timers` is on):
   - On entry: `++req_calls[caller]`, `req_bytes[caller] += sum of lengths`. Time the whole call in `req_ns[caller]` (wall).
   - Around `EnsureHostGpuMemoryAllocated`: `ensure_ns`.
   - Around `global_critical_region_.Acquire()` (~401): `lockw_ns` (+ `lockw_max_ns`, `lockw_slow` > 1 ms).
4. **`VulkanSharedMemory::UploadRanges`:** at entry and exit, read wall and thread CPU → `up_calls`, `up_ns`, `up_cpu_ns`, `up_bytes` (+ per caller `up_bytes[caller]`). Inside the loop, wall-time `RequestPartial` → `pool_ns`, the `memcpy` → `copy_ns`, `MakeRangeValid` → `valid_ns`.
5. **`SharedMemory::MakeRangeValid`:** wall-time its lock acquisition into `lockw_ns` too (same counters, so `lockw` is the total CP wait on the global lock in shared memory). Wall-time the `EnablePhysicalMemoryAccessCallbacks` call → `watch_ns`, `watch_calls`.
6. **Caller tags**, each a braced `PortShmCallerScope` around the one call: `primitive_processor.cpp:914` → `Index`; `vulkan/command_processor.cpp:4903` → `Vertex`; `4921`, `4933` → `Memexport`; `texture/cache.cpp:576`, `895` → `Texture`; `vulkan/render_target_cache.cpp:1473` → `Resolve`.
7. **`PrimitiveProcessor::Process`:** in the convert branch (the `else` after `GetFoundResult()`, ~646–905): `++conv_calls`, `conv_indices += guest_draw_vertex_count`, wall `conv_ns`. Count cache hits (`GetFoundResult()` true) → `conv_cache_hit`.
8. **Per-frame CP CPU time:** in the swap handler (CP thread), read `PortThreadCpuNs()` once per frame. Store the delta as this frame's `cp_cpu`, and add it to `cp_cpu_ns` for the window.
9. **`[port-spike]`** (~1398): append, from per-frame deltas of the same counters (snapshotted like `last_frame_io_reads`):
   ` | cp_cpu={:.1f}ms up#={} up={}KB up_ms={:.1f} lockw={:.1f}ms watch={:.1f}ms pool={:.1f}ms conv#={}`
   Appending keeps `thor_log.py` parsing intact (it reads `key=value`).
10. **New window line** `void PortPerfLogUploads(float f_count)` in `shared_memory.cpp`, called after `PortPerfLogRpEndSites(f_count);`, per frame:
```
[port-perf-up] cp_cpu={:.1f}ms | req#={:.0f} req={:.1f}ms ensure={:.1f}ms lockw={:.2f}ms(max={:.1f} slow#{}) | up#={:.1f} up={:.0f}KB up={:.2f}ms cpu={:.2f}ms [pool={:.2f} copy={:.2f} valid={:.2f}] watch={:.2f}ms(#{:.1f}) | by caller req#/KB/up_KB/ms: idx={:.0f}/{:.0f}/{:.0f}/{:.2f} vtx=… tex=… mexp=… res=… oth=… | conv#={:.1f} idx={:.0f} conv={:.2f}ms hit={:.1f}
```
`max`/`slow#` are window values; everything else is per frame.
11. Build tag line 422: `R103s-gpuframe` → `R103t-upload`.

Constraints:
- State only in file-`static` / `thread_local` / the new private header. Nothing under `include/` changes; no class member changes.
- No cvar. All timing is gated on `REXCVAR_GET(gpu_coarse_timers)` (already on for the Thor). The thread CPU clock (a syscall on arm64) is read only once per `UploadRanges` call and once per frame, never per `RequestRange`.

## Do not touch
- `port/generated/**`, `port/toohuman_manifest.toml`, `sdk/rexglue-sdk/include/**`, `src/system/xmemory.cpp` (timed from the caller instead)
- Existing log lines, except the appended `[port-spike]` fields

## Build / verify
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -c "port-perf-up\]\|R103t-upload\|cp_cpu="   # expect >= 3
```
Then deploy per `.clinerules/20-build-deploy.md`.

**Smoke check (menus):** `[port-build] build_tag=R103t-upload`, `[port-perf-up]` prints, `up#` per frame ≈ `shm_up` in `[port-perf-rpend]` (each upload ends a render pass when one is open), no `Failed to open` / `VK_ERROR`.

## Run 103t benchmark
Same as Run 103s, and **capture the attract → main-menu transition again** (wait on the attract screen, press Start, note the time). Then cutscene, bridge idle, combat. Overhead check: idle p50 / gpu / CP busy within ~1 ms of Run 103s (49.8 / 48.1 / 28.2).

| Result on the stutter frames (`[port-spike]` fields) and combat >75 ms frames | Verdict | Next |
|---|---|---|
| `lockw` covers most of `bind`+`prim` | **H-UP1** | Card: who holds `global_critical_region` (hold timer on the guest side), or narrow the lock in `RequestRanges` |
| `watch` large, with `up` cpu ≪ `up` wall | **H-UP2** | Batch the re-protect calls (fewer, larger ranges) |
| `pool` large | **H-UP3** | Upload buffer pool sizing |
| `cp_cpu` ≈ `dt`, with `copy` or `conv` large | **H-UP4** | Run 107: spread uploads, cache converted indices |
| None of these adds up to `bind`+`prim` | All rejected for that path | Split `bind` (`UpdateBindings`, constants) next |

Idle/combat: `up#` and `up` KB per frame vs the `shm_up` render-pass end counts give the Run 106 baseline (how many uploads land inside the main RT pass, and how big they are).

## Act report (filled in after the edit)
- Files changed:
- Commands run + last lines of output:
- Anything unexpected:

### Filled in (Claude Code, 2026-11-22)
- Files changed: new `src/graphics/port_upload_stats.h`; `src/graphics/shared_memory.cpp` (stats definitions, caller tag, `PortUpFrameDeltas`, `PortPerfLogUploads`, `RequestRanges` call/ensure/lock timers, `MakeRangeValid` lock + watch timers); `src/graphics/vulkan/shared_memory.cpp` (`UploadRanges` wall + thread CPU, pool/copy/valid); `src/graphics/primitive_processor.cpp` (conversion count/indices/time, cache hits, index caller tag); caller tags in `vulkan/command_processor.cpp` (vertex, memexport ×2), `pipeline/texture/cache.cpp` (×2), `vulkan/render_target_cache.cpp` (resolve); `src/graphics/command_processor.cpp` (per-frame deltas, `[port-spike]` fields, window call, build tag).
- Build: Android `rexruntime rexgpu-xenos` links with no errors; `strings | grep -c` = 3.
- Notes: `valid` (MakeRangeValid inside UploadRanges) includes its own lock wait and `watch`. `lockw` totals both lock sites. `if (!RequestRange(...))` call sites became a tagged call into a local bool, then the same `if`. Not yet run on the device.
- Unexpected: none. SDK commit `70d8074`.

## Review
APPROVED. Matches the card; instrumentation only. Deploy and smoke check are Run 103t.
