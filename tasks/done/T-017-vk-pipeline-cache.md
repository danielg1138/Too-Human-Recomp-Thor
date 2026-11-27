# T-017: Persist the Vulkan pipeline cache (startup compile ~3 min → ?)

**Run:** Run 103ac (automated: one cold launch, then warm launches)   **Type:** performance, startup only (visually invariant)
**Written by:** Claude Code, 2026-11-27   **Build tag:** `R103ac-pcache`   **Status:** approved by user 2026-11-27, implemented (SDK `574bcdc`, fix `995b324`)

## Goal
Every launch spends **158 s re-creating the 1,794 stored pipelines** before the first frame (`toohuman_040.log`: first `Creating graphics pipeline state` at 14:48:24.4, `Created 1794 graphics pipelines from Vulkan storage (1794 requested)` at 14:51:02.8; ~88 ms each, 2 creation threads). The shader store (`cache/shaders/shareable/4D5307DE.xsh`) and the pipeline-description store (`4D5307DE.fbo.vk.xpso`) already work. But `vkCreateGraphicsPipelines` is called with `VK_NULL_HANDLE` as the pipeline cache (`pipeline_cache.cpp` ~3490), so the Adreno driver compiles every pipeline from SPIR-V again on every launch.

**Hypothesis H-PSO1:** most of the 158 s is driver compilation (`vkCreateGraphicsPipelines`), not our Xenos → SPIR-V translation. A persisted `VkPipelineCache` lets the driver skip it on warm launches. **Measurement:** timers for the two parts during the startup batch, then cold vs warm launch with the cache.

This removes most of the wait from every automated run and every playtest. It also helps first-use stutter later (new pipelines in new areas get cached too).

## Files to read
- `sdk/rexglue-sdk/src/graphics/vulkan/pipeline_cache.cpp`: `InitializeShaderStorage` (~405; storage paths ~433), the startup creation batch (~640–705; `Created {} graphics pipelines from Vulkan storage` ~701), creation threads (~376–400), `ShutdownShaderStorage` (~736), `EnsureShadersTranslated` (~1032), `TranslateAnalyzedShader` (~1265), `EnsurePipelineCreated` (~3011), `vkCreateGraphicsPipelines` (~3490).

## Exact change (one file: `pipeline_cache.cpp`; state file-static, no header changes)
1. **Startup timers (instrumentation):** file-static atomics for the nanoseconds spent in `TranslateAnalyzedShader` and in `vkCreateGraphicsPipelines`, plus counts. Right after the `Created {} graphics pipelines from Vulkan storage` line, print once:
   ```
   [port-pso-startup] pipelines=1794 wall=158.2s create_ms=… (#…) translate_ms=… (#…) threads=2 pcache_in=…KB pcache_hit_est=…
   ```
   The timer sums run across threads, so they can exceed `wall`. After startup, `[port-perf]`'s existing `pso_new` stays the per-window counter.
2. **Pipeline cache:**
   - Cvar `vulkan_pipeline_cache_file` (bool, default `true`; `false` = today's behavior, for the A/B).
   - In `InitializeShaderStorage`: read `<shareable dir>/<title>.vk.pcache` (same directory as the `.xpso`) if it exists and is ≤ 256 MB, and create one file-static `VkPipelineCache` with it as `pInitialData`. The driver validates its own header (vendor, device, `pipelineCacheUUID`) and starts empty on a mismatch. If the file is unreadable or creation fails, create an empty cache and log why.
   - Pass that cache instead of `VK_NULL_HANDLE` to `vkCreateGraphicsPipelines` (~3490). A `VkPipelineCache` is internally synchronized, so the creation threads can share it.
   - **Saving** (the app is usually force-stopped, so it can't rely on shutdown): save once right after the startup batch, then from a small detached thread every 60 s if pipelines were created since the last save, and in `ShutdownShaderStorage`. Write `vkGetPipelineCacheData` to `….vk.pcache.tmp`, then `rename` over the real file (never a half-written file). Never save on the CP thread.
   - Log `[port-pso-cache] load=…KB ok|empty|rejected save=…KB in …ms reason=startup|periodic|shutdown` at each load and save.
3. Build tag `R103ab2-xferguest` → `R103ac-pcache`.

## Do not touch
- `port/generated/**`, `include/rex/**`, the `.xsh` / `.xpso` storage format, the creation-thread clamp (2, F2), pipeline contents.

## Build / verify
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -cE "R103ac-pcache|port-pso-(startup|cache)\]"
```
Success = no `error:` lines, count ≥ 3. Sanity expectation for the smoke check: the first launch logs `load=0KB empty` and a `save=` of several MB; the second launch logs `load=…KB ok`.

## Run 103ac plan (automated, `thor_bench.sh`)
1. Launch 1 (cold cache): `thor_bench.sh pcache_cold --tag R103ac-pcache`. Expect `wall` ≈ 158 s, `create_ms` vs `translate_ms` split recorded, then a save.
2. Launch 2 (warm): `thor_bench.sh pcache_warm --tag R103ac-pcache`. Expect `wall` much lower if H-PSO1 holds.
3. Launch 3 (warm, cache off): `thor_bench.sh pcache_off --tag R103ac-pcache --toml "vulkan_pipeline_cache_file = false"`. Expect `wall` back near 158 s (rules out "the warm launch was faster for another reason").
4. The idle benchmark in each launch is a free check that frame time and GPU time are unchanged (p50 ~50.0, gpu ~48).
5. User: one playtest checkpoint afterwards (does the game look the same, and does the start feel faster).

## Success criteria / verdict rules
| Check | Pass |
|---|---|
| Warm startup `wall` vs cold | ≤ 50% (target: ≤ 40 s) |
| Cache off `wall` | ≈ cold (±15%) |
| Idle p50 / gpu (all three) | unchanged (49.9–50.0 / 47.8–48.4) |
| Cache file size | recorded; ≤ 256 MB |
| Visuals | unchanged (user checkpoint) |

**H-PSO1 confirmed** if warm ≤ 50% of cold and cache-off ≈ cold. If warm barely improves, translation dominates (`translate_ms`), and the next step is caching translated SPIR-V instead.

## Act report
- Files changed (SDK): `src/graphics/vulkan/pipeline_cache.cpp` only (plus the build tag in `src/graphics/command_processor.cpp`): cvar `vulkan_pipeline_cache_file`; file-static cache state, `PortPcacheInit` / `PortPcacheSave`, `PortPsoTimer`; the cache is created in `InitializeShaderStorage`, passed to `vkCreateGraphicsPipelines`, saved after the startup batch, every 60 s if dirty (detached thread), and in `ShutdownShaderStorage`. The three Vulkan functions come from `vkGetDeviceProcAddr` (adding them to `include/rex/ui/vulkan/functions/device_1_0.inc` would change a header struct layout).
- Commands: Android build clean; tag + format strings present; jniLibs, install copy and APK libs match (`cmp`); APK installed. Run 103ac (four automated launches) documented in RUN_LOG.
- Deviation from the card: no `pcache_hit_est` field (the warm `create_ms` shows the hit rate directly).
- Unexpected: `VK_INCOMPLETE` on the first periodic save while the cache was growing; fixed in `995b324` with a retry (build tag `R103ac2-pcache`), confirmed in `toohuman_044`.

## Review (Claude Code, 2026-11-27)
Matches the card. No `include/` or generated-code changes. The cache never changes what a pipeline does, only whether the driver recompiles it. The cache object is never destroyed (process exit frees it), so the saver thread can't race a destroy. Saves go through `.tmp` + `rename`.
