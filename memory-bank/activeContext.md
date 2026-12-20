# Active Context (update after every run)

**As of:** 2026-11-28. Pruned from ~30 KB to current truth after `docs/AUDIT_2026_11_28.md`; the old run-by-run notes are in `RUN_LOG.md` and in git history of this file.
**Last completed run:** Run 103bs (T-049: bridge textures = unsigned + gamma only, one sign combination per PS; option C no effect). Deployed: `R103bs-tsigns` (T-049 counter + option C cvar, both off). Deployed: `R103bq-psoir` (adds `vulkan_pipeline_ir_dump`, off) (= R103bm + T-045 cvar off + Vulkan `dump_shaders` + T-046 counter, off). **Deployed build on the Thor:** `R103bm-shmnu-on` (SDK tag `run-103bm`) = `R103bb-t031off` + T-043 (stats, default off) + T-044 (`vulkan_shared_memory_nonuniform`, **default on**): everything through T-033, T-031 vertex upload-ahead **off** by default, persisted `VkPipelineCache` (T-017), separate present queue (T-006), VFS listing cache (T-010). Device `toohuman.toml` is the original; bench save on the device.

## Where we are (bridge idle, 4,305 d/f, Thor `FAST` session)
- p50 **49.7 ms**, frame GPU **45.5 ms** (T-044; was 47.9), CP busy ~28 ms. Still GPU-bound on the bridge. Combat GPU ~49–66 ms (heavy bridge combat 7,300 d/f); **boss arena GPU ~63 ms and CP busy 45–59 ms at ~8,100 d/f (Run 103bl): CPU-bound there too.**
- **30 fps on the bridge needs frame GPU ≤ ~37 ms** (every probe arm at 36.8–37.1 ms ran p50 33.2–33.6 ms). Combat and boss need much more.
- Fixed since Run 102: warm boot 168 → 16 s (T-017), lock stalls gone (T-010), every guest frame presented (T-004/T-006).
- Main RT `0x0C84000` ≈ 27.7 of 47.8 ms GPU. Breakdown from the probe sweep (Runs 103bc–103bi, main RT, ceilings, not additive):
  | Item | Cost | Source |
  |---|---|---|
  | Translated vertex shader, per draw | ~10 ms (~3.3 µs/draw) | Run 103bg |
  | ├ vertex fetch path | ~4.4 ms, of which the 4-way shared-memory binding `OpSwitch` ~2.9 ms | Runs 103bh/103bi |
  | ├ float constants | ~0.6 ms | Run 103bh |
  | └ rest of the VS body | ~5.2 ms, unexplained | Run 103bh |
  | Fragments | ~10.4 ms; scale with pixel count, but **shader cost vs fill not separated** (trivial PS probe never run) | Run 103bd |
  | Constants rebinds / pipeline binds | ~2.7 / ~1.9 ms | Run 103be |
- Outside the main RT: real `xfer` 4.9 ms (depth ping-pong), post-processing resolve → texture round trip ≈ 8.4 ms (resolve 4.5 + load 2.1 + copy 1.8), CPU DRAM traffic slows the GPU (Run 103av).
- **Retired (2026-11-28 audit, screenshots re-checked):** the Run 103au "build-dependent 25–35 % GPU slowdown" was broken rendering (`shots/toohuman_083/084/086_bridge.png`), not the same GPU work. The cross-build rule and the bus-vote lever built on it are void. Correction in `RUN_LOG.md`.

## Current plan: `docs/PLAN_THOR_30FPS_V3.md` (2026-12-20)
Written after a three-week break: audit, upstream review (rexglue-sdk v0.15 + GPU phase 3 stack; thextictac game fork progression work) and phases 0–5. **Next: Phase 0** (push backup with user OK, reboot/FAST check, T-050 playtest → default on). The 2026-11-28 list below is kept for its history; V3 supersedes it.

## Plan (agreed with the user 2026-11-28, from the audit, adjusted)
1. ~~Housekeeping: RUN_LOG correction, this file, `progress.md`, screenshot check in `thor_bench.sh`.~~
2. ~~Driver shader statistics~~ done (Run 103bj, T-043; `vulkan_pipeline_stats = true` + `vulkan_pipeline_cache_file = false`, summary `scripts/android/pso_stats.py LOG`). **Confirmed:** every VS texture-read count is a multiple of 4 (the binding switch = 4 loads per dword). Median VS ~2,000 driver instructions, PS ~1,830. Scratch rare (10/93 VS, 46/1,167 PS), but **all 7 VS with labels use scratch** (hypothesis: the program-counter loop). No VS uses dynamic register addressing. Stats unweighted (next counter: main-RT draws per VS/PS hash).
3. ~~Timestamp-cost A/B~~ done (Run 103bn): ≤ ~0.2 ms (45.60 vs 45.40), not a lever; timestamps stay on.
4. ~~Shared-memory switch~~ done (Run 103bk, T-044): **−2.0 ms frame GPU** (A 47.4/47.9 vs B 45.5/45.7, noise 0.5), VS texture reads ÷ 4, flow control −92 %, instructions −35 %, screenshots correct. User playtest OK (Run 103bl, "Looked fine"; boss GPU 63.3 vs 70.6 ms in Run 103ba, unmatched); **default on since Run 103bm** (gpu 45.5). Stores (memexport) still use the switch.
5. Probe: trivial pixel shader (shader cost vs fill inside the ~10.4 ms).
6. Translator cleanups, one per run, visually invariant (screenshot + `spirv-val` on `dump_shaders` output): ~~individual registers~~ (Run 103bo, T-045: −0.5 ms, inconclusive; PS scratch shaders 46 → 26, VS unchanged), next: the main loop / program-counter switch (all 7 labeled VS still use scratch), then A/B the `DontFlatten` hints. `spirv-tools` installed (Homebrew); validate with `spirv-val --target-env vulkan1.3 --uniform-buffer-standard-layout --scalar-block-layout`. Off-cvar SPIR-V isn't guaranteed byte-identical (Run 103bo): expect one cold compile per arm after a translator change.
7. Later: resolve → host texture path (≤ ~3.9 ms), depth `xfer` (~4.9 ms). T-036 (T-031 stale-vertex fix, worth ~0.9 ms) parked until last.
- **CP cost in heavy scenes is now a measured problem:** boss arena CP busy 45–59 ms, heavy bridge combat 40–44 ms (Run 103bl). Plan a CP line (per-draw CP cost, ClusterTune H-CAP1 A/B) alongside the GPU work; a boss-arena bench route (save `docs/history/save_backups/2026-11-28_thor_playtest_119/`) would make it measurable.

## Shader findings (Run 103bp, T-046 + dumps)
- Main RT (bridge): 3,234 draws/f, 2.11 M vertices/f; VS `9C5C` + `D729` = 80 % of draws (967 / 525 driver instr, util 100 %); **0 draws use a scratch or labeled VS** (VS-scratch line closed). Top PS `CCE0` / `CBBE` (37 % of draws): ~2,800 driver instr, util 25–37 %, no scratch. `scripts/android/shader_draws.py LOG --from --to` joins counts and stats.
- Code expansion ~40× (PS `CCE0`: ~70 guest instr → 2,864). Every guest multiply = FMul + 2 FAbs + NMin + FOrdEqual + Select ("0 × anything = 0" emulation); dot products scalarized with the same check. **Hypothesis:** a large share of shader cost. Driver internal representations: **not available** on this driver (Run 103bq). SPIR-V of the top PS: texture-fetch emulation ~826 of 2,281 ops (12 image samples for 6 fetches; per-component runtime format switches: unsigned / signed / gamma) vs ~330 for the multiply zero-checks. **Probe T-048 (Run 103br): removing the texture sign handling = −4.5 ms frame GPU (45.65 → 41.15), bridge p50 50 → 34 ms; top PS instructions −45 %, flow control 105 → 5.** Run 103bs: bridge textures use only unsigned + gamma components (0 signed / biased), 62 PS ↔ 62 sign combinations; option C (no DontFlatten) changes nothing in the driver output. **Next: option A card** (exact per-combination specialization: one sample, no per-component switch, gamma kept), expected 2.5–4 ms (hypothesis); then the multiply probe.

## In progress (2026-11-28 evening): T-050 texture-sign specialization
- Implemented (SDK commit "T-050 WIP", cvar `vulkan_spirv_tfetch_specialize`, default off; header field `texture_sign_classes : 14` under the user-approved exception; kVersion kept). Step 0 (`toohuman_137`): bridge sign bytes are only `0x3F` (xyz gamma, w unsigned) 8,492/f and `0x00` 2,670/f → table 00/3F/FF.
- First launch on (`toohuman_138`, with counters + stats + dumps): `sign_mismatches=0` (2.6 M textures checked per 10 s), spirv-val 1,564 / 1,564, `CCE0` specialized 1,786 instr (general 2,864, probe 1,574), flow 105 → 5; gpu 42.6 (mixed launch, not an A/B); screenshots 2.44 MB.
- **Run 103bt done (2 pairs): −3.1 ms (FAST pair) / −3.0 ms (SLOW pair `_142`/`_143`), visually identical.** Next: user playtest with `vulkan_spirv_tfetch_specialize = true`, then default on. Toggling the ClusterTune underclock does not set `sched_boost` (stayed 0).
- Earlier note (partial): A 45.2 / 45.6, B 42.3 ms gpu (−3.1 ms), screenshots identical, 0 sign mismatches; B2 blocked because `sched_boost` dropped to 0 again at ~20:03 (~15 min after the user opened ClusterTune, no reboot). Next: B2 in a FAST state, then user playtest, then default on.
- Earlier blocker (resolved by opening ClusterTune): the series aborted at the pre-launch core check (`core_ctl` paused CPU5 + CPU7, cores 3/0). Findings: the old load burst didn't help; a burst pinned with `taskset f8` unpauses them only while it runs; temps 43 °C, thermal status 0; `Boost` flag 0 in both the slow state and a fresh-boot 4/1 state (boost hypothesis rejected); a reboot gave 4/1 for < 4 min, then 3/0 again at idle and it stayed (nothing rewrote `core_ctl` after boot; ClusterTune running, screen on). Burst removed from `thor_bench.sh` (abort only); snapshot now logs paused CPUs.

## Process rules learned the hard way
- **Look at the bench bridge screenshot after every behavior change.** `thor_bench.sh` warns when a non-probe bridge shot is < 1.5 MB (correct ≈ 2.4 MB; broken 180–560 KB). Probe arms that drop pixels make small shots on purpose.
- **No `--cool` for GPU-only runs or in-launch A/Bs** (GPU stays at 680 MHz; PROCESS_V3 §3). **Keep `vulkan_pipeline_cache_file` on (default) in every run.** The driver cache is keyed on the SPIR-V and create flags, so probe and real variants coexist in one file without wrong hits: a changed translator recompiles once (~3 min), and every later launch of either variant is warm (~16 s). Turning it off (Runs 103bg–103bj) only made every launch cold. Put translator changes behind a startup cvar so one build can A/B by launch with both variants warm.
- Thor `SLOW` sessions: the digest's session check; reboot before benches and playtests. `bash scripts/android/thor_snapshot.sh LABEL` before every run.
- **Root of the SLOW state (correlation, 100 snapshots, 2026-11-28): `/proc/sys/walt/sched_boost`.** It was 1 in all 86 snapshots with cores 4/1 (FAST) and 0 in all 14 with paused cores (13 × 3/0, 1 × 3/1); ClusterTune caps and `core_ctl` min/max were identical in both. Who sets it is unknown (candidate: ClusterTune, or another tuning setting; user is checking). Note: every baseline so far ran with sched_boost = 1, which is not the stock state.
- **SLOW = Qualcomm `core_ctl` has paused cores (confirmed correlation, 2026-11-28):** in every snapshot with `cpu3 active=3` + `cpu7 active=0` the session was SLOW (runs 047, 060, 112, 113: 4 of 4); with `4 / 1` it was FAST in 57 runs (exceptions: 090, the CPU-burning probe; 086 borderline). In SLOW menus the game's threads almost never run on the prime core (`cp7%` 0–7 vs 37–56 FAST). Not caused by leftover game processes (force-stop verified, none in `top`). Why `core_ctl` gets into and stays in that state: unknown (hypothesis: light, even menu load never crosses `busy_up_thres` 60 % to unpause; core_ctl files were rewritten ~3 min after the 16:28 boot, by an unknown agent, possibly ClusterTune or the perf HAL). `thor_bench.sh` (2026-11-28) now reads `core_ctl` before launch: if mid/prime active ≠ 4/1 it runs a 6 s 8-thread load burst over adb and aborts if the cores stay paused (`--no-core-check` skips it); it also logs the state in the menu and writes `cores_pre / cores_after_burst / cores_in_menu` to `<log>.bench.txt`. **Untested on a real paused state** (dry-tested both branches; the burst leaves no processes behind): check the first time it fires whether the burst unpauses the cores and the session comes out FAST.
- Read Thor logs only through `scripts/android/thor_log.py` (`pull`, `digest --all --from/--to`, `window`, `grep`, `--by-arm`, `rpseq`).

## Device and tooling facts (still true)
- ClusterTune (`com.aure.clustertune`) caps prime 2.09/3.19 GHz and mid 2.05/2.80 GHz; static, part of every baseline; GPU uncapped (680 MHz). Uncapping is its own A/B (H-CAP1).
- On Android only `CoarsePerfTimer` timers run; `ScopedPerfTimer` fields print 0.0 (`PORT_PERF_FINE_TIMERS` undefined).
- `WAIT_REG_MEM` spins on `sched_yield` (~10 ms/frame in 3D), so CP thread CPU% can't separate work from waiting.
- Generated code takes `global_critical_region` itself (`REX_ENTER_GLOBAL_LOCK` in `toohuman_pch.h`), so game-side hold times can't be timed.
- `adb shell am start … --es args` is ignored; set cvars in the device `toohuman.toml` (restore after) or use `thor_bench.sh --toml`.
- Save hygiene: the game rewrites the saves on bridge load; restore from `docs/history/save_backups/2026-11-23_thor_pre_run103v/`. Heavy-scene save: `docs/history/save_backups/2026-11-28_thor_playtest_095/`.
- GPU tracing: AGI System Profile doesn't work; use `debug.graphics.gpu.profiler.perfetto=1` + `scripts/android/perfetto/`. AGI/`gapit` leave that property at 1 (+4.6 ms GPU) and can set `gpu_debug_layers=GraphicsSpy` (breaks Vulkan init); `thor_bench.sh` warns about both.
- Lid sensor can sleep the Thor (`adb logcat -d | grep SW_LID` if a run dies quietly).

## Open items
- Mac SDK build broken by stale PCHs after a macOS update (low priority).
- Gradle needs `JAVA_HOME` = Homebrew `openjdk@21` (`.clinerules/20-build-deploy.md`).
