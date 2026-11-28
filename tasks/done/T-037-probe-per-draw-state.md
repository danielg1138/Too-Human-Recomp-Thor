# T-037: PROBE, per-draw state cost ceilings on the main RT (pipeline switches vs draw calls)

**Run:** Run 103bc (done; see RUN_LOG)   **Type:** **probe** (Process v3; breaks visuals, never shipped, reverted after the run). The user asked for the sweep, 2026-11-28. Build tag `R103bc-probe-ds`.
**Written by:** Claude Code, 2026-11-28

## Goal
About 5 µs of GPU per draw remains in the geometry pass with no fragments, ~no vertices and constants bound once (Runs 103ak/103al/103ao). With ~4,300 draws per bridge frame (8,164 in the boss arena), that's ~20 ms of the 47 ms bridge frame. Find which part of a draw carries it, to pick a fix worth ≥ 5 ms.

## Arms (cvar `probe_draw_state`, hot-reload, applied to main-RT guest passes only)
- **A `0`:** off.
- **B `1`:** empty scissor on every main-RT draw (no fragments; reference, as in Run 103ak).
- **C `2`:** B + skip pipeline binds after the first real bind in the same pass, when the pipeline layout is the same (wrong shaders; render-pass compatible by construction). Counters `pipe_kept` / `pipe_skipped`.
- **D `3`:** skip the main-RT draw calls (`vkCmdDraw*` and index binds); all other state is still recorded.

## Hypotheses and pre-set rules (frame GPU from `[port-perf]`, main-RT GPU from `rpseq --by-arm`)
- **H-PS1 (pipeline switches are the per-draw cost):** C ≥ 4 ms below B in frame GPU → supported (fix: sort or merge pipelines); < 1 ms → rejected.
- **H-DC3 (draw execution itself carries it, not recorded state):** D ≥ 15 ms below A in frame GPU → the cost scales with draws in the driver/GPU (fix direction: fewer draws, e.g. merging, instancing or culling); if D is far less than the per-draw estimate (< 8 ms), the cost is outside the draws (state recording, passes).
- Sanity: `[port-probe-ds]` `applied` ≈ main-RT draws per frame (~3,000) in B/C; `pipe_skipped` ≈ several hundred per frame in C; `draw_skipped` ≈ main-RT draws in D; A all zero. No `VK_ERROR`, no device loss.

## Run
`bash scripts/android/thor_bench.sh probeds --tag R103bc-probe-ds --attract 10 --cool --ab "probe_draw_state=0,1,2,3" --toml "perf_rp_seq_period_s = 2"`

## Do not touch
`port/generated/**`, `include/rex/**` layouts. Revert after the run; archive the patch in `docs/history/probes/`.
