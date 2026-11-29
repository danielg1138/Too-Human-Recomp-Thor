# T-050: Pixel-shader variants with the texture sign modes fixed at compile time (option A)

**Run:** Run 103bt (+ step 0 counter)   **Type:** performance (visually invariant), startup cvar, default **off** until measured
**Written by:** Claude Code, 2026-11-28; storage section re-evaluated the same day after the user's header-exception message (relayed by a side session). **Needs the user's OK in this session before implementation** (behavior change, header exception, kVersion choice).

## Goal
Today every texture fetch decides at runtime, per pixel, how to decode each component (unsigned / signed / biased / gamma), and keeps a second, signed-view sample. The probe T-048 (Run 103br) showed that this costs ~4.5 ms of bridge GPU (45.65 → 41.15 ms, p50 50 → 34 ms). The sign modes come from the fetch constants and are fixed for a whole draw. This card makes the pipeline pick a pixel-shader variant compiled for the draw's actual sign modes, so the shader does exactly the needed decoding in straight-line code, with one sample.

## Evidence
| Fact | Source |
|---|---|
| Removing sign handling (probe): −4.5 ms GPU; top PS 2,864 → 1,574 instructions, flow control 105 → 5 | Run 103br |
| Bridge main-RT textures: unsigned + gamma components only; **0 signed, 0 biased** | Run 103bs |
| 62 PS ↔ 62 (PS, signs) combinations: each PS sees one combination; 2 / 16 / 45 cover 50 / 90 / 99 % of draws | Run 103bs |
| `DontFlatten` removal (option C): no change in the driver's code | Run 103bs |

- **Hypothesis H-TS1:** fixed sign modes give most of the probe's gain while staying correct. **Expected (hypothesis):** −2.5 to −4 ms bridge GPU; the gamma decode stays (straight-line `PWLGammaToLinear` per gamma component). Visual output identical: each variant runs the same decode the general shader would choose for that draw.

## Design
**Key.** The pixel-shader `Modification` is a 64-bit union; its declared fields end at bit 48 (`interpolator_mask` 16 + `interpolators_centroid` 16 + 17 bits in word 1). Bits 50–63 (14 bits) are unused.
- Per texture fetch constant used by the shader (its unique fetch constants from `Shader::texture_bindings()`, sorted ascending, first 7), a 2-bit **sign class**:
  - 0: general (today's runtime code, always correct),
  - 1, 2, 3: one of three fixed swizzled-sign bytes, chosen from step 0's data (expected: all unsigned `0x00`, the dominant gamma-RGB + unsigned-alpha byte, and the next most common).
- Any texture whose byte isn't one of the three, or an 8th+ fetch constant, stays class 0. So any combination renders correctly, and the variant count is bounded (at most 4⁷ per shader; in practice ~1 per PS on the bridge).
- No persistence problem: the classes are a fixed table in the code, so a stored pipeline from an earlier launch decodes to the same signs.

**Storage of the 14 bits: re-evaluated 2026-11-28 after the user allowed a narrow header exception** (relayed from a side session; to be confirmed by the user in this session before implementation):
- **(b) named bitfield in the header (now recommended):** `include/rex/graphics/pipeline/shader/spirv_translator.h`, `Modification::PixelShaderModification`, word 1: add `uint32_t texture_sign_classes : 14;` after `depth_stencil_mode : 3` (bits 49–62 of the union; bit 63 unused). Exception conditions:
  1. **Nothing in the game build includes the header (checked 2026-11-28):** 0 hits for `spirv_translator` in `port/generated/default/` and `port/src/`; `toohuman_pch.h` includes no `rex/graphics` header; Ninja's recorded dependencies of the Android (241 objects) and Mac (242) game builds never name `spirv_translator.h`. Caveat: deps are recorded only for objects built so far. If a later check finds an include, fall back to (a).
  2. Only unused bits; the union stays 8 bytes (`static_assert_size(*this, sizeof(value))` must still pass); no existing field moves (add a `static_assert` / startup check that `depth_stencil_mode` keeps its bit position).
  3. **`Modification::kVersion`: proposed NOT to bump.** The header comment asks for a bump only for changes "not compatible with the previous layout". This one is compatible: stored values have the new field = 0 = class 0 = today's general code, so every stored pipeline stays correct. A bump would discard the pipeline storage (the list of ~1,860 pipelines precreated at startup), so the next launch would compile pipelines on first use during gameplay (hitches) until the list is rebuilt. **User decision:** keep the version (recommended) or bump it anyway.
  4. Record the exception in this card, in RUN_LOG, and as a line in `.clinerules/00-project-core.md` (naming this header, the field and why). Editing the rules file waits for the user's confirmation in this session.
- (a) raw shifts on `Modification::value` from `.cpp` files, no header change: still possible, and the fallback if condition 1 or 2 fails. It needs a self-check that the declared fields never reach bit 50.

**Where.**
1. `src/graphics/vulkan/command_processor.cpp`, right after `GetCurrentPixelShaderModification` (around line 5448), when the cvar is on:
   - for each of the PS's unique fetch constants, get the swizzled signs with the static `TextureCache::BindingInfoFromFetchConstant(regs.GetTextureFetch(fc), key, &signs)`;
   - map each to its class and set `pixel_shader_modification.pixel.texture_sign_classes` (design (b); raw bits 50–63 of `value` with design (a)).
   This must come before `GetOrCreateTranslation`, so the variant is part of the translation and the pipeline key.
2. `src/graphics/pipeline/shader/spirv_translator_fetch.cpp`, `ProcessTextureFetchInstruction` (pixel shaders only, only with `features_.image_view_format_swizzle`):
   - Look up this fetch's class from `texture_sign_classes` (rank of its fetch constant among the shader's sorted unique fetch constants).
   - If class ≠ 0: the signs are compile-time constants. Sample the unsigned view only (no `if`, no signed sample; only valid when the byte has no signed component). Per result component, unsigned → as sampled, gamma → `PWLGammaToLinear` inline. No `OpSwitch`, no phi. `is_all_signed` / `is_any_signed` become constant false, so `QueryTextureLod` uses the unsigned view.
   - Class 0: unchanged code.
3. Vertex shaders: unchanged (they also fetch textures; separate card if it matters).
4. Startup cvar `vulkan_spirv_tfetch_specialize` (bool, default false, `kInitOnly`). `[port-tfetch-spec] enabled=… table=…` logged once. Counters: variants created, and draws per frame with class ≠ 0 textures (added to `[port-tex-signs]`).

## Runs
0. **Step 0, instrumentation (no OK needed):** extend `[port-tex-signs]` with a histogram of per-texture swizzled-sign bytes on main-RT draws (top 8). This fixes classes 1–3. One launch.
1. Build with the cvar; `dump_shaders` + `spirv-val` (must be 0 failures); driver stats for the top PS (expected near the probe's 1,574 instructions for `CCE0`, plus the gamma math).
2. Warm-up launch with the cvar on, then 4 warm launches A B A B (`--attract 10`, cache on, core check on). Rule: B ≤ A − 1.5 ms in both pairs, with correct screenshots. Report pipelines created at startup and new pipelines per scene (variant cost).
3. If supported: user playtest (bridge, combat, boss; watch for wrong colors / brightness, and compile hitches when entering new areas), then default on.

## Risks
- **Wrong class mapping** → wrong brightness or colors. Mitigation: one shared table and sign-byte decode, used by both sides; spirv-val; screenshots; playtest.
- **Variant growth** in other scenes → first-visit compile hitches (each new variant compiles once, then is cached). Measured in the playtest.
- **The 2-bit table may not fit other scenes' patterns** → those textures use class 0 (correct, just not faster).

## Do not touch
- `port/generated/**`, `include/rex/**` except the one bitfield of design (b), vertex fetch, the multiply emulation, `VulkanSharedMemory`, texture-cache binding logic.

## Build / verify
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
Success = no `error:` lines; then `.clinerules/20-build-deploy.md`.

## Review (Claude Code, 2026-11-28)
- Implemented with design (b): header field `texture_sign_classes : 14` (bits 49–62; startup check `layout_ok=1 field_ok=1`), kVersion kept; classes computed in `IssueDraw` from `texture_util::SwizzleSigns`; translator: thread_local `t_tfetch_spec` per fetch; cross-check `[port-tfetch-spec] … sign_mismatches` (0 in every launch). Table from step 0: 00 / 3F / FF.
- spirv-val 1,564 / 1,564; screenshots identical in look; 0 pipeline failures.
- Run 103bt: −3.1 ms (FAST pair) and −3.0 ms (SLOW pair). Default stays off until the user playtest.
