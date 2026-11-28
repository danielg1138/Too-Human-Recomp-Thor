# T-039: PROBE, state ladder on the fixed per-draw cost of main-RT draws

**Run:** Run 103be (done; see RUN_LOG)   **Type:** **probe** (breaks visuals, never shipped, reverted after the run). The user asked for it ("Run the ladder", 2026-11-28). Build tag `R103be-probe-ladder`.
**Written by:** Claude Code, 2026-11-28

## Goal
Run 103bd: with no pixels and one triangle per draw, main-RT draws still cost ~15.5 ms GPU/f (~4.8 µs per draw, 3,231 draws/f). Find which recorded per-draw state carries it.

## Arms (cvar `probe_ladder`, hot-reload, main-RT guest passes only; each rung adds to the previous)
- **A `0`:** off.
- **B `1`:** empty scissor + first triangle only (= Run 103bd arm E).
- **C `2`:** B + constants set bound once per pass (later dynamic-offset rebinds skipped).
- **D `3`:** C + texture descriptor sets bound once per pass (only when the set layout matches).
- **E `4`:** D + pipeline bound once per pass (only when the pipeline layout matches).
- Dynamic state isn't a rung: it's already elided when unchanged (Run 103ao: ≈ 0).

## Pre-set rules (main-RT GPU from `rpseq --by-arm`; frame GPU from `[port-perf]`)
- A rung that drops main-RT GPU by ≥ 3 ms names a lever worth a real fix.
- If E is still ≥ 10 ms, most of the cost is the draw call itself in the driver/GPU (→ fewer draws or a different pass mode, not state elision).
- Sanity: `[port-probe-ladder]` `applied` ≈ 3,231/f in B–E; `const_skip` ≈ 2,000+/f from C; `tex_skip` > 0 from D; `pipe_skip` > 0 in E. No `VK_ERROR`.

## Run
`bash scripts/android/thor_bench.sh probeladder --tag R103be-probe-ladder --attract 10 --cool --ab "probe_ladder=0,1,2,3,4" --toml "perf_rp_seq_period_s = 2"`
