# T-049: Texture sign-mode counter (instrumentation) + option C (no DontFlatten in texture fetch)

**Run:** Run 103bs   **Type:** instrumentation + visually invariant codegen setting (default off). User OK: "Go forward with this plan" (2026-11-28).

## Change
- `vulkan/command_processor.cpp`: when `perf_shader_draws_period_s > 0`, `UpdateSystemConstantValues` records the swizzled signs (2 bits per component: unsigned / signed / biased / gamma) of the draw's used textures; main-RT draws are counted by kind and by (PS, signs) and (VS, PS, signs) combination. Lines `[port-tex-signs]`, `[port-tex-signs-draws]`, `[port-tex-signs-cover]` with every `[port-shader-draws]` dump.
- `spirv_translator_fetch.cpp`: startup cvar `vulkan_spirv_tfetch_allow_flatten` (default false): the 9 texture-fetch `DontFlatten` hints become `None`.
- Build tag `R103bs-tsigns`.

## Review (Claude Code, 2026-11-28)
- spirv-val 1,321 / 1,321 with option C on. Driver stats with option C on vs `toohuman_128`: flow control identical in all 1,171 PS, instructions −33 of 2.57 M: the driver ignores the hint, so no timing A/B was run (identical code). Cvar kept, default off, documented as no effect.
- Counter: see RUN_LOG Run 103bs.
