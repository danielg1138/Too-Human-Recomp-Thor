# Active Context (update after every run)

**As of:** 2026-12-26. Synced to [PLAN_THOR_30FPS_V5.md](docs/PLAN_THOR_30FPS_V5.md) after [AUDIT_2026_12_23.md](docs/AUDIT_2026_12_23.md). Old run-by-run notes are in `RUN_LOG.md` and git history.
**Last completed runs:** Run 103bx (`H-CAP1` → keep ClusterTune cap), Run 103by (T-051 `.xpso` OOM fix, ~9 GB RAM saved), Run 103bz–103cb (T-052 `vulkan_spirv_fast_mul` default on), Run 103cc (T-053 `#757` + T-054 `#763` isolated A/Bs), **Run 103cd** (Phase 0.2–0.3 combined `R103cc-cp-fast-on` smoke check `toohuman_159` + combat/boss/Cyberspace playtest `toohuman_160.1`/`160`: visually clean **D1**, bridge CP busy `25.4 ms`, boss CP busy `41.1–41.8 ms` **−10.5 ms** vs `154`, boss p50 `66.3 → 50.1 ms`, post-boss p50 `49.7 → 33.7 ms`).
**Deployed APK on Thor:** `R103cc-cp-fast-on` (`#757` + `#763` + T-052 + T-051 + T-050 + T-044 all default on; T-031 off; persisted `VkPipelineCache`; separate present queue; VFS listing cache) — **verified and locked in (Run 103cd)**.

## Where we are (2026-12-26, SLOW `sched_boost = 0`, `gmhz = 680`)
- **Targets (Plan v5):** Stable 30 FPS requires **GPU ≤ ~32 ms** and **CP busy ≤ ~30 ms** (≥ 95% frames ≤ 34 ms). A 20 FPS boss fallback requires **GPU ≤ ~48 ms** and **CP busy ≤ ~48 ms** (boss CP `41.1 ms` is already under 48 ms).
- **Measured scenes (`R103cc-cp-fast-on`, Run 103cd `toohuman_159` & `160.1`/`160`):**
  - Cyberspace (`1,733 d/f`, 61w): GPU **27.2 ms**, CP busy **15.6 ms**, p50/p90 **32.7/33.9 ms** (locked 30 FPS).
  - Interior (`3,516 d/f`, 53w): GPU **33.5 ms**, CP busy **24.4 ms**, p50/p90 **33.4/34.2 ms**.
  - Bridge idle (`4,305 d/f`, `159`, 26w): GPU **36.4 ms**, CP busy **25.4 ms**, p50/p90 **33.6/50.1 ms**.
  - Post-boss (`5,163 d/f`, 96w): GPU **36.1 ms**, CP busy **29.2 ms**, p50/p90 **33.7/50.3 ms**.
  - Heavy combat (`7,552 d/f`, 26w): GPU **41.7 ms**, CP busy **34.8 ms**, p50/p90 **50.0/50.5 ms**.
  - Boss arena (`8,085 / 8,201 d/f`, 56w/17w): GPU **49.9 / 49.0 ms**, CP busy **41.1 / 41.8 ms**, p50/p90 **50.1/50.8 ms**.
  - New room (`8,610 d/f`, 3w): GPU **45.9 ms**, CP busy **44.7 ms**, p50/p90 **50.4/84.3 ms**.
- **Primary bottleneck (Confirmed in Run 103cd):** **GPU** in every measured scene. Render-target copying is a nearly fixed **11.2–12.6 ms** in every scene: resolve chain (`dump + cpy` ~4.4–4.8 ms + `tex` reload ~2.1 ms = 6.5–6.9 ms) + real `xfer` excluding guest-depth `0x06842E0` (4.7–5.7 ms). Non-main-RT render passes excluding `xfer` are only 2.8–3.8 ms.
- **Note on `direct_host_resolve`:** cvar already exists (`render_target/cache.cpp:60`, default `true`), but `TryResolveCopyDirectly` (`vulkan/render_target_cache.cpp:6425`) is a stub returning `false` (`res_direct/fall=0/20`). Flip default to `false` before adding any new direct-resolve code.
- **Note on `#752` / `#766` / `#764`:** All three removed from roadmap — dynamic UBO constants (`#752`) are already in our SDK (`VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER_DYNAMIC`), `execute_unclipped_draw_vs_on_cpu` (`#766`) is already `false`, and `#764` saves ~0.04 ms/frame.
- **Note on `#757` side effect:** `shm_request_lockfree` returns before T-030 page stamps, so `[port-shm-split]` hazard counters may undercount when enabled.
- **Note on boss CP `issue` gap:** In `toohuman_154` boss (`21:48:35`), `issue = 35.3 ms` while named sub-timers sum to `28.3 ms` (**7.0 ms unaccounted**; Hypothesis: per-draw timer overhead). `def_exec = 7.7 ms`. Turning off `gpu_coarse_timers` currently also disables CP `busy`.

## Current plan: `docs/PLAN_THOR_30FPS_V5.md` (2026-12-23)
GPU-first path to stable 30 FPS (sits alongside `PLAN_THOR_30FPS_V4.md`). Save point `snapshot-pre-v4` tagged in both repos + APFS clone `~/Snapshots/too-human-2026-12-20-pre-v4`.
- **Phase 0:** ✅ Done (Run 103cd).
- **Phase 1 (current):** Measurement hygiene — (1.1) test `2026-12-20_thor_playtest_154` for a repeatable ~8,000+ d/f route, (1.2) `sched_boost` note (Thor High Performance `performance_mode=2` already tested: kept `sched_boost=0` / `3/0`), (1.3) separate `gpu_per_draw_timers` cvar to measure the `7.2 ms` unaccounted boss `issue` gap.
- **Phase 2:** Cheap shader checks & low-risk VS win — Probe 2.2 trivial PS (**D3**), Counter 2.3 VS texture-fetch signs, conditional VS `9C5C` tfetch specialization (~0.5–1.5 ms, T-050 pattern).
- **Phase 3:** Render-target copying & boss reality check — read-only resolve audit → targeted 1–2 resolve prototype (~2–3 ms, **D2**, flip `direct_host_resolve` default `false` first) → non-guest-depth `xfer` reduction (~1.5–3 ms) → Boss decision (**D4**: visual trade-offs for 30 FPS vs. 20 FPS floor ≤ 48 ms).
- **Phase 4 (conditional on D4):** Profile `bind` (~9 ms) and/or `def_exec` (~7.7–8 ms) only if CP busy exceeds the D4 target (≤ 30 ms or ≤ 48 ms).
- **Phases 5–6:** Even 30 FPS pacing (≥ 95% ≤ 34 ms), 20-min M3 validation, then post-30 FPS polish/progression.

## Shader findings (Runs 103bp–103cb)
- Main RT (bridge): 3,234 draws/f, 2.11 M vertices/f; VS `9C5C` + `D729` = 80 % of draws (967 / 525 driver instr, util 100 %); **0 draws use a scratch or labeled VS**. Top PS `CCE0` / `CBBE` (37 % of draws): ~2,800 driver instr before T-050/T-052.
- T-050 (`vulkan_spirv_tfetch_specialize`, PS only) recovered −3.0/−3.1 ms GPU; T-052 (`vulkan_spirv_fast_mul`, VS+PS) recovered −5.8 ms GPU; VS `9C5C` tfetch sign specialization remains open (gated on Counter 2.3).
- `spirv-tools` installed (Homebrew); validate with `spirv-val --target-env vulkan1.3 --uniform-buffer-standard-layout --scalar-block-layout`.

## Process rules learned the hard way
- **Look at the bench bridge screenshot after every behavior change** (never claim "pixel-identical" without an actual pixel diff). `thor_bench.sh` warns when a non-probe bridge shot is < 1.5 MB (correct ≈ 2.4 MB; broken 180–560 KB).
- **No `--cool` for GPU-only runs or in-launch A/Bs** (GPU stays at 680 MHz; PROCESS_V3 §3). **Keep `vulkan_pipeline_cache_file` on (default) in every run** so probe and real variants coexist warm (~16 s launch).
- Thor `SLOW` sessions: check `thor_snapshot.sh` (`sched_boost` = 1 for FAST, 0 for SLOW; `core_ctl` 4/1 vs 3/0). All Dec 20 runs were SLOW (`sched_boost=0`); always record FAST/SLOW in `RUN_LOG.md` and prefer in-launch A/Bs.
- Read Thor logs only through `scripts/android/thor_log.py` (`pull`, `digest --all --from/--to`, `window`, `grep`, `--by-arm`, `rpseq`).

## Device and tooling facts (still true)
- ClusterTune (`com.aure.clustertune`) caps prime 2.09/3.19 GHz and mid 2.05/2.80 GHz; GPU uncapped (680 MHz). Keep cap on (Run 103bx).
- On Android only `CoarsePerfTimer` timers run; `ScopedPerfTimer` fields print 0.0 (`PORT_PERF_FINE_TIMERS` undefined).
- `WAIT_REG_MEM` spins on `sched_yield` (~10 ms/frame in 3D), so CP thread CPU% can't separate work from waiting.
- Generated code takes `global_critical_region` itself (`REX_ENTER_GLOBAL_LOCK` in `toohuman_pch.h`), so game-side hold times can't be timed.
- `adb shell am start … --es args` is ignored; set cvars in the device `toohuman.toml` (restore after) or use `thor_bench.sh --toml`.
- Save hygiene: bridge bench save `docs/history/save_backups/2026-11-23_thor_pre_run103v/`; heavy-scene candidate save `docs/history/save_backups/2026-12-20_thor_playtest_154/`.
- GPU tracing: use `debug.graphics.gpu.profiler.perfetto=1` + `scripts/android/perfetto/` (avoid leaving `perfetto=1` or `gpu_debug_layers=GraphicsSpy` set).
- Lid sensor can sleep the Thor (`adb logcat -d | grep SW_LID` if a run dies quietly).

## Open items
- Mac SDK build broken by stale PCHs after a macOS update (low priority).
- Gradle needs `JAVA_HOME` = Homebrew `openjdk@21` (`.clinerules/20-build-deploy.md`).
