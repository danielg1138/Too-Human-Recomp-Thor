# T-057: Probe 2.2 — Trivial Pixel Shader (`probe_trivial_ps`, Reverted)

**Run:** Run 103cg (Plan v5 Phase 2.1)   **Type:** probe (user-approved D3, never shipped)
**Backfilled:** 2026-12-26 from `docs/history/probes/T-057_probe_trivial_ps.patch` and `RUN_LOG.md`

## Goal
Replace pixel shader bodies with constant `vec4(0.5, 0.5, 0.5, 1.0)` (preserving VS, rasterization, depth, MSAA, and blending) to isolate remaining Main-RT pixel shader ALU + texture sampling cost after T-050 and T-052.

## Result (`toohuman_164.log` vs. `toohuman_163.log`, bridge idle `4,305 d/f`, SLOW `sched_boost=0`, `gmhz=680`)
- Total GPU: **36.0 → 26.0 ms (−10.0 ms)**, locked 30 FPS (`p50=32.9 / p90=33.9 ms`).
- Main RT (`0x0C84000`): **17.58 → 12.32 ms (−5.26 ms)** — entire remaining Main-RT PS shader ceiling.
- Post-processing / other RPs: **2.52 → 1.24 ms (−1.28 ms)**.
- Texture reload path: `tex` dispatches **2.04 → 0.16 ms (−1.88 ms)** + untimed buffer-to-image copy gap **2.10 → 0.37 ms (−1.73 ms)** = **~3.7 ms** total reload cost.
- `dump + cpy + xfer`: unchanged (`11.70 → 11.65 ms`).

## Status
Patch archived at `docs/history/probes/T-057_probe_trivial_ps.patch`; SDK reverted cleanly to `db30fa4` (`run-103cg`); clean non-probe `R103cf-vstsigns` APK reinstalled on Thor.
