# T-048: PROBE: texture fetch without signedness handling (one sample, no per-component format switch)

**Run:** Run 103br   **Type:** **probe** (labeled, never shipped; allowed to look wrong; PROCESS_V3)
**Written by:** Claude Code, 2026-11-28. User OK: "Texture fetch first" (2026-11-28, choosing this probe from the two proposed).

## Goal
Measure the ceiling of the texture-fetch emulation overhead in translated shaders. In the top bridge PS (`CCE0`, 24 % of main-RT draws), the 6 guest `tfetch2D` are ~826 of 2,281 SPIR-V operations (Run 103bq): two conditional image samples per fetch (unsigned view and signed view, each under a `DontFlatten` `if`, `SampleTexture`, `spirv_translator_fetch.cpp:2180`), and per result component a runtime 3-way `OpSwitch` on the fetch constant's sign (signed / unsigned-biased / gamma with `PWLGammaToLinear`, `spirv_translator_fetch.cpp:1936–2040`).

- **Hypothesis H-TF1:** that structure costs meaningful GPU time (code size, registers, branches; the top PS run at 25–37 % SP utilization). **Measurement:** frame GPU (probe off vs on, warm launches) and driver stats of the top PS (instructions, registers, utilization).
- Rule: probe GPU ≥ 1.5 ms lower → a real, visually invariant fix is worth designing (e.g. choose the sign handling per draw / per pipeline instead of per pixel). < 0.5 ms → texture-fetch structure isn't a lever; go to the multiply probe.

## Change (probe, startup cvar `probe_tfetch_simple`, default false, `kInitOnly`, in `spirv_translator_fetch.cpp`)
1. `SampleTexture`: when on, sample only the unsigned view, unconditionally (no `if`); keep the lerp; signed result = `const_float4_0_`.
2. Per-component sign switch: when on, `result[c]` = the unsigned sampled component; no switch, no bias, no gamma.
3. Everything else unchanged (coordinates, LOD/gradients, swizzle, exponent bias, `QueryTextureLod`).
4. Build tag `R103br-probe-tfetch`. Expected visuals with it on: signed textures (normal maps), biased and gamma textures wrong.

## Runs (pipeline cache on)
1. Smoke + `dump_shaders`: `spirv-val` the probe SPIR-V; confirm `CCE0` shrinks.
2. Stats launch (probe on, `vulkan_pipeline_stats = true`): compare top PS / VS with `toohuman_128` (same hashes).
3. Timing: warm launches A (off) B (on) A B, `--attract 10`, no `--cool`. Screenshots expected wrong in B (probe), so the screenshot warning is not judged for B (tag contains `probe`).
4. Revert the probe code after the run; archive the patch in `docs/history/probes/T-048_probe_tfetch_simple.patch`; Thor back to `R103bq-psoir`.

## Do not touch
- `port/generated/**`, headers, the multiply emulation, vertex fetch, anything outside the texture-fetch sign handling.

## Review (Claude Code, 2026-11-28)
- Implemented as written (`spirv_translator_fetch.cpp`: cvar + early return in `SampleTexture` + `continue` in the per-component sign loop). spirv-val not run on the probe output (probe, never shipped); device: 0 pipeline failures, 0 VK_ERROR.
- Run 103br: −4.5 ms frame GPU (2 pairs), p50 49.8 → 34.2; top PS instructions ~−45 %, flow control 105 → 5. Reverted; patch `docs/history/probes/T-048_probe_tfetch_simple.patch`; Thor on `R103bq-psoir`.
