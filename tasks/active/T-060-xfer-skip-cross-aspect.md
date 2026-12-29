# T-060: Cross-Aspect Render-Target Transfer Skip (`vulkan_xfer_skip_cross_aspect`)

## Goal
Test whether skipping cross-aspect EDRAM ownership transfers (`is_depth` mismatch between source and destination render targets) in `VulkanRenderTargetCache::TransferRenderTargets` cuts GPU frame time by **~1.5–2.5 ms** on the bridge (`34.8 ms → ≤ 32.5 ms`) and in combat/boss without visible rendering defects.

## Hypothesis
- **H-XF2:** In Too Human, cross-aspect EDRAM transfers (`kDepthToColor`, `kColorToDepth`, and `kColorAndHostDepth*ToDepth`/`kColorToStencilBit`) occur when the game reuses EDRAM tile ranges across passes (e.g. shadow/depth ↔ color post-processing) without actually relying on bit-reinterpreted depth-as-color or color-as-depth contents.
- **Measurement:** In-launch 3-arm A/B (`vulkan_xfer_skip_cross_aspect=0,1,2`, period 5) on bridge idle (`4,305 d/f`), comparing total GPU, `[port-perf-xfer-gpu]`, and bridge screenshots across arms.

## Implementation
- File: `sdk/rexglue-sdk/src/graphics/vulkan/render_target_cache.cpp`
- Hot-reload int cvar `vulkan_xfer_skip_cross_aspect` (default `0`):
  - `0`: off (stock behavior)
  - `1`: skip pure `kDepthToColor` (`d2c`) and `kColorToDepth` (`c2d`) (`j == 0 && source_rt_key.is_depth != dest_rt_key.is_depth && !host_depth_source_vulkan_rt`)
  - `2`: skip all cross-aspect transfers (`source_rt_key.is_depth != dest_rt_key.is_depth`), including `chd2d`, `chdc2d`, and `c2s` (matching skip in the `stencil_clear_rectangle_count` loop)
- When `current_transfer_invocations_.empty()`, skip source barriers, `PortXferNoteCopyPass`, and `SubmitBarriersAndEnterRenderTargetCacheRenderPass` (still allowing `if (resolve_clear_needed)` to run normally).
- Build tag: `R103ck-xfer-skip` in `sdk/rexglue-sdk/src/graphics/command_processor.cpp`.

## Verification & Stop Rules
1. Zero `VK_ERROR` / validation crashes across all 3 arms.
2. Bridge screenshots (`_bridge.png`, `_bridge2.png`) visually inspected for any missing shadows, lighting, depth artifacts, or corruption.
3. Keep default `0` until user multi-area Smart-fan playtest (Work Item 4) clears the winning mode visually in bridge, combat, interior, boss, and Cyberspace.
