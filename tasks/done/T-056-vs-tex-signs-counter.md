# T-056: VS Texture-Fetch Sign Counter (`[port-vs-tex-signs]`, Plan v5 Phase 2.2)

**Run:** Run 103cf   **Type:** instrumentation
**Written by:** Antigravity, 2026-12-26

## Goal
Log vertex-shader texture-fetch counts and swizzled sign bytes on main-RT draws (`[port-vs-tex-signs]`) when `perf_shader_draws_period_s > 0`, to determine whether `VS 9C5C` (and other top VS) use texture fetches with a uniform sign mode (gating Plan v5 Phase 2.3 VS texture-fetch sign specialization).

## Files changed
- `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp`: capture `vertex_shader->GetUsedTextureMaskAfterTranslation()` when `perf_shader_draws_period_s > 0`, record per-`(vs_hash, fc, sign_byte)` counts in `PortTexSignsRecordMain`, and dump `[port-vs-tex-signs]` in `PortTexSignsDump`.
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: bump `build_tag` to `R103cf-vstsigns`.

## Constraints & Sanity Expectation
- No changes to `include/` headers or `port/generated/**`. Zero overhead when `perf_shader_draws_period_s = 0` (default).
- Sanity expectation: when `perf_shader_draws_period_s = 10` on bridge idle, `[port-vs-tex-signs]` prints once every 10 s alongside `[port-tex-signs]` with `main_draws ≈ 3234/f`.
