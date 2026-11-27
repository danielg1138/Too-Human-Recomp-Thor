# T-014: Core placement per thread + GPU clock/load (H-SD1)

**Run:** Run 103z (one plain idle run)   **Type:** instrumentation (game behavior and visuals unchanged)
**Written by:** Claude Code, 2026-11-26   **Build tag:** `R103z-place`   **Status:** approved by user 2026-11-26, implemented (SDK `f19435b`)

## Goal
Run 103y ran ~2.5 ms more idle CP busy than Run 103x (30.5 / 29.9 vs 28.0 ms) on the same scene and the same GPU time. Every CP part got 9–12% slower, `proc_cpu` went 147 → 165%, and `cp_idle` went 6 → 26 ms per window, so the guest threads got slower too. The sampled cluster clocks, the code, the temperature and ClusterTune (static, unchanged, user 2026-11-26) don't explain it.

**H-SD1 (Hypothesis):** the scheduler (WALT) put the CP thread and/or the guest threads on mid cores (cpu3–6) more in Run 103y and less on the prime core (cpu7). A uniform 9–12% slowdown at similar clocks fits a change of core type. **Measurement:** log which core each heavy thread runs on, per 2 s window, and check whether CP busy follows the prime-core share, within a run and between sessions.

The same card adds the **GPU clock and GPU load** per window (plan item 2b: first check whether the app can read the Adreno sysfs nodes). That rules the GPU clock in or out as a session variable, and it's the base for the later thermal run.

## Files to read
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`:
  - `LogSystemSampler` (~297–424): `/proc/self/task/*/stat` parse (fields 14/15), top-5 thread list.
  - T-013 worker `PortSysSamplerKick` (~426–465): `s_sys_mu`, `s_sys_cv`, `s_sys_pending`, the detached `PortSysSampler` thread.
  - `ExecutePacketType3_XE_SWAP` (~1394): `PortVblCpSwap(PortNowNs())` (~1460), the window block from `port_win_t0` (~1499) to `swap_count = 0;` (~1712), `PortSysSamplerKick(window_sec)` (~1617).
  - cvars at ~49–60.
- `scripts/android/thor_log.py` (~114–145): the tags it attaches to each `[port-perf]` window.

## Exact change

### SDK: `src/graphics/command_processor.cpp` only
All new code is inside `#if defined(__linux__) || defined(__ANDROID__)`, in the anonymous namespace, with file-static state.

1. **Cvar**, next to `perf_sys_sampler_async`:
   ```cpp
   REXCVAR_DEFINE_INT32(perf_sys_place_hz, 10, "GPU",
                        "T-014: core-placement / GPU-clock samples per second on the sampler worker (0 = off)");
   ```
   (`REXCVAR_DEFINE_INT32` is already used in this file at ~93. Clamp the value to 0–20 where it's read.)

2. **CPU topology line, once at the first sampler call and again only if a value changes** (on the worker):
   - For each `cpuN` that exists (N = 0..15, stop at the first missing `/sys/devices/system/cpu/cpuN`): read `cpufreq/related_cpus`, `cpufreq/cpuinfo_max_freq`, `cpufreq/scaling_max_freq`. Group by policy (the first CPU of `related_cpus`).
   - Print:
     ```
     [port-perf-topo] cpus=8 policy0=0-2 max=2016 cap=2016 | policy3=3-6 max=2803 cap=2054 | policy7=7 max=3187 cap=2092
     ```
     (MHz, integer.) This records the ClusterTune cap in every log, since the cap is a run variable.
   - Keep a file-static `int s_cpu_policy[16]` (the CPU → policy-first-CPU map) for the lines below. Don't hard-code the Thor layout.

3. **CP-thread core per CP swap** (on the CP thread, ~1 syscall per frame):
   - File-static: `uint32_t s_cp_cpu_hist[16]`, `int s_cp_last_cpu = -1`, `uint32_t s_cp_migr`, `std::atomic<int> s_cp_tid{0}`.
   - In `ExecutePacketType3_XE_SWAP`, right after the `PortVblCpSwap(PortNowNs())` line: `int c = sched_getcpu();` If `0 <= c < 16`, increment `s_cp_cpu_hist[c]`. If `s_cp_last_cpu >= 0 && c != s_cp_last_cpu`, increment `s_cp_migr`. Then set `s_cp_last_cpu = c`. On the first call, `s_cp_tid = gettid()`.
   - Only the CP thread touches these (the window block runs on the CP thread inside `XE_SWAP`), so plain statics are fine except `s_cp_tid`, which the worker reads.
   - In the window block, right after `PortSysSamplerKick(window_sec);`, print and reset:
     ```
     [port-perf-cpcpu] swaps=41 cpu=0/0/0/2/5/0/0/34 migr=6
     ```
     (One count per CPU, slash-separated, as many entries as `cpus` in the topo line.)

4. **Per-thread placement + GPU clock sampled at `perf_sys_place_hz`** (on the T-013 worker, async mode only):
   - Change the worker wait to `s_sys_cv.wait_for(lk, period, [] { return s_sys_pending; })` with `period = 1000 ms / perf_sys_place_hz`. On timeout, call `PortPlaceSample()`. When pending, run `LogSystemSampler(w)` exactly as today, then `PortPlaceLogWindow()`. If `perf_sys_place_hz == 0`, keep today's plain `wait`.
   - **Tracked threads:** at the end of `LogSystemSampler`, store the tids and names of the **top 8** threads by CPU% (from the same `usages` list, which is already sorted) in a file-static vector, and always add `s_cp_tid` if it isn't already in it. The `[port-perf-sys]` line format stays exactly the same (still top 5).
   - **`PortPlaceSample()`:** for each tracked tid, read `/proc/self/task/<tid>/stat`, skip to after the last `)`, and take field 3 (state) and **field 39 (`processor`, the CPU the thread last ran on)**. Count `hist[tid][cpu]++` and `run[tid]++` if the state is `R`. Skip tids whose file is gone. Then read the GPU nodes:
     - `/sys/class/kgsl/kgsl-3d0/gpuclk` (Hz) → MHz.
     - `/sys/class/kgsl/kgsl-3d0/gpu_busy_percentage` (text like `47 %`) → integer.
     - If `fopen` fails, remember the `errno` once and print `n/a` below. Don't retry every sample after an EACCES.
   - **`PortPlaceLogWindow()`:** print two lines, then reset the counts:
     ```
     [port-perf-place] n=20 | GPU Commands (F(2617):cpu=0/0/0/1/3/0/0/16 run=95% | XThreadBC9BCB0 (4458):cpu=4/2/1/6/3/2/1/1 run=60% | ...
     [port-perf-gpuclk] n=20 mhz=680/680/680 busy=93/88/99%
     ```
     `n` is the number of samples in the window. `mhz=` is median/min/max, `busy=` is mean/min/max. When the nodes can't be read: `[port-perf-gpuclk] n=0 gpuclk=n/a(errno=13) busy=n/a(errno=13)`.
   - Names: same `name(tid)` text as `[port-perf-sys]`, so the two lines can be matched.
   - The two lines print right after `[port-perf-sys]`, still before the next `[port-perf]`, so `thor_log.py` attaches them to the right window.

5. **Build tag** `R103y-sysasync` → `R103z-place` (~485).

Cost (Hypothesis, checked by the run): one `sched_getcpu` per CP swap (~1 µs), and on the worker ~10 × (≤ 9 small `/proc` reads + 2 sysfs reads) per second, well under 1% of one core. The CP thread does no new file I/O.

Constraints:
- No `include/` changes, no class-layout changes, no generated code. New state is file-static in this `.cpp`.
- `[port-perf-sys]` and every T-001–T-013 line keep their exact format.
- Inline mode (`perf_sys_sampler_async = false`) keeps exactly today's behavior: no placement samples and no `[port-perf-place]` / `[port-perf-gpuclk]` lines. `[port-perf-cpcpu]` and `[port-perf-topo]` print in both modes.
- No thread affinity or priority changes anywhere: this card only observes.

### Project: `scripts/android/thor_log.py`
6. Add `port-perf-cpcpu`, `port-perf-place`, `port-perf-gpuclk` to the per-window attach list (~121). In `digest`, add two columns: `cp7%` (the CP's share of `[port-perf-cpcpu]` swaps on the prime policy, taken from the last `[port-perf-topo]` line; on the Thor that's cpu7) and `gmhz` (the `[port-perf-gpuclk]` median). Show `-` when the line is missing, so old logs still parse. Test it on `toohuman_031.log` (columns show `-`, everything else unchanged).

## Do not touch
- `port/generated/**`, `toohuman_pch.h`, `port/toohuman_manifest.toml`, `include/rex/**`
- `[port-perf-sys]` format, the vsync thread, thread affinity/priority, the CP's wait/spin logic.

## Build / verify (run exactly; stop if a step fails twice)
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -c R103z-place
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -cE "port-perf-(topo|cpcpu|place|gpuclk)\]"
```
```bash
python3 scripts/android/thor_log.py digest port/out/thor-logs/toohuman_031.log --all --from 23:02:15 --to 23:04:00
```
Success = no `error:` lines, the tag count is 1, the format count is ≥ 4, and the old-log digest prints the same rows as before plus `-` in the new columns. Then deploy per `.clinerules/20-build-deploy.md`.

## Run 103z plan (one arm, default config)
1. Save md5 check against `docs/history/save_backups/2026-11-23_thor_pre_run103v/`. Device `toohuman.toml` unchanged (`grep -c perf_sys` = 0). ClusterTune on as in every run so far (the topo line records its caps).
2. Cool start like Run 103y: with the game stopped, read `cpu-1-9` and `gpuss-0`; start at ≤ ~41 °C / ~40 °C (Run 103y's start), waiting with a Monitor if needed (20 min max).
3. Smoke check (Rule 5): `build_tag=R103z-place`; one `[port-perf-topo]` line; `[port-perf-cpcpu]`, `[port-perf-place]`, `[port-perf-gpuclk]` once per window; `[port-perf-win] block` ≤ 3 ms, `sys=async`, `sys_skipped=0`; no `Failed to open` / `VK_ERROR`. If `[port-perf-gpuclk]` says `n/a`, note the errno (the app can't read kgsl, which settles item 2b's precondition) and continue: the placement part is the main goal.
4. Same route as Run 103y Arm A: attract (~60 s, untouched) → Start → Continue Campaign → **bridge idle ~105 s** → pause. Pull the log, force-stop right away (thermals), restore the save.
5. Optional, user's call: if this session is "fast" (idle CP busy ≈ 28 ms), a second plain run later in a warm session, to catch a "slow" one.

## Success criteria (Hypothesis → Measurement)
| Check | Pass |
|---|---|
| New lines present, once per window | yes; topo once |
| `[port-perf-win] block` (idle median) | ≤ 3 ms (unchanged from Run 103y Arm A, 0.2) |
| `PortSysSampler` thread CPU in `[port-perf-sys]` | ≤ 2% |
| Idle p50 / gpu | 50.0 / ~48 (unchanged) |
| Idle CP busy | recorded; compare with Run 103x 28.0 and Run 103y 29.9 / 30.5 |
| CP `cpu=` histogram, `migr` | recorded per window |
| GPU `mhz=` / `busy=` | recorded, or `n/a(errno)` |

**Verdict rules (for H-SD1):**
- **Supported for the CP** if, inside this run, windows where the CP's prime share is < 70% show idle CP busy ≥ 1.5 ms higher than windows with ≥ 90% (at least 5 windows in each group), or if a slow session (CP busy ≥ 29.5 ms) has a clearly lower CP prime share than a fast one (≥ 20 points).
- **Rejected for the CP** if the CP is on cpu7 in ≥ 95% of swaps in a window set with CP busy ≥ 29.5 ms. Then check the guest threads (`XThread…`) the same way, using `cp_idle` as their proxy: if they sit on little cores (cpu0–2) more in windows with high `cp_idle`, H-SD1 holds for the guest side.
- **Not testable yet** if this session is fast (busy ≈ 28) and the CP prime share is high and stable: record the baseline placement and run step 5 later.
- **GPU clock:** if `mhz=` stays at the top level (680) in every idle window, the GPU clock is ruled out as a session variable (consistent with GPU time 48.1 / 48.2 in both sessions).

## Act report (filled in after the edit)
- Files changed (SDK): `src/graphics/command_processor.cpp` only. Includes `<sched.h>`, `<cerrno>`; cvar `perf_sys_place_hz` (INT32, default 10, clamped 0–20); file-static T-014 state and `PortTopoCheck` / `PortPlaceSample` / `PortPlaceLogWindow` before `LogSystemSampler`; `LogSystemSampler` calls `PortTopoCheck` (every call when async, first call only when inline) and stores the top 8 tids for the next placement window (`[port-perf-sys]` format unchanged); the T-013 worker uses `wait_for(1000/hz ms)`; `sched_getcpu` + `gettid` after `PortVblCpSwap`; `[port-perf-cpcpu]` printed right after `PortSysSamplerKick`; build tag `R103z-place`.
- Files changed (project): `scripts/android/thor_log.py`: new tags attached per window; `cp7%` (CP swaps on the fastest policy from `[port-perf-topo]`; windows before the first topo line use the first one in the log) and `gmhz` columns.
- Commands: Android build clean (no `error:`). `grep -c R103z-place` = 1; new-format string count = 4. `digest toohuman_031.log --all --from 23:02:15 --to 23:04:00` matches the pre-change output exactly, plus `-` in the two new columns; a synthetic new-format window gives `cp7% 75` (30 of 40 swaps) and `gmhz 680`. jniLibs, install copy and APK libs match (`cmp`). APK installed; device `toohuman.toml` has no `perf_sys` key.
- Unexpected: the first window has no tracked threads in `[port-perf-place]` (the set is adopted from the first sampler call), and the topo line first appears after the first `[port-perf]` line, hence the fallback in `thor_log.py`.

## Review (Claude Code, 2026-11-26)
Matches the card. One file in the SDK, no `include/` or generated-code changes, all state file-static. The CP thread gets only one `sched_getcpu` per swap, plus one topology read on the first window in inline mode only. Sampler-side state is touched only by the thread that runs `LogSystemSampler` (the worker when async); `s_cp_tid` and `s_cpu_count` are atomics. No affinity or priority changes. Run 103z pending.
