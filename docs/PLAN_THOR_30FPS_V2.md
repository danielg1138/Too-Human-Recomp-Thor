# Plan v2: Stable 30 FPS, High Responsiveness, Cool Thermals on the Ayn Thor Max

> **How we run experiments changed on 2026-11-27:** see [PROCESS_V3.md](PROCESS_V3.md) (automated benchmark, in-launch A/B, GPU profiler, speed-of-light probes). This plan still says what to work on.

Written 2026-11-07 after re-auditing Runs 096–101 on the Thor. It replaces the "Phase 3: EDRAM resolve optimization" step in [DIAGNOSTIC_AND_STABILIZATION_PLAN.md](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/docs/history/antigravity-artifacts/DIAGNOSTIC_AND_STABILIZATION_PLAN.md). That step was based on a hypothesis that hasn't been measured.

---

## 1. Audit of Runs 096–101

### 1.1 Claims that hold

| # | Claim | Evidence | Verdict |
| :--- | :--- | :--- | :--- |
| F1 | `WaitMultiple` 0 ms spin fixed; Audio Worker CPU dropped from 55% to ~0% | simpleperf + `top -H` (Run 099) | ✅ Fact |
| F2 | Clamping the pipeline compiler to 2 threads lowered boot CPU load and menu temperature | `top`, thermal zones (Run 099) | ✅ Fact |
| F3 | Ring-buffer hook stops the guest main thread spinning (100% → 10% CPU) | `top -H`, `[port-perf-rb] sleep_ms≈1057/2s` (Run 101) | ✅ Fact |
| F4 | Boot logo #2 freeze comes from engine boot work, not the video file | File-swap A/B (Run 100) | ✅ Fact (the cause *inside* the engine work isn't isolated yet) |
| F5 | Sustained gameplay holds at ~63°C | User observation + thermal zones | ✅ Fact |

### 1.2 Claims I'm retracting or downgrading (Rule 1 / Rule 2 violations)

| # | What I said | Problem | Corrected status |
| :--- | :--- | :--- | :--- |
| R1 | "Run 101 doubled 3D FPS (84–100 ms → 50 ms)" | **Scenes don't match.** The baseline windows ran ~15,000 draws/frame (heavy gameplay). The Run 101 windows ran ~2,200 draws/frame (cutscene). Run 097, which had no hook, already measured **50.6 ms** on the same cutscene. | ❌ **Withdrawn.** The hook's effect on frame time is **unmeasured**. |
| R2 | "GPU time dropped 100 → 52 ms because the memory bus is no longer clogged" | Same scene mismatch. No bandwidth counter was ever read. | ❌ **Withdrawn.** It's a hypothesis with no evidence behind it. |
| R3 | "Gameplay runs at 26 FPS" | `p50=33.7, p90=50.2` is a **33/50 ms alternation** (vblank multiples, see Audit A1). Average frame rate ≈ 52 frames / 2 s ≈ 26 FPS, but frames arrive unevenly. | ⚠️ Average is correct. The **judder is the likely source of the "hitching" you feel** (hypothesis H-P1). |
| R4 | `gpu=` is "physical GPU time per frame" | In gameplay, `gpu=38.7 ms` is **higher than** `p50=33.7 ms`. A serialized GPU can't take longer than the frame interval unless (a) submissions overlap, (b) the timestamps include queue or idle gaps, or (c) one frame spans several submissions. | ⚠️ **The metric isn't validated.** Fix it before using it to choose optimizations. |
| R5 | "25 EDRAM dumps are the GPU bottleneck; next step is resolve optimization" | Nobody has measured how much GPU time the dumps take. The last attempt to change resolves (Run 092) corrupted visuals. On the M3 (also a tile-based GPU), dispatch and render-pass counts were shown **not** to drive frame time (Audit A3). | ⚠️ **Hypothesis only.** Demoted until per-pass GPU timing exists. |
| R6 | Run 099/101 "massive success" headlines | They mix real fixes (F1–F3) with unmatched comparisons. | Re-scope the verdicts to F1–F3 only. |

### 1.3 Blind spots in the current telemetry

| Gap | Why it matters |
| :--- | :--- |
| `pm4`, `draw_pkt`, `wfn`, `submit` and `pres` all read **0.0** on Android (micro-timers are gated off) | We can't tell whether the CP thread is CPU-bound or waiting on the GPU |
| No frame-time histogram or 1% lows; p50/p90 are quantized to vblank | Hitching is invisible in p50 |
| No timing per render pass or per dispatch on the GPU | Can't attribute GPU time (R4/R5) |
| No guest-thread CPU attribution in-log; `top` is only spot-checked | Can't see CPU-side hitches (interpreter fallbacks, suspend churn) |
| No pipeline-creation events tagged *after* boot | Can't tell if gameplay hitches are shader/pipeline compiles |
| Temperature and CPU frequency aren't logged with `[port-perf]` | Can't link slowdowns to throttling |
| **No fixed benchmark scene on the Thor** | Every comparison so far is between different scenes |
| Rule 4 checklist is still Mac-only (`dylib`, `@rpath`) | Android deploy (manual `link_libmain.sh` → `jniLibs` → Gradle → `adb install`) isn't covered by a verified checklist |

---

## 2. Working hypotheses (none proven)

| ID | Hypothesis | Measurement that proves or disproves it |
| :--- | :--- | :--- |
| **H-P1** | Most of the perceived "hitching" in gameplay is **frame-pacing judder** (frames alternating between 2 and 3 vblanks), not long stalls | Per-frame interval histogram: share of 50 ms frames vs >67 ms frames |
| **H-P2** | Rare large spikes (100–500 ms) come from **runtime pipeline creation** or **guest-side stalls** (interpreter fallback, `NtSuspendThread` churn, streaming I/O) | Tag every spike frame with the events in its window: pipeline creates, `port-discovery`, suspend calls, file I/O |
| **H-G1** | GPU cost is dominated by a few **content passes** (post-processing, shadows, MSAA, fill rate at internal resolution), not by resolves | GPU timestamps per render pass and dispatch, grouped by type (draw pass / dump / copy / clear) |
| **H-G2** | Adreno tile load/store traffic from ~70 render-pass breaks/frame costs real time (unlike the M3) | Same per-pass data plus load-op/store-op counts; A/B with `vulkan_coalesce_render_passes` on a fixed scene |
| **H-G3** | The internal render resolution or MSAA is higher than needed on a 1080p handheld | Log draw resolution scale and MSAA per render target; A/B at 1× scale with MSAA off (visual experiment, Rule 3) |
| **H-C1** | The CP thread (~50% of a core) becomes the limit once the GPU is faster | Re-enable cheap CP timers (`pm4` busy vs `wfn`) behind a cvar |
| **H-T1** | Thermals can drop further by pinning hot threads to the right cores and cutting remaining busy-waits (CP idle loop's 10,000-spin `MaybeYield`) | Per-core frequency + per-thread CPU + temperature in-log over a 10-minute run |
| **H-R1** | Input-to-photon latency is high because of frame queue depth (guest ring buffer + frames in flight + swapchain images) | Count frames in flight; optional high-speed camera test with a controller press |

---

## 3. The plan

```mermaid
flowchart LR
  M0["M0 Benchmark + telemetry foundation"] --> M1["M1 Attribute: pacing vs spikes vs GPU vs CPU"]
  M1 --> M2a["M2a Frame pacing and spike removal"]
  M1 --> M2b["M2b GPU throughput (branch picked by data)"]
  M1 --> M2c["M2c CPU, thermals, latency"]
  M2a --> M3["M3 20-minute validation"]
  M2b --> M3
  M2c --> M3
```

### M0 — Measurement foundation (no behavior changes)

**Exit criterion:** two back-to-back runs of the same benchmark produce matching numbers (p50 within ±1 vblank, 1% low within ±10%).

| Step | Directive |
| :--- | :--- |
| 0.1 | **Fixed benchmark segments on the Thor.** (a) Opening cutscene heavy shot (~2,200 draws/f). (b) Gameplay checkpoint from the save: stand still for 30 s, then a scripted short walk. (c) The busiest combat area you can reach reliably. Record each segment's draw count range as its fingerprint, and reject any comparison where fingerprints don't match. |
| 0.2 | **Frame-time histogram** in `[port-perf]`: counts in buckets ≤17 / ≤34 / ≤50 / ≤67 / ≤100 / >100 ms, plus 1% and 0.1% lows. |
| 0.3 | **Spike log:** for any frame over 67 ms, emit `[port-spike]` with the frame number, duration, and counts of pipeline creates, `port-discovery` hits, suspend/resume calls, and file reads in that frame. |
| 0.4 | **Validate `gpu=`** (R4). Log submissions per frame, and GPU begin/end timestamps per submission. Report GPU busy (sum of intervals) separately from GPU span (first begin to last end). |
| 0.5 | **Per-pass GPU timing:** timestamp queries around each render pass and each compute dispatch group (dump, copy, clear, texture, swap). Report the top 10 per frame. Behind a cvar; off by default. |
| 0.6 | **Cheap CP timers:** re-enable `pm4` busy and `wfn` wait on Android behind a cvar (`steady_clock`, a few per frame, not per draw). |
| 0.7 | **System sampler:** once per second, log max temperature, cluster frequencies (`scaling_cur_freq`), and the top-5 thread CPU from `/proc/self/task/*/stat`. |
| 0.8 | **Android pre-launch checklist** (amend Rule 4): rebuild `.so` → `cmp` against `jniLibs` → Gradle → `adb install` → confirm a build-ID log line in the new log. Keep `patches/` in sync with the SDK diff. |
| 0.9 | Re-run the Run 101 build on the benchmarks to get an **honest baseline**, and correct R1–R6 in `RUN_LOG.md`. |

### M1 — Attribution (Completed in Run 102 — `toohuman_015_full.log`)

Use the M0 data to fill this table for each benchmark segment:

| Bucket | Question | Segment `0.1a` (Opening Cutscene, `1,556–2,287 draws/f`) | Segment `0.1b` (Bridge Idle, `4,305 draws/f`) | Segment `0.1c` (Bridge Combat, `4,408–4,876 draws/f`) | Bonus Stress: Attract #2 (`15,004–15,310 draws/f`) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Pacing** | What % of frames are 50 ms in a scene whose GPU+CPU cost is under 33 ms? (`H-P1`) | `p50=50.0ms`, `p90=66.5ms`. Physical `gpu=46.8–56.6ms` (>33ms), so 50/67ms cadence is GPU-bound. | `p50=49.9ms`, `p90=50.7ms` (`82%` `<=50ms`, `18%` `<=67ms`, `0` `>100ms`). Physical `gpu=48.1ms` (>33ms), so 50ms cadence is GPU-bound. | `p50=50.3–66.6ms`, `p90=66.6–83.6ms`. Physical `gpu=51.5–64.3ms`, plus acute multi-frame spikes (`200–400ms`). | `p50=83.5–100.5ms`, `gpu=87.9–105.0ms`. Purely GPU-bound (`rt[0x0C84000]=68ms`). |
| **Spikes** | Which events line up with >67 ms frames? (`H-P2`) | Only camera-cut transitions (`io_reads=3..4`, `pso_new=1`). | None (`0` frames `>100ms` over 37s). | **1.** Synchronous file reads (`io_reads=10..32`, `0.7–4.0MB/f`) stalling `prim=46–67ms` & `bind=13–18ms` (`dt=309–368ms`).<br>**2.** Runtime pipeline compiles (`pso_new=5`, `dt=400.1ms`). | Scene load transitions (`io_reads=25`, `pso_new=7`). |
| **GPU** | Which passes make up ≥80% of GPU busy time? (`H-G1`, `H-G2`, `H-G3`) | **`89%` attributed:**<br>1. `rt[0x0C84000]` (2x MSAA): **`25.21ms`** (`7p/1626d`)<br>2. `xfer` tile load/clear: **`6.74ms`** (`30p/311d`)<br>3. `resolve` (`dump+cpy+tex`): **`6.81ms`**<br>4. `rt[0x060D000]` + `0x0C08000`: **`8.72ms`** | **`88%` attributed:**<br>1. `rt[0x0C84000]` (2x MSAA): **`27.75ms`** (`30p/3231d`)<br>2. `xfer` tile load/clear: **`7.44ms`** (`23p/983d`)<br>3. `resolve` (`dump+cpy+tex`): **`5.24ms`**<br>4. Other RTs: **`2.63ms`**<br>*Split cause:* `ends=73 [force=60 unforced=13]`, `shmem=45`, `rt=27`, `edram=17` | **`87%` attributed:**<br>1. `rt[0x0C84000]` (2x MSAA): **`36.38–39.17ms`** (`62p/3462d` — **+11.4ms from passes doubling 30→62!**)<br>2. `xfer` tile load/clear: **`6.58–7.72ms`** (`18–25p/985d`)<br>3. `resolve`: **`2.96–5.12ms`**<br>*Split cause:* `ends=128 [force=110 unforced=17]`, **`shmem=90` (`copy=90`)**, `rt=31`, `edram=20` | **`95%` attributed:**<br>1. `rt[0x0C84000]`: **`67.98ms`** (`10p/11292d`)<br>2. `xfer`: **`12.63ms`** (`31p/3720d`)<br>3. `resolve`: **`6.28ms`** |
| **CPU** | Is the CP thread busy more than 25 ms per frame? Is any guest thread? (`H-C1`, `H-T1`) | **No (`18.5ms/f`):** `IssueDraw=6.8ms` + `def_exec=4.3ms` + `pres=6.8ms`. `proc_cpu=117%`, `67.4°C`. | **Borderline (`26.4ms/f`):** `IssueDraw=12.6ms` (`bind=4.3 tex=3.4 prim=2.6`) + `def=5.2ms` + `pres=7.8ms`. `proc_cpu=173%`, `67.8°C`. | **Yes in Combat (`33.6–38.3ms/f`):** `IssueDraw=15.4–18.8ms` + `def=7.1ms` + `pres=10.5ms`. Guest workers `t16724–t16727` hit **`proc_cpu=281–306%`** (`75.7°C`, `80.9°C` peak) with **`interp=260..1027 calls/f`** (29 unregistered functions). | **Yes (`51.6ms/f` at `15k` draws):** `IssueDraw=31.3ms` + `def=8.4ms` + `pres=10.8ms`. |

**Exit criterion:** every segment's frame time is ≥80% attributed. Optimization branches are chosen **only** from this table.

> [!WARNING]
> **The table above is superseded by the M1 re-audit below (2026-11-09).** Several cells were written from memory rather than copied from the log: the "+11.4 ms from passes doubling", "`pso_new=5` at 400 ms", "29 functions", the spike `prim`/`bind` breakdown, and the CP "18.5 / 26.4 ms" totals. They are corrected below. The original is kept for traceability.

### M1 re-audit (2026-11-09): checked against verbatim `toohuman_015_full.log` lines

#### Corrected attribution

| Axis | Bridge Idle `0.1b` (4,305 d/f) | Bridge Combat `0.1c` (4,450–4,800 d/f) | Status |
| :--- | :--- | :--- | :--- |
| Frame | `p50=49.8–50.1`, hist `<=34:7 <=50:30–32 <=67:3–4` | `p50=66.1–66.6` (sustained stretches), `50.0–50.6` in others | ✅ Fact |
| GPU span | `48.0–48.3 ms` (1 submission/frame) | `59.4–64.3 ms` | ✅ Fact |
| GPU: main 2x RT `0x0C84000` | `27.8–27.9 ms` (30–31 passes, 3,231 draws) | `39.17 ms` (46p) · `32.0 ms` (55p) · `32.1 ms` (60p) | ✅ Fact |
| GPU: `xfer` (RT ownership transfers) | `7.44 ms` (23p) | `6.8–7.5 ms` | ✅ Fact. **~7 ms in every scene**, including the 323-draw title screen (`6.60 ms`, 31p/70 draws) |
| GPU: resolves (`dump+cpy+tex`) | `5.2 ms` (19 res/f) | `3.0–4.5 ms` | ✅ Fact. ~5–6.5 ms in every scene |
| GPU: unattributed gaps | `48.1 − 43.2 ≈ 5 ms` | similar | ⚠️ Gaps between passes (barriers/flushes), not yet split out |
| CP thread | `pm4=48.3`, of which fence wait `wfn=7.7` → **≤40 ms/frame not waiting on the GPU**. Thread CPU **78–79% (R)** | `pm4=62–64`, `wfn=12.1` → **≤50 ms/frame**. Thread 75% | ⚠️ **New co-bottleneck hypothesis (H-C1 upgraded)**. Untimed portions (wait packets, `pres` acquire) may hide waits |
| Spikes ≥150 ms | none | 20 spikes. Every 184–235 ms spike has **`io_reads=10–23` (1–2.9 MB)**; the 366–400 ms spikes have `io_reads=3`. `pso_new` = 0 on 17/20 and 1–2 on 3/20. Window averages during spikes: **`prim=67.1 ms`, `bind=18.2 ms`** (vs 3.3 / 4.4 in idle) | ✅ Fact (correlation). Cause = hypothesis |
| Interpreter | spike frames `interp=102–165` | normal combat frames `interp=266–336` (one 936). **Spike frames have *lower* interp (140–250)** | ✅ Fact: interp is **not** correlated with spikes |
| Guest threads | 8–16% each | 20–26% each | ✅ Fact. No guest thread close to a full core |
| Thermals | 66–69°C | 72°C typical in combat. Bridge-segment max 80.9°C, avg 71.4°C; process CPU avg 194%, max 307% | ✅ Fact |
| Internal resolution | `guest_out=1280x720`, scale 1x | same | ✅ Fact: **already native 720p**. No cheap resolution lever |

#### Claims withdrawn or downgraded

| # | Earlier claim | Data | Verdict |
| :--- | :--- | :--- | :--- |
| C1 | "Passes doubling 30→62 adds +11.4 ms on `0x0C84000`" | 46p → 39.2 ms, but 55p → 32.0 ms and 60p → 32.1 ms. Content matters more than pass count | ❌ Withdrawn. Rough slope ≈ 0.17 ms/pass (27.8 ms @30p → 32.0 ms @55p, same draw count) ⇒ splits likely cost **~3–8 ms**, not ~20 (hypothesis) |
| C2 | "`shmem=45..90` = mid-frame `UploadRanges` causes the splits" | `shmem` counts barrier batches that *contain* a shared-memory barrier. Texture loads, resolve writes and guest-DMA copies also produce those | ⚠️ Hypothesis. Needs per-call-site forced-end counters |
| C3 | "`--native_2x_msaa=false` = 1x MSAA experiment" | Code: with it off, 2x guest RTs are **allocated as 4x host RTs** (`render_target_cache.cpp:2043`, `:2154`) | ❌ **Removed. It would make the GPU slower.** True 1x would mean forcing guest MSAA. That changes EDRAM tile layout and resolve addressing, so it's a high-risk research item |
| C4 | "400 ms spike = `pso_new=5`" | Frame 7994: `dt=400.1 ms pso_new=0 io_reads=3` | ❌ Withdrawn |
| C5 | "29 unregistered functions drive combat CPU and heat" | 60 `port-discovery` lines total (unique count not yet computed). Guest threads 20–26%; interp isn't correlated with spikes | ⚠️ Demoted to low priority |
| C6 | "CP is 18.5 / 26.4 ms (No / Borderline)" | That sum left out the untimed part of `pm4` (~22 ms in idle) | ❌ Wrong. CP is ≤40 ms (idle) / ≤50 ms (combat) excluding GPU fence wait |

#### What 30 FPS requires (arithmetic, not prediction)
- **GPU:** idle 48 → ≤30 ms (−18 ms). Combat 60–64 → ≤30 ms (**−30 to −34 ms**).
- **CP thread:** must also be ≤30 ms of real work per frame. Current upper bound is 40 ms (idle) / 50 ms (combat), and the true value is unknown until the waits are split out.
- **Fixed emulation overhead** (`xfer` + resolves ≈ 12–13 ms, plus ~5 ms gaps) is the only large, scene-independent, visually invariant GPU target. Main-RT shading (20–39 ms) is content cost. Shrinking it substantially likely needs visual trade-offs.
- **Implication:** stable 30 in idle and light scenes looks reachable. Stable 30 in combat may need both the overhead work and visual trade-offs. 40 FPS isn't supported by current data.

### Revised M2 order (2026-11-09; replaces the earlier Run 103–106 proposal)

| Run | Type | Directive | Decision it unlocks |
| :--- | :--- | :--- | :--- |
| **103** | Instrumentation only (no behavior change) | **(a) CP split:** time `WAIT_REG_MEM`/wait packets, `ib` remainder, swapchain acquire vs present work, and `def_exec`, so we get *CP busy ms/frame* excluding all waits. **(b) Forced render-pass ends by call site:** `UploadRanges`, texture load, dump, resolve copy, guest-DMA copy, other. **(c) Upload counters:** shared-memory upload bytes/calls and primitive-processor conversions per frame (tests the spike hypothesis below). **(d) `xfer` breakdown:** per transfer, src→dst key, MSAA, format, depth/color, and whether it's a clear or a copy. **(e)** Unique `port-discovery` address count | Picks between the CP-first and GPU-first branches, and the spike fix |
| 104 | Performance (visually invariant) | **If CP busy > 30 ms:** reduce per-draw CP cost (`bind`/`tex`/`prim`, `def_exec` replay). Concrete target chosen from 103(a) | CP headroom |
| 105 | Performance (visually invariant) | **`xfer` reduction:** from 103(d), eliminate redundant ownership transfers (e.g. the same RT bounced each frame, or clears done as copies). Target ≈ −3 to −6 ms (hypothesis) | GPU fixed overhead |
| 106 | Performance (visually invariant) | **Render-pass splits:** `vulkan_coalesce_render_passes=true` (13–17 unforced ends/frame) as one A/B, then batch or hoist the top forced-end call site from 103(b) as a separate A/B. Expected ≈ −3 to −8 ms (hypothesis) | GPU |
| 107 | Spikes | **Hypothesis H-P2':** spikes happen when newly streamed geometry hits the CP thread as large `prim` (index conversion) + `bind` (shared-memory upload) work in one frame, *triggered by* file reads rather than blocked on them. If 103(c) confirms: spread or throttle uploads, and cache converted indices. Persist `VkPipelineCache` separately (boot time, plus 3/20 spikes) | Hitching |
| 108+ | **Visual** (separate runs, Rule 3) | Only after 104–107: options picked from `[port-draw-dump]` on the most expensive main-RT draws (post effects, particles, shadows). Forcing guest 1x MSAA stays a research item | Combat GPU gap |
| later | Codegen | Register the discovered functions (your approval needed). Low priority: no spike or heat correlation measured | Correctness / minor CPU |

### M2a — Frame pacing and spike removal (likely the biggest *felt* win)

| If M1 shows… | Directive |
| :--- | :--- |
| 33/50 ms alternation while the work fits in 33 ms | Present at a steady 30 Hz: `VK_KHR_present_wait`/`present_id` if Adreno supports it, otherwise Android Swappy or `AChoreographer`. Lock the guest vsync cadence to 2 vblanks. Success: ≥95% of frames at 33 ms ±2 ms. |
| Work is sometimes just over 33 ms | Pacing alone won't fix it. Shave GPU time (M2b) until the 1% low is ≤33 ms. Optional "40 FPS on a 120 Hz panel" mode, if the panel supports 120 Hz. |
| Pipeline creates line up with spikes | Persist `VkPipelineCache` to disk. Pre-build from the stored pipeline list in the background. Also shorten the ~100 s boot pre-compile by loading the cache. |
| Interpreter (`port-discovery`) lines up with spikes | Add the reported addresses to the codegen function list. **This changes generated code, so it needs your approval:** Rule 6 forbids hand edits, and regenerating is a separate decision. |
| Suspend/resume or I/O lines up with spikes | Profile those kernel paths (`NtSuspendThread` cost on Android, file-read granularity). |

### M2b — GPU throughput (branch picked by the M1 data)

| If M1 shows… | Directive |
| :--- | :--- |
| A few content passes dominate | Look at those passes' draw state (`[port-draw-dump]`) before any shader change (Rule 3). Options: reduced-resolution post effects, a cheaper translated shader. Each is a separate visual experiment. |
| Resolution or MSAA dominates (H-G3) | Thor setting: MSAA off or 1× + cheap AA; check the internal resolution scale. A/B with screenshots. |
| Dumps/copies (resolves) dominate | Then, and only then, revisit resolves the safe way: one compute pass from the render target into `shared_memory_`, keeping aliasing and exp-bias. Never raw image copies (that's what broke Run 092). |
| Render-pass load/store traffic dominates (H-G2) | Fix unforced render-pass ends (17/frame measured) and mark attachments `DONT_CARE` where it's provably safe. Validate with layers once on the Thor. |

**Target:** GPU busy ≤ 28 ms in all three benchmarks, leaving headroom for 30 FPS.

### M2c — CPU, thermals, responsiveness

| Directive | Success measure |
| :--- | :--- |
| Replace the CP idle spin (10,000 × `MaybeYield`) with an event wait after a short spin, same pattern as the ring-buffer hook | CP thread CPU drops with no frame-time change on the benchmark |
| Re-tune the ring-buffer hook using data: log how long waits last; consider a host event signalled by CP read-pointer writeback instead of a 100 µs sleep | No regression in 1% low; fewer wakeups |
| Thread placement: CP + guest main thread on big/prime cores, compiler/audio/I/O on little cores (`sched_setaffinity`) | Lower average cluster frequency at the same frame time |
| Optional 30 FPS power profile: cap the guest at 2 vblanks even in menus (menus currently render at 60 FPS and waste heat) | Temperature drop in menus |
| Latency: measure frames in flight; cap at 2; use present-wait so input is sampled close to submit | Frames in flight ≤ 2; subjective responsiveness check |

### M3 — Validation

| Segment | Target |
| :--- | :--- |
| Opening cutscene (heavy shot) | p50 = 33.3 ms, 1% low ≥ 30 FPS, no frame over 50 ms |
| Gameplay checkpoint and combat | Same as above, plus ≥95% of frames at 33 ms ±2 |
| 20-minute sustained run | Max ≤ 65°C, no FPS drop from throttling |
| Boot | Second launch with a warm pipeline cache reaches the menu in under 30 s |
| Visuals | Screenshots match the pre-change baseline (Rule 3) |

---

## 4. Order of work and rules

1. **M0 first, in full.** It's mostly telemetry and cheap to build. Without it, every M2 decision is a guess (that's how R1/R2 happened).
2. One change per run, measured on a **matched** benchmark, logged in `RUN_LOG.md` (Rule 7).
3. Performance changes and visual changes never go in the same run (Rule 3).
4. Generated code is never hand-edited. Adding functions to codegen is your call (Rule 6).
5. Every success claim names its benchmark segment and log file.

## 5. Confirmed User Decisions (2026-11-08)

1. **Benchmark checkpoint:** Back up the current save (`TH1_SaveGame0`, which loads into combat) as a dedicated combat-on-load backup, then capture a new primary benchmark save in a quiet spot with a nearby combat encounter (for both idle test `0.1b` and active combat test `0.1c`).
2. **Target frame rate & display cadence:** **Stable, responsive 30 FPS is the minimum acceptable target; 40 FPS is also welcome.** The Ayn Thor screen supports **60 Hz and 120 Hz** (allowing clean vblank divisors for both 30 FPS and 40 FPS).
3. **Codegen regeneration for interpreter fallbacks:** **Approved in principle** if M1 attribution proves interpreter hits (`port-discovery`) cause measurable spikes. Check in with the user before triggering codegen regeneration.
4. **Visual trade-offs vs. performance/thermals:** **Performance and thermals take priority over graphical fidelity.** Disabling MSAA, lowering post-processing resolution, or simplifying heavy shaders are all approved levers once M1 attributes GPU cost to them (still kept in separate runs from pure performance changes per Rule 3).

