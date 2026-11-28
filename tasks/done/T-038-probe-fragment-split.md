# T-038: PROBE, split the main-RT fragment and per-draw costs

**Run:** Run 103bd (done; see RUN_LOG)   **Type:** **probe** (breaks visuals, never shipped, reverted after the run). The user asked for it ("Run it", 2026-11-28). Build tag `R103bd-probe-frag`.
**Written by:** Claude Code, 2026-11-28

## Goal
Run 103bc: main-RT draws = 27.5 ms GPU/f. Fragments ~10.2 ms, other per-draw work ~15.4 ms. Find out whether the fragment cost scales with pixel count (→ resolution / MSAA levers) and how the per-draw rest splits into vertex work vs fixed per-draw cost.

## Arms (cvar `probe_frag`, hot-reload, main-RT guest draws only)
- **A `0`:** off.
- **B `1`:** empty scissor (no fragments; same as Run 103bc arm B).
- **C `2`:** the draw's scissor height halved (~½ of the pixels).
- **D `3`:** width and height halved (~¼ of the pixels).
- **E `4`:** B + first triangle only (vertex work ~0, draw call kept).
- MSAA (log `msaa=1`, i.e. 2x on most RT updates) isn't hot-reloadable; not in this sweep.

## Hypotheses and pre-set rules (frame GPU, main-RT GPU from `rpseq --by-arm`)
- **H-FR1 (fragment cost scales with pixel count):** main-RT saving C ≈ ½ and D ≈ ¾ of the A − B saving (each within ±25%) → supported. Then resolution and MSAA sample count are levers. If C and D save ≤ ¼ of A − B → not pixel-count bound (fixed per-draw fragment overhead or shader setup).
- **H-VX1 (vertex work is a large part of the ~15 ms per-draw rest):** E main-RT ≥ 4 ms below B → supported; < 1.5 ms → the rest is a fixed per-draw cost.
- Sanity: `[port-probe-frag] applied` ≈ 3,231/f in B–E; `trunc` ≈ same in E; A all zero. No `VK_ERROR`.

## Run
`bash scripts/android/thor_bench.sh probefrag --tag R103bd-probe-frag --attract 10 --cool --ab "probe_frag=0,1,2,3,4" --toml "perf_rp_seq_period_s = 2"`
