# Session Summary (2026-12-26): Plan v5 Phases 0–2 Complete

> **Checkpoints:** `run-103cd` → `run-103ce` → `run-103cg` (SDK `db30fa4`, project `c76b9e3`; clean non-probe `R103cf-vstsigns` APK installed on Thor).
> **Plan reference:** [PLAN_THOR_30FPS_V5.md](PLAN_THOR_30FPS_V5.md).
> **Note:** Every run today was in stock `sched_boost = 0` (SLOW) with GPU locked at `680 MHz` (`gmhz = 680`). Items marked **Hypothesis** are unmeasured.

---

## 1. What We Accomplished Today

### Phase 0 — Repo Sync & Lock In `R103cc-cp-fast-on` (`run-103cd`)
- **0.1 Repo & docs sync (`642719f`, pushed to `origin/main`):** Committed [AUDIT_2026_12_23.md](AUDIT_2026_12_23.md), [PLAN_THOR_30FPS_V5.md](PLAN_THOR_30FPS_V5.md), backfilled task cards `T-051`–`T-054` in `tasks/done/`, and synced `memory-bank/activeContext.md` and `memory-bank/progress.md`.
- **0.2 Combined smoke check (`toohuman_159.log`, `R103cc-cp-fast-on`):** First confirmed log with `#757` (`shm_request_lockfree`) and `#763` (`cp_type0_bulk`) both on together. Bridge idle (`4,305 d/f`) CP busy dropped **−4.5 ms** (`29.9 → 25.4 ms`, `prim=0.4 ms`, `rest=2.8 ms`). Bridge screenshot (`2.43 MB`) verified clean.
- **0.3 Multi-area combat/boss/Cyberspace playtest (`toohuman_160.1.log` + `toohuman_160.log`, Decision D1):**
  - User visual verdict: *"visually looked fine"* (brief 1–2 s character shimmer right on bridge load that cleared immediately).
  - **Boss CP busy dropped −10.5 ms** (`51.6 → 41.1 ms` at `8,085 d/f`), lifting boss arena from 15 FPS (`p50=66.3`) to steady 20 FPS (`p50=50.1 / p90=50.8 ms`).
  - **Post-boss CP busy dropped −6.0 ms** (`35.2 → 29.2 ms`), lifting p50 from 20 FPS (`49.7 ms`) to 30 FPS (`33.7 ms`).
  - **Confirmed Fact:** GPU is now the #1 bottleneck in **every** measured scene.

### Phase 1 — Measurement Hygiene (`run-103ce`, `run-103cf`)
- **1.3 Per-draw timer overhead (`T-055`, `toohuman_161.log`, `R103ce-drawtimers`):**
  - Added hot-reload cvar `gpu_per_draw_timers` gating the 10 per-draw `CoarsePerfTimer` scopes inside `VulkanCommandProcessor::IssueDraw` while keeping `gpu_coarse_timers` on for frame-level `pm4`, `busy`, `waits`, `def_exec`, and `pres`.
  - In-launch A/B on bridge idle (`4,305 d/f`, 4 cycles): **`busy` dropped 24.8 → 20.0 ms (−4.8 ms / −19.4%, `1.11 µs/draw`)**, `cp7%` dropped ~96% → 82–87%, CPU temp dropped 2–4 °C.
  - **Defaulted `gpu_per_draw_timers = false`** (`R103ce-drawtimers-off`). **Hypothesis:** extrapolates to **~−9.0 ms** in the 8,100 d/f boss arena (`41.1 → ~32 ms`), putting even boss CP near the 30 FPS budget without any further CP ports.
- **1.2 `sched_boost` toggle check (`20261226_143425` / `143546` snapshots):**
  - Confirmed Thor's built-in High Performance toggle (`performance_mode=2`, `fan_mode=4`) keeps `sched_boost=0`, `core_ctl` `3/0`, and ClusterTune caps (`2054 / 2092 MHz`) unchanged. Stock `sched_boost=0` is accepted as our realistic baseline (GPU clock stays `680 MHz` in both states).
- **1.1 Heavy-scene save test (`toohuman_162.log`):**
  - Added `--save` and `--min-dpf` support to `scripts/android/thor_bench.sh` (and fixed `restore_save` cleanup).
  - `docs/history/save_backups/2026-12-20_thor_playtest_154/` loads at **`4,003 d/f`** (smaller than `playtest_119`'s `5,150 d/f` — Too Human checkpoints in calm corridors before heavy rooms). We will keep bridge idle (`4,305 d/f`) as the primary automated bench and use `playtest_119` / manual playtests for heavier scenes.

### Phase 2 — Cheap Shader Checks (`run-103cf`, `run-103cg`)
- **2.2 Counter 2.3 — VS texture-fetch sign counter (`T-056`, `toohuman_163.log`, `R103cf-vstsigns`):**
  - Measured **`vs_tex_draws = 0.0/f`, `vs_tex_fetches = 0.0/f`** across all 3,235 main-RT draws/f on the bridge (and 0.0/f across intro, attract, and menu).
  - **Phase 2.3 (VS texture-fetch sign specialization) is CLOSED** — zero wasted implementation effort.
- **2.1 Probe 2.2 — Trivial pixel shader (`T-057`, `toohuman_164.log`, `R103cg-probe-tps`, reverted):**
  - Replaced pixel shaders with constant `vec4(0.5, 0.5, 0.5, 1.0)` (preserving VS, rasterization, depth, MSAA, and blending; patch archived at [T-057_probe_trivial_ps.patch](history/probes/T-057_probe_trivial_ps.patch), SDK reverted cleanly, clean non-probe `R103cf-vstsigns` APK reinstalled).
  - Total frame GPU dropped **−10.0 ms** (`36.0 → 26.0 ms`, locked 30 FPS `p50=32.9 / p90=33.9 ms`):
    - **Main RT (`0x0C84000`):** `17.58 → 12.32 ms` (**−5.26 ms** = entire remaining Main-RT PS shader ALU + texture sampling ceiling after T-050 and T-052).
    - **Post-processing / other RPs:** `2.52 → 1.24 ms` (**−1.28 ms**).
    - **`tex` reload dispatches:** `2.04 → 0.16 ms` (**−1.88 ms**, skipped because trivial PS sampled 0 textures).
    - **`dump + cpy + xfer`:** unchanged (`11.70 → 11.65 ms`).

---

## 2. Current Performance Snapshot (2026-12-26)

Target for locked 30 FPS: **GPU ≤ ~32 ms** and **CP busy ≤ ~30 ms** (≥ 95% frames ≤ 34 ms).
Target for 20 FPS boss floor: **GPU ≤ ~48 ms** and **CP busy ≤ ~48 ms**.

| Scene | Log / Build | draws/f | GPU | CP busy | p50 / p90 | Gap to 32 ms GPU |
|---|---|---|---|---|---|---|
| Cyberspace | `160` (`R103cc-cp-fast-on`) | 1,733 | **27.2 ms** | 15.6 ms | 32.7 / 33.9 ms | ✅ 0 ms (locked 30) |
| Interior | `160.1` (`R103cc-cp-fast-on`) | 3,516 | **33.5 ms** | 24.4 ms *(~20 ms est. w/ T-055)* | 33.4 / 34.2 ms | −1.5 ms |
| Bridge idle | `161` (`R103ce-drawtimers-off`) | 4,305 | **35.8 ms** | **20.0 ms** | 33.5 / 50.0 ms | −3.8 ms |
| Post-boss | `160` (`R103cc-cp-fast-on`) | 5,163 | **36.1 ms** | 29.2 ms *(~23 ms est. w/ T-055)* | 33.7 / 50.3 ms | −4.1 ms |
| Heavy combat | `160.1` (`R103cc-cp-fast-on`) | 7,552 | **41.7 ms** | 34.8 ms *(~26 ms est. w/ T-055)* | 50.0 / 50.5 ms | −9.7 ms |
| Boss arena | `160.1` / `160` | 8,085 / 8,201 | **49.9 / 49.0 ms** | 41.1 / 41.8 ms *(~32 ms est. w/ T-055)* | 50.1 / 50.8 ms | −17.0 ms *(−1 to −2 ms to 48 ms floor)* |
| New room | `160` (`R103cc-cp-fast-on`) | 8,610 | **45.9 ms** | 44.7 ms *(~35 ms est. w/ T-055)* | 50.4 / 84.3 ms | −13.9 ms |

*(Note: Playtest `160` ran with the Thor fan accidentally in quiet mode, peaking at 92.3 °C; switch fan back to Smart mode before the next playtest.)*

### What Probe 2.2 Changed About Our GPU Picture
- **Only `5.26 ms`** of Main-RT pixel shader ALU + texture sampling remains on the bridge after T-050 and T-052 — visually-invariant shader translation is now largely tapped out.
- **Render-target copying is a fixed `11.2–12.6 ms` across every scene** (`dump + cpy` ~4.5–4.9 ms + `tex` reload ~2.1 ms + non-guest-depth `xfer` ~4.7–5.7 ms) — over **2× larger** than all remaining Main-RT PS shader cost.
- Closing the **~3.8 ms** bridge gap (and **~1.5 ms** interior gap, **~4.1 ms** post-boss gap) to locked 30 FPS (`≤ 32 ms` GPU) now depends squarely on **Phase 3 (render-target copying)**.

---

## 3. Next Steps (Plan v5, Phase 3 Onward)

1. **Phase 3.1 — Read-only resolve audit (next immediate step, zero code):**
   - Inspect Too Human's ~20 resolves/frame (`[port-perf-res]`, `[port-tex-load]`, Run 103at aliasing/exp-bias data) and review upstream `#789` to identify **1–2 simple, non-aliased resolves** suitable for a small targeted direct host resolve (replacing `dump + cpy` ~4.5–4.9 ms while keeping shared-memory writes; **Hypothesis:** ~2–3 ms GPU gain).
   - Output: written **Go/No-Go** recommendation for **Decision D2**.
2. **Phase 3.2 — Targeted direct host resolve prototype (if Go + D2 approved):**
   - First flip `direct_host_resolve` default from `true` → `false` (`render_target/cache.cpp:60`) so nothing activates silently.
   - Implement the 1–2 approved resolves behind it, A/B on bridge + screenshot check + combat/boss playtest (guarding against Run 092 visual corruption).
3. **Phase 3.3 — Audit & reduce non-guest-depth `xfer` (4.7–5.7 ms):**
   - Inspect `[port-perf-xfer-pairs]` (dominated by base `736` 2x↔4x depth ping-pong and base `0` depth/color transfers) to safely eliminate or coalesce redundant transfers (**Hypothesis:** ~1.5–3 ms GPU gain).
   - Together, Phases 3.2 + 3.3 target **~3.5–6 ms GPU**, which is enough to bring **Interior, Bridge, and Post-boss** under **≤ 32 ms GPU** (locked 30 FPS) and bring **Boss arena** comfortably under the **≤ 48 ms** 20 FPS floor.
4. **Phase 3.4 — Boss-arena decision (Decision D4):**
   - With post-Phase-3 boss GPU measured (and Probe 2.2's ALU vs. fill split in hand), choose between: **(a) visual trade-offs** (MSAA probe / shader simplification / sub-1× resolution research) to chase 30 FPS in boss, OR **(b) accept a locked 20 FPS floor (`≤ 48 ms`) in boss** while holding locked 30 FPS everywhere else.
5. **Phase 4 (Conditional on D4):**
   - With `gpu_per_draw_timers = false` already projected to bring boss CP busy to ~32 ms, Phase 4 (`bind` split / `def_exec` offload) may be **skipped entirely** if we accept a 20 FPS boss floor (and only needs ~2 ms if chasing 30 FPS in boss).
6. **Phases 5–6:**
   - Even 30 FPS frame pacing (`≥ 95%` frames ≤ 34 ms), 20-minute M3 sustained playtest with Smart fan mode, then post-30 FPS polish (async pipelines `#788`/`#753`, manifest thunks **D6**).
