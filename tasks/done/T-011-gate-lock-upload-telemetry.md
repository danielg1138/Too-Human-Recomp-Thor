# T-011: Compile out the T-008/T-009 per-call counters (clean baseline build)

**Run:** Run 103w (short, its own run)   **Type:** instrumentation removal (behavior and visuals unchanged)
**Written by:** Claude Code, 2026-11-26   **Build tag:** `R103w-telemoff`   **Status:** approved by user 2026-11-26, implemented

## Goal
T-008 (Run 103t) and T-009 (Run 103u) added per-call counters and timers to find the global-lock holder. That job is done (H-VFS1 fixed, Run 103v). Run 103u measured their cost at ~2–3 ms of CP time per frame in idle. It never measured which part costs what. Put every per-call part behind one compile-time switch per library, default **off**, so the deployed build is a clean baseline for H-PC1c and later GPU work. Turning a switch back on means rebuilding with it set to 1, with no code to restore.

**What's left to gain is small.** Arm A of Run 103v already reads idle CP busy 28.3–28.7 ms. Run 103s, before T-008, read 27.9 ms; its idle histogram was 10% / 87% / 3% vs Run 103v Arm A's 9% / 87% / 4%. Much of Run 103u's ~3 ms was probably lock contention, which T-010 removed. **Hypothesis:** the counters now cost ≤ 1 ms of CP time per frame. This run measures that. Its main value is a build with fewer moving parts.

## Keep (cheap, still useful)
- The contended-only lock wait timer in `SharedMemory::RequestRanges` / `MakeRangeValid` (`TryAcquire`, clock reads only when the lock is busy) and `PortLockWaitAdd`. It feeds `[port-spike] lockw=`, which is how we'd see a lock problem come back.
- `PortUpFrameDeltas()` (once per guest frame: one thread-CPU syscall, a few atomic loads) and the `[port-spike]` line, **format unchanged** (`thor_log.py` parses it). Fields whose counters are compiled out print 0.
- `up_calls` / `up_bytes` relaxed adds in `VulkanSharedMemory::UploadRanges` (~47 per frame).
- T-010's `[port-vfs]` counters (~3 calls per frame; Run 103v showed them working).
- Everything from T-001 to T-007.

## Compile out (when the switch is 0)
| Site | Per-frame volume (Run 103u) | What goes |
|---|---|---|
| `PortShmCallerScope` (6 sites: index, vertex, texture ×2, memexport ×2, resolve) | ~6,000 `RequestRanges` calls | thread-local exchange ×2 per scope |
| `RequestRanges` per-caller counters (`shared_memory.cpp` ~467) | ~6,000 | 2 relaxed adds and a byte-sum loop |
| `UploadRanges` wall/CPU timer, pool/valid/copy timers, `up_bytes_by` (`vulkan/shared_memory.cpp` ~279–340) | ~47 uploads | 2 thread-CPU syscalls + ~6 clock reads per upload |
| `MakeRangeValid` watch timer (`shared_memory.cpp` ~429) | per upload range | 2 clock reads |
| Index-conversion counters and timer (`primitive_processor.cpp` ~648–660) | 0 conversions in this game | (cleanup only) |
| `PortLockHoldScope` (9 heap sites + 4 more in `xmemory.cpp`, AV in `mmio_handler.cpp`, file_cb in `xfile.cpp`) | ~130 AV + ~200 heap holds | 2 clock reads + 4–6 atomics per hold |
| `[port-perf-up]` and `[port-lock]` window lines | per window | not printed |

## Exact change
1. **`src/graphics/port_upload_stats.h`** (private to librexgpu-xenos): near the top, add
   ```cpp
   // T-011: per-call upload/lock counters (T-008/T-009). 0 = compiled out (default).
   #ifndef PORT_UPLOAD_TELEMETRY
   #define PORT_UPLOAD_TELEMETRY 0
   #endif
   ```
   - `PortShmCallerScope`: when 0, the constructor and destructor do nothing (keep the class and its `explicit PortShmCallerScope(uint8_t)` signature, so call sites stay unchanged and compile to nothing).
   - Add `inline bool PortUpTimedPerCall() { return PORT_UPLOAD_TELEMETRY && PortUpTimed(); }`.
2. **Per-call sites use `PortUpTimedPerCall()` instead of `PortUpTimed()`:** `shared_memory.cpp` line ~404 (watch timer), `vulkan/shared_memory.cpp` line ~280 (upload timer, also guarding pool/valid/copy), `primitive_processor.cpp` line ~659 (conversion timer). **Keep** `PortUpTimed()` in `PortUpFrameDeltas()` (`shared_memory.cpp` line ~54).
3. **Wrap in `#if PORT_UPLOAD_TELEMETRY`:** the `RequestRanges` per-caller block (`shared_memory.cpp` ~467–473); the `up_bytes_by[...]` add in `vulkan/shared_memory.cpp` (keep `up_calls` / `up_bytes`); the `conv_cache_hit` / `conv_calls` / `conv_indices` adds in `primitive_processor.cpp`.
4. **`PortPerfLogUploads`** (`shared_memory.cpp` ~84): when `PORT_UPLOAD_TELEMETRY` is 0, still reset the window counters it resets today (so `PortUpFrameDeltas` snapshots stay right), but don't print `[port-perf-up]`.
5. **`src/system/port_lock_stats.h`** (private to librexruntime): add `#ifndef PORT_LOCK_TELEMETRY` / `#define PORT_LOCK_TELEMETRY 0`. When 0, `PortLockHoldScope` keeps its constructor signature `(uint8_t site, bool owns = true, uint64_t bytes = 0)` but stores nothing, reads no clock and records nothing. `PortLockLogWindow` resets and returns without printing `[port-lock]`; `[port-lock-hold]` can't fire. No call-site edits in `xmemory.cpp`, `mmio_handler.cpp` or `xfile.cpp`.
6. **Build tag** in `src/graphics/command_processor.cpp` line ~429: `R103v-vfscache` → `R103w-telemoff`. Append ` up_telem={}` with `PORT_UPLOAD_TELEMETRY` to the same `[port-build]` line. The runtime switch shows as `[port-lock]` lines being absent or present.

Constraints:
- No `include/` changes, no class-layout changes (both headers are private, under `src/`). No generated code.
- No behavior change: the same locks are taken in the same places (`TryAcquire` + `lock()` stays). Only counting changes.

## Do not touch
- `port/generated/**`, `toohuman_pch.h`, `port/toohuman_manifest.toml`, `include/rex/**`
- T-010's VFS cache and `[port-vfs]` counters; T-001–T-007 telemetry; `gpu_coarse_timers` semantics for `[port-perf]`

## Build / verify (run exactly; stop if a step fails twice)
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -c R103w-telemoff
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -c "port-perf-up\]"
```
Success = no `error:` lines, first count ≥ 1. The `[port-perf-up]` format string may still be in the binary if the print is a runtime `if`; that's fine as long as the run's log has no `[port-perf-up]` lines. Then deploy per `.clinerules/20-build-deploy.md` (launch with **no** `--es args`).

## Run 103w plan (short)
1. Restore the bridge save from `docs/history/save_backups/2026-11-23_thor_pre_run103v/` if it's not already on the device (md5 check).
2. Smoke: `[port-build] build_tag=R103w-telemoff`; `[port-vfs]` prints; **no** `[port-perf-up]` / `[port-lock]` lines; `[port-spike]` still prints with `lockw=`.
3. User: attract → Start → menu ~20 s → Continue Campaign → bridge idle ~60 s (longer than usual, for a tighter histogram) → combat ~40 s → pause. Pull the log, force-stop, restore the save.

## Success criteria (Hypothesis → Measurement)
| Check | Baseline: Run 103v Arm A (`toohuman_026.log`) | Pass |
|---|---|---|
| Idle CP busy (median windows, 4,305 d/f) | 28.3–28.7 ms | ≤ 28.3 ms; report the delta either way (Run 103s: 27.9) |
| Idle `prim` / `bind` | 2.2 / 3.9 | same or lower |
| Idle histogram ≤34 / ≤50 / ≤67 | 9% / 87% / 4% | 67 ms share no worse |
| Lock-bound frames (`lockw` > 50 ms) | 0 | still 0 |
| Combat p50 / gpu | 66.5 / 60.6 | same (GPU-bound) |
| Visuals, saves | — | unchanged (user); save files rewritten on bridge load |

If CP busy doesn't move, record that the counters were already cheap after T-010, and keep the build anyway as the baseline.

## Act report (filled in after the edit)
- Files changed (SDK): `src/graphics/port_upload_stats.h` (switch, no-op `PortShmCallerScope`, `PortUpTimedPerCall()`), `src/graphics/shared_memory.cpp` (watch timer → per-call, `RequestRanges` per-caller block gated, `[port-perf-up]` print gated after the resets), `src/graphics/vulkan/shared_memory.cpp` (upload/pool/valid/copy timers → per-call, `up_bytes_by` gated; `up_calls`/`up_bytes` kept), `src/graphics/primitive_processor.cpp` (conv counters gated, timer → per-call), `src/system/port_lock_stats.h` (switch, no-op `PortLockHoldScope` with the same signature), `src/system/port_lock_stats.cpp` (`[port-lock]` print gated after the resets), `src/graphics/command_processor.cpp` (build tag `R103w-telemoff`, `up_telem=`). No call-site edits in `xmemory.cpp` / `mmio_handler.cpp` / `xfile.cpp`; no `include/` changes.
- Commands: Android build clean (no `error:`; one new `-Wunused-parameter` for `f_count` fixed). `strings … librexgpu-xenos.so | grep -c R103w-telemoff` = 1; `grep -c "port-perf-up\]"` = 0; `strings … librexruntime.so | grep -c "\[port-lock\]"` = 0. jniLibs, install copy and APK libs match (`cmp`).
- Unexpected: none. `[port-spike]` `up_ms`/`watch`/`pool`/`conv#` now print 0 (their counters are compiled out); `cp_cpu`, `up#`, `up`, `lockw` still live.

## Review (Claude Code, 2026-11-26)
Diff matches the card. Same locks taken in the same places (`TryAcquire` + `lock()` unchanged); only counting changed. Both headers are private under `src/`; no generated code touched. Run 103w pending (Thor not connected yet).
