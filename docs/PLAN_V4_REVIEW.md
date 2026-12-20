# Review of Plan v4 (`PLAN_THOR_30FPS_V4.md`)

> Written 2026-12-20. Checks every factual claim in [PLAN_THOR_30FPS_V4.md](PLAN_THOR_30FPS_V4.md) against `RUN_LOG.md`, the task cards and the SDK code, and gives a verdict on each change V4 makes to [PLAN_THOR_30FPS_V3.md](PLAN_THOR_30FPS_V3.md). Code reading gives a **Hypothesis**; log lines and A/B results are **Confirmed**.

**Bottom line:** V4 is a better plan than V3 and should be adopted, with four corrections (§3): sub-1× resolution scale doesn't exist, the 120 Hz check probably can't change frame-time steps, the `[port-discovery]` check can't measure what it's meant to, and there's no separate probe pipeline cache setting. (This review first called the 178 MB cache figure unrecorded; that was wrong, see §1.) **The revised V4 addresses all of them; see §6.**

---

## 1. Numbers checked

| V4 claim | Verdict | Source |
|---|---|---|
| Run 103bd: ½ pixels −4.65 ms, ¼ pixels −7.87 ms (main RT) | ✅ Confirmed, **but it was a scissor probe** (half the image not drawn), not a lower resolution. See §3.1 | `RUN_LOG.md` Run 103bd table (arms C, D) |
| VS `9C5C`: 1,641 draws/f (50.8 %), 921 K verts/f, 967 driver instr | ✅ Confirmed | Run 103bp |
| T-048 probe cut VS `9C5C` 967 → 704 instr | ✅ Confirmed ("VS `9C5C` 967 → 704 (vertex texture fetches), `D729` unchanged") | Run 103br |
| T-048 at 41.1 ms GPU ran p50 34.2 ms | ✅ Confirmed (`toohuman_133`, 39 of 52 windows < 40 ms) | Run 103br |
| Run 103be: constants 2.73, pipelines 1.93, texture sets 0.02 ms | ✅ Confirmed (arms C, E, D) | Run 103be |
| Resolve chain 8.4 ms (dump 2.44 + cpy 2.03 + load 2.11 + copy 1.78) | ✅ Consistent with V3's 4.5 + 2.1 + 1.8 | Runs 103as, 103at |
| Boss arena p50 66.6, GPU ~63, CP busy 45–59 | ✅ Confirmed (gpu median 63.3, busy median 47.6, 8,049–8,243 d/f, 17:16:17–17:16:35) | Run 103bl |
| Heavy bridge combat p50 50–67 | ✅ Confirmed (50.4–66.7) | Run 103bl |
| `VkPipelineCache` grew 45 → 178 MB (Run 103bo) | ✅ Confirmed ("The driver cache file is now 178 MB (was 45 MB…"). *Corrected: the first version of this review said it wasn't recorded; the search matched the line but truncated it before the number.* | `RUN_LOG.md:2157`, Run 103bo |
| 140 commits unpushed | ⚠️ Stale: `main` was pushed 2026-12-20 (`e006c4f`) | `git status` |

## 2. Verdict per V4 change

| # | V4 change | Verdict | Notes |
|---|---|---|---|
| 1 | ClusterTune A/B (H-CAP1) before any CP tooling | **Agree** | Cheapest test; decides whether Phase 4 is needed. Caveats in §4.1 |
| 2 | Pull visual trade-offs forward | **Agree on priority, disagree on the lever** | Resolution scale < 1 isn't available (§3.1). Lead with post-processing pass sizing instead |
| 3 | VS texture-fetch sign specialization replaces V3 step 2.5 | **Agree** (V3 missed it) | T-048 −4.5 ms vs T-050 −3.0/−3.1 ms leaves ≤ ~1.4 ms, mostly VS `9C5C`. V4's 0.5–1.5 ms estimate fits |
| 4 | Mul + `OpDot` probe across VS + PS; simple cvar instead of a static NaN/Inf prover | **Agree** | Fits the owner's "performance over fidelity" priority. Caveats in §4.2 |
| 5 | Defer `#789` (`direct_host_resolve`) | **Agree** | Better reasoning than V3. Resolve shortcuts corrupted visuals before (Run 092) |
| 6 | Small CP ports first (`#757`, `#763`, `#764`), then a dynamic-UBO subset of `#752` | **Agree on order** | GPU part of the dynamic-UBO win is a hypothesis (§4.3) |
| 7a | Timebox `sched_boost` | **Agree** | Keep it out of the H-CAP1 run (§4.1) |
| 7b | Manage pipeline cache bloat (separate probe cache path, wipe after T-050) | **Disagree / optional** | §3.4 |
| 7c | Test the 120 Hz panel | **Probably no effect** | §3.2 |
| 7d | Check `[port-discovery]` in combat | **Can't answer the question** | §3.3; check was run, results below |
| 0.4 | No full re-bench after T-050 default-on | **Agree** | Two A/B pairs already exist (Run 103bt) |

## 3. Corrections

### 3.1 Resolution scale below 1× doesn't exist (V4 step 3.3a)
- **Code:** `draw_resolution_scale_x/y` default 1 and are asserted `>= 1` (`sdk/rexglue-sdk/src/graphics/pipeline/texture/cache.cpp:215–217`) and clamped with `std::max(1, …)` (`:239–244`). The runtime only scales **up**.
- Run 103bd's "½ pixels" arm shrank the scissor, so half the image was never drawn. It sizes the fragment cost; it isn't a shippable setting.
- A real sub-1× internal resolution in an EDRAM emulator (tile layout, resolve addresses, texture sizes) is substantial engineering. **Research item, not a quick lever.**
- **Realistic quick visual lever:** skip or simplify specific post-processing passes. Size them first from per-pass GPU timing that's already logged (`[port-perf-gpu-passes]`, `thor_log.py rpseq`), no new code needed.
- Guest-side MSAA reduction touches EDRAM layout and resolves: high risk. (`native_2x_msaa = false` remains slower, as V4 says.)
- **Suggested reorder of 3.3:** (b) post-pass sizing and skips first → (c) MSAA only with a probe → (a) resolution as research.

### 3.2 The 120 Hz panel check (V4 step 1.4) probably can't change frame-time steps
- **Code:** the guest vblank is a timer at the refresh rate returned by `VdQueryVideoMode` (60 Hz), independent of the panel (`sdk/rexglue-sdk/src/graphics/graphics_system.cpp:163–179`).
- Run 103x: the game's swap is gated on that guest vblank ("CP swap vblank-gated, guest 2 frames ahead").
- **Hypothesis:** the 33/50 ms quantization comes from the emulated 60 Hz vblank, so a 120 Hz panel leaves it unchanged and only affects presentation. **Measurement:** the proposed short `thor_bench.sh` run at 120 Hz, `[port-perf-hist]`; expect no new 41.7 ms bucket.
- What would change the steps is the **guest** vblank rate (upstream `gpu.vblank_rate`, 62b2c3f). That also changes the game's own timing, so it belongs with Phase 5 pacing work, behind a cvar and a playtest.

### 3.3 The `[port-discovery]` check (V4 step 1.1) can't measure CP cost — check run
- **Ran 2026-12-20 on the Run 103bl logs:** `toohuman_119.1.log` 74 lines, `toohuman_119.log` 4 lines. In `toohuman_119.log`, two addresses were first hit inside the boss-arena window (17:16:21, 17:16:24) and two more at 17:17:06 / 17:17:08.
- Each address is logged **once** (static `std::unordered_set<uint32_t> reported`, `sdk/rexglue-sdk/src/system/function_dispatcher.cpp:155–163`), so the count says nothing about how often they run.
- Most are tiny vtable stubs (`lwz r12,0(r3); lwz r11,N(r12); mtctr r11; bctr` patterns, or a bare `blr`).
- They run on **guest CPU threads**, not the GPU command-processor thread, so they can't explain "CP busy".
- **Verdict:** not a CP lever. Measuring their cost needs a per-window call counter in the dispatcher (instrumentation only). Progression imports stay in Phase 6.

### 3.4 Separate probe pipeline cache
- **Code:** the only setting is `vulkan_pipeline_cache_file` (bool, `sdk/rexglue-sdk/src/graphics/vulkan/pipeline_cache.cpp:69`). There's no cache-path cvar.
- Recorded lesson (`memory-bank/activeContext.md`): the driver cache is keyed on SPIR-V and create flags, so probe and real variants coexist in one file without wrong hits; turning the cache off (Runs 103bg–103bj) only made every launch cold.
- Size on record: 45.7 → 91.2 MB (Run 103bk), then 178 MB (Run 103bo, `RUN_LOG.md:2157`). Nothing shows the size slowing launches (warm boot ~16 s, startup batch ~1 s).
- **Verdict:** wiping the cache at V4 step 0.4 is harmless (one cold compile, ~1.5–3 min) but optional. A cache-path cvar is a small change if wanted; not on the critical path.

## 4. Caveats on steps that stand

### 4.1 ClusterTune A/B (H-CAP1, V4 step 1.2)
- V4's "−25–30 % CP busy" is an **upper bound**: the prime cap is −34 % (2.09 of 3.19 GHz), and part of CP time is memory-bound or waits on the global lock.
- In the boss arena the GPU (63.3 ms) is still the tighter limit than CP (47.6 ms). Uncapping alone won't raise boss fps; it tells us how much CP work remains once the GPU is fixed.
- Don't toggle the Thor's own performance mode (V4 step 1.3) in the same run: it may change CPU caps and confound the result. Run 1.3 separately.
- Log temperatures and `gmhz`; the owner decides whether to keep the cap (D3).

### 4.2 Fast-mul / `OpDot` (V4 steps 2.1, 3.1)
- Native `OpDot` also drops the Xenos per-product "0 × anything = 0" rule, not just plain multiplies.
- A NaN in one pixel can spread through bloom/blur into visible blocks. The playtest must include post-processing-heavy scenes, not only the bridge.
- If the combined probe or the real cvar shows artifacts, split the multiply change and the `OpDot` change into separate arms.
- "Captures 100 % of the ceiling" holds only if the result is visually accepted.

### 4.3 Dynamic UBO constants (V4 step 4.3)
- Run 103be's −2.73 ms came from binding constants **once per pass**. Dynamic offsets still issue a descriptor-set bind per draw, so the GPU saving isn't the same thing.
- **Hypothesis:** the solid win is CP-side (fewer descriptor writes); the GPU part needs its own A/B.

## 5. Proposed edits to V4

| V4 section | Edit |
|---|---|
| §1 item 2, §3 step 3.3 | Replace "resolution scale" as the lead lever with post-processing pass sizing from existing per-pass timing; mark sub-1× resolution as research; MSAA only after a probe |
| §1 item 7, step 1.1 | Replace with: "per-window interpreter call counter (instrumentation)"; record that discovery lines are once per address and run on guest threads |
| Step 1.3 | Add: never in the same run as H-CAP1 |
| Step 1.4 | Expected result "no change" (guest vblank is 60 Hz); move guest `vblank_rate` to Phase 5 |
| §2.1, step 0.4, rules line, Phase 2 intro, Risks | Drop the separate probe cache path; cache wipe optional (178 MB figure is correct) |
| §2.1 repo risk, step 0.1, D1 | Mark done: `main` pushed 2026-12-20; SDK remote still open |
| Steps 2.1 / 3.1 | Add the `OpDot` and post-processing NaN caveats (§4.2) |
| Step 4.3 | GPU part of the dynamic-UBO win is a hypothesis (§4.3) |
| Step 1.2 | Note the upper bound and that boss stays GPU-bound (§4.1) |

## 6. Status after the V4 revision (re-checked 2026-12-20)

| Correction / caveat | Addressed in revised V4? | Where |
|---|---|---|
| §3.1 no sub-1× resolution; lead with post-processing | ✅ | §1 item 2, step 1.1 (new), step 3.3 reordered (a) post skips → (b) MSAA after probe → (c) resolution research |
| §3.2 120 Hz can't change guest vblank steps | ✅ | §1 item 7; 1.4 removed; 120 Hz and `gpu.vblank_rate` moved to 5.1 with a cvar + playtest note |
| §3.3 `[port-discovery]` can't measure CP cost | ✅ | Note under Phase 1; interpreter call counter moved to 4.4 (guest threads) |
| §3.4 no separate probe cache | ✅ | Rules line, §2.1, 0.4 (wipe optional), Risks |
| §4.1 H-CAP1 upper bound, boss stays GPU-bound, don't mix with 1.3 | ✅ | Step 1.2, step 1.3, Risks |
| §4.2 `OpDot` + NaN bloom, split arms | ✅ | Steps 2.1, 3.1, Risks |
| §4.3 dynamic-UBO GPU win is a hypothesis | ✅ | Step 4.3 |
| Stale "140 unpushed commits" | ✅ | §2.1, 0.1, D1, Risks |

**New claims in the revision, checked:**
- Step 1.1 (size post passes from existing logs, zero code) is feasible: the Run 103bl logs already hold per-pass data (`toohuman_119.1.log`: 209 `[port-perf-gpu-passes]`, 43 `[port-rp-seq]`, 3,688 `[port-rp-seq-pass]`; `toohuman_119.log`: 63 / 12 / 1,260), because `vulkan_per_pass_timestamps` defaults on and `perf_rp_seq_period_s` defaults to 10.
- §1 item 5 "Too Human aliases resolve addresses across formats/sizes (Run 103at)" is supported: the same address `0x1E9A8000` (1280×720) is loaded as `fmt=32` and as `fmt=7` in one frame. "Heavily" is stronger than one frame's sample shows, but the point holds.

**Leftovers (minor):**
- §1 item 4 still says the cvar "captures 100% of the ceiling"; step 3.1 now says "if visually accepted". Align §1 item 4 with 3.1.
