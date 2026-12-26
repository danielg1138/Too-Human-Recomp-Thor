# T-052: SPIR-V Fast Multiply & Native `OpDot` (`vulkan_spirv_fast_mul`)

**Run:** Runs 103bz (probe) / 103ca (playtest) / 103cb (default on)   **Type:** shader-semantics (performance)
**Backfilled:** 2026-12-26 from SDK commits `64212d7`, `185800f` and `RUN_LOG.md`

## Goal
Emit plain IEEE `OpFMul` (dropping the 5-op SM3 `0 * x = 0` check) and native SPIR-V `OpDot` for dot products in both VS and PS behind startup cvar `vulkan_spirv_fast_mul`.

## Files changed
- `sdk/rexglue-sdk/src/graphics/pipeline/shader/spirv_translator_alu.cpp`: added `vulkan_spirv_fast_mul` (initially default `false` in `64212d7`, flipped to default `true` in `185800f`).
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: build tags `R103ca-fastmul` → `R103cb-fastmul-on`.

## Verification & Result
- **Probe 2.1 (Run 103bz):** −5.8 ms GPU on bridge idle (SLOW session).
- **`spirv-val` + 12-minute multi-area playtest (Run 103ca, `toohuman_154.log`):** 327/327 shaders passed `spirv-val`; visually clean across interior, bridge, combat, boss, and new room; `MemAvailable = 8.79 GB`.
- **Measured GPU (`toohuman_154`, SLOW):** interior 34.7 ms, bridge/early combat 35.6 ms, heavy combat 43.5 ms, boss arena 49.2 ms, earlier heavy stretch (`21:42:38–21:43:02`) 54.3 ms.
- **Status:** Default `on`, tagged `run-103cb` (`185800f` SDK / `26bb78f` project).
