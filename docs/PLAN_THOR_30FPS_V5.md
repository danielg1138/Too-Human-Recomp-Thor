# Plan v5: GPU-First Path to Stable 30 FPS on the Ayn Thor Max

> Written 2026-12-23, sitting alongside [PLAN_THOR_30FPS_V4.md](PLAN_THOR_30FPS_V4.md) (left untouched for reference). Updated 2026-12-26 after completing Phases 0–2 (`run-103cg`) and validating [AUDIT_2026_12_26.md](AUDIT_2026_12_26.md). Process rules remain [PROCESS_V3.md](PROCESS_V3.md) and `.clinerules/00-project-core.md`. Every number below comes from `RUN_LOG.md`, saved Thor logs (`toohuman_159`–`164`), and SDK code inspection unless explicitly marked **Hypothesis**.

---

## 1. Strategic Summary & Core Rules

1. **Tight targets:** Stable 30 FPS requires **GPU ≤ ~32 ms** and **CP busy ≤ ~30 ms** (≥ 95% frames ≤ 34 ms). A 20 FPS combat floor (3 vblanks at 60 Hz = 50.0 ms) is **not free**—it requires **GPU ≤ ~48 ms** and **CP busy ≤ ~48 ms**.
2. **GPU is confirmed #1 bottleneck everywhere (Run 103cd/103ce):** Combined `#757 + #763` cut boss CP busy by **−10.5 ms** (`51.6 → 41.1 ms`), and T-055 (`gpu_per_draw_timers = false`) cut bridge CP busy by another **−4.8 ms** (`24.8 → 20.0 ms`, `1.11 µs/draw`, extrapolating to **~32 ms** in the boss, **Hypothesis** until measured in Step 3.6).
3. **Shader translation status after Phase 2:**
   - VS texture-fetch sign specialization is **closed** (`vs_tex_draws = 0.0/f`, Run 103cf).
   - Main-RT pixel shader ALU + texture sampling has only **5.26 ms** remaining on the bridge after T-050 and T-052 (Probe 2.2, Run 103cg).
   - The remaining **12.32 ms** of Main RT is **translated VS + raster/depth/MSAA fill** — split unknown since Run 103bg predated T-044/T-052 → re-run the **trivial VS probe** (Step 3.2) before D4.
4. **Key Phase 3 levers (updated per [AUDIT_2026_12_26.md](AUDIT_2026_12_26.md)):**
   - **Direct resolve → target the ~3.7 ms texture reload** (`tex` dispatches `2.04 ms` + untimed buffer-to-image copy gap `~1.7–2.1 ms`), NOT `dump + cpy` while still writing shared memory. Best first candidates: full-screen 1280×720 1× color resolves (46% of reloaded bytes in `toohuman_088` → **~1.7 ms Hypothesis**), invalidating host textures on format reuse (Run 092 lesson). A single-pass RT→shared-memory shader replacing `dump + cpy` is a separate option to size independently.
   - **Bring T-036 forward from Phase 6:** fixing T-031's stale-vertex bug recovers avoidable main-RT splits (`covered` = 18/f bridge → 35/f bridge combat → 44–50/f boss → estimated **~1.1 ms bridge / ~2.1 ms bridge combat / ~2.7–3.1 ms boss, Hypothesis**).
   - **Scope Decision D4 to ALL combat (not just boss):** bridge combat (`44.4 ms` GPU, max `49.7 ms`) and heavy combat (`39.9–41.7 ms`) also sit well above 32 ms.
5. **Retired CP ports (unchanged):** `#752` dynamic UBOs already present (`VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER_DYNAMIC`), `#766` draw extent already `false` by default, `#764` viewport reuse worth ~0.04 ms/frame.

---

## 2. Confirmed Baseline (2026-12-26, Stock `sched_boost = 0`, `gmhz = 680`)

### 2.1 Per-Scene Status (Runs 103cd–103cf, `toohuman_160.1`, `160`, `161`, `163`)

| Scene | Log | draws/f | GPU | CP busy | Frames ≤ 34 ms | Gap to 32 ms GPU |
|---|---|---|---|---|---|---|
| Cyberspace | `160` | 1,733 | **27.2 ms** | 15.6 ms | **96%** | ✅ 0 ms (locked 30) |
| Interior | `160.1` | 3,516 | **33.5 ms** | 24.4 ms *(pre-T-055)* | 88% | −1.5 ms |
| Bridge idle | `163` / `161` | 4,305 | **36.0 / 35.8 ms** | **21.1 / 20.0 ms** *(T-055 off)* | 79% | −4.0 ms |
| Post-boss | `160` | 5,163 | **36.0 ms** | 29.1 ms *(pre-T-055)* | 67% | −4.0 ms |
| Heavy combat | `160.1` | 7,519 | **39.9 ms** *(wide spread)* | 34.7 ms *(pre-T-055)* | 21% | −7.9 ms |
| **Bridge combat** (`14:40:14–14:41:10`) | `160.1` | 4,633 | **44.4 ms (max 49.7)** | 33.1 ms *(pre-T-055)* | **33%** | **−12.4 ms** |
| Boss arena | `160.1` | 8,084 | **49.8 ms (max 55.8)** | 41.1 ms *(pre-T-055; ~32 ms est.)* | 1% | −17.8 ms *(~88% ≤ 50 ms)* |

### 2.2 GPU Pass Breakdown & Avoidable Main-RT Splits

| Scene | Main RT | Main-RT passes | `xfer`* | `dump + cpy` | `tex` reload | Untimed gap | Avoidable splits (`covered`) | T-036 est. (**Hypothesis**) |
|---|---|---|---|---|---|---|---|---|
| Bridge idle | 17.4 ms | 32 | 7.2 ms | 4.5 ms | 2.0 ms | 2.1 ms | 18/f (of 25) | ~1.1 ms |
| Interior | 14.3 ms | 47 | 7.1 ms | 4.8 ms | 2.1 ms | 2.1 ms | 24/f (of 38) | ~1.5 ms |
| Post-boss | 15.4 ms | 38 | 7.2 ms | 4.6 ms | 2.1 ms | 2.1 ms | 19/f (of 32) | ~1.2 ms |
| Bridge combat | 23.4 ms | 58 | 7.6 ms | 5.1 ms | 2.1 ms | 2.4 ms | 35/f (of 49) | ~2.1 ms |
| Heavy combat | 21.2 ms | 37 | 6.9 ms | 4.9 ms | 2.2 ms | 2.0 ms | 18/f (of 31) | ~1.1 ms |
| Boss arena | 28.2 ms | 68 | 9.3 ms | 4.9 ms | 2.0 ms | 2.2 ms | 44–50/f (of 62–68) | **~2.7–3.1 ms** |

*\* `xfer` includes the game's own guest depth pass (~2 ms bridge, ~3.7 ms boss), which is not copying.*
*Note: `direct_host_resolve` already exists (`render_target/cache.cpp:60`, default `true`), calling `TryResolveCopyDirectly` (`vulkan/render_target_cache.cpp:6425`), which is a stub returning `false` (`res_direct/fall=0/20`). Flip default to `false` before adding any new direct-resolve code.*

---

## 3. Execution Plan

Rules unchanged from Process v3: one behavior change per run or in-launch A/B arm; performance, visual, and `probe` changes never mixed; `probe` builds never shipped (archive patch and revert immediately); open and verify bridge screenshots after every behavior change; `RUN_LOG.md` entry (Hypothesis → Measurement → Result → Verdict) + commit + tag `run-NNN` in both repos before moving on.

### Completed Phases (Phases 0–2)

| Phase | Status | Confirmed Summary |
|---|---|---|
| **Phase 0** — Sync & Lock In `R103cc-cp-fast-on` | ✅ **Done** (`run-103cd`) | Repo synced (`642719f`); combined `#757 + #763` smoke (`toohuman_159`: bridge CP `25.4 ms`) + multi-area playtest (`toohuman_160.1`/`160`: boss CP `51.6 → 41.1 ms` **−10.5 ms**, visually clean **D1**). GPU confirmed #1 bottleneck everywhere. |
| **Phase 1** — Measurement Hygiene | ✅ **Done** (`run-103ce`, `103cf`) | **1.3** T-055 `gpu_per_draw_timers = false` saved **−4.8 ms** bridge CP (`24.8 → 20.0 ms`, `1.11 µs/draw`, defaulted `false`). **1.2** High Perf toggle (`performance_mode=2`) kept `sched_boost=0` / `3/0`; stock state accepted as baseline. **1.1** `playtest_154` loads at `4,003 d/f` (keep bridge idle + `playtest_119` / manual playtests). |
| **Phase 2** — Cheap Shader Checks | ✅ **Done** (`run-103cf`, `103cg`) | **2.2** T-056 `[port-vs-tex-signs]` measured **`vs_tex_draws = 0.0/f`** → **Phase 2.3 (VS tfetch spec) CLOSED**. **2.1** Probe 2.2 trivial PS (`toohuman_164`, reverted) proved only **5.26 ms** of Main-RT PS shader cost remains (`17.58 → 12.32 ms`) and confirmed the **~3.7 ms** texture reload path (`tex` `2.04 → 0.16` + untimed gap `2.10 → 0.37 ms`). |

---

### Phase 3 — Render-Target Copying, T-036, VS Probe & Combat Decision (Active)

*Test Steps 3.3, 3.4, and 3.5 strictly separately (one behavior change per run).*

| # | Step | Type | Hypothesis / Goal | Measurement & Done When |
|---|---|---|---|---|
| **3.0** | **`thor_bench.sh` save backup (prerequisite before any bench run):** update `push_save` to pull a timestamped backup of any modified device save into `docs/history/save_backups/` before `rm -rf`. | script fix | Prevents bench runs from overwriting playtest progress. | Device save backed up automatically before every overwrite |
| **3.1** | **Combined resolve + `xfer` audit (instrumentation only):** `NotifyResolveFrameEnd` currently dumps only the 3rd and 20th frames (intro), so add a small default-off cvar to print the resolve classification report periodically or above a draw count, then capture a **bridge** (and ideally **combat**) report alongside `[port-perf-xfer-pairs]`. Verify: (a) which full-screen 1280×720 1× color resolves qualify to skip the **~3.7 ms texture reload** safely with format-reuse invalidation; (b) confirm resolves 09–11 are second-half tiles (not unused); (c) separately size a single-pass RT→shared-memory shader (`dump + cpy`); (d) rank top non-guest-depth `xfer` pairs. | instrumentation only | Full-screen 1280×720 1× color resolves (46% of reloaded bytes) can skip the reload for **~1.7 ms** (Hypothesis) without Run 092 visual corruption, and top `xfer` pairs offer another **~1.5–3 ms**. | Written go/no-go naming the exact resolves, format-aliasing safety rules, and top `xfer` targets (**User OK D2** before coding 3.4) |
| **3.2** | **Re-run trivial vertex shader probe (two launches with ladder):** manually rebase `docs/history/probes/T-041_probe_trivial_vs.patch` (includes the T-040 ladder; no longer applies cleanly) onto current HEAD (never shipped; archive & revert right after). Run two launches — real VS and trivial VS — each with `--ab "probe_ladder=0,1,4"`. Comparing Arm 1 (no pixels, one triangle/draw) across the two launches isolates per-draw VS cost without pixel-drop confounding. | probe (**User OK D3b**) | Splits the remaining **12.32 ms** of Main RT into **translated VS** vs. **raster/depth/MSAA fill**, determining whether more visually-invariant VS work exists before D4. | Two-launch Arm 1 VS vs. fill split recorded in `RUN_LOG.md` |
| **3.3** | **T-036 (brought forward from Phase 6):** fix T-031 (`shm_vertex_upload_block_kb`) broken-mesh bug without losing `#757`. **(a)** First fix the `#757` conflict in `SharedMemory::RequestRanges` (`shared_memory.cpp:682-683`): run the lock-free fast path on the originally requested pages first, and widen only on a miss (when an upload is actually needed); **(b)** run T-036 instrumentation with T-031 on (`[port-shm-ahead] unwatched / stale_hits`) from manual launcher start to test H-T31a — **count `stale_hits` before the fast path's early return, verify the counter sees fast-path requests, and if it reads zero repeat with `shm_request_lockfree = false` before applying the stop rule** (**stop rule:** if instrumentation still does not support H-T31a, stop and reassess before trying page-clipping); **(c)** clip widening to writable guest pages, then verify with bridge A/B + several manual-launcher starts + combat. | correctness → perf (**User OK D3c** for T-031 on) | Recovering avoidable main-RT splits (`covered` = 18/f bridge, 35/f bridge combat, 44–50/f boss) saves **~1.1 ms bridge / ~2.1 ms bridge combat / ~2.7–3.1 ms boss** with zero broken meshes and no CP regression. | H-T31a verified, 0 broken meshes across manual launches, confirmed bridge + combat GPU gain, and **no rise in CP busy** |
| **3.4** | **Direct-resolve prototype targeting the texture reload** *(only if 3.1 is Go and D2 approved)*: **(a)** first flip `direct_host_resolve` default from `true` → `false` (`render_target/cache.cpp:60`); **(b)** implement direct host-texture writes (with format-reuse invalidation) for the approved resolves behind it. | perf (visually invariant) | Skips the shared-memory → host-texture reload (`tex` dispatches + copy gap) on the approved resolves for **~1.7 ms** GPU across all scenes (Hypothesis). | Bridge A/B + screenshot check + combat/boss playtest (check bloom, lighting, reflections, HUD, boss effects) |
| **3.5** | **Non-guest-depth `xfer` reduction** *(guided by 3.1)*: eliminate or coalesce top redundant `xfer` pairs behind a cvar (default `off`). | perf (visually invariant) | Recovers **~1.5–3 ms** GPU across all scenes. | Bridge A/B + screenshot check + playtest |
| **3.6** | **Combat + boss playtest (fan in Smart mode):** full multi-area playtest (bridge idle, bridge combat, interior, heavy combat, boss, post-boss) on the post-3.3–3.5 build. | **User playtest** | Measures **real** boss CP busy with `gpu_per_draw_timers = false` (testing the ~32 ms projection) and post-Phase-3 GPU across all combat scenes. | Complete scene table + Smart-fan thermals in `RUN_LOG.md` |
| **3.7** | **Decision D4 (all combat — bridge combat, heavy combat, and boss):** compare Step 3.6 numbers against 30 FPS (`≤ 32 ms`) vs. 20 FPS combat floor (`≤ 48 ms` GPU & CP). | **User Decision (D4)** | Visually-invariant wins **could** bring Cyberspace, Interiors, Bridge idle, and Post-boss under 32 ms and bring Boss under the 48 ms 20 FPS floor; bridge/heavy combat (~36–40 ms) still need visual trade-offs for 30 FPS. | User chooses: **(a) visual trade-offs** (guided by Probe 2.2 + Step 3.2 VS probe: MSAA probe, shader simplification, or sub-1× resolution research) to chase 30 FPS in combat, OR **(b) accept a 20 FPS combat floor (`≤ 48 ms`)** while locking 30 FPS in exploration |

---

### Phase 4 — Conditional CP Optimization (Waits for Step 3.6 + Decision D4)

**Trigger:** Run only if Step 3.6 shows CP busy exceeds the target chosen in D4 (**≤ ~30 ms** if chasing 30 FPS in combat/boss; **≤ ~48 ms** if accepting a 20 FPS combat floor—in which case Phase 4 is likely **skipped**, since boss CP was already `41.1 ms` pre-T-055 and is projected near ~32 ms with T-055 off).

| # | Step | Hypothesis | Measurement | Exit |
|---|---|---|---|---|
| 4.1 | **Profile `bind` (~7.3 ms in boss):** add a lightweight sub-timer split inside `bind` to find what dominates it before optimizing. | One sub-step inside `bind` dominates. | Heavy-scene breakdown | Ranked `bind` hotspot → targeted card if ≥ ~2 ms |
| 4.2 | **Deferred command replay (`def_exec`, ~8–9.7 ms in boss):** investigate moving secondary/deferred command buffer execution off the CP thread onto a worker thread. | **Hypothesis:** overlapping `def_exec` cuts boss CP busy by ~4–7 ms. | Prototype behind cvar + heavy-scene A/B + playtest | CP busy under the D4 target |

---

### Phase 5 — Frame Pacing & M3 Validation

*Start only once target scenes have both GPU and CP busy under their D4 budgets (`≤ ~32 ms` / `≤ ~30 ms` for 30 FPS scenes; `≤ ~48 ms` if 20 FPS combat floor chosen).*

| # | Step | Notes | Done when |
|---|---|---|---|
| 5.1 | **Even 30 FPS pacing:** cap at every 2nd vblank (60 Hz) or every 4th vblank (120 Hz) to eliminate 33/50 ms alternation. Reference: upstream `#792` (`precise_pacing`), `gpu.vblank_rate` (behind cvar—changes guest timing), game fork frame cap (`a1848da`). | Measure with `[port-perf-hist]` and log Smart-fan thermals. | ≥ 95% of frames ≤ 34 ms in 30 FPS target scenes |
| 5.2 | **M3 Validation:** 20-minute sustained playtest across bridge, interiors, combat, and boss arena with Smart-fan thermals and frame histograms logged. | **User playtest** | Stable 30 FPS (and chosen combat floor) + acceptable thermals documented in `RUN_LOG.md` |

---

### Phase 6 — Post-30 FPS Quality, Progression & Polish (Off Critical Path)

Only after M3 is signed off:
1. **Hitch reduction:** port `#788` / `#753` (async shader translation & pipeline creation) and game-fork placeholder-frame skip (`9ed86ce`).
2. **Progression (`thextictac/Too-Human-Recomp`):** import manifest thunks (+299 lines in `port/toohuman_manifest.toml`) → codegen regen + full rebuild (**User OK D6**), plus selective runtime fixes (script-error recovery, Equip dispatch, null-vtable guards).

---

## 4. Housekeeping (Before Next Bench Run)

- **`thor_bench.sh` save safety:** update `push_save` to auto-backup any modified device save into `docs/history/save_backups/` before `rm -rf`, so playtest progress is never overwritten.
- **Session check (`thor_log.py`):** stop using `cp_idle` to judge SLOW (faster CP code raises idle time naturally); judge FAST/SLOW by `menu proc_cpu` and `sched_boost`.
- **Docs & git:** add a brief `tasks/done/T-057-probe-trivial-ps.md` card, commit `SESSION_SUMMARY_2026_12_26.md` + `AUDIT_2026_12_26.md` + updated `PLAN_THOR_30FPS_V5.md`, and push `main` (4 commits ahead of `origin/main`).

---

## 5. Decisions Needed from the User

| # | Decision | When |
|---|---|---|
| **D1** | ~~Playtest verdict on `R103cc-cp-fast-on`~~ **Done (Run 103cd, visually clean)** | Phase 0.3 |
| **D3** | ~~OK for Probe 2.2 (trivial PS)~~ **Done (Run 103cg)** | Phase 2.1 |
| **D3b** | OK for **Step 3.2** (re-run trivial VS probe, two launches with ladder, never shipped) | Phase 3.2 |
| **D3c** | OK for **Step 3.3** (T-036 runs with T-031 on, instrumentation first) | Phase 3.3 |
| **D2** | OK to implement direct-resolve prototype (skipping reload) if Step 3.1 audit supports it | Phase 3.1 → 3.4 |
| **D4** | **All-combat target** (bridge combat, heavy combat, boss): visual trade-offs for 30 FPS (`≤ ~32 ms`) vs. 20 FPS combat floor (`≤ ~48 ms` GPU & CP) | Phase 3.7 (after Step 3.6) |
| **D5** | Push pending commits on `main` to `origin/main` | Any time |
| **D6** | Codegen regeneration for game-fork manifest thunks | Phase 6 |

---

## 6. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| `direct_host_resolve` is currently `true` by default—adding new code directly would enable it silently | Flip `direct_host_resolve` default to `false` first (Step 3.4a) before touching `TryResolveCopyDirectly` |
| Direct resolve or `xfer` shortcuts corrupt visuals (Run 092 lesson) | Mandatory bridge/combat resolve audit first (3.1), format-reuse invalidation, cvar default `off`, screenshot check, full combat+boss playtest before defaulting on |
| T-031 widening corrupts meshes (missing sword in Run 103ay) or disables `#757` fast path | Fix `#757` conflict first (3.3a: lock-free check on requested pages, widen only on miss), run T-036 instrumentation first (3.3b) with H-T31a stop rule, test from manual launcher start, verify CP busy does not rise |
| `thor_bench.sh` overwrites playtest save progress | Add automatic pre-overwrite backup in `thor_bench.sh` (Housekeeping) |
| `#757` lock-free fast path masks `[port-shm-split]` hazard counts | Note in `RUN_LOG.md`; re-test with `shm_request_lockfree = false` whenever investigating shared-memory hazards |
| `sched_boost = 0` (SLOW) vs `1` (FAST) confounds cross-run CP comparisons | Judge by `menu proc_cpu` + `sched_boost` (not `cp_idle`), record in `RUN_LOG.md`, prefer in-launch A/Bs |
