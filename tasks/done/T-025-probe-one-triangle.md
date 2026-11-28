# T-025 (probe P4): vertex shading vs per-draw cost of the geometry pass

**Run:** Run 103al   **Type:** **probe** (behavior change, cvar-gated, default off; visuals broken; never shipped). Approved by the user 2026-11-27 ("Approve P4"). Build tag `R103al-probe-tri`.
**Written by:** Claude Code, 2026-11-27

## Hypothesis → measurement
Run 103ak: the geometry pass (2,065 draws) keeps 13.19 of 15.88 ms with no fragments, so it is vertex/draw-bound. Split that further:
- **Mode 3:** every main-RT guest draw records only its first 3 vertices/indices (`min(count, 3)`). Draws, pipeline binds, descriptors, dynamic state and the vertex-shader setup per draw stay; ~1.29 M vertices drop to ~6 K.
- Arms in one launch: `probe_geom_pass=0,1,3` (A off, B no fragments as a same-session reference, C one triangle per draw).
- Verdict rules (set before the run): C's geometry pass ≥ 75% of B's → per-draw/state-bound (lever: draw/state batching, bind cost); C ≤ 30% of B's → vertex-shader-bound (lever: translated Xenos vertex shaders); in between → mixed. ≥ 4 non-settle dumps per arm.

## Change
Start from `docs/history/probes/T-024_probe_geometry_pass_v2.patch`; add mode 3 in `IssueDraw` (count clamp for `CmdVkDraw` and `CmdVkDrawIndexed`), counters `trunc=…/f verts_before=…/f` on `[port-probe-geo]`. Reverted after the run, patch archived as `T-025_probe_one_triangle.patch`.

## Run
`bash scripts/android/thor_bench.sh tri --tag R103al-probe-tri --attract 10 --ab "probe_geom_pass=0,1,3" --toml "perf_rp_seq_period_s = 2"`

## Sanity expectations
C: `trunc` ≈ 3,231/f and `verts_before` ≈ 1.8 M/f in idle; A: zeros; A geometry pass 15.6–16.1 ms, B ≈ 13.2 ms.

## Act report (Claude Code, 2026-11-27)
- Implemented on top of the T-024 patch, one run (`toohuman_071`), reverted (`git checkout -- src`), `R103aj-ab` rebuilt and redeployed (APK libs `cmp` ok, no `probe_geom_pass` string). Sanity expectations met (C `trunc=3231/f`, `verts_before=2.11 M/f`; A 15.84–16.32 ms; B 13.09 ms). Result: Run 103al.
