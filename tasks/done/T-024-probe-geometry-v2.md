# T-024 (= T-022 v2, probe P3 rerun): fragment vs vertex/draw cost of the main RT, one launch

**Run:** Run 103ak   **Type:** **probe** (behavior change, cvar-gated, default off; breaks visuals on purpose; never shipped). Approved by the user 2026-11-27. Build tag `R103ak-probe-geo2`.
**Written by:** Claude Code, 2026-11-27 (proposed after T-023; not approved yet)

## Why a rerun
Run 103ai (T-022) gave a weak lead: the ~16 ms geometry pass kept ~87% of its time with no fragments (n = 1) and halved with half the draws (n = 3). Two flaws: (1) the target was picked by its ordinal in the previous frame, and that ordinal shifts (26–28 main-RT passes), so most frames probed the wrong pass; (2) three launches, so arms had different sessions. T-023's in-launch A/B fixes (2). This card fixes (1) by dropping the ordinal.

## Hypothesis → measurement
- **H-GEO1 (from Run 103ai, weak):** the main RT's geometry pass is vertex/draw-bound, not fill-bound.
- Arm A = off; Arm B = empty scissor on **every main-RT guest draw** (no fragments on the main RT; vertex, primitive and per-draw cost kept); Arm C = skip **every odd main-RT guest draw** (half the draws).
- Read per arm (`thor_log.py rpseq --by-arm`, `digest --by-arm`): `main_gpu` (sum of the main-RT passes), the largest main-RT pass (recorded draws ≥ 1,000), frame `gpu`.
- Verdict rules (set before the run):
  - B's largest pass ≥ 70% of A's → H-GEO1 supported (vertex/draw-bound); ≤ 40% → rejected (fill-bound); in between → mixed.
  - C's largest pass ≈ 50% of A's (40–60%) confirms cost ∝ draws.
  - Need ≥ 4 non-settle dumps per arm with a ≥ 1,000-draw main pass; otherwise inconclusive.

## Exact change (`sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp`, file-static state)
Start from `docs/history/probes/T-022_probe_geometry_pass.patch`, but:
1. Cvar `probe_geom_pass` (0 off, 1 empty scissor, 2 skip odd draws), hot-reload, read per draw (the T-023 switch flips it between frames on the CP thread).
2. **No target selection.** The probe applies to every guest pass whose RT key is main (`0x0C84000`, not transfer, not swap). Mode 2's odd/even index counts draws per pass (reset at each main-RT pass begin).
3. Counter per window: `[port-probe-geo] mode=… passes=…/f applied=…/f skipped=…/f`.
4. `[port-rp-seq-pass]` keeps showing per-pass GPU time and recorded draws (`d=`), so the largest pass is found the same way in every arm.

## Run
```bash
bash scripts/android/thor_bench.sh geo2 --tag R103ak-probe-geo2 --attract 10 \
  --ab "probe_geom_pass=0,1,2" --toml "perf_rp_seq_period_s = 2"
```
Idle defaults to 3 arms × 5 windows × 2 s × 4 + 10 = 130 s. `perf_rp_seq_period_s = 2` gives ~4 dumps per arm per cycle (~16 per arm). Render-stage property 0.

## Sanity expectations (smoke check)
- `[port-perf-ab]` cycles A/B/C with `ok=1`; `[port-probe-geo]` shows `applied` ≥ 3,000/f in B (main-RT guest draws in idle: i=23 ~976 + geometry pass 2,065 + small passes; the depth pre-pass is in a transfer pass and excluded) and `skipped` ≈ half of that in C, 0 in A.
- Arm A's largest pass 15.4–16.1 ms (Runs 103af–103ai).

## Risks
- Arm B removes main-RT depth writes, and the game may change later passes (Run 103ai saw 1,083- and 1,949-draw variants). Report the largest pass's draw count per arm, and compare `main_gpu` as well.
- Probe visuals are broken in arms B/C, including the menus while the switch cycles. Not shipped; code reverted and the patch archived after the run, as for T-020–T-022.

## Do not touch
- `port/generated/**`, `include/rex/**`, transfer passes, the default path (cvar 0 = identical to `R103aj-ab`).

## Act report (Claude Code, 2026-11-27)
- Implemented as specified in `src/graphics/vulkan/command_processor.cpp` (main-pass flag set in `PortRpSeqBegin`, cleared in `PortRpSeqEnd`; probe in `IssueDraw`; `[port-probe-geo]` every window). Build tag `R103ak-probe-geo2`. One run (`toohuman_070`), then reverted (`git checkout -- src`), rebuilt and redeployed `R103aj-ab` (APK libs `cmp` ok, no `probe_geom_pass` string). Patch: `docs/history/probes/T-024_probe_geometry_pass_v2.patch`.
- Result: Run 103ak in RUN_LOG. Sanity expectations met (B `applied=3231/f`, C `skipped≈1605/f`, A geometry pass 15.63–16.05 ms).
