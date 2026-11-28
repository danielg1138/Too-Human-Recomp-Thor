# T-033: resolve → texture attribution (instrumentation)

**Run:** Run 103at   **Type:** instrumentation. Build tags `R103at-texres`, `R103at2-texres`.
**Written by:** Claude Code, 2026-11-27 (autonomous stretch; card written after the fact, as a small instrumentation change)

## Goal
Run 103as: ~16 texture loads per idle frame (2.11 ms) plus their image copies (1.78 ms). Find whether the loaded textures are this frame's resolve outputs.

## Change
- `src/graphics/shared_memory.cpp`: resolve stamps (frame number and sequence per 4 KB unit), `PortResolveAge`, texture-load records, window line `[port-tex-load]`, one frame's list every 10 s `[port-tex-load-ev]`, frame advance.
- `src/graphics/vulkan/render_target_cache.cpp`: stamp after the unscaled resolve destination `RequestRange`.
- `src/graphics/pipeline/texture/cache.cpp`: `PortTexLoadNote` after a successful load.
- `src/graphics/vulkan/command_processor.cpp`: frame advance at the closing-frame `EndSubmission`; `src/graphics/command_processor.cpp`: window call, tag.

## Sanity expectations
- Idle `loads` ≈ 16–17/f (Run 103as `tex #17`); menu small. Overhead within noise.

## Act report (Claude Code, 2026-11-27)
- Implemented as above; v2 added the resolve sequence and `no_resolve_since_last_load`. Builds clean, APK libs `cmp` ok, sanity met (`loads=16.0/f`; gpu 46.7–46.8, busy 26.6–26.8 vs Run 103as 46.7 / 26.1). Kept in the build. Results: Run 103at.
