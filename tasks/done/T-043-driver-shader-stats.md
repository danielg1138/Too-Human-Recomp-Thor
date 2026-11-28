# T-043: Driver shader statistics per pipeline (`VK_KHR_pipeline_executable_properties`)

**Run:** Run 103bj   **Type:** instrumentation (default off; startup cvar)
**Written by:** Claude Code, 2026-11-28 (plan step 2 in `memory-bank/activeContext.md`, from `docs/AUDIT_2026_11_28.md` review)

## Goal
The translated vertex shader costs ~10 ms/f on the main RT (Run 103bg) and ~5.2 ms of it is unexplained (Run 103bh). The audit lists candidate translator patterns (register array, wrapper loop, `DontFlatten`), all unmeasured. Ask the Adreno driver what it compiled: per pipeline and stage, its own statistics (registers, spills / scratch, instruction counts, whatever it reports). That decides which translator change to probe first.

- **H-VS1 (register array spills):** shaders with many GPRs use scratch/private memory. Measurement: a spill/scratch/private-memory statistic > 0 on a meaningful share of VS (or PS).
- **H-VS2 (code size / control flow):** instruction count grows with SPIR-V size and the loop/switch structure. Measurement: driver instruction count vs `vs_spv` KB, `labels`, `dyn`.
- Device check done (2026-11-28, `adb shell cmd gpu vkjson`): the Thor has `VK_KHR_pipeline_executable_properties`. (Also: `shaderStorageBufferArrayNonUniformIndexing` = 1 and `...Native` = 1, `bufferDeviceAddress` = 1, `maxStorageBufferRange` = 128 MB; driver E031.41.03.47, 12/27/23.)

## Files
- `sdk/rexglue-sdk/src/ui/vulkan/vulkan_device.cpp` (`CreateIfSupported`: extension request, feature chain, feature enable)
- `sdk/rexglue-sdk/src/graphics/vulkan/pipeline_cache.cpp` (`EnsurePipelineCreated`, around the `vkCreateGraphicsPipelines` call)
- new `scripts/android/pso_stats.py` (offline summary)

## Exact change
1. `vulkan_device.cpp`: cvar `vulkan_pipeline_stats` (bool, default false, `kInitOnly`). Only when it's true: request `VK_KHR_pipeline_executable_properties` (local bool), link `VkPhysicalDevicePipelineExecutablePropertiesFeaturesKHR`, enable `pipelineExecutableInfo` if supported. Log `[port-pso-stats] device ext=%d feature=%d`. Default-off builds request and enable exactly what they did before.
2. `pipeline_cache.cpp`: on first use, read the cvar by name (`rex::cvar::Query<bool>`) and load `vkGetPipelineExecutablePropertiesKHR` / `vkGetPipelineExecutableStatisticsKHR` via `vkGetDeviceProcAddr` (null when the extension isn't enabled → feature off). When on: add `VK_PIPELINE_CREATE_CAPTURE_STATISTICS_BIT_KHR` to the create flags; after a successful non-placeholder creation, log one line per pipeline:
   `[port-pso-stats] vs=%016X ps=%016X vs_spv=%u ps_spv=%u vs_regs=%u vs_dyn=%d vs_labels=%u ps_regs=%u ps_dyn=%d ps_labels=%u | <exe name>: <stat>=<v> ...; ...`
   (SPIR-V sizes in bytes; stat names with spaces → `_`). The first pipeline also logs each statistic's description once: `[port-pso-stats-def] <exe>: <name> = <description>`.
3. `scripts/android/pso_stats.py LOG`: per stage, count/median/p90/max of every numeric stat; share of pipelines with a non-zero stat whose name matches spill/scratch/private; correlation of instruction-like stats with SPIR-V size; split by `dyn`/`labels`.

Constraints: file-static state only; no header changes; no behavior change with the cvar off (default).

## Run
One launch, not a perf measurement (the capture flag changes the pipeline cache key, so every pipeline compiles): `thor_bench.sh psostats --tag R103bj-psostats --attract 10 --idle 30 --no-session-abort --toml "vulkan_pipeline_stats = true / vulkan_pipeline_cache_file = false"`. Smoke: `[port-pso-stats] device ext=1 feature=1`, ≥ 1,000 `[port-pso-stats] vs=` lines, 0 `vkCreateGraphicsPipelines failed`, correct bridge screenshot. Sanity expectation: every VS line has at least one stat; a register-count-like stat > 0.

## Do not touch
- `port/generated/**`, `port/toohuman_manifest.toml`, `include/rex/**` class layouts, the shader translator.

## Build / verify
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
Success = no `error:` lines; then the deploy steps in `.clinerules/20-build-deploy.md`.

## Review (Claude Code, 2026-11-28)
- Implemented as written; one addition: `thor_bench.sh --compile-wait S` (default 420, unchanged behaviour). Diff: `vulkan_device.cpp` +25 (cvar, extension/feature only when the cvar is on), `pipeline_cache.cpp` +114 (file-static helpers, capture flag, one log line per non-placeholder pipeline), build tag `R103bj-psostats`. No header changes. With the cvar off nothing new is requested or enabled (code-inert; not separately timed).
- Run 103bj (`toohuman_111.log`): smoke passed (`device ext=1 feature=1`, 1,850 stats lines, 0 creation failures, bridge shots 2.44 MB). Sanity expectations met (every VS line has stats; register footprint > 0 everywhere).
- Result: see RUN_LOG Run 103bj. Switch confirmed as 4 loads per dword; spills rare (all labeled VS use scratch); stats are unweighted.
