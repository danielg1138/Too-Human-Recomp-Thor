# Active Context (update after every run)

**As of:** 2026-12-29. **M3 Validated (`m3-thor-validated`, `R103cw-m3-final`).** All `docs/AUDIT_2026_12_29.md` §7 criteria passed in sustained Tram/GRNDL-1 gameplay (`98.6% <= 34 ms` exploration, `98.2% <= 50 ms` heavy with `62.3% <= 34 ms`, worst 10 s active `21.4 fps`, `0 VK_ERROR`).
**Last completed runs:** Run 103cu (`R103cu-hoist-up`, T-065 A/B: −1.5 ms GPU, −1.94 ms `def_exec`, `#79 → #39` RPs, `42p → 7p` Main RT), Run 103cv (Tram → GRNDL-1 playtest: all §7 M3 bars passed, zero gameplay geometry glitches), **Run 103cw (`R103cw-m3-final`, `toohuman_186.log`):** `vulkan_hoist_shm_uploads = true` default on — bridge `3,227 d/f`, GPU **`29.0 ms`**, `p50/p90/1%_low = 33.3/33.3/33.4 ms`, `0 VK_ERROR`, clean screenshot.
**Deployed APK on Thor:** `R103cw-m3-final` (T-065 + T-064 v2 + T-061 + T-060 + `#757` + `#763` + T-055 + T-052 + T-051 + T-050 + T-044 all default on; user's Aesir City save restored).

## Where we are (2026-12-26, SLOW `sched_boost = 0`, `gmhz = 680`)
- **Targets (Plan v5):** Stable 30 FPS requires **GPU ≤ ~32 ms** and **CP busy ≤ ~30 ms** (≥ 95% frames ≤ 34 ms). A 20 FPS boss fallback requires **GPU ≤ ~48 ms** and **CP busy ≤ ~48 ms** (boss CP `41.1 ms` is already under 48 ms).
- **Measured scenes (`R103cc-cp-fast-on`, Run 103cd `toohuman_159` & `160.1`/`160`):**
  - Cyberspace (`1,733 d/f`, 61w): GPU **27.2 ms**, CP busy **15.6 ms**, p50/p90 **32.7/33.9 ms** (locked 30 FPS).
  - Interior (`3,516 d/f`, 53w): GPU **33.5 ms**, CP busy **24.4 ms**, p50/p90 **33.4/34.2 ms**.
  - Bridge idle (`4,305 d/f`, `161` `gpu_per_draw_timers=false`): GPU **35.8 ms**, CP busy **20.0 ms** (down from 29.9 pre-`#757`/`#763`!), p50/p90 **33.5/50.0 ms**.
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
- **Phase 1:** ✅ Done (1.3 `gpu_per_draw_timers=false` −4.8 ms bridge CP; 1.2 High Perf toggle checked, `sched_boost=0` stock baseline; 1.1 `playtest_154` loads at `4,003 d/f`, keeping bridge idle + manual boss playtests).
- **Phase 2:** ✅ Done (Counter 2.3 `vs_tex_draws = 0.0/f` closed Phase 2.3 VS tfetch spec; Probe 2.2 trivial PS proved only `5.26 ms` of Main-RT PS shader cost remains vs `12.32 ms` VS + raster/MSAA fill).
- **Phase 3 (done for 30/20 target):** (3.0–3.2) ✅ Done (`run-103ch`/`103ci`); (3.3) T-036 retired to `0` (`H-T31b` streamed-vertex corruption confirmed in `103cl`/`103cm`); (3.5/T-060) ✅ **`vulkan_xfer_skip_cross_aspect = 2` default on (`R103cm-xfer2-on`)** — bridge `33.5 ms` GPU (`p50/p90 33.2/34.0`, `94.8% <=34 ms`), interior `30.2–31.6 ms`, boss `44.9 ms` GPU / `28.9 ms` CP (`p50/p90 49.7/50.5`), Cyberspace `25.0 ms`; (3.4 direct host resolve deferred).
- **Phase 4:** Deferred (boss CP `28.9 ms` is already well under both 30 ms and 48 ms!).
- **Phase 5 (M3):** ✅ **Done (`m3-thor-validated`, `R103cw-m3-final`)** — (Step 1) ✅ T-062; (Step 2) ✅ Probe T-063; (Step 3) ✅ T-064 v2 default on (`vulkan_tile_bounds_mode = 1`); (Step 4) ✅ T-065 default on (`vulkan_hoist_shm_uploads = true`, −1.5 ms bridge GPU, `#79 → #39` RPs); (Step 5 T-066 direct resolve) ⏭️ skipped (all §7 M3 bars already passed in Run 103cv).
- **Known minor cutscene observations:** Right-half dark-grey overlay flicker during camera takeovers/cutscenes (associated with `vulkan_tile_bounds_mode = 1`) and brief black blob around GRNDL-1 rising in intro cutscene (unmeasured). Gameplay visuals clean.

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
