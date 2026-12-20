# Plan v4: Fastest Path to Stable 30 FPS on the Ayn Thor Max

> Written 2026-12-20, sitting alongside [PLAN_THOR_30FPS_V3.md](PLAN_THOR_30FPS_V3.md) (left untouched for reference), and updated after [PLAN_V4_REVIEW.md](PLAN_V4_REVIEW.md). Built from the same audit and upstream review, re-ordered to close both **bridge** and **combat/boss** gaps to stable 30 FPS in the fewest sessions. Process rules remain [PROCESS_V3.md](PROCESS_V3.md) and `.clinerules/00-project-core.md`. Every number below comes from `RUN_LOG.md` / `memory-bank/` unless marked **Hypothesis**.

---

## 1. Key Changes vs. Plan v3

1. **Test the zero-code CPU clock lever (`H-CAP1`, ClusterTune off vs. on) before writing CP automation or instrumentation.** Boss CP busy is 45–59 ms while prime/mid cores are capped −34% / −27%. A 10-minute manual A/B on the existing boss save immediately tells us whether clocks solve the CP gap or whether upstream CP ports are required.
2. **Pull visual trade-offs forward instead of deferring them to Phase 4.2—leading with post-processing passes.** Bridge idle only needs −5.5 ms GPU, but combat/boss need **−15 to −30 ms GPU**. Visual trade-offs were already approved in principle (2026-11-08). Because sub-1× resolution scaling does **not** exist in the runtime (`draw_resolution_scale_x/y` are integer scales clamped `>= 1` in `texture/cache.cpp:215–251`; Run 103bd's ½ and ¼ pixel arms were scissor probes), lead with **post-processing pass sizing & skips** (sizeable immediately from existing `[port-perf-gpu-passes]` / `rpseq` logs), test MSAA only after a probe, and treat sub-1× resolution as research.
3. **Replace stale Step 2.5 (labeled-VS loop) with VS texture-fetch sign specialization.** Run 103bp proved 0.0 labeled/scratch VS draws/f on the bridge. Meanwhile, T-050 only specialized **pixel** shaders (`PixelShaderModification`), leaving `VS 9C5C` (50.8% of main-RT draws, 921K verts/f) unspecialized even though the T-048 probe cut `VS 9C5C` from **967 → 704 driver instructions (−27%)**.
4. **Broaden the multiply probe (VS + PS + native `OpDot`) and simplify the real fix.** Include scalarized dot products → native SPIR-V `OpDot` across both VS and PS. Replace V3's static NaN/Inf prover with a playtest-verified fast-mul/`OpDot` cvar (simpler, faster, captures the ceiling if visually accepted).
5. **Defer `#789` (`direct_host_resolve`) off the critical path.** It is a high-effort, high-regression-risk port across 700 diverged commits, Too Human heavily aliases resolve addresses across formats/sizes (Run 103at), and copying host RTs → shared memory may not skip the ~3.9 ms untile+copy half. Audit its diff first; only port it later if needed to buy back resolution or push for 40 FPS.
6. **Reorder Phase 3 (CP ports) from smallest/safest to largest.** If CP is still over budget after `H-CAP1`, port the small surgical PRs (`#757`, `#763`, `#764`) before the invasive `#752` descriptor refactor—and if `#752` is needed, consider porting **just dynamic UBO constants** first (Run 103be: constants rebinds = ~2.73 ms GPU, texture-set rebinds = ~0.02 ms GPU).
7. **Timebox `sched_boost` (kept separate from `H-CAP1`).** Drop `[port-discovery]` from Phase 1 (already checked on Run 103bl; logs once per address and runs on guest threads, not CP) and defer 120 Hz / `gpu.vblank_rate` to Phase 5 (guest vblank is fixed at 60 Hz). Keep the `VkPipelineCache` wipe optional (178 MB logged in Run 103bo, warm boot still ~16 s; no separate probe-cache cvar needed).

---

## 2. Baseline Snapshot (2026-12-20, Confirmed Facts)

### 2.1 Measured Performance (FAST session, cores 4/1, 60 Hz panel)

| Scene | draws/f | p50 | Frame GPU | CP busy | Bound by | Gap to 30 FPS | Source |
|---|---|---|---|---|---|---|---|
| Bridge idle | ~4,300 | 49.7 ms | 45.5 ms → **~42.5 ms (T-050)** | ~28 ms | GPU | ~5.5 ms GPU | Runs 103bm, 103bt |
| Heavy bridge combat | ~7,300 | 50–67 ms | 49–66 ms | 40–44 ms | GPU + CP | ~12–29 ms GPU, ~10–14 ms CP | Run 103bl |
| Boss arena | ~8,100 | 66.6 ms | ~63 ms | 45–59 ms | GPU **and** CP | ~26 ms GPU, ~15–29 ms CP | Run 103bl |

- **30 FPS threshold (bridge):** probe arms at 36.8–37.1 ms frame GPU ran p50 33.2–33.6 ms; T-048 at 41.1 ms GPU ran p50 34.2 ms (~70% of windows < 40 ms). Target: **frame GPU ≤ ~35–37 ms** and **CP busy ≤ ~30 ms**.
- **Repository state:** Project `main` is **pushed to `origin/main`** (`e006c4f`, 2026-12-20, backing up `patches/rexglue-runtime-patches.patch`). `sdk/rexglue-sdk` (`too-human`, 43 commits) still has **no remote of its own** (optional private remote).
- **Pipeline cache:** `VkPipelineCache` grew 45 → 178 MB (Run 103bo, `RUN_LOG.md:2157`), though warm launches remain ~16 s (~1 s startup batch). Probe and real variants coexist safely in one file.
- **Upstream decision (unchanged from V3):** Selective porting behind cvars, **no full rebase** onto `rexglue-sdk` v0.15/`development` (would force 479-TU codegen regen, re-porting Android bring-up, and pulling in GPU-costly accuracy work like #797/#799).

### 2.2 Measured GPU Breakdown (Bridge Idle, Ceilings, Not Additive)

| Item | Cost | Source | Status |
|---|---|---|---|
| Translated VS, per draw | ~10 ms (~3.3 µs/draw) | Run 103bg | Binding switch fixed by T-044 (−2.0 ms); **VS `9C5C` tfetch + mul/dot4 open** |
| ├ rest of VS body | ~5.2 ms | Run 103bh | Labeled-VS loop **ruled out** (0.0 draws/f, Run 103bp); mul/`OpDot` + VS tfetch untested |
| Fragments (main RT) | ~10.4 ms (scissor probe: ½ px = −4.65, ¼ px = −7.87) | Run 103bd | Shader vs. fill **not yet separated** (trivial-PS probe pending); sub-1× res scale not implemented |
| Texture sign handling (PS + VS) | ~4.5 ms ceiling | Run 103br | T-050 recovers −3.0/−3.1 ms (PS only); VS `9C5C` tfetch still unspecialized |
| Multiply "0 × x = 0" + scalarized dots | ~330 of 2,281 ops in top PS `CCE0`; VS uncounted | Run 103bq | **Unmeasured** (Phase 2 probe) |
| Constants rebinds / pipeline binds / tex sets | ~2.73 / ~1.93 / ~0.02 ms | Run 103be | Open (dynamic UBOs target ~2.73 ms; tex sets ≈ 0 GPU) |
| Resolve → texture round trip | ~8.4 ms (dump 2.44 + cpy 2.03 + load 2.11 + copy 1.78) | Runs 103as, 103at | Heavy address/format aliasing; deferred off critical path |
| Depth `xfer` ping-pong | ~4.9 ms | Run 103ab | Deferred unless needed |

---

## 3. Execution Plan

Rules unchanged from Process v3: one behavior change per run or in-launch A/B arm; performance and visual changes never mixed; `probe` builds never shipped (keep `vulkan_pipeline_cache_file = true`; probe and real variants coexist safely); screenshot check after every behavior change; `RUN_LOG.md` entry (Hypothesis → Measurement → Result → Verdict) + commit + tag `run-NNN` in both repos before moving on.

### Phase 0 — Lock In T-050 (One Session)

| # | Step | Needs | Done when |
|---|---|---|---|
| 0.1 | ~~Push the 140 project commits to `origin`~~ **Done** (`e006c4f`, 2026-12-20). Optional: add a private remote for `sdk/rexglue-sdk` `too-human`. | **User OK (D1, optional)** | `main` level with `origin/main` (already true) |
| 0.2 | Reboot Thor, `thor_snapshot.sh`, confirm `sched_boost = 1`, cores 4/1. | – | Snapshot shows FAST |
| 0.3 | Deploy with `vulkan_spirv_tfetch_specialize = true` in device `toohuman.toml`. User playtest: bridge → combat → boss (check colors, brightness, new-area hitches). | **User playtest (D2)** | `RUN_LOG.md` entry with visual verdict + combat/boss GPU numbers |
| 0.4 | If OK: flip `vulkan_spirv_tfetch_specialize` default to `true`, bump build tag, run one smoke check (no full multi-pair re-bench needed). Optional: wipe/rebuild device `VkPipelineCache` (~178 MB → lean, one cold compile ~1.5–3 min). | – | Warm launch clean, bridge GPU ≈ 42.5 ms confirmed |
| 0.5 | Prune `memory-bank/activeContext.md` stale "In progress" notes. | – | Memory bank current |

---

### Phase 1 — Zero-Code Hardware & Log Checks (Fastest Branch Point)

Run **before** writing CP automation or porting upstream CP PRs.

| # | Step | Hypothesis | Measurement | Exit |
|---|---|---|---|---|
| 1.1 | **Size post-processing passes from existing logs** (zero code): inspect `[port-perf-gpu-passes]` and `thor_log.py rpseq` on bridge and combat/boss logs. | A small number of post-processing / resolve passes account for a large share of non-main-RT GPU time (~8.4 ms resolve→texture chain + post passes). | Ranked table of post-processing passes (ms, draws, formats) from existing logs | Candidate passes ranked for Phase 3.3 |
| 1.2 | **H-CAP1: ClusterTune off vs. on** (manual A/B on existing boss save `docs/history/save_backups/2026-11-28_thor_playtest_119/`). **Do not toggle Thor performance mode (1.3) in the same run.** | Uncapping prime (2.09 → 3.19 GHz) and mid (2.05 → 2.80 GHz) cuts boss CP busy up to ~25–30% (upper bound; memory/lock waits won't scale linearly). Boss stays GPU-bound (~63.3 ms), so FPS won't rise here—we are sizing CP headroom for after GPU is fixed. | Matched combat/boss runs: CP busy, GPU, p50, temps, `gmhz` | Verdict + thermal cost; **user decides (D3)** whether to uncap. **Decides whether Phase 4 (CP ports) is needed.** |
| 1.3 | **30-min timeboxed `sched_boost` check** (separate run from `H-CAP1`): test the Thor's built-in Performance/Sport mode toggle and check `thor_snapshot.sh` across idle/screen-off. | Built-in Thor performance profile holds `sched_boost = 1` / cores 4/1. | Snapshots before/after idle | Working device toggle, OR timebox expires and we keep `thor_bench.sh` abort + reboot workaround (do **not** block Phase 2). |

*(Note: `[port-discovery]` in Run 103bl was already checked—74 lines in `_119.1`, 4 in `_119`—and logs once per address on guest CPU threads, not CP. Only add a per-window interpreter call counter later if guest-thread CPU becomes a bottleneck. 120 Hz / guest `vblank_rate` belongs in Phase 5.)*

---

### Phase 2 — Size the Remaining GPU Ceilings (Two Fast Probes)

| # | Step | Type | Hypothesis | Measurement | Exit |
|---|---|---|---|---|---|
| 2.1 | **Multiply + `OpDot` probe (VS + PS)**: emit plain IEEE `OpFMul` (no 5-op "0 × x = 0" check) and native SPIR-V `OpDot` for dot products in **both VS and PS**. *(Note: native `OpDot` also drops per-product `0 × x = 0`; if artifacts appear, split plain-mul and `OpDot` into separate arms.)* | probe (**User OK D4**) | 2–5 ms frame GPU across VS (`9C5C`/`D729`) + PS (`CCE0`/`CBBE`), plus lower register pressure / higher SP utilization. | In-launch or 2-launch warm A/B + driver stats + screenshots (allowed to look wrong) | Exact GPU ceiling + VS/PS instruction drop |
| 2.2 | **Trivial pixel shader probe** (carried from V2/V3): replace PS body with constant output on main RT. | probe (**User OK D4**) | Splits Run 103bd's ~10.4 ms main-RT fragment cost into PS shader ALU vs. raster/fill/bandwidth. | In-launch A/B (`rpseq --by-arm`) | Exact shader vs. fill split → informs Phase 3.3 |
| 2.3 | **VS texture-fetch sign counter** (instrumentation only, no OK needed): log sign bytes for VS texture fetches on bridge (`VS 9C5C`, 1,641 draws/f). | instr | `VS 9C5C` vertex texture fetches use a single uniform sign mode (like PS did in Run 103bs). | New `[port-vs-tex-signs]` counter on bridge | Confirms whether VS tfetch specialization is worth a card |

---

### Phase 3 — Highest-ROI GPU Wins (Target: Bridge AND Combat/Boss ≤ 35–37 ms GPU)

Execute in order of confirmed ceiling ÷ implementation effort.

| # | Step | Type | Hypothesis | Measurement | Exit |
|---|---|---|---|---|---|
| 3.1 | **Fast-mul / native `OpDot` cvar (VS + PS)** (only if Probe 2.1 ≥ ~1.5 ms): simple cvar (default off → playtest → default on), **no complex static NaN/Inf prover**. *(Split plain-mul vs. `OpDot` if artifacts appear; a single-pixel NaN can bloom into visible blocks, so playtest must cover post-processing-heavy scenes, not just the bridge.)* | shader-semantics (separate run) | Captures Probe 2.1's ceiling (if visually accepted) with no visible artifacts in Too Human. | 2-pair A/B + `spirv-val` + screenshots + **user playtest (bridge/combat/boss + post-heavy scenes)** | Default on if visually clean |
| 3.2 | **VS texture-fetch sign specialization** (only if 2.3 confirms uniform signs, e.g., `9C5C`): extend T-050 pattern to VS (or fast path for all-unsigned VS fetches). | perf (visually invariant) | Recovers ~0.5–1.5 ms on bridge and more in combat/boss (scales with 921K+ verts/f). | 2-pair A/B + `spirv-val` + mismatch counter = 0 + screenshots | Default on after playtest |
| 3.3 | **Visual trade-offs** (sized by Phase 1.1 + Probe 2.2, **User OK D5**), evaluated one lever at a time in separate runs: **(a) skip or simplify top post-processing passes** (targets part of the 8.4 ms resolve→texture chain without porting `#789`); **(b) guest-side MSAA reduction** (only after a dedicated probe; high EDRAM-layout risk; `native_2x_msaa = false` remains slower); **(c) sub-1× internal resolution** (research item only—not supported by `draw_resolution_scale_x/y`, would require EDRAM/resolve engineering or guest video-mode investigation). | visual trade-off (never bundled with perf) | Closes the remaining **combat/boss GPU gap** (63 ms → ≤ 35–37 ms). | Bridge A/B + **combat/boss playtest** + screenshots | User selects acceptable visual preset that holds ≤ 35–37 ms GPU in combat/boss |

---

### Phase 4 — CP Optimization (Conditional on Phase 1.2 `H-CAP1`)

**Skip or cut short if `H-CAP1` already brings boss CP busy ≤ ~30–32 ms within acceptable thermals.**

| # | Step | Hypothesis | Measurement | Exit |
|---|---|---|---|---|
| 4.1 | **Boss-arena bench route + per-draw CP cost counter** (`[port-perf-cp]` split by draw / packet type). | Identifies which CP paths scale from 4,300 → 8,100 d/f. | Matched boss runs (two runs within ~1 ms) | Ranked CP hotspots |
| 4.2 | **Small, surgical upstream CP ports first** (one card each, cvar default off, ordered by 4.1): `#757` lock-free `RequestRange` (65 → 16 ns), `#763` bulk `WriteRegistersFromMem`, `#764` viewport reuse, `#766` cheaper shader analysis / unclipped draw extent (after measuring `execute_unclipped_draw_vs_on_cpu`). | Low-risk, fast ports that shave several ms off boss CP busy. | A/B on boss route + screenshots | Default on for each confirmed win |
| 4.3 | **Dynamic UBO constants (`#752` subset, or full `#752`)**: only if CP busy is still > 30 ms. | Solid win is **CP-side** (fewer descriptor writes). **Hypothesis (GPU):** may also recover part of Run 103be's ~2.73 ms constants-rebind cost, though dynamic offsets still bind a descriptor set per draw (unlike Run 103be's once-per-pass probe) and need their own GPU A/B. Texture-set reuse is CP-only (0.02 ms GPU). | A/B on bridge + boss + screenshots + playtest | Default on if confirmed |
| 4.4 | Upstream kernel locking changes (1a8d419, ccc231e, etc.) + per-window interpreter call counter. | Only if a **guest CPU thread**, not CP, shows as the bottleneck. | Thread CPU / wait telemetry | Skip unless measured |

---

### Phase 5 — Frame Pacing & M3 Validation

| # | Step | Notes | Done when |
|---|---|---|---|
| 5.1 | **30 FPS cap with even pacing** (every 2nd vblank at 60 Hz / every 4th at 120 Hz; no 33/50 alternation). Reference: upstream `gpu.vblank_rate` (62b2c3f—changes guest vblank/timing, needs cvar + playtest), `precise_pacing` (#792), game fork frame cap (a1848da). Test 120 Hz panel mode here if exploring 4-vblank pacing or 40 FPS. | Measure with `[port-perf-hist]`; check thermals (capping interiors/bridge at 30 saves power/heat). | ≥ 95% of frames at 33.3 ms in matched scenes |
| 5.2 | **M3 Validation:** 20-minute sustained playtest across bridge, heavy combat, and boss arena at stable 30 FPS with thermals logged. | **User playtest** | Stable 30 FPS + acceptable thermals documented in `RUN_LOG.md` |

---

### Phase 6 — Post-30 FPS Quality, Progression & Polish (Off Critical Path)

Only after M3 (stable 30 FPS) is achieved:

1. **Smoothness / hitch reduction:** port `#788` / `#753` (async shader translation & pipeline creation) and game fork's placeholder-frame skip (`9ed86ce`) to eliminate first-visit area hitches.
2. **Buying back visuals or pushing 40 FPS (120 Hz):**
   - Audit upstream `#789` (`direct_host_resolve`) diff first (verify whether it bypasses shared-memory untile+copy and how it handles Run 103at format/size aliasing and exp-bias). Port only if the risk/reward checks out.
   - Revisit depth `xfer` ping-pong (~4.9 ms, Run 103ab) and parked T-036 (~0.9 ms).
3. **Progression (from `thextictac/Too-Human-Recomp`):**
   - Import manifest thunks (+299 lines in `port/toohuman_manifest.toml`) → codegen regen + full rebuild (**User approval D6**).
   - Diff and selectively port runtime fixes (script-error recovery, Equip dispatch, null-vtable guards).
4. **Long-term:** Full rebase onto upstream `rexglue-sdk` as a separate project if ever needed.

---

## 4. Decisions Needed from the User

| # | Decision | When |
|---|---|---|
| **D1** | ~~Push the 140 project commits to `origin`~~ Done (`e006c4f`). Optional: create a private remote for `sdk/rexglue-sdk` `too-human` | Phase 0.1 (optional) |
| **D2** | T-050 playtest verdict → flip default on (optional cache wipe) | Phase 0.3–0.4 |
| **D3** | OK to run `H-CAP1` (ClusterTune off vs. on) on boss save, and whether to keep uncapped clocks given thermals | Phase 1.2 |
| **D4** | OK for Probe 2.1 (multiply + `OpDot`, VS+PS) and Probe 2.2 (trivial PS) | Phase 2.1–2.2 |
| **D5** | Which visual trade-offs (post-processing skips / MSAA probe) are acceptable if needed for combat/boss 30 FPS | Phase 3.3 |
| **D6** | Codegen regeneration for game-fork manifest thunks | Phase 6 |

---

## 5. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Local SDK branch has no remote (patch is backed up in pushed `main`) | Optional private remote (D1); keep `patches/rexglue-runtime-patches.patch` synced on every SDK commit |
| Visual artifacts / NaN bloom from fast-mul/`OpDot` (3.1) or VS tfetch (3.2) | Behind cvars (default off), `spirv-val`, bridge screenshots + post-processing-heavy combat/boss playtest; split plain-mul vs. `OpDot` if needed |
| Pipeline cache growth (178 MB as of Run 103bo) | Optional wipe/rebuild at 0.4; no warm-launch slowdown observed (~16 s) |
| Uncapping CPU clocks (`H-CAP1`) raises thermals too high or gets confounded by Thor performance mode | Log temps/clocks in 1.2; run 1.3 separately; fall back to Phase 4 CP ports if too hot |
| `sched_boost = 0` (SLOW state) invalidates runs | Timeboxed check in 1.3; `thor_snapshot.sh` + `thor_bench.sh` abort gate on every run |
