# Plan v5: GPU-First Path to Stable 30 FPS on the Ayn Thor Max

> Written 2026-12-23, sitting alongside [PLAN_THOR_30FPS_V4.md](PLAN_THOR_30FPS_V4.md) (left untouched for reference), following validation of [AUDIT_2026_12_23.md](AUDIT_2026_12_23.md) and a follow-up plan audit. Process rules remain [PROCESS_V3.md](PROCESS_V3.md) and `.clinerules/00-project-core.md`. Every number below comes from `RUN_LOG.md`, saved Thor logs (`toohuman_154`, `157`, `158`), and SDK code inspection unless explicitly marked **Hypothesis**.

---

## 1. Why Plan v5 Supersedes Plan v4 (and the Previous Phase 4 Prompt)

The previous continuation prompt targeted Phase 4 CP ports (`#764` viewport reuse, `#766` draw extent, `#752` dynamic UBO constants) plus VS `9C5C` texture-fetch sign specialization (Step 3.2). Re-verifying the logs and SDK code changes those priorities:

1. **Tighten the GPU target from `≤ 35–37 ms` to `≤ ~32 ms`.** A 30 FPS frame budget is 33.3 ms. At 34.7–36.1 ms GPU (Interior / Bridge idle), only p50 hits 33.4–33.6 ms while p90 remains 49.5–50.1 ms (only 77–83% of frames ≤ 34 ms). Stable 30 FPS requires **GPU ≤ ~32 ms** and **CP busy ≤ ~30 ms**. (A 20 FPS fallback is 50.0 ms / 3 vblanks at 60 Hz, which is **not free**—it still requires both **GPU ≤ ~48 ms** and **CP busy ≤ ~48 ms**.)
2. **Lock in and measure `R103cc-cp-fast-on` before writing more CP code.** The APK/jniLibs on disk carry `R103cc-cp-fast-on` (`#757` + `#763` both default on), but no local log has that tag—the two ports were timed separately on bridge idle (`toohuman_157` / `toohuman_158`, both SLOW sessions), never together, and never playtested in combat or the boss arena.
3. **Remove `#752`, `#766`, and `#764` from the roadmap.**
   - **`#752` (dynamic UBO constants) is already in our SDK:** `src/graphics/vulkan/command_processor.cpp` already uses `VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER_DYNAMIC` (lines 2452, 8630, 8831, 8855) and reuses texture descriptor sets (`[port-perf-dcb]` confirms set 1 is bound 2,887 times/pass with only 7 set changes).
   - **`#766` (draw extent)** targets `execute_unclipped_draw_vs_on_cpu`, which is **already `false` by default** (`src/graphics/util/draw_extent_estimator.cpp:27`).
   - **`#764` (viewport reuse)** is negligible: `draw_util::GetHostViewportInfo` still runs per draw (the `viewport=0..1` count in `[port-perf-dcb]` only counts emitted `vkCmdSetViewport` commands), but upstream's own figure is ~5 ns/draw, or **~0.04 ms** per 8,100-draw boss frame.
4. **Shift primary focus back to GPU—combining cheap shader wins first, then render-target copying.** With `#757` + `#763` projected to cut boss CP busy by ~10 ms (to ~41 ms, **Hypothesis** until measured), GPU (49.2 ms boss, 54.3 ms heavy stretch, 36.1 ms bridge) is likely the binding limit again. Closing the ~4.1 ms bridge gap to ≤ 32 ms will likely require stacking multiple levers:

| Step | Likely GPU gain (**Hypothesis**, unmeasured) | Effort / Risk |
|---|---|---|
| VS `9C5C` texture-fetch sign specialization (after Counter 2.3) | ~0.5–1.5 ms | Low — reuses proven T-050 pattern |
| Targeted direct host resolve (small subset of `#789` idea) | ~2–3 ms (only targets `dump + cpy` ~4.5–4.9 ms; `~2.1 ms` `tex` reload stays) | Medium–High — Run 092 visual regression risk |
| Non-guest-depth `xfer` reduction | ~1.5–3 ms (out of 4.7–5.7 ms) | Medium — EDRAM ownership semantics |
| **Combined** | **~4–7.5 ms** | Plausible path to locked 30 FPS on bridge & interiors |

5. **Keep CP work conditional on the Phase 0 playtest, Phase 1 timer test, and the boss FPS decision (D4).** If boss CP still needs work, profile what actually makes up the ~9 ms `bind` time and/or target deferred command replay (`def_exec`, ~7.7–8 ms).

---

## 2. Confirmed Baseline (2026-12-23)

### 2.1 Measured Performance (All Dec 20 Sessions Were SLOW, `sched_boost = 0`)

| Scene | Log | draws/f | GPU | CP busy | p50 / p90 | Avg FPS | Frames ≤ 34 ms | Gap to 32 ms GPU |
|---|---|---|---|---|---|---|---|---|
| Interior | `154` | 3,538 | 34.7 ms | 29.0 ms | 33.4 / 49.5 ms | ~28 | 83% | −2.7 ms |
| Bridge / early combat | `154` | 4,627 | 35.6 ms | 31.3 ms | 33.6 / 50.1 ms | ~27 | 77% | −3.6 ms |
| Bridge idle (`#757` on) | `158` | 4,305 | 36.1 ms | 26.5 ms | 33.6 / 50.0 ms | ~27 | 78% | −4.1 ms |
| Post-boss | `154` | 5,063 | 36.7 ms | 35.2 ms | 49.7 / 50.6 ms | ~23 | 37% | −4.7 ms |
| Heavy combat | `154` | 7,268 | 43.5 ms | 45.4 ms | 50.2 / 66.2 ms | ~19 | 1% | −11.5 ms |
| New room | `154` | 8,532 | 43.6 ms | 47.4 ms | 50.1 / 51.2 ms | ~19 | 0% | −11.6 ms |
| Boss arena | `154` | 8,129 | 49.2 ms | 51.6 ms | 66.3 / 67.2 ms | ~16 | 0% | −17.2 ms |
| Earlier heavy stretch (`21:42:38–21:43:02`) | `154` | 7,572 | 54.3 ms | 55.2 ms | 66.4 / 83.0 ms | ~16 | 0% | −22.3 ms |

*(Log `154` = `R103ca-fastmul`, predating `#757` and `#763`. Bridge in-launch A/Bs measured `#763` at −2.0 ms CP busy in `toohuman_157` and `#757` at −3.4 ms CP busy in `toohuman_158`.)*

### 2.2 Fixed Render-Target Copying Cost (GPU, Confirmed Across All Scenes)

| Scene | Resolve chain (`dump + cpy` / `tex` reload) | Real `xfer` (excl. guest-depth `0x06842E0`) | Total RT copy | Main RT (`0x0C84000`) |
|---|---|---|---|---|
| Bridge idle | 6.6 ms (~4.5 + ~2.1) | 4.8 ms | **11.4 ms** | 17.7 ms |
| Interior | 6.8 ms (~4.7 + ~2.1) | 5.1 ms | **11.9 ms** | 15.5 ms |
| New room | 6.5 ms (~4.4 + ~2.1) | 4.7 ms | **11.2 ms** | 22.9 ms |
| Boss arena | 6.9 ms (~4.8 + ~2.1) | 5.7 ms | **12.6 ms** | 27.7 ms |

*(Note: `direct_host_resolve` already exists in `src/graphics/pipeline/render_target/cache.cpp:60` and is `true` by default, calling `TryResolveCopyDirectly` in `vulkan/render_target_cache.cpp:1535`, but it falls back 100% of the time (`res_direct/fall=0/20`) because `TryResolveCopyDirectly` (`vulkan/render_target_cache.cpp:6425`) is a stub that always returns `false`. Its comment says it was disabled because tiled resolves must reach shared memory for multi-format texture aliasing.)*

### 2.3 Boss CP Breakdown (`toohuman_154`, window `21:48:35.180`, 8,156 d/f, pre-`#757`/`#763`)

- `pm4 = 66.4 ms`, `busy = 56.4 ms`, `waits = 10.0 ms (wrm_mem=10.0)`
- `issue = 35.3 ms` — named sub-timers sum to **28.3 ms** (`pre 2.9 + prim 6.3 + tex 6.4 + rt 1.4 + pipe 1.2 + bind 9.1 + draw 1.0`), leaving **7.0 ms unaccounted** inside `issue`. **Hypothesis:** per-draw `CoarsePerfTimer` calls account for a meaningful share of that 7.0 ms.
- `def_exec = 7.7 ms` (~8 ms command-buffer replay on the CP thread).
- `rest = 9.3 ms` (partially targeted by `#763` bulk Type-0).
- Note on `#757` side effect: the lock-free fast path in `src/graphics/shared_memory.cpp:682–710` returns before T-030 page stamps, so `[port-shm-split]` hazard counters may now undercount.

---

## 3. Execution Plan

Rules unchanged from Process v3: one behavior change per run or in-launch A/B arm; performance, visual, and `probe` changes never mixed; `probe` builds never shipped; open and verify bridge screenshots after every behavior change (never claim "pixel-identical" without an actual pixel diff); `RUN_LOG.md` entry (Hypothesis → Measurement → Result → Verdict) + commit + tag `run-NNN` in both repos before moving on.

### Phase 0 — Housekeeping & Lock In `R103cc-cp-fast-on` (1 Session)

| # | Step | Needs | Done when |
|---|---|---|---|
| 0.1 | **Repo & docs sync:** (a) push the 4 unpushed commits on `main` to `origin/main` (optional: private remote for SDK `too-human`); (b) update `memory-bank/activeContext.md` and `progress.md` (add T-050..T-054 entries and point to Plan v5); (c) backfill brief task cards (or a single consolidation note) for T-051..T-054; (d) decide whether to track or remove untracked `docs/history/toml_backups/2026-12-20_pre_run103bu_playtest_toohuman.toml`. | **User OK (D5)** for push | `main` synced with `origin/main`, memory bank current, `git status` clean |
| 0.2 | **Automated smoke check of `R103cc-cp-fast-on`:** run `thor_bench.sh` on the deployed APK, verify `[port-build] build_tag=R103cc-cp-fast-on`, record combined `#757 + #763` bridge CP busy, and verify screenshots (visual check + pixel diff against `R103cb` if claiming invariance). | – | Clean `R103cc-cp-fast-on` bridge log + screenshot check |
| 0.3 | **Combat & boss playtest of `R103cc-cp-fast-on`:** play bridge → combat → boss → new room to check for visual/sync regressions from `#757`/`#763` and measure **real** combined boss CP busy vs. GPU. | **User playtest (D1)** | `RUN_LOG.md` entry with `R103cc-cp-fast-on` tag, real boss CP/GPU table (incl. worst-case heavy stretch), and visual verdict |

---

### Phase 1 — Measurement Hygiene (1 Session, Instrumentation Only)

| # | Step | Hypothesis | Measurement | Exit |
|---|---|---|---|---|
| 1.1 | **Repeatable heavy-scene bench route (~8,000+ d/f):** test **`docs/history/save_backups/2026-12-20_thor_playtest_154/`** (saved around the 8,532 d/f new room; note `2026-11-28_thor_playtest_119/` only reached 5,151–5,721 d/f in Run 103bx) to see where it loads and whether it gives a deterministic ~8,000+ d/f route. | `playtest_154` loads into an ~8,000+ d/f scene suitable for repeatable heavy-load GPU/CP benchmarks. | Two back-to-back runs on the same build | Two heavy-scene runs within ~1 ms on GPU and CP busy (or a documented short walk/save if `playtest_154` loads earlier) |
| 1.2 | **30-min timeboxed `sched_boost` check:** test Thor's built-in Performance/Sport toggle across idle/screen-off with `thor_snapshot.sh` (all Dec 20 runs had `sched_boost = 0` / SLOW). | A device performance toggle holds `sched_boost = 1` / cores 4/1. | `thor_snapshot.sh` before/after idle | Working device toggle, OR timebox expires and we record SLOW/FAST consistently without blocking Phase 2 |
| 1.3 | **Per-draw timer overhead test (new cvar):** add a separate cvar (e.g., `gpu_per_draw_timers`, default `true`) that disables per-draw timers (`pre/prim/tex/rt/pipe/bind/draw/post`) while keeping `gpu_coarse_timers` on so frame-level `pm4` and `busy` still report. | Part of the ~7.0 ms unaccounted boss `issue` time (`35.3 − 28.3 ms`) is the overhead of the per-draw timers themselves. | In-launch A/B on bridge + heavy route (`gpu_per_draw_timers = true` vs `false`) | Exact per-draw timer overhead in ms; default `false` if overhead ≥ ~1 ms |

---

### Phase 2 — Cheap Shader Checks & Low-Risk VS Win (Before Risky Resolve Work)

*Run these first: they are fast, cheap, reuse the proven T-050 pattern, and inform both bridge headroom and the later boss decision.*

| # | Step | Type | Hypothesis | Measurement | Exit |
|---|---|---|---|---|---|
| 2.1 | **Probe 2.2 — Trivial pixel shader probe (main RT):** replace main-RT PS body with constant output behind a probe cvar (never shipped). | probe (**User OK D3**) | Splits Run 103bd's ~10.4 ms main-RT fragment cost into PS ALU vs. raster/fill/bandwidth. | In-launch A/B (`rpseq --by-arm`) on bridge (+ heavy route if available) | Exact PS ALU vs. fill split recorded in `RUN_LOG.md` |
| 2.2 | **Counter 2.3 — VS texture-fetch sign counter:** log sign bytes for VS texture fetches (`[port-vs-tex-signs]`, instrumentation only). | instr (no OK needed) | `VS 9C5C` (50.8% of main-RT draws, 921K+ verts/f) uses a single uniform sign mode, like PS did in Run 103bs. | `[port-vs-tex-signs]` on bridge + heavy route | Confirms whether VS tfetch specialization is worth a card |
| 2.3 | **VS texture-fetch sign specialization (old Step 3.2)** *(only if 2.2 confirms uniform signs)*: extend T-050 pattern to VS behind a cvar (default `off`). | perf (visually invariant) | Recovers **~0.5–1.5 ms** GPU on bridge and more in 8,100-draw boss combat. | 2-pair A/B + `spirv-val` + 0 mismatch counter + screenshots + playtest | Default `on` if confirmed |

---

### Phase 3 — Render-Target Copying & Boss Reality Check

*Targets the remaining ~2.5–3.5 ms needed to bring Bridge idle and Interiors under **≤ 32 ms GPU**, plus ~3.5–6 ms off Combat and Boss.*

| # | Step | Type | Hypothesis | Measurement | Exit |
|---|---|---|---|---|---|
| 3.1 | **Read-only resolve audit:** identify which of the ~20 resolves per frame are safe to resolve directly (no multi-format aliasing or exp-bias; see Run 103at), and review upstream `#789` (~6,900 added lines across 50 files, part 5 of a 15-part series) to design a **small, targeted direct resolve for 1–2 simple resolves** rather than a full port. The existing `TryResolveCopyDirectly` is a stub (§2.2), so this is new code, not a repair. | research (zero code) | A small targeted direct resolve can replace `dump + cpy` (~4.5–4.9 ms; `~2.1 ms` `tex` reload stays) on Too Human's hottest non-aliased resolves for **~2–3 ms** GPU without pulling in 6,900 lines or triggering Run 092 visual corruption. | Written go/no-go assessment (which 1–2 resolve types qualify, aliasing/exp-bias safety, expected ms saved) | Clear Go/No-Go decision (**User OK D2** before coding) |
| 3.2 | **Targeted direct host resolve prototype** *(only if 3.1 is Go and D2 approved)*: (a) first flip the `direct_host_resolve` default from `true` to `false` (`render_target/cache.cpp:60`; no behavior change while the function is a stub); (b) then implement the 1–2 approved resolves behind it, still writing to shared memory. | perf (visually invariant) | Recovers **~2–3 ms** GPU across every scene (bridge, interior, combat, boss). | Bridge A/B + heavy route + pixel-diff / visual screenshot check + **user playtest** (check bloom, lighting, reflections, HUD, boss effects) | Default `on` only if visually clean in playtest and confirmed GPU win |
| 3.3 | **Audit & reduce non-guest-depth `xfer` (4.7–5.7 ms):** inspect `[port-perf-xfer-pairs]` (dominated by base 736 2x↔4x depth ping-pong and base 0 depth/color transfers) to identify redundant ownership transfers or avoidable format/MSAA bounces. | research → perf (cvar default `off`) | Eliminating or coalescing top redundant `xfer` pairs recovers **~1.5–3 ms** GPU across all scenes. | Bridge A/B + heavy route + screenshots + playtest | Default `on` if visually invariant and confirmed win |
| 3.4 | **Boss-arena branch point (Decision D4):** re-evaluate boss GPU after Phases 2 and 3 against both targets: **30 FPS (`≤ ~32 ms`)** vs. **20 FPS floor (`≤ ~48 ms`, 3 vblanks at 60 Hz)**. Note that 20 FPS is not free—boss was 49.2 ms GPU and the heavy stretch 54.3 ms, so even a 20 FPS floor requires ~6+ ms off the heavy stretch. | **User Decision (D4)** | Visually-invariant wins likely get Bridge + Interiors to ≤ 32 ms and bring Boss near/under 48 ms, while 30 FPS in Boss still needs ~10–15 ms more GPU. | Measured boss & heavy-stretch GPU after Phases 2–3 + Probe 2.2 ALU/fill split | User chooses: **(a) visual trade-offs** (MSAA probe, shader simplification, or sub-1× resolution research—each in its own run) to chase 30 FPS in boss, OR **(b) accept a 20 FPS floor (`≤ ~48 ms`) in boss** while locking 30 FPS everywhere else |

---

### Phase 4 — Conditional CP Optimization (Trigger Depends on Decision D4)

**Trigger:** Run only if Phase 0.3 + Phase 1.3 show CP busy exceeds the target chosen in D4:
- **≤ ~30 ms** if targeting 30 FPS in boss/heavy combat, OR
- **≤ ~48 ms** if accepting a 20 FPS boss floor (while still requiring **≤ ~30 ms** on bridge/interiors).

| # | Step | Hypothesis | Measurement | Exit |
|---|---|---|---|---|
| 4.1 | **Profile `bind` (~9 ms in boss):** since dynamic UBO constants (`#752`) and texture-set reuse are already present, add a lightweight sub-timer split inside `bind` to find what actually dominates those ~9 ms before writing any optimization. | One specific sub-step inside `bind` (e.g., constant buffer upload/memcpy, descriptor set lookup, or `CmdVkBindDescriptorSets` recording) dominates the ~9 ms. | Boss/heavy route breakdown | Ranked `bind` hotspot → targeted card if ≥ ~2 ms |
| 4.2 | **Deferred command replay (`def_exec`, ~7.7–8 ms in boss):** investigate moving secondary/deferred command buffer execution off the CP thread onto a worker thread (or reducing replay overhead). | **Hypothesis:** `def_exec` work can overlap off the CP thread, cutting boss CP busy by ~4–7 ms. | Prototype behind cvar + heavy route A/B + stability/playtest | CP busy under the D4 target |

*(Removed/retired: `#752` dynamic UBOs already implemented; `#766` draw extent already off by default; `#764` viewport reuse worth ~0.04 ms/frame; kernel locking / interpreter counters deferred unless a guest CPU thread shows up as the bottleneck.)*

---

### Phase 5 — Frame Pacing & M3 Validation

*Start only once target scenes have both GPU and CP busy under their budgets (`≤ ~32 ms` / `≤ ~30 ms` for 30 FPS scenes; `≤ ~48 ms` if 20 FPS boss floor chosen).*

| # | Step | Notes | Done when |
|---|---|---|---|
| 5.1 | **Even 30 FPS pacing:** cap at every 2nd vblank (60 Hz) or every 4th vblank (120 Hz) to eliminate 33/50 ms alternation. Reference: upstream `#792` (`precise_pacing`), `gpu.vblank_rate` (behind cvar—changes guest timing), game fork frame cap (`a1848da`). | Measure with `[port-perf-hist]` and log thermals (capping bridge/interiors saves heat). | ≥ 95% of frames ≤ 34 ms in 30 FPS target scenes |
| 5.2 | **M3 Validation:** 20-minute sustained playtest across bridge, interiors, combat, and boss arena with thermals and frame histograms logged. | **User playtest** | Stable 30 FPS (and chosen boss floor) + acceptable thermals documented in `RUN_LOG.md` |

---

### Phase 6 — Post-30 FPS Quality, Progression & Polish (Off Critical Path)

Only after M3 is signed off:
1. **Hitch reduction:** port `#788` / `#753` (async shader translation & pipeline creation) and game-fork placeholder-frame skip (`9ed86ce`).
2. **Progression (`thextictac/Too-Human-Recomp`):** import manifest thunks (+299 lines in `port/toohuman_manifest.toml`) → codegen regen + full rebuild (**User OK D6**), plus selective runtime fixes (script-error recovery, Equip dispatch, null-vtable guards).
3. **Parked small wins:** T-036 (T-031 stale-vertex fix, ~0.9 ms).

---

## 4. Decisions Needed from the User

| # | Decision | When |
|---|---|---|
| **D1** | Playtest verdict on `R103cc-cp-fast-on` (combat + boss) | Phase 0.3 |
| **D2** | OK to implement targeted direct host resolve if the Phase 3.1 audit supports it | Phase 3.1 → 3.2 |
| **D3** | OK to run Probe 2.2 (trivial pixel shader on main RT) | Phase 2.1 |
| **D4** | Boss arena target: visual compromises for 30 FPS (`≤ ~32 ms`) vs. 20 FPS floor (`≤ ~48 ms` GPU & CP) | Phase 3.4 |
| **D5** | Push the 4 unpushed commits on `main` to `origin/main` (optional: private remote for SDK `too-human`) | Phase 0.1 (any time) |
| **D6** | Codegen regeneration for game-fork manifest thunks | Phase 6 |

---

## 5. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| `direct_host_resolve` is currently `true` by default—adding new code directly would enable it silently | Flip `direct_host_resolve` default to `false` first (Phase 3.2a) before touching `TryResolveCopyDirectly` |
| Direct resolve or `xfer` shortcuts corrupt visuals (Run 092 lesson) | Mandatory read-only audit first, small 1–2 resolve scope, cvar default `off`, pixel-diff/screenshot check, full combat+boss playtest before defaulting on |
| `#757` lock-free fast path masks `[port-shm-split]` hazard counts | Note in `RUN_LOG.md`; re-test with `shm_request_lockfree = false` whenever investigating shared-memory hazards |
| Unverified combined `#757 + #763` regression in combat/boss | Phase 0.2 smoke check + Phase 0.3 playtest before any new optimization work |
| `sched_boost = 0` (SLOW) confounds cross-run comparisons | Timeboxed check in Phase 1.2; always record `sched_boost` and session check (`FAST`/`SLOW`) in `RUN_LOG.md`, and prefer in-launch A/Bs |
| Chasing boss 30 FPS (or 20 FPS floor) without knowing PS ALU vs. fill split | Run Probe 2.2 (Phase 2.1) before designing any visual trade-off |
