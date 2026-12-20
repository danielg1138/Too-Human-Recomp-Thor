# Plan v3: Stable 30 FPS on the Ayn Thor Max

> Written 2026-12-20, after a three-week break (last run: Run 103bt, 2026-11-28). It replaces the "Plan" list in `memory-bank/activeContext.md` and builds on [PLAN_THOR_30FPS_V2.md](PLAN_THOR_30FPS_V2.md). How experiments are run is still [PROCESS_V3.md](PROCESS_V3.md). Every number below comes from `RUN_LOG.md` / `memory-bank/` unless it is marked **Hypothesis**. Upstream claims are quoted from PR descriptions; they were measured on an M2 Mac or Windows, never on Adreno.

---

## 1. Audit: where the work stands (2026-12-20)

### 1.1 Repository and device state

| Item | State |
|---|---|
| Project repo | `main`, clean, tag `run-103bt`. **140 commits ahead of `origin` (danielg1138/Too-Human-Recomp-Thor); last push 2026-11-21.** |
| SDK repo | `sdk/rexglue-sdk`, branch `too-human`, 43 commits on top of upstream v0.10.0, tag `run-103bt`. **No remote of its own** (`origin` = upstream rexglue). Its only off-machine copy would be `patches/rexglue-runtime-patches.patch` in the unpushed project commits. |
| Snapshot | `snapshot-run102` + `~/Snapshots/too-human-2026-11-21-run102/` (frozen, don't touch). |
| Deployed on the Thor | `R103bt-tfspec` with `vulkan_spirv_tfetch_specialize` **off** (default). |
| Open cards | T-050 done but default off pending playtest. T-036 (T-031 stale-vertex fix, ~0.9 ms) parked in `tasks/active/`. |
| Known broken | Mac SDK build (stale PCHs after the macOS 27 update). Low priority. |
| Device quirk | "SLOW" sessions = `core_ctl` paused CPU5/CPU7; correlates 100/100 with `/proc/sys/walt/sched_boost = 0`. Who sets it is unknown. `thor_bench.sh` aborts in that state; play is not protected. |

### 1.2 Measured performance (fast session, cores 4/1)

| Scene | draws/f | p50 | Frame GPU | CP busy | Bound by | Source |
|---|---|---|---|---|---|---|
| Bridge idle | ~4,300 | 49.7 ms | 45.5 ms (T-044 on) → **~42.5 ms with T-050** | ~28 ms | GPU | Runs 103bm, 103bt |
| Heavy bridge combat | ~7,300 | – | 49–66 ms | 40–44 ms | GPU + CP | Run 103bl |
| Boss arena | ~8,100 | – | ~63 ms | 45–59 ms | GPU **and** CP | Run 103bl |

- **Target:** every probe arm at 36.8–37.1 ms frame GPU ran p50 33.2–33.6 ms → **30 fps on the bridge needs frame GPU ≤ ~37 ms.** Gap after T-050: **~5.5 ms**.
- Combat/boss need roughly −15 to −30 ms GPU **and** CP busy under ~30 ms. Neither line has a plan that reaches that yet; Phase 1 is meant to size the CP side cheaply.

### 1.3 Where the bridge GPU time goes (ceilings from probes, not additive)

| Item | Cost | Source | Status |
|---|---|---|---|
| Translated VS, per draw | ~10 ms (~3.3 µs/draw) | Run 103bg | fetch switch fixed by T-044 (−2.0 ms) |
| ├ rest of VS body | ~5.2 ms, unexplained | Run 103bh | open |
| Fragments | ~10.4 ms, shader vs fill **not separated** | Run 103bd | open (trivial-PS probe never run) |
| Texture sign handling in PS | ~4.5 ms ceiling | Run 103br | T-050 recovers −3.0/−3.1 ms |
| Multiply "0 × x = 0" emulation | ~330 of 2,281 SPIR-V ops in top PS `CCE0` | Run 103bq | **unmeasured** |
| Constants rebinds / pipeline binds | ~2.7 / ~1.9 ms | Run 103be | open |
| Resolve → texture round trip | ~8.4 ms (resolve 4.5 + load 2.1 + copy 1.8) | Run 103at | open |
| Depth `xfer` ping-pong | ~4.9 ms | Run 103ab | open |
| CPU DRAM traffic slowing GPU | +8.1 ms at ~27 GB/s (probe) | Run 103av | context only |

### 1.4 What's already fixed and stays fixed
Warm boot 168 → 16 s (T-017 pipeline cache), VFS lock stalls (T-010), every guest frame presented (T-004/T-006), shared-memory binding switch (T-044, default on), audio/compiler/ring-buffer spins (Runs 098–101).

---

## 2. Upstream review

### 2.1 rexglue/rexglue-sdk (runtime + GPU)

- Our base: **v0.10.0** (2026-08-21). Upstream since: v0.11 → **v0.15.0** (2026-12-13), ~700 commits on `main`, plus the `development` branch with a **15-part "GPU phase 3" stack merged 2026-12-18** (PRs #785–#799, ported from has207/xenia-edge) and more GPU fixes on 2026-12-19/20.
- Structure changed: GPU code moved from `src/graphics/…` to `src/gpu/xenos/…`; module system rewritten (`rex::Module`, `REX_SERVES`/`REX_NEEDS`, core modules, reload); codegen gained variants and `GetRecompiledModule()` (would force regenerating the 479 TUs); settings moved to `REX_SETTING`.
- **Upstream has no Android/Adreno work** (0 commits mention it). Our Android bring-up stays ours.

#### Changes that map to our measured costs

| Upstream | What it does (per PR text) | Our measured cost it targets | Priority |
|---|---|---|---|
| **#789** `direct_host_resolve` | Copies host render targets straight into shared memory without going through EDRAM (setting, starts off) | Resolve → texture round trip ~8.4 ms | **High** (Phase 2) |
| **#752** descriptor reuse | Reuses texture descriptor sets while views/samplers match; guest constants as dynamic UBOs (rebind instead of new set). XDK sample: 45,096 → 49 writes/frame | CP per-draw cost; constants rebinds ~2.7 ms GPU | High (Phase 3) |
| **#757** shared-memory lock skip | `RequestRange(s)` returns without the write-watch lock when all pages are valid (65 → 16 ns) | CP per-draw cost | Medium |
| **#763** bulk register writes | `WriteRegistersFromMem` copies runs in bulk; read pointer published on time | CP packet cost | Medium |
| **#766** cheaper shader analysis + draw extent | Cuts CPU work of analysis and the unclipped-draw extent estimate | CP per-draw cost (we run `execute_unclipped_draw_vs_on_cpu`) | Medium, check first |
| **#764** viewport reuse | Skips viewport recompute between draws | CP per-draw cost | Low–medium |
| **#788 / #753** async translation + pipelines | Translation and pipeline creation off the draw thread; submissions don't wait for pipelines | Hitches entering new areas | Medium (smoothness) |
| Kernel perf (1a8d419, ccc231e, 00e5914, c3b6e08, 1493466) | Critical-section handoff to spinner, lock-free tick/clock reads | Guest CPU threads | Low, unmeasured for us |
| `gpu.vblank_rate` (62b2c3f), `precise_pacing` (#792) | Guest vblank rate; on-time vblank/frame-limit wakeups | Frame pacing at 30 | Phase 3 reference |
| #736 per-frame counter CSV | Benchmark tooling | – | Skip (ours is richer) |

#### Changes that cut the other way
| Upstream | Why we don't want it as-is |
|---|---|
| #797 / #799 "like the console" fetches and math | Accuracy work. #799 keeps exact rounding (`alu_round_toward_zero`) off **because it costs GPU time**; #797 doubles upload for 16-bit-per-channel formats. Bring individual fixes over only if we see a matching visual bug. |
| #797 "pixel shaders whose textures are all plain leave the rare conversions out" | Same idea as our T-050. Confirms the direction; nothing to port. |

#### Decision: port selected changes, don't rebase
Rebasing means: ~700 commits, a moved source tree, breaking module API, codegen changes that force a 479-TU regeneration (needs user approval), re-porting the Android bring-up and our 43 SDK commits, and taking accuracy changes that likely raise GPU cost. Estimated weeks. **Port one upstream change per card, behind a cvar, measured by in-launch A/B** (process unchanged). A full rebase is a separate, later project.

Reference clone used for this review: `git clone --depth 1 -b development https://github.com/rexglue/rexglue-sdk` (`a42a8bc`, 2026-12-20). The PR numbers above are on that repo.

### 2.2 thextictac/Too-Human-Recomp (the game fork we forked from)

- 66 commits ahead of our fork point `b79034b` (2026-10-07); we're 0 behind it in shared history. Still on SDK 0.10.1 + runtime patch. Target: Linux x86-64 PC.
- Their focus is **progression**, not performance: Chapter 1 complete, Chapter 2 (Aesir Airport, Ice Forest, Cyberspace, `w02_07` bosses) reached with save/reload verified (`docs/KNOWN-ISSUES.md` there).
- Files changed since our fork point:

| File | Change | Meaning for us |
|---|---|---|
| `port/toohuman_manifest.toml` | +299 / −1 | Adjustor/vtable thunks and functions codegen missed. **Hypothesis:** without them, later chapters hit the same faults/`[port-discovery]` stalls on our build. Needs codegen regen (user approval) + full rebuild. |
| `patches/rexglue-runtime-patches.patch` | +2,988 / −153 | Runtime fixes (script-error recovery, Equip dispatch, null-vtable cases, placeholder-frame skip). Against a near-identical SDK base, so it should apply more easily than upstream SDK changes; overlaps with our patch must be checked. |
| `port/src/guest_hooks.*`, `check_save.cpp`, `playtest_state.*`, `toohuman_app.h` | new | Hooks + an unattended playtest harness (actor telemetry, teleport, autopilot). |
| Settings overlay (a1848da) | – | F4 overlay with frame cap and resolution scale; a reference for a Thor 30 fps cap. |
| 9ed86ce | – | "Skip frames with async placeholder draws instead of presenting them" — relevant to hitches. |

Plan: separate track after the performance phases (Phase 5).

---

## 3. Plan

Rules that apply to every step: one behavior change per run or per in-launch A/B arm; performance and visual changes never in the same run; `probe` builds never shipped; screenshot check after every behavior change; RUN_LOG entry (Hypothesis → Measurement → Result → Verdict) before the next step; commit + tag `run-NNN` in both repos.

### Phase 0 — Restart and backup (one session)

| # | Step | Needs | Done when |
|---|---|---|---|
| 0.1 | Push the project repo to `origin` (backs up the SDK patch too). Consider a private remote for the SDK `too-human` branch. | **User OK** | `git status` shows `main` level with `origin/main` |
| 0.2 | Reboot the Thor, `thor_snapshot.sh`, confirm `sched_boost = 1`, cores 4/1 | – | snapshot shows FAST |
| 0.3 | Deploy with `vulkan_spirv_tfetch_specialize = true` in the device toml; user playtest bridge → combat → boss (watch colors, brightness, hitches entering new areas) | User playtest | RUN_LOG entry with the user's observation |
| 0.4 | If OK: default on, new build tag, bench | – | bridge frame GPU ≈ 42.5 ms confirmed |
| 0.5 | Prune `activeContext.md` "In progress" (T-050 now covered by RUN_LOG) | – | memory bank current |

### Phase 1 — CPU and device levers (mostly no code)

| # | Step | Hypothesis | Measurement | Exit |
|---|---|---|---|---|
| 1.1 | **Boss-arena bench route** (save `docs/history/save_backups/2026-11-28_thor_playtest_119/`; manual or a `thor_bench.sh` route) | – | repeatable boss window with matching draws/f (~8,100) | two runs within ~1 ms of each other |
| 1.2 | **Per-draw CP cost counter** (instrumentation, no OK needed): CP busy split per draw / per packet type in heavy scenes | – | `[port-perf-cp]` + new counter on bridge vs boss | we know which CP paths scale with draws |
| 1.3 | **H-CAP1: ClusterTune off vs on** in the boss arena and combat (prime capped 2.09/3.19 GHz, mid 2.05/2.80; CP thread ~86 % on prime) | CP busy falls roughly with the clock in CP-bound scenes (up to ~30 %) | matched A/B on 1.1; CP busy, gpu, p50, temperatures, `gmhz` | verdict + thermal cost; **user decides** whether to keep the cap |
| 1.4 | **Make FAST stick**: find what sets `sched_boost` (ClusterTune, perf HAL, other); test holding it from the app or a setting | SLOW sessions come from `sched_boost = 0` (correlation 100/100) | snapshots across reboots / idle periods | no SLOW session in a week of runs, or a documented workaround |

### Phase 2 — Bridge GPU to ≤ 37 ms (gap ~5.5 ms after T-050)

| # | Step | Type | Hypothesis | Measurement | Exit |
|---|---|---|---|---|---|
| 2.1 | **Multiply probe**: drop the "0 × x = 0" emulation (FMul + 2 FAbs + NMin + FOrdEqual + Select per guest multiply) | probe | 1–2 ms frame GPU | in-launch A/B, screenshots (allowed to look wrong) | ceiling known |
| 2.2 | If 2.1 pays: keep the zero check only where the shader needs it (operand provably non-NaN/Inf or result unaffected), behind a cvar | perf | most of the 2.1 ceiling with identical screenshots | A/B pairs + `spirv-val` + screenshots | default on after playtest |
| 2.3 | **Trivial pixel shader probe** (plan item from V2) | probe | splits the ~10.4 ms fragment cost into shader vs fill | in-launch A/B | decides whether resolution/post trade-offs (4.2) are worth it |
| 2.4 | **Port `direct_host_resolve` (#789)** behind a cvar | perf | part of the ~8.4 ms resolve → texture round trip (≤ ~3.9 ms reachable per V2 estimate) | A/B + screenshots (resolves broke visuals in Run 092: keep aliasing and exp-bias semantics) | default on after playtest |
| 2.5 | Next translator cleanup (main loop / program-counter switch; rest of VS body ~5.2 ms) | perf | unknown | stats + A/B | only if 2.1–2.4 leave a gap |
| 2.6 | Depth `xfer` ping-pong (~4.9 ms) | perf | some of it avoidable | A/B | only if needed |

### Phase 3 — Combat and boss: CP side

Ordered by what 1.2 shows; default order below. One card each, cvar default off, in-launch A/B on the boss route, then playtest, then default on.

| # | Port | Expected effect (hypothesis) |
|---|---|---|
| 3.1 | #752 descriptor reuse + dynamic constant buffers | fewer descriptor writes per draw on CP; may also cut the ~2.7 ms constants-rebind GPU cost |
| 3.2 | #757 lock-free shared-memory range check | less CP time per draw |
| 3.3 | #763 bulk register writes | less PM4 parse time |
| 3.4 | #766 cheaper draw extent / shader analysis (first measure what `execute_unclipped_draw_vs_on_cpu` costs us) | less CP time per draw |
| 3.5 | #764 viewport reuse | small |
| 3.6 | #788 / #753 async translation + pipelines, and the game fork's placeholder-frame skip (9ed86ce) | fewer hitches on new areas (smoothness, not average) |
| 3.7 | Upstream kernel locking changes | only if a guest thread, not CP, shows as the limit |

### Phase 4 — Pacing and visual trade-offs (separate runs from Phases 2–3)

| # | Step | Notes |
|---|---|---|
| 4.1 | **30 fps cap with even pacing** (present every 2nd vblank at 60 Hz / every 4th at 120 Hz; no 33/50 alternation). References: upstream `gpu.vblank_rate`, `precise_pacing`; game fork frame cap | Measure with `[port-perf-hist]`; target ≥ 95 % of frames at 33.3 ms in matched scenes |
| 4.2 | **Visual trade-offs** (approved in principle by the user, 2026-11-08), only if combat is still over 33 ms: cheaper or skipped post-processing passes (part of the resolve round trip), guest-side MSAA reduction, lower internal resolution if the runtime supports it | Never with a perf change. `native_2x_msaa = false` is known to be **slower** (2x guest → 4x host). Each one gets screenshots + user sign-off |
| 4.3 | 40 fps on the 120 Hz panel | stretch goal, only after a stable 30 |

### Phase 5 — Validation and playability

| # | Step | Needs |
|---|---|---|
| 5.1 | **M3:** 20-minute session across bridge, combat, boss at a stable 30, thermals logged | user playtest |
| 5.2 | Import the game fork's manifest thunks (+299 lines) → codegen regen + full rebuild | **User approval (codegen)** |
| 5.3 | Merge relevant runtime fixes from the game fork's patch (script errors, Equip, null vtables) after diffing against ours | card per fix group |
| 5.4 | Optional: reuse their playtest harness ideas (actor telemetry, autopilot) for an automated combat bench | – |
| 5.5 | Later project: full rebase onto upstream SDK | separate decision |

---

## 4. Decisions needed from the user

| # | Decision | When |
|---|---|---|
| D1 | OK to push the 140 project commits to `origin` (and whether to add a private remote for the SDK branch) | Phase 0 |
| D2 | T-050 playtest verdict → default on | Phase 0 |
| D3 | OK to run the ClusterTune off/on A/B (H-CAP1), and whether to keep the cap if it helps | Phase 1 |
| D4 | OK for the multiply probe and later probes (probes need OK per workflow) | Phase 2 |
| D5 | Which visual trade-offs are acceptable, if Phases 1–3 aren't enough | Phase 4 |
| D6 | Codegen regeneration for the game fork's manifest thunks | Phase 5 |

## 5. Risks

| Risk | Mitigation |
|---|---|
| Work lost (nothing pushed, SDK branch local only) | Phase 0.1 |
| SLOW device state makes playtests unrepresentative | Phase 1.4; snapshot before every run |
| Upstream ports pull in visual regressions (resolve paths broke visuals before, Run 092) | cvar default off, screenshots, user playtest before default on |
| CP-bound boss scenes don't move enough with code changes | H-CAP1 sizes the clock lever first; visual trade-offs as fallback |
| Thermals rise if ClusterTune is removed | log temps in H-CAP1; user decides |

## 6. Expected outcome (hypothesis)
- **Bridge:** stable 30 after Phase 0 + 2.1–2.4 (needs ~5.5 ms; candidates add up to more than that, ceilings not additive).
- **Combat / boss:** decided mainly by Phase 1.3 and 1.2. If the clock lever cuts CP busy substantially, Phase 3 is short; if not, Phase 4.2 trade-offs are the likely route.
