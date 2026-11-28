# T-041: PROBE, does the translated vertex shader carry the bare-draw cost? (H-BD1)

**Run:** Run 103bg   (done; see RUN_LOG) **Type:** **probe** (breaks visuals; never shipped, reverted). Continues the user's "go ahead and find it" (2026-11-28). Build tag `R103bg-probe-tvs` (T-040 probe + this).
**Written by:** Claude Code, 2026-11-28

## Change
Startup cvar `probe_trivial_vs` (pipeline_cache.cpp): every guest pipeline without a geometry shader and not tessellated is created with a GLSL-compiled trivial VS. It writes 16 vec4 outputs = 0, `gl_Position = (0,0,0,1)`, `gl_PointSize = 1`. All triangles are degenerate, so there are no fragments. `[port-probe-tvs]` logs that the module compiled and how many pipelines used it.

## Runs (two launches, same build, back to back with `--cool`)
- X: `probe_trivial_vs` off, `--ab "probe_ladder=0,1,4"`.
- Y: `probe_trivial_vs = true` + `vulkan_pipeline_cache_file = false` (keep probe pipelines out of the cache file), same `--ab`.

## Rule (main-RT GPU, `rpseq --by-arm`, arm `4` = bare draw)
- **H-BD1 supported** if Y4 ≤ X4 − 5 ms (the VS carries ≥ half of the ~11 ms) → fix direction: cheaper translated vertex shaders.
- **Rejected** if Y4 ≥ X4 − 2 ms → per-draw cost is in the driver/GPU (H-BD3) → fix direction: fewer draws / pass mode.
- Sanity: `[port-probe-tvs] trivial VS module=ok`, no `vkCreateGraphicsPipelines failed`, same d/f in X and Y.
