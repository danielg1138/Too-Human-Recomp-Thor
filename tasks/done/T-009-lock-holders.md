# T-009: Who holds `global_critical_region` (H-UP1a) + low-overhead lock wait timer

**Run:** Run 103u (instrumentation + profiler capture, its own run)   **Type:** instrumentation
**Written by:** Claude Code, 2026-11-22   **Build tag:** `R103u-lockhold`

## Goal
Run 103t confirmed H-UP1: the menu stutter and combat long frames are the CP blocked on `global_critical_region` (one process-wide `std::recursive_mutex`, `src/core/mutex.cpp:16`) inside `SharedMemory::RequestRanges`. That's 60% of long-frame time. Single waits are 160–200 ms; combat lock-bound frames all read ~2 MB of files; the biggest menu waits read nothing.
- **Hypothesis H-UP1a:** a guest thread holds the lock for ~160–200 ms at a time. Candidates from code reading:
  - *(F) file read:* `XFile::ReadInternal` (`src/system/xfile.cpp` ~168) fires `TriggerCallbacks` for the whole read buffer under the lock after each read. That calls `SharedMemory::MemoryInvalidationCallback` and the other watchers, page by page.
  - *(A) access violation:* a guest write to a watched page faults. `MMIOHandler::ExceptionCallback` (`src/system/mmio_handler.cpp:408`) takes the lock and runs `Memory::AccessViolationCallback` with it.
  - *(H) heap:* guest allocate / protect / decommit / release under the lock (`xmemory.cpp`: 9 `AcquireHostPageReconcileLock` sites + 4 `PhysicalHeap` sites).
  - *(G) game code:* the generated code takes the lock itself via `REX_ENTER_GLOBAL_LOCK` (`toohuman_pch.h:348-366`, 92 of 479 files). It can't be timed from inside (no generated-code or header edits), so a simpleperf capture covers it, and timed library holds that don't account for the CP's waits point to it by elimination.
- **Second goal: remove T-008's overhead** (idle CP busy 27.3 → 32.7 ms, 67 ms frames 3% → 9%). It came from timing every one of ~6,000 `RequestRanges` calls per frame. Replace that with a contended-only wait timer: `try_lock` first, clock reads only when the lock is busy.

## Part A: low-overhead CP wait timer (`librexgpu-xenos`)
A1. `src/graphics/shared_memory.cpp`, `RequestRanges`: remove T-008's `PortReqTimer` (whole-call timer) and the `ensure_ns` timer. Keep the per-caller call/byte counts (relaxed atomics only, no clock reads, no cvar read).
A2. Same file, both lock sites (`RequestRanges`, `MakeRangeValid`): replace `Acquire()` + T-008 timing with
```cpp
auto global_lock = global_critical_region_.TryAcquire();  // T-009: time only contended waits
if (!global_lock.owns_lock()) {
  const uint64_t port_l0 = PortNowNs();
  global_lock.lock();
  PortLockWaitAdd(PortNowNs() - port_l0);
}
```
Same lock semantics: `std::unique_lock` with `try_to_lock`, then `lock()`; recursive re-entry still succeeds on the first try.
A3. `[port-perf-up]`: drop the `req=…ms ensure=…ms` fields and the per-caller `ms`. New per-caller form `req#/KB/up_KB`. Everything else stays (uploads are ~45/frame, so their timers are cheap).
A4. `src/graphics/command_processor.cpp` line 422 build tag `R103t-upload` → `R103u-lockhold`.

## Part B: lock hold timers by site (`librexruntime`)
B1. New file `src/system/port_lock_stats.h` (private, under `src/`), plus definitions in `src/system/port_lock_stats.cpp` (add it to `REXSYSTEM_SOURCES` in `src/system/CMakeLists.txt`):
- `enum PortLockSite : uint8_t { kLockSiteFileCb, kLockSiteAccessViolation, kLockSiteHeap, kLockSiteCount };`
- RAII `PortLockHoldScope(uint8_t site, bool owns = true, uint64_t bytes = 0)`. Constructor reads `steady_clock`; destructor adds the duration to the site's `count`, `total_ns`, `max_ns`, `n_over_1ms`, `n_over_20ms`, `bytes`. For holds over 20 ms it logs at most 10 lines per window:
  `[port-lock-hold] site={} ms={:.1f} tid={} bytes={}`
  (tid = `gettid()` on Android/Linux, 0 elsewhere). The destructor runs before the lock's own destructor (declared after it), so it measures the hold.
- `void PortLockLogWindow(float f_count)` in namespace `rex::graphics` (same cross-library pattern as `g_port_perf_io_reads`, defined in `librexruntime`, called from `librexgpu-xenos`):
  `[port-lock] file_cb=#{:.1f}/f {:.2f}ms/f max={:.1f} >1ms#{} >20ms#{} {:.0f}KB/f | av=… | heap=…`
B2. Sites (each one line, directly after the lock is taken, inside the same scope):
- **F:** `xfile.cpp` ~168: wrap the `buffer_physical_heap->TriggerCallbacks(AcquireDirect(), …)` call in `{ PortLockHoldScope h(kLockSiteFileCb, true, buffer_length); … }`. The lock is moved into the call, so this times the callback pass, which is all of the hold.
- **A:** `mmio_handler.cpp:408`: after `auto lock = global_critical_region_.Acquire();` add `PortLockHoldScope h(kLockSiteAccessViolation);`. The lock is moved into `access_violation_callback_`, which releases it before returning, so the scope ends at about the same time.
- **H:** `xmemory.cpp`: after each `auto global_lock = AcquireHostPageReconcileLock();` (1213, 1355, 1466, 1606, 1636, 1730, 1954, 1987, 2023) add `PortLockHoldScope h(kLockSiteHeap, global_lock.owns_lock());` (the reconcile lock can be empty). Same after the four `PhysicalHeap` `global_critical_region_.Acquire()` lines (2056, 2071, 2097, 2151), with `true`.
B3. `src/graphics/command_processor.cpp`: declare `void PortLockLogWindow(float f_count);` with the other `PortPerf…` declarations and call it after `PortPerfLogUploads(f_count);`.

Constraints: no edits under `include/`, `port/generated/**` or `toohuman_pch.h`. No class member changes. Kernel-object sites (`kernel_state.cpp` 32 sites, `object_table.cpp` 11, `content_manager.cpp` 10) stay untimed on purpose: the profiler covers them.

## Part C: simpleperf capture (no code)
Checked 2026-11-22: `/system/bin/simpleperf` is present, the debug APK allows `run-as com.toohuman.recomp`, `perf_event_paranoid=1`, and `sched:sched_switch` is listed from the app context. Off-CPU capture from the app context is **not yet tested**; step C0 tests it.
- **C0 (menus, before the benchmark, 3 s):** `adb shell "run-as com.toohuman.recomp simpleperf record -p <PID> -e task-clock --trace-offcpu -g --duration 3 -o /data/data/com.toohuman.recomp/perf_c0.data"`, then `run-as … simpleperf report -i … --sort comm | head`. If `--trace-offcpu` is refused, fall back to on-CPU only (`-e task-clock -g`) and say so in the RUN_LOG.
- **C1 (menu stutter, 20 s):** user waits on the attract screen; I start the capture (`--duration 20`, `perf_menu.data`) and tell the user to press Start.
- **C2 (combat, 15 s):** after the normal idle and combat segments (no profiler running, so the overhead check is clean), a second capture in combat (`perf_combat.data`).
- **Report** on the device with `run-as … simpleperf report -i <file> --sort tid,comm,symbol -g caller --percent-limit 1`, focused on (1) the `GPU Commands` thread's off-CPU time under `RequestRanges` / `pthread_mutex_lock`, and (2) the other threads' samples at the same time (holder candidates: `XThread…` stacks inside `ReadInternal`, `TriggerCallbacks`, `AccessViolationCallback`, heap calls, or `sub_XXXXXXXX` game code). Pull the `.data` files to `port/out/thor-logs/` as a backup. Note: the `WAIT_REG_MEM` `sched_yield` spin produces many context switches; if a capture exceeds ~200 MB, shorten it to 10 s.

## Build / verify
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
strings sdk/rexglue-sdk/out/linux-arm64/librexruntime.so | grep -c "port-lock-hold\|port-lock\]"   # expect 2
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -c "R103u-lockhold"            # expect 1
```
Deploy per `.clinerules/20-build-deploy.md`. Both `.so` files change this time.

**Smoke check (menus):** `[port-build] build_tag=R103u-lockhold`; `[port-lock]` and `[port-perf-up]` print; no `Failed to open` / `VK_ERROR`; C0 succeeds.

## Run 103u benchmark order and how to read it
1. Boot to the attract screen, C0 in menus, then C1 over Start → main menu.
2. Load the bridge: idle ~30 s, combat ~30 s (no profiler). **Overhead check:** idle CP busy within 1 ms of Run 103s (27.3 ms median) and the idle histogram back near 10% / 87% / 3%.
3. C2 in combat, then pause.

| Result | Verdict | Next |
|---|---|---|
| `[port-lock-hold] site=file_cb` events of ~160–200 ms line up with the CP's `lockw` waits | **H-UP1a (F)** | Shorten the file-read callback pass (e.g. invalidate the range in one step, or fire callbacks outside the global lock): a performance card, its own run |
| `site=av` or `site=heap` events line up | **H-UP1a (A) / (H)** | Card for that path |
| No library hold over 20 ms during the CP waits; the profiler shows the holder in `sub_XXXXXXXX` code | **H-UP1a (G)**: game code | Decide with the user whether regenerating codegen is worth it (needs approval) |
| Profiler shows a holder in an untimed library site (`kernel_state`, `object_table`, …) | That site | Card for it |

## Act report (filled in after the edit)
- Files changed:
- Commands run + last lines of output:
- Anything unexpected:

### Filled in (Claude Code, 2026-11-22)
- Part A: `src/graphics/shared_memory.cpp`: both lock sites use `TryAcquire()`, with clock reads only on contention. Removed the per-call `RequestRanges` timer and the `ensure` timer. `[port-perf-up]` drops `req=`/`ensure=` and the per-caller ms. Build tag `R103u-lockhold`.
- Part B: new `src/system/port_lock_stats.{h,cpp}` (added to `REXSYSTEM_SOURCES`). Hold scopes: `xfile.cpp` (file_cb, with bytes), `mmio_handler.cpp` (av), `xmemory.cpp` (heap: 9 reconcile sites with `owns_lock()`, 4 PhysicalHeap sites). `PortLockLogWindow` is called from the GPU window log.
- Notes: PhysicalHeap Decommit/Release/Protect pass the lock into `TriggerCallbacks`; the scope ends at function exit, just after that call. Nested heap holds (PhysicalHeap → BaseHeap) are counted twice in the totals but not in `max`. `EnableAccessCallbacks` also runs on the CP (from MakeRangeValid); `tid` in `[port-lock-hold]` tells the two apart.
- Build: Android `rexruntime rexgpu-xenos` link with 0 errors (only pre-existing unused-parameter warnings). strings: runtime 2, gpu 1. Not yet run on the device.
- SDK commit `9fe5a95`.

## Review
APPROVED. Matches the card; instrumentation only. Deploy, smoke check (including C0) and the run are Run 103u.
