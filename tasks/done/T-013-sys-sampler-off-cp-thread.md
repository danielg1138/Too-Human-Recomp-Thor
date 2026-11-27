# T-013: Run the system sampler off the CP thread (H-PC1d A/B)

**Run:** Run 103y (same-build A/B)   **Type:** instrumentation change (game behavior and visuals unchanged)
**Written by:** Claude Code, 2026-11-26   **Build tag:** `R103y-sysasync`   **Status:** approved by user 2026-11-26, implemented

## Goal
Run 103x found that 44 of 69 idle 4-vblank (67 ms) frames end within one frame of a telemetry window print, where chance would give ~2. The 2 s window block runs inside `XE_SWAP` on the CP thread and takes ~21 ms (median, 19–27 ms). About 20 ms of that is `LogSystemSampler` (`[port-perf-sys]`), which reads every `/sys/class/thermal` zone, three CPU frequency files and every `/proc/self/task/*/stat`. Idle has only ~1.5 ms of slack before the CP misses the 3rd vblank.

**H-PC1d (Hypothesis):** our own sampler on the CP thread causes most idle 67 ms frames, about one every 2 s. That could be part of the user's "hitch every few seconds". **Measurement:** same build, sampler on a worker thread (Arm A) vs inline on the CP thread as today (Arm B), with everything else equal.

## Files to read
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: `LogSystemSampler` (~line 291, file-static `s_prev_ticks` delta map at ~345); the window block in `ExecutePacketType3_XE_SWAP` (~1490–1660, `LogSystemSampler(window_sec)` at ~1569); cvar definitions at ~49.

## Exact change (one file: `src/graphics/command_processor.cpp`)
1. **Cvar**, next to `gpu_coarse_timers`:
   ```cpp
   REXCVAR_DEFINE_BOOL(perf_sys_sampler_async, true, "GPU",
                       "T-013: run the [port-perf-sys] sampler on a worker thread instead of the CP thread");
   ```
2. **Worker** (file-static, below `LogSystemSampler`, inside the same `#if defined(__linux__) || defined(__ANDROID__)`):
   - `static std::mutex s_sys_mu; static std::condition_variable s_sys_cv; static bool s_sys_pending = false; static double s_sys_window_sec = 2.0; static std::atomic<uint32_t> s_sys_skipped{0};` plus a `static std::once_flag` that starts one `std::thread` and calls `detach()` on it. The thread loops: wait until `s_sys_pending`, copy `s_sys_window_sec`, clear `s_sys_pending`, unlock, call `LogSystemSampler(w)`. Name it `"PortSysSampler"` with `pthread_setname_np` (Android/Linux). It is never joined; the process exit ends it.
   - `static void PortSysSamplerKick(double window_sec)`: if `REXCVAR_GET(perf_sys_sampler_async)` is false, call `LogSystemSampler(window_sec)` inline (exactly today's behavior). Otherwise start the worker once, then take `s_sys_mu`. If `s_sys_pending` is still set (the worker hasn't picked up the last request), increment `s_sys_skipped` and return. If not, set pending and the window, then `notify_one`.
   - `LogSystemSampler` is only ever called from one thread at a time, inline or on the worker. Its `s_prev_ticks` deltas stay right because the cvar can't change during a run (set in `toohuman.toml` at launch).
3. **Call site** (~1569): `LogSystemSampler(window_sec);` → `PortSysSamplerKick(window_sec);`.
4. **Window-block timer** (new line, so both arms show the CP cost directly):
   - Read `PortNowNs()` (already available from `port_upload_stats.h`) once at the very start of the window block (just before the `[port-perf]` print), and once at its end (after the last window line, just before `swap_count = 0;` ~line 1653).
   - Then print:
     ```
     [port-perf-win] block={:.1f}ms sys={} sys_skipped={}
     ```
     Here `sys` is `async` or `inline` (from the cvar), and `sys_skipped` is `s_sys_skipped.exchange(0)` (always 0 on non-Linux, where it prints `n/a` for `sys`).
5. **Build tag** `R103x-vblank` → `R103y-sysasync` (~line 429).

Constraints:
- No `include/` changes, no class-layout changes, no generated code. New state is file-static in this `.cpp`.
- The `[port-perf-sys]` line format is unchanged. In Arm A it prints a few ms after the other window lines, but still before the next `[port-perf]`, so `thor_log.py` still attaches it to the right window (it attaches the first `port-perf-sys` after each `port-perf`).
- No change to what the game sees: the same locks and packets, and the vsync thread is untouched. Only where the sampler runs changes.

## Do not touch
- `port/generated/**`, `toohuman_pch.h`, `port/toohuman_manifest.toml`, `include/rex/**`
- `LogSystemSampler`'s contents and line format; T-001–T-012 telemetry; the vsync thread.

## Build / verify (run exactly; stop if a step fails twice)
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -c R103y-sysasync
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -c "port-perf-win\]"
```
Success = no `error:` lines and both counts ≥ 1. Then deploy per `.clinerules/20-build-deploy.md`.

## Run 103y plan (two arms, same build)
1. Save md5 check against `docs/history/save_backups/2026-11-23_thor_pre_run103v/`. Pull a copy of the device `toohuman.toml` first.
2. **Arm A (async, default):** smoke check: `build_tag=R103y-sysasync`, `[port-perf-win] … sys=async`, `[port-perf-sys]` still once per window. User: attract → Start → Continue Campaign → **bridge idle ~90 s** → pause (combat is optional; it's GPU-bound and the window effect is lost there). Pull the log, force-stop, restore the save.
3. **Arm B (inline = today):** add `perf_sys_sampler_async = false` to the device `toohuman.toml` (confirm the section/key syntax against `port/android/toohuman_thor.toml` and the Run 103v Arm B note), launch, and check `sys=inline`. Same route and idle time. Pull the log, force-stop, restore the save, and push back the original `toohuman.toml` (`grep -c perf_sys` = 0).
4. **Cool-down gate (user request, 2026-11-26):** both arms start from the same measured temperature, not after a fixed wait. Before Arm A, with the game stopped, read `cpu-1-9` (the same zone `[port-perf-sys]` reports as the max) with `adb shell cat /sys/class/thermal/thermal_zone*/temp` + `type` (readable without root, checked 2026-11-26: idle at rest `cpu-1-9` 44.9 °C, `gpuss-0` 38.5 °C). Record it as `T0`. After Arm A, force-stop, keep the screen on at the launcher, and wait (Monitor, polling every 15 s) until `cpu-1-9` ≤ `T0 + 2 °C` **and** `gpuss-0` ≤ its `T0` value + 2 °C, with at most 20 min. If the cap is hit, record the start temperature and go anyway. Record the start temperature and the idle peak `[port-perf-sys] temp` for each arm in the RUN_LOG table. Arm order stays A then B.

## Success criteria (Hypothesis → Measurement)
| Check | Arm B (inline) expected ≈ Run 103x | Arm A (async) pass |
|---|---|---|
| `[port-perf-win] block` (idle median) | ~21 ms | ≤ 3 ms |
| Idle 4-vblank frames ending ≤ 80 ms after a window print | ~44 of ~69 (≈ 1 per window) | ≤ 5 per 50 windows (chance level) |
| Idle frames > 50 ms (`[port-perf-hist]` ≤67 share) | ~4% | ≤ 2% |
| Idle 4-vblank frames total (`[port-vbl] frames`) | ~69 per 110 s | about 25–30 per 110 s (the unexplained rest) |
| Idle CP busy / p50 / gpu | 28.0 / 50.0 / 48.1 | same or lower; p50 unchanged |
| `sys_skipped` | n/a | 0 |
| Start temp `cpu-1-9` / idle peak | recorded | within 2 °C of Arm B at start |
| Visuals, saves | — | unchanged |

**Verdict rules:** if Arm A meets the first three rows and Arm B reproduces Run 103x, **H-PC1d is confirmed** (same-build A/B), and Arm A becomes the default. If the share doesn't move, H-PC1d is rejected and the correlation came from something else in the window block (then time the other window parts).

## Act report (filled in after the edit)
- Files changed (SDK): `src/graphics/command_processor.cpp` only: cvar `perf_sys_sampler_async` (default true); includes `<condition_variable>`, `<thread>`, `<pthread.h>` (Linux/Android); `PortSysSamplerKick` + detached worker `PortSysSampler` in the anonymous namespace after `LogSystemSampler`; call site swapped; `[port-perf-win]` timer from the start of the 2 s block to just before `swap_count = 0`; build tag `R103y-sysasync`.
- Commands: Android build clean (no `error:`). `grep -c R103y-sysasync` = 1, `grep -c "port-perf-win\]"` = 1. jniLibs, install copy and APK libs match (`cmp`). Device `toohuman.toml` backed up to `docs/history/toml_backups/2026-11-26_pre_run103y_toohuman.toml` (flat `key = value` format, so Arm B appends `perf_sys_sampler_async = false`).
- Unexpected: none.

## Review (Claude Code, 2026-11-26)
Matches the card. The sampler body and the `[port-perf-sys]` format are unchanged; the worker is the only caller when async (one request in flight, extra requests counted as skipped). No `include/` or generated-code changes. Run 103y pending.
