# T-023: in-launch A/B switch (Process v3 step 5)

**Run:** Run 103aj (smoke test)   **Type:** build/infra + instrumentation (no behavior change by itself; no approval needed). Build tag `R103aj-ab`.
**Written by:** Claude Code, 2026-11-27 (user asked for it during Run 103ai)

## Goal
Run several arms of a runtime-switchable change inside **one launch**: one cvar cycles through a list of values every N stats windows (A B C A B C …), every window is tagged with its arm, and `thor_log.py` reports per-arm medians. Session drift, heat and device state then hit every arm equally, and a 3-arm test costs one ~3 min launch instead of three (Runs 103ag–103ai). Changes that only take effect at startup (e.g. T-021's RT height, pipeline-cache file) can't use it; the switch reports them as rejected.

## Files to read
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp` ~1760–1900: end of a stats window (`f_count`, the `[port-perf]` line at ~1844 and the `[port-perf-*]` lines after it). Runs on the CP thread.
- `sdk/rexglue-sdk/include/rex/cvar.h` (`SetFlagByName`, ~192; lifecycles ~138–149) and `src/core/cvar.cpp` `SetFlagFromSource` (~299: takes the registry mutex; refuses `kInitOnly` after finalize and `kRequiresRestart`).
- `scripts/android/thor_log.py` (`parse`, `cmd_digest` window grouping ~150–175, `KEEP_RE`), `scripts/android/thor_bench.sh` (`--toml`).

## Exact change
### SDK (`src/graphics/command_processor.cpp`, file-static state, CP thread)
1. Cvars: `REXCVAR_DEFINE_STRING(ab_cvar, "", "GPU", "T-023: name of the cvar the in-launch A/B switch cycles (empty = off)")`, `REXCVAR_DEFINE_STRING(ab_values, "", "GPU", "T-023: comma-separated values, one per arm (A, B, C, …)")`, `REXCVAR_DEFINE_INT32(ab_period_windows, 5, "GPU", "T-023: stats windows per arm before switching")`.
2. At the end of each stats window (after the window's `[port-perf*]` lines are printed), if `ab_cvar` is set: count windows; every `ab_period_windows` windows advance to the next value (wrapping) and apply it with `rex::cvar::SetFlagByName(ab_cvar, value)`. Apply arm 0 once, at the first window, so the starting state is explicit.
3. Print one line per window, right after `[port-perf]` (so the digest can attach it): `[port-perf-ab] arm=B idx=1 cvar=probe_geom_pass val=1 win=12 settle=0 ok=1`. `settle=1` on the first window after a switch (mixed arms; the tooling drops it). `ok=0` if `SetFlagByName` returned false (unknown name, startup-only cvar, bad value); then the arm label stays but the line says the switch did nothing.
4. `[port-rp-seq]` (T-019) header gets `ab=<arm>` (current arm when printed), so dumps split by arm too.

### Tooling
5. `thor_log.py`: keep `[port-perf-ab]` (already matched by `KEEP_RE`), attach it to its window, and add `digest … --by-arm`: per-arm medians (p50, p90, gpu, CP busy, d/f, window count) over the selected range, excluding `settle=1` windows, plus a warning if any window says `ok=0`. Also `rpseq --by-arm` (or a small `rpseq` subcommand): per arm, median GPU ms of the largest main-RT pass and `main_gpu`.
6. `thor_bench.sh --ab "cvar=v1,v2[,v3]" [--ab-period N]`: writes `ab_cvar` / `ab_values` / `ab_period_windows` through the existing toml mechanism (restored after), sets the default `--idle` to cover ≥ 4 full cycles (arms × period × 2 s × 4 + settle), and prints the `--by-arm` table at the end.

## Do not touch
- `port/generated/**`, `include/rex/**` (no header changes), existing `[port-perf*]` formats.
- The cvars being switched: the switch only calls `SetFlagByName`.

## Smoke test (Run 103aj, no behavior change)
Switch a cvar that changes nothing visible or costly, to prove the plumbing: `--ab "perf_rp_seq_period_s=10,9"` (period 5).
- `[port-build] build_tag=R103aj-ab`; `[port-perf-ab]` on every window with arms alternating every 5 windows, `ok=1`, `settle=1` on the first window after each switch.
- `--by-arm` shows two arms with equal p50 / gpu (47–48 ms) within noise and similar window counts.
- Negative check: one short launch with `--ab "vulkan_pipeline_cache_file=true,false"` (or another startup-only cvar) must print `ok=0`.

## Then (separate approval, as before)
Rerun P3 as one launch with `--ab "probe_geom_pass=0,1,2"` and targeting that can't miss (every main-RT guest pass instead of an ordinal): T-022 v2.

## Build / verify
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
python3 scripts/android/thor_log.py digest port/out/thor-logs/toohuman_065.log --by-arm   # old log: must say "no [port-perf-ab] lines" and not crash
```
Success = no `error:` lines; deploy per `.clinerules/20-build-deploy.md`.

## Act report (Claude Code, 2026-11-27)
- Files changed: SDK `src/graphics/command_processor.cpp` (cvars, file-static `PortAbState`, `PortAbWindow()` after `[port-perf]`, `PortAbArmLabel()` / `PortAbSettle()`, build tag `R103aj-ab`), `src/graphics/vulkan/command_processor.cpp` (`ab=` / `ab_settle=` appended to the `[port-rp-seq]` header). Project: `scripts/android/thor_log.py` (`digest --by-arm`, new `rpseq [--by-arm]`), `scripts/android/thor_bench.sh` (`--ab`, `--ab-period`, default idle from the cycle length).
- Deviations from the card: (1) startup-only detection uses the registry lifecycle (`GetFlagInfo`), because `SetFlagByName` returns true for `kRequiresRestart` cvars and `vulkan_pipeline_cache_file` is declared hot-reload; the negative check used `vulkan_pipeline_creation_threads` (`kRequiresRestart`) instead. `ok=0` lines carry `why=startup_only|unknown|rejected`. (2) New `[port-perf-ab-cfg]` line once at start. (3) The first window (before the switch starts) has no `[port-perf-ab]` line; arm A is applied at its end.
- Commands: Android SDK build (no errors), deploy + APK `cmp` ok, `digest toohuman_065.log --by-arm` prints "no [port-perf-ab] lines", Run 103aj (`toohuman_068`, `toohuman_069`): see RUN_LOG.
- Review: no header changes, no generated code, state file-static; the default (`ab_cvar` empty) only adds one `GetFlagInfo`-free early return per window.
