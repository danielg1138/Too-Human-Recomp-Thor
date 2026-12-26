# T-051: Skip Eager `.xpso` Startup Pipeline Pre-Creation

**Run:** Run 103by (`R103by-skipxpso`)   **Type:** performance / memory stability (visually invariant)
**Backfilled:** 2026-12-26 from SDK commit `692a99a` and `RUN_LOG.md` (Run 103bw/103by)

## Goal
Stop eager startup creation of all cached `.xpso` `VkPipeline` objects on Android (which consumed ~9.0 GB of Qualcomm driver/kgsl memory and caused LMK/OOM stalls in multi-area play), while keeping `VkPipelineCache` (`.pcache`) warm for fast on-demand pipeline creation.

## Files changed
- `sdk/rexglue-sdk/src/graphics/vulkan/pipeline_cache.cpp` (+8 lines): added `vulkan_skip_xpso_startup_prewarm` (default `true`).
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: bumped build tag to `R103by-skipxpso`.

## Verification & Result
- **Run 103bw / 103by:** Menu `VmRSS = 1,003 MB`, `MemAvailable = 11.67 GB` (vs. ~9 GB lost with eager `.xpso` prewarm); boss-area `MemAvailable = 9.34 GB`; warm `.pcache` retained.
- **Status:** Default `on`, tagged `run-103by` (`692a99a` SDK / `6ae13e8` project).
