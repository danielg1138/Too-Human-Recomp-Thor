# T-046: Draws per VS/PS hash on the main RT, joined with driver stats

**Run:** Run 103bp   **Type:** instrumentation (default off, hot-reload cvar)
**Written by:** Claude Code, 2026-11-28 (side-session suggestion 1 after T-045; small card, written after implementation)

## Goal
T-043 stats are unweighted. Count draws (and host vertices) per VS/PS hash pair, split main RT (`0x0C84000`, non-transfer passes, T-030 `s_ss_open_main`) vs other passes, so the stats can be weighted by what the bridge actually draws.

## Change
- `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp`: cvar `perf_shader_draws_period_s` (int, default 0, hot reload). At the draw postamble (`++s_frame_draw_counter`), `PortShaderDrawsRecord(vs_hash, ps_hash, host_draw_vertex_count, frame)` into a file-static `unordered_map`; every N seconds `[port-shader-draws] frames= pairs= main_draws=/f main_verts=/f other_draws=/f other_verts=/f` plus one `[port-shader-draws-pair] vs= ps= main=/f main_verts=/f other=/f other_verts=/f` per pair, then reset. Build tag `R103bp-shaderdraws`.
- `scripts/android/shader_draws.py LOG [--stats LOG2] [--from --to] [--top N] [--scope main|other|all]`: averages dumps in range and joins with `[port-pso-stats]` (instructions, scratch, registers, utilization, texture reads, flow control, labels).
- Sanity expectation: bridge idle main draws ≈ 3,0xx–3,2xx/f (T-040 counted 3,075).

## Review (Claude Code, 2026-11-28)
- File-static state only; no header changes; off by default. Bridge idle with it on: gpu 45.6 ms, CP busy 28.6 (normal).
- Run 103bp: main 3,231/f in every steady bridge dump (sanity met). Results in RUN_LOG.
