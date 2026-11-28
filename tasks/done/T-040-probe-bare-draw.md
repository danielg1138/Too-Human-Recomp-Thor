# T-040: PROBE + counters, why a bare main-RT draw costs 3.4 µs

**Run:** Run 103bf   (done; see RUN_LOG) **Type:** **probe** + counters (breaks visuals in arms ≥ 4; never shipped, reverted). The user asked for it ("go ahead and find it", 2026-11-28). Build tag `R103bf-probe-bare`.
**Written by:** Claude Code, 2026-11-28

## Goal
Run 103be: a main-RT draw with no pixels, 1 triangle and no state changes still costs ~3.4 µs (11.1 ms/f). Find out why.

## Counters (every main-RT guest draw, all arms): `[port-draw-kind]`
Draws/f, draws needing a geometry shader (point / rect / quad lists, not VS-expanded, not tessellated), tessellated, VS-expanded, indexed, average VS / PS SPIR-V size, VS ≥ 16 KB, host primitive-type histogram.

## Arms (cvar `probe_ladder`; arms ≥ 4 build on T-039 mode 4 = "bare draw")
- **A `0`:** off.
- **B `4`:** bare draw (as Run 103be arm E). The probe sets an empty scissor on every draw, so the scissor toggles twice per draw.
- **C `5`:** B + scissor set once per pass (later scissor updates in the pass ignored). Isolates the probe's own scissor toggling.
- **D `6`:** C + skip draws that need a geometry shader (H-BD2).
- **E `7`:** C + non-indexed draws (`vkCmdDraw(3)`, no index buffer).

## Hypotheses and rules (main-RT GPU, `rpseq --by-arm`)
- **Probe confound:** C ≥ 3 ms below B → the per-draw scissor toggling was part of the "bare" cost. Re-base on C.
- **H-BD2 (geometry shaders):** D ≥ 3 ms below C, with `gs` ≥ 200/f → supported.
- **H-BD5 (index fetch / primitive restart):** E ≥ 2 ms below C → supported.
- If C − D − E leaves ≥ 8 ms → per-draw cost not explained by GS / index / scissor. Next would be VS launch latency (H-BD1) or the driver's per-draw cost (H-BD3). Use `vs_kb_avg` to judge.

## Run
`bash scripts/android/thor_bench.sh probebare --tag R103bf-probe-bare --attract 10 --cool --ab "probe_ladder=0,4,5,6,7" --toml "perf_rp_seq_period_s = 2"`
