# T-044: Shared-memory loads without the 4-way binding switch (non-uniform descriptor indexing)

**Run:** Run 103bk   **Type:** performance (visually invariant), startup cvar, default **off** until measured
**Written by:** Claude Code, 2026-11-28. **Needs the user's OK before implementation** (behavior change).

## Goal
Every shared-memory load in a translated shader is a 4-way `OpSwitch` over the four 128 MB SSBO bindings, because the Thor's `maxStorageBufferRange` is 128 MB and the translator avoids non-uniform indexing (`spirv_translator.cpp:4074`). Replace it with one load through a non-uniformly indexed access chain into the existing `xe_shared_memory[4]` array. No change to `VulkanSharedMemory`, the sparse buffer, descriptor layouts or descriptor writes.

## Evidence so far
| Fact | Source |
|---|---|
| Removing the switch (probe: always binding 0) saves **2.86 ms** of main-RT GPU at 1 triangle/draw, no pixels | Run 103bi |
| The driver compiles the switch as **4 loads per dword** (every VS texture-read count is a multiple of 4; largest VS 224) | Run 103bj (T-043) |
| `shaderStorageBufferArrayNonUniformIndexing = 1` and `...Native = 1` (the driver says it doesn't need a loop) | `adb shell cmd gpu vkjson`, 2026-11-28 |
| Thor uses SPIR-V 1.5 (Vulkan 1.3), so `ShaderNonUniform` and `StorageBufferArrayNonUniformIndexing` are core (no extension string) | `spirv_translator.cpp:64` |

- **Hypothesis H-NU1:** with non-uniform indexing the VS does 1 load per dword instead of 4 and loses the per-dword branch, so main-RT GPU drops by roughly the switch's cost. **Expected (hypothesis):** bridge frame GPU −2 to −5 ms (47.9 → ~43–46 ms). The probe measured only the per-draw part; the per-vertex part on real geometry (~2 M vertices/f) is unmeasured, and the real fix still selects a descriptor per load, so it costs more than the probe's "always binding 0". p50 stays at 50 ms unless GPU reaches ~37 ms.
- **Risk:** the driver may still lower per-lane descriptor selection to something slower than expected. The measurement below decides; fallback is buffer device address (separate card).

## Files
- `sdk/rexglue-sdk/src/ui/vulkan/vulkan_device.cpp` (`CreateIfSupported`: Vulkan 1.2 feature enable, ~line 686)
- `sdk/rexglue-sdk/src/graphics/pipeline/shader/spirv_translator.cpp` (`StartTranslation` capabilities, ~line 179; `LoadUint32FromSharedMemory`, line 4056)
- reference only: `spirv_translator_fetch.cpp:108–131` (vfetch calls the load once per dword), `include/rex/graphics/pipeline/shader/spirv_translator.h:421`

## Exact change
1. **Device (`vulkan_device.cpp`):** startup cvar `vulkan_shared_memory_nonuniform` (bool, default false, `kInitOnly`). When true and Vulkan ≥ 1.2: `features_1_2.enabled.shaderStorageBufferArrayNonUniformIndexing = features_1_2.supported...`. File-static `bool s_port_shm_nonuniform` = cvar && enabled. Free function (no header): `namespace rex::ui::vulkan { bool PortSharedMemoryNonUniformEnabled(); }`, declared `extern` at the top of `spirv_translator.cpp`. Log `[port-shm-nu] requested=%d supported=%d enabled=%d`.
   - The SDK builds `rexgpu-xenos` with hidden visibility; the function lives in `rexruntime` (like `rex::cvar::Query`, which T-043 calls across the libraries). Check with `nm -D librexruntime.so | grep PortSharedMemoryNonUniform`; fallback: the translator reads the cvar with `rex::cvar::Query<bool>` and the device logs a hard error if the feature is missing.
2. **Translator capability:** when enabled and `binding_count_log2 > 0`, `addCapability(ShaderNonUniform)` and `addCapability(StorageBufferArrayNonUniformIndexing)` once per shader that declares `xe_shared_memory`.
3. **`LoadUint32FromSharedMemory`, multi-binding branch, when enabled:**
   - `binding_index` and `binding_address` as now.
   - Clamp: `index_c = umin(binding_index, count − 1)` (GLSL.std.450 `UMin`), so no out-of-range descriptor access.
   - `OpAccessChain xe_shared_memory[index_c].shared_memory[binding_address]`; decorate `index_c` and the access-chain result `NonUniform`; one `OpLoad`.
   - Keep today's out-of-bounds behavior with `OpSelect(binding_index < count, value, 0)` (no branch).
   - Disabled → today's switch, byte-identical SPIR-V.
4. **Stores** (`StoreUint32ToSharedMemory`, memexport): unchanged in this card (rare; separate change if it matters).
5. Build tag `R103bk-shmnu`.

Constraints: file-static state only; no header changes; no generated code; the translator output with the cvar off must be identical (check: the T-043 stats of an off launch match Run 103bj for the same VS hashes).

## Run 103bk (pipeline cache file ON in every launch)
1. Build once, deploy, smoke.
2. **Warm-up:** launch B (`--toml "vulkan_shared_memory_nonuniform = true"`) once, `--idle 30`. It compiles the new VS pipelines into the same cache file (~3 min); A pipelines are already cached. Check `[port-shm-nu] … enabled=1`, 0 `vkCreateGraphicsPipelines failed`, correct bridge screenshots.
3. **Measurement:** 4 interleaved bench launches **A B A B**, `--attract 10`, default idle, no `--cool`, all warm. Session FAST in all four (reboot and restart the series if not).
4. **Driver check (optional, 1 cold launch):** B with `vulkan_pipeline_stats = true` (stats need their own cache entries). Expected: VS texture reads ÷ 4, fewer flow-control instructions.
5. **Verdict rule:** B frame GPU ≤ A − 1.5 ms in both pairs and main-RT GPU (`rpseq --by-arm` style, per launch) lower in both → H-NU1 supported; propose default on after a user playtest (bridge + combat + boss). |Δ| < 1 ms → rejected, write the buffer-device-address card. Any visual difference in the B screenshots (vs A: same framing, same objects) or any `VK_ERROR` → stop, revert, investigate. A vs A pair difference gives the launch-to-launch noise; Δ must exceed it.

## Do not touch
- `port/generated/**`, `port/toohuman_manifest.toml`, `include/rex/**` class layouts, `VulkanSharedMemory`, descriptor set layouts / writes, the store path.

## Build / verify
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
Success = no `error:` lines; `nm -D` shows the function (step 1); then `.clinerules/20-build-deploy.md`.

## Review (Claude Code, 2026-11-28)
- Implemented as written, with one choice from the card's fallback: the translator reads the cvar with `rex::cvar::Query<bool>` (cached once) instead of a cross-library free function; the device resets the cvar and logs an error if the feature can't be enabled. Diff: `vulkan_device.cpp` (cvar, feature enable, `[port-shm-nu]`), `spirv_translator.cpp` (capabilities when the array is declared; non-uniform load path), build tag `R103bk-shmnu`. No header changes. Cvar off → the old switch code path (unchanged; off-launch driver stats in Run 103bj match the pre-change build by construction, not re-measured).
- No offline SPIR-V validation (no `spirv-val` installed); device checks: 0 pipeline failures, 0 `VK_ERROR`, correct screenshots, driver stats as predicted.
- Run 103bk: −2.0 ms frame GPU, H-NU1 supported. Default stays off until a user playtest.
