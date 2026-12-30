# T-064: Conservative Screen Bounds for `EVENT_WRITE_EXT` (`vulkan_tile_bounds_mode`)

## Goal
Implement conservative, self-verifying CPU screen-space bounding boxes for `PM4_EVENT_WRITE_EXT` (Audit 2026-12-29 Step 3, Option A) so Too Human's native Xbox 360 predicated tiling skips off-tile Tile-2 draws automatically without missing geometry.

## Design
1. **Per-shader auto-discovery & cross-verification (zero hardcoded hashes):**
   - Rejects any VS with `float_dynamic_addressing` (skinned meshes), `texture_bindings`, or `!ShaderInterpreter::CanInterpretShader`.
   - On the first draw of a VS with `>= 5` vertices, runs `ShaderInterpreter` on 5 real vertices and scans active `float_bitmap` 4-constant blocks (1-matrix WVP or 2-matrix `M2 * M1`, row/col major).
   - Cross-verifies on the next 2 draws with that VS before promoting to `kVerified`. Any mismatch permanently demotes the VS to `kFallback` (full screen `0..8192`).
2. **Coherent object-space AABB cache:**
   - Caches `(min_xyz, max_xyz)` per static mesh `(vb_addr, stride, offset, fmt, ib_addr, num_indices, indx_offset, min_idx, max_idx)`.
   - Validated against `PortShmPageInvalGenRange(vb_addr, vb_bytes)` incremented in `SharedMemory::MemoryInvalidationCallback`. Dynamic VBs (`>= 2` invalidations) fall back to full screen.
3. **Conservative 8-corner screen projection:**
   - If any AABB corner has `cw <= 1e-3f` (near-plane straddle) or non-finite projection → full screen `0..8192`.
   - Expands projected screen rect by `±32 px` margin, clamps to `[0, 8192]`, writes `>> 3` extents.
4. **Cvar:** `vulkan_tile_bounds_mode` (int, hot-reload, **default `0`**; `1` = enabled).
5. **Telemetry:** `[port-perf-tile-bounds]` per window + one-time `[port-tile-bounds-vs]` per shader.

## Measurement & Stop Rules
- In-launch A/B `vulkan_tile_bounds_mode=0,1` on bridge (`4,305 d/f`).
- **Continue if:** `>= 2 ms` GPU win on bridge, `0 VK_ERROR`, and Arm `1` bridge screenshot visually clean (zero missing objects).
- Keep default `0` until user multi-area playtest confirms zero popping at the center line or screen edges.
