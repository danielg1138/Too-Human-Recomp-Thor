# Too Human Recomp — Core Rules (always loaded)

Static recompilation of Xbox 360 *Too Human* (PowerPC → C++) running on the ReXGlue SDK runtime.
Target device: **Ayn Thor Max** (Android, Snapdragon 8 Gen 2 / Adreno 740). Mac (M3) is the secondary bring-up host.
Goal right now: stable 30 FPS on the Thor (see `memory-bank/activeContext.md`).

## Where code lives
| Path | What | Edit? |
|---|---|---|
| `sdk/rexglue-sdk/` | ReXGlue SDK (own git repo, branch `too-human`). **Almost all work happens here.** | Yes |
| `port/src/hooks.cpp` | Game-specific function overrides (Lua/longjmp/exit) | Yes, carefully |
| `port/generated/default/*.cpp`, `toohuman_pch.h` | 479 generated translation units | **NEVER** |
| `port/toohuman_manifest.toml` | Codegen input. Changing it forces a ~15 min full rebuild | Only with user approval |
| `extracted/`, `*.iso` | Game data | **NEVER** |
| `RUN_LOG.md` | Canonical experiment log | Append after every run |

## Hard constraints (breaking these corrupts the build or the ABI)
1. Never edit generated code. Never re-run `rexglue codegen` without explicit user approval.
2. Never add/remove member variables or virtual functions in SDK headers under `sdk/rexglue-sdk/include/`. Put new state in `static` or `thread_local` variables inside `.cpp` files.
   - **Exception (user-approved 2026-11-28, T-050):** `include/rex/graphics/pipeline/shader/spirv_translator.h`, `SpirvShaderTranslator::Modification::PixelShaderModification`, may gain the bitfield `texture_sign_classes : 14` in previously unused bits of the 64-bit union (size unchanged, no field moved, `kVersion` kept because old stored keys read as 0 = general code). Allowed because nothing in the game build includes this header (grep + Ninja deps, 2026-11-28). No other header change is covered.
3. Never run plain `ninja` / `cmake --build` in `port/out/build/*`. It may re-run codegen and rebuild all 479 files. Use the commands in `20-build-deploy.md`.
4. Never delete or "fix" the symlink at `~/.gemini/antigravity/brain/0f3ee659-…/scratch/rexglue-sdk`. Existing build trees use that absolute path.
5. One **behavior** change per run (or per in-launch A/B arm). Instrumentation that doesn't change behavior can be batched. Performance changes (visually identical output) and visual/shader changes are never in the same run. Labeled `probe` builds (speed-of-light tests, allowed to look wrong, never shipped) are the one exception; see `docs/PROCESS_V3.md`.

## Evidence rules
- Code reading gives a **Hypothesis**, never a "root cause". Write: *"Hypothesis: X. Measurement: Y."*
- Only call something "Confirmed" when a log line, counter, or A/B test proves it, and quote that line.
- Compare frame times only on **matching scenes** (same benchmark segment, similar `draws/f`).
- Trust the user's eyes over theory. If they still see the bug, the fix or the deploy is wrong.
- Don't optimize a code path until telemetry shows it costs meaningful frame time.

Full rule text: `AGENTS.md`. Background: `memory-bank/`. History (large, read only when needed): `RUN_LOG.md`, `DEVLOG.md`, `docs/`.
