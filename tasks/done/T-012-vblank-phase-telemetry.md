# T-012: Vblank-relative timing of VdSwap, CP swap and the vblank interrupt (H-PC1c)

**Run:** Run 103x   **Type:** instrumentation (behavior and visuals unchanged)
**Written by:** Claude Code, 2026-11-26   **Build tag:** `R103x-vblank`   **Status:** approved by user 2026-11-26, implemented

## Goal
Bridge idle runs at 50 ms (3 vblanks at 60 Hz), but 4% of frames take 67 ms (4 vblanks), and the user still feels a hitch every few seconds. Run 103s ruled out GPU time and late submission for those frames (H-PC1 and H-PC1b rejected: GPU time 48.7 vs 48.2 ms, GPU idle gap ~1 ms). **H-PC1c (Hypothesis):** a 67 ms frame happens when the frame's swap lands just after a vblank instead of just before it, because there is only ~1.5 ms of slack (GPU ~48.4 of 50 ms). The vblank itself may also arrive late. This card measures where each frame's swap lands relative to the emulated vblank, for 50 ms and 67 ms frames separately. The run should make clear which of four explanations fits.

## Code facts (read 2026-11-26; Hypotheses until measured)
- **The vblank is a host thread** ("GPU VSync", `src/graphics/graphics_system.cpp:151–184`, librexgpu-xenos). It loops with `Sleep(1 ms)` and calls `MarkVblank()` when ≥ 16.67 ms of guest ticks have passed. If it oversleeps past a whole interval, it fires the missed vblanks back to back (`while` catch-up loop, line 165). Each loop also walks every XThread to update `kernel_time` (object-table lookup every 1 ms).
- **`MarkVblank()`** bumps the CP `counter_` (written by `EVENT_WRITE` with bit 31, `command_processor.cpp:1890`) and calls `DispatchInterruptCallback(0, 2)`. That runs the game's interrupt routine on the vsync thread through `FunctionDispatcher::ExecuteInterrupt` (`src/system/function_dispatcher.cpp:808`, librexruntime), **which takes `global_critical_region` for the whole routine** (line 814). So a vblank interrupt can be delayed by any lock holder, including game code inside `REX_ENTER_GLOBAL_LOCK`.
- `CP_INTERRUPT` packets (source 1) run the same routine on the CP thread (`command_processor.cpp:1331`); `[port-perf-cp] intr` already times them (0.1 ms/f, 3/f idle).
- The guest calls `VdSwap` (`src/kernel/xboxkrnl/xboxkrnl_video.cpp:440`, librexruntime), which writes an `XE_SWAP` packet. The CP handles it later in `ExecutePacketType3_XE_SWAP` (`command_processor.cpp:1340`). The `[port-perf]` frame time is measured between consecutive CP `XE_SWAP`s.
- `D1MODE_V_COUNTER` (0x194C) always returns the display height, and the interrupt status (0x1951) always returns 1 (`graphics_system.cpp:255–261`). If the game polls these registers for timing, it never sees the real phase. The card counts the reads.
- From the guest's point of view, the GPU is "done" when the CP processes the fence packet, not when the Vulkan GPU finishes. The CP gets there late only by waiting in `BeginSubmission` for an older submission's fence (`wfn`, ~11–13 ms/f idle). So the CP swap time, together with that frame's `wfn`, covers "GPU completion". No calibrated GPU timestamps are needed (left out on purpose).

## The four explanations and what tells them apart
| | Explanation (Hypothesis) | Shows as, on 4-vblank frames vs 3-vblank frames |
|---|---|---|
| **c-a** | Vblank delivery late or bunched (vsync thread oversleeps, or the interrupt waits on the global lock) | the largest vblank interval > 18 ms, catch-up vblanks > 0, or interrupt lock wait > 2 ms on those frames |
| **c-b** | Guest late: the game's CPU work finishes after the 3rd vblank | guest `VdSwap` phase shifts (lands later after the previous vblank) |
| **c-c** | CP/GPU late: the guest is on time, but the CP reaches the swap after the vblank (fence wait) | guest phase unchanged, CP swap phase or `cp_lag` larger, `wfn` higher that frame |
| **c-d** | None of these: phases look the same | **H-PC1c rejected**; the hitch is somewhere else |

## Exact change
All new state is file-`static` / atomics in `.cpp` files. No `include/` changes and no class-layout changes.

1. **New file `src/system/port_vblank_stats.cpp`** (librexruntime; add it to `src/system/CMakeLists.txt` next to `port_lock_stats.cpp`), plus a private header `src/system/port_vblank_stats.h`, namespace `rex::graphics`, all functions `extern`:
   - `void PortVblMark(uint64_t now_ns, bool catch_up)`: called for each `MarkVblank`. Stores the time in a 16-entry ring indexed by a vblank count (atomic). Per window it keeps the interval min/max/sum, the number of intervals > 18 ms, and the number of catch-up vblanks.
   - `void PortVblIsr(uint32_t source, uint64_t lock_wait_ns, uint64_t total_ns)`: per window, per source (0 = vblank, 1 = CP), the count, the lock-wait sum/max, the number of waits > 2 ms, and the total max.
   - `void PortVblGuestSwap(uint64_t now_ns)`: called from `VdSwap_entry`. Stores the time in an 8-entry ring indexed by a guest swap count, and also stores the phase (now minus the latest vblank time).
   - `struct PortVblFrame { uint32_t n_vbl; float cp_phase_ms, guest_phase_ms, cp_lag_ms, max_int_ms; uint32_t catch_up; float isr_wait_max_ms; };` and `PortVblFrame PortVblCpSwap(uint64_t now_ns)`, called once per CP `XE_SWAP`. It returns: the vblanks since the previous CP swap; the CP phase (now minus the latest vblank); the guest phase and `cp_lag` (CP swap #N minus guest `VdSwap` #N, taken from the ring; −1 if the ring was overrun); and the largest vblank interval, catch-ups and vblank-interrupt lock wait **since the previous CP swap**. It also adds the frame to the window counters: frames by `n_vbl` (≤2 / 3 / 4 / ≥5); for 3- and 4-vblank frames separately, the CP phase and guest phase in buckets `<2 / 2–5 / 5–10 / 10–17 / ≥17 ms` and their sums.
   - `void PortVblRegRead(uint32_t reg)`: relaxed counters for 0x194C and 0x1951.
   - `void PortVblLogWindow(float f_count)`: prints `[port-vbl]` (format below) and resets the window counters.
2. **`src/graphics/graphics_system.cpp`** (vsync worker, ~line 165): inside the `while (current_time - last_frame_time >= interval_ticks)` loop, call `PortVblMark(PortNowNs(), fired_this_pass)` just before `MarkVblank()`, where `fired_this_pass` is a local bool set after the first call in the same outer pass. In `ReadRegister`, call `PortVblRegRead(0x194C)` / `PortVblRegRead(0x1951)` in those two cases. Forward-declare the functions the way `command_processor.cpp:118` declares `PortLockLogWindow`.
3. **`src/system/function_dispatcher.cpp` `ExecuteInterrupt`** (line 814): replace `auto global_lock = global_critical_region_.Acquire();` with the T-009 pattern: `TryAcquire()`, and only if it doesn't own the lock, read the clock, call `lock()` and read the clock again. Time the whole call (one clock read at entry and one at exit, plus the contended pair) and call `PortVblIsr(uint32_t(args[0]), wait_ns, total_ns)` before returning, on both return paths. Same lock, same scope, so no behavior change.
4. **`src/kernel/xboxkrnl/xboxkrnl_video.cpp` `VdSwap_entry`**: call `PortVblGuestSwap(now)` first thing.
5. **`src/graphics/command_processor.cpp` `ExecutePacketType3_XE_SWAP`**, next to `PortUpFrameDeltas()` (~line 1400): `const PortVblFrame port_vbl = PortVblCpSwap(PortNowNs());`. If `port_vbl.n_vbl >= 4` and fewer than 12 lines have been printed this window, print `[port-vbl-frame]` (format below). Also capture this frame's `wfn` as the delta of the existing `bs_wait` coarse counter since the previous swap, if that's a plain read of an existing cumulative counter. If it isn't, print `wfn=-1` and don't add a counter. In the `[port-perf]` window block (~line 1534, where `PortLockLogWindow` was called), call `PortVblLogWindow(f_count)`.
6. **Build tag** `R103w-telemoff` → `R103x-vblank` (`command_processor.cpp:429`).

Log formats (exact):
```
[port-vbl] vbl=#{:.2f}/f int={:.2f}/{:.2f}/{:.2f}ms(min/avg/max) late18#{} catchup#{} | isr0=#{:.2f}/f wait={:.2f}ms/f max={:.2f} >2ms#{} tot_max={:.2f} | isr1=#{:.2f}/f wait_max={:.2f} >2ms#{} | frames n<=2/3/4/5+={}/{}/{}/{} | ph3 cp={:.1f}ms[{}/{}/{}/{}/{}] guest={:.1f}ms[{}/{}/{}/{}/{}] | ph4 cp={:.1f}ms[{}/{}/{}/{}/{}] guest={:.1f}ms[{}/{}/{}/{}/{}] | lag3={:.1f} lag4={:.1f} | regs v_counter={:.1f}/f int_status={:.1f}/f
[port-vbl-frame] frame={} dt={:.1f}ms n_vbl={} cp_ph={:.1f}ms guest_ph={:.1f}ms cp_lag={:.1f}ms max_int={:.1f}ms catchup={} isr_wait_max={:.2f}ms wfn={:.1f}ms
```
(`ph3`/`ph4` = average phase for 3-/4-vblank frames; brackets = bucket counts `<2/2–5/5–10/10–17/≥17`.)

Cost (Hypothesis, to be checked): about 60 vblanks/s plus 20 swaps/s, each with 2–4 clock reads and a few relaxed atomics, and 60 interrupts/s with 2 clock reads. That is well under 0.1 ms per frame. Check: idle CP busy stays within the Run 103w range (27.7–28.5 ms).

## Do not touch
- `port/generated/**`, `toohuman_pch.h`, `port/toohuman_manifest.toml`, `include/rex/**`
- The vsync timing itself (the `Sleep(1)`, the catch-up loop, the interval) and the `kernel_time` walk: measure only. Any fix is its own card and run.
- T-001–T-011 telemetry and the `[port-spike]` format.

## Build / verify (run exactly; stop if a step fails twice)
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -c R103x-vblank
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexruntime.so | grep -c "port-vbl\]"
```
Success = no `error:` lines, both counts ≥ 1. Then deploy per `.clinerules/20-build-deploy.md`.

## Run 103x plan
1. Save md5 check against `docs/history/save_backups/2026-11-23_thor_pre_run103v/`.
2. Smoke: `[port-build] build_tag=R103x-vblank`; `[port-vbl]` prints with `vbl≈#3.0/f` in 3D; `int` avg ≈ 16.67 ms.
3. User: attract → Start → menu ~20 s → Continue Campaign → **bridge idle ~90 s** (it needs ~80+ four-vblank frames at 4%) → combat ~40 s → pause. Pull the log, force-stop, restore the save.

## Success criteria (Hypothesis → Measurement)
| Check | Pass |
|---|---|
| Counters work | `vbl` ≈ 3.0/f idle, 4.0/f combat; `n_vbl` split matches `[port-perf-hist]` (≤50 vs ≤67 shares) |
| Overhead | idle CP busy within 27.7–28.5 ms (Run 103w IQR), histogram no worse than 8/87/4 % |
| H-PC1c verdict | one of c-a / c-b / c-c / c-d chosen from idle 4-vblank vs 3-vblank frames, quoting `[port-vbl]` and `[port-vbl-frame]` lines; if two fit, report both with counts |

## Act report (filled in after the edit)
- Files changed (SDK): new `src/system/port_vblank_stats.{h,cpp}` (+ `src/system/CMakeLists.txt`); `src/graphics/graphics_system.cpp` (`PortVblMark` in the vsync catch-up loop, `PortVblRegRead` for 0x194C/0x1951); `src/system/function_dispatcher.cpp` (`ExecuteInterrupt`: `TryAcquire` + contended-only wait timer, whole-call timer via a scope struct, same lock and scope); `src/kernel/xboxkrnl/xboxkrnl_video.cpp` (`PortVblGuestSwap` at `VdSwap_entry` entry); `src/graphics/command_processor.cpp` (forward decls, `PortVblCpSwap` + `[port-vbl-frame]` at `XE_SWAP`, `PortVblLogWindow` in the window block, build tag `R103x-vblank`).
- `wfn` per frame = delta of the existing `g_port_perf_bs_wait_fences_ns` (reset by the window block with `exchange(0)`; on the frame after a reset the delta is the new value, so that one frame per window can miss a little).
- Guest/CP swap pairing: CP swap #N ↔ guest `VdSwap` #N via an 8-entry ring; resyncs if out of step (`guest_ph`/`cp_lag` print −1 then).
- Commands: Android build clean (no new warnings in touched files). `grep -c R103x-vblank` = 1, `grep -c "port-vbl\]"` (runtime) = 1; librexruntime exports 6 `PortVbl*` symbols, librexgpu-xenos imports 4. jniLibs, install copy and APK libs match (`cmp`).
- Unexpected: none.

## Review (Claude Code, 2026-11-26)
Matches the card. Measurement only: vsync timing, catch-up loop and `kernel_time` walk unchanged; `ExecuteInterrupt` holds the same lock for the same scope. No `include/` or generated-code changes. Run 103x pending.
