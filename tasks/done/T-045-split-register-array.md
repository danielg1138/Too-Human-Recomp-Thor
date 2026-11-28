# T-045: One SPIR-V variable per guest register (no `xe_var_registers[N]` array) when there's no dynamic addressing

**Run:** Run 103bo   **Type:** performance (visually invariant), startup cvar, default **off** until measured
**Written by:** Claude Code, 2026-11-28. **Needs the user's OK before implementation** (behavior change).

## Goal
The SPIR-V translator keeps all guest GPRs in one function-local `float4[N]` array (`spirv_translator.cpp:527–532`) and reads and writes them through access chains. An array is only needed for dynamic register addressing (`a0`/`aL`). The D3D12 translator in the same SDK already uses plain temporaries when `!uses_register_dynamic_addressing()` (`dxbc_translator.cpp:183, 347–413`). Do the same in SPIR-V: one `float4` `Function` variable per register, chosen at translation time.

## Evidence so far (Run 103bj driver stats, `toohuman_111.log`)
| Fact | Value |
|---|---|
| Shaders using dynamic register addressing | **0 of 93 VS, 0 of 1,167 PS** (change applies to all of them) |
| VS using scratch memory | 10 of 93: **all 7 VS with labels** (10–16 slots) + 3 without |
| PS using scratch memory | 46 of 1,167, all without labels; up to **528 slots** (≤ 47 guest registers) |
| Driver's own warning | "If the shader uses any scratch memory, it will perform poorly." |
| VS body cost not explained by fetch or constants | ~5.2 ms main RT (Run 103bh, before T-044) |

- **Hypothesis H-RA1:** the driver can't always promote the indexable array to registers, so some shaders spill it to scratch and others pay extra moves. Separate variables let it do plain SSA promotion. **Measurement:** driver stats (scratch, instructions, register footprint, utilization) on the same shader hashes, then frame GPU.
- **Expected (hypothesis, honestly uncertain):** scratch drops in some or all of the 56 affected shaders; frame GPU between ~0 and a few ms. If scratch and instruction counts don't move, the driver was already promoting the array and the A/B can be skipped.
- **Risk:** a missed access site keeps using the (now absent) array and fails translation, or reads a stale value. Same arithmetic, only storage changes, so the output should be bit-identical when correct.

## Files
- `sdk/rexglue-sdk/src/graphics/pipeline/shader/spirv_translator.cpp`: every `var_main_registers_` site (line numbers as of `run-103bn`):
  - 527–532 declaration
  - 814–817 zeroing in the rectangle-list vertex loop
  - 949–951 rectangle vertex index store (register 0, component 0)
  - 1816–1822 zeroing at the start of `main`
  - 1880–1890 `store_register_component` (vertex index / tessellation params)
  - 3190–3199 pixel-shader interpolator → register copies
  - 3315–3318 pixel parameter-generation store
  - 3523–3531 `LoadOperandStorage` (register source)
  - 3638–3650 `StoreResult` (register target)
- reference only: `include/rex/graphics/pipeline/shader/spirv_translator.h:976` (`var_main_registers_`, **not** changed), `dxbc_translator.cpp:183, 347–413`

## Exact change
1. Startup cvar `vulkan_spirv_split_registers` (bool, default false, `kInitOnly`), defined in `spirv_translator.cpp` (graphics library, same as its only reader). Read once (function-static).
2. Per translation: `split = cvar && !current_shader().uses_register_dynamic_addressing()`. File-`thread_local` state in the `.cpp` (no header members): `std::vector<spv::Id> s_split_regs` plus the owning translator pointer, reset at the start of each translation.
3. Declaration (527–532): if `split`, create `register_count()` `float4` `Function` variables `xe_r0`…`xe_rN` (initializer `const_float4_0_`, so the explicit zero loops can stay or be skipped) and leave `var_main_registers_ = NoResult`; else unchanged.
4. One helper in the `.cpp`: `RegisterPointer(uint32_t reg, int component = -1)` → the split variable (optionally an access chain to one component) or the old array access chain. Replace the access-chain construction at every site listed above with it. For `LoadOperandStorage` / `StoreResult`, `split` implies the addressing mode is absolute; use `operand.storage_index` directly and assert the mode (`kAbsolute`). Indices outside `register_count()` get a zero load / dropped store, matching what an out-of-bounds array access would most likely do (assert in debug).
5. Build tag `R103bo-splitregs`. Cvar off → byte-identical SPIR-V to today.

Constraints: file-static / `thread_local` state only; no header changes; no generated code; one subsystem (register storage only; the main loop and `DontFlatten` hints are later, separate cards).

## Run 103bo (pipeline cache file ON in every launch)
1. Build, deploy, smoke (`[port-build]`, a new `[port-split-regs] enabled=1` line at the first translation).
2. **Driver-stats launch first** (cold): `--toml` both `vulkan_spirv_split_registers = true` and `vulkan_pipeline_stats = true`. Compare with `toohuman_118` (T-044 on, split off) for the same VS/PS hashes: scratch, instructions, register footprint, SP utilization. **Gate:** if neither scratch nor instructions change, stop here (H-RA1 rejected by stats) and skip to the loop card.
3. Warm-up launch with the cvar on (compiles the new variants into the cache), then 4 interleaved warm bench launches **A B A B** (off / on), no `--cool`, pre-launch core check on.
4. **Verdict rule (as T-044):** B ≤ A − 1.0 ms in both pairs (lower bar than T-044's 1.5 because the A–A noise was 0.5 ms) and correct screenshots → supported; propose a user playtest (bridge, combat, boss) and then default on. |Δ| < 0.5 ms → no gain, keep default off. Any visual difference, translation failure or `VK_ERROR` → stop, revert, investigate.

## Optional (needs the user's OK, it's a download)
Install `spirv-tools` (`brew install spirv-tools`) for `spirv-val` / `spirv-dis`, and dump a few translated shaders (`dump_shaders` cvar) to validate the new SPIR-V offline before the device runs. Useful for this and the following translator cards.

## Do not touch
- `port/generated/**`, `port/toohuman_manifest.toml`, `include/rex/**` class layouts (`var_main_registers_` stays), the main loop / switch structure, `DontFlatten` hints, constants, vertex fetch.

## Build / verify
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
Success = no `error:` lines; then `.clinerules/20-build-deploy.md`.

## Review (Claude Code, 2026-11-28)
- Implemented as written: `thread_local std::vector<spv::Id> t_split_regs` + `PortRegisterPointer` helper in `spirv_translator.cpp`; all nine sites converted; header untouched. Added (instrumentation): Vulkan `dump_shaders` output in `VulkanPipelineCache::TranslateAnalyzedShader` and a one-time `[port-split-regs]` line.
- Correction to the card: with the cvar off the SPIR-V is semantically unchanged but not byte-identical (the helper changes instruction order / IDs), so the first off launch compiled cold.
- Validation: `spirv-val` 1,321 / 1,321; screenshots correct in all six launches; 0 failures.
- Run 103bo: −0.5 ms (−0.4 / −0.6), below the 1.0 ms bar; PS stats improve, VS stats don't. Default stays off.
