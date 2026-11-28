# T-029: per-draw cost by driver render mode (binned vs Direct), render-stage trace + probe

**Run:** Run 103ap   **Type:** measurement + **probe** (mode 3 = one triangle per draw, as T-025; visuals broken; never shipped). Asked for by the user 2026-11-27 ("let's go for the render-stage trace"). Build tag `R103ap-probe-tri-rs`.
**Written by:** Claude Code, 2026-11-27

## Hypothesis → measurement
- **H-DM2:** the ~5 µs of GPU per draw left in the geometry pass (Runs 103al/103ao) is a per-draw overhead of the driver's Direct (unbinned) mode, which binned passes pay less of.
- Two launches, render stages on (`debug.graphics.gpu.profiler.perfetto=1`), `perf_rp_seq_period_s = 2`, 10 s trace 10 s into bridge idle: (1) probe off, (2) `probe_geom_pass = 3` (first triangle per main-RT draw: fill and vertex work ≈ 0, draws and state kept).
- Pairing: trace `Surface` slices of one submission in order ↔ `[port-rp-seq-pass]` of a dump with the same pass count (pass structure is stable in idle; check by matching surface sizes).
- Read: for main-RT passes, µs per draw in binned vs Direct mode, with and without the probe; fit `time ≈ a + b × draws` per mode.
- Verdict rules: Direct per-draw cost (probe on) ≥ 2× the binned one → H-DM2 supported (lever: get the geometry pass binned); within ±30% → rejected (the cost is per draw in any mode).

## Run
```bash
bash scripts/android/thor_bench.sh rsoff --tag R103ap-probe-tri-rs --attract 10 --toml "perf_rp_seq_period_s = 2" --idle 40   # + trace_at_idle.sh
bash scripts/android/thor_bench.sh rstri --tag R103ap-probe-tri-rs --attract 10 --toml "perf_rp_seq_period_s = 2
probe_geom_pass = 3" --idle 40
```
Afterwards: render-stage property back to 0, probe reverted (patch `docs/history/probes/T-029_probe_tri_renderstages.patch`), HEAD redeployed.

## Act report (Claude Code, 2026-11-27)
- Probe re-added by hand (mode 3 only) on HEAD; two traced launches; new `scripts/android/perfetto/pair_rpseq.py` (two parser fixes: `d=` inside the RT key text, untimed `gpu=-` passes). Probe reverted, HEAD redeployed (APK libs `cmp` ok, no probe string), render-stage property reset to 0 (gapit had set it to 1 again). Result: Run 103ap.
