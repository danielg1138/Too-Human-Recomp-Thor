# T-047: Driver internal representations for selected shaders

**Run:** Run 103bq   **Type:** instrumentation (default off, startup cvar). Small card, written after implementation (side-session suggestion 2).

## Change
`sdk/rexglue-sdk/src/graphics/vulkan/pipeline_cache.cpp`: cvar `vulkan_pipeline_ir_dump` (comma-separated guest VS/PS hashes). With `vulkan_pipeline_stats = true` and `dump_shaders` set, up to 3 pipelines per listed hash get `VK_PIPELINE_CREATE_CAPTURE_INTERNAL_REPRESENTATIONS_BIT_KHR`; after creation each executable's representations are written to `<dump_shaders>/ir/` and logged as `[port-pso-ir]`. File-static state only. Build tag `R103bq-psoir`.

## Review (Claude Code, 2026-11-28)
- Works as written, but the Adreno driver returns 0 representations, with the cache on (`toohuman_129`) and off (`toohuman_130`). Kept (inert, default off) in case another driver supports it. Offline `spirv-dis` breakdown used instead (RUN_LOG Run 103bq).
