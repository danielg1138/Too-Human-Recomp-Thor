# System Patterns

## Architecture
```
default.xex ──rexglue codegen──▶ port/generated/default/*.cpp (479 TUs, DO NOT EDIT)
                                        │ linked with port/src/{main,hooks}.cpp
                                        ▼
                     toohuman (Mac exe) / libmain.so (Android)
                                        │ loads
              ┌─────────────────────────┴─────────────────────────┐
     librexruntime (kernel HLE, threads,           librexgpu-xenos (PM4 command processor,
     memory, audio, XAM, function dispatch)        Xenos→SPIR-V, Vulkan renderer, EDRAM emulation)
```
- **Fast loop:** almost every fix goes in the two SDK libraries. They rebuild in seconds. The game code is rebuilt only when codegen inputs change.
- **Overriding game functions:** strong symbol overrides of `sub_XXXXXXXX` in `port/src/hooks.cpp`, or runtime hooks registered in `sdk/rexglue-sdk/src/system/runtime.cpp`. Neither touches generated code.
- **Interpreter fallback:** functions codegen missed are run by the trap in `src/system/function_dispatcher.cpp` and reported as `[port-discovery]`. The permanent fix is adding them to `port/toohuman_manifest.toml` and regenerating (needs user approval).

## Files carrying most of our SDK changes (by diff size)
| File | Area |
|---|---|
| `src/graphics/vulkan/command_processor.cpp` | Vulkan submission, render-pass coalescing, per-pass timestamps, perf telemetry |
| `src/graphics/command_processor.cpp` | PM4 parsing, packet timing, ring-buffer/interrupt handling |
| `src/system/function_dispatcher.cpp` | Interpreter fallback for unregistered functions |
| `src/graphics/vulkan/render_target_cache.cpp` | EDRAM / render targets, resolves, `xfer` ownership transfers |
| `src/system/runtime.cpp` | Game-function hooks (XAudio, ring-buffer cooperative sleep, legacy Lua) |
| `src/system/xmemory.cpp` | 16 KB host page vs 4 KB guest page write-watch fix |
| `src/kernel/xboxkrnl/*` | Threading waits (WaitMultiple spin fix), RTL, debug |
| `include/rex/ui/surface_android.h`, `src/ui/windowed_app_main_sdl.cpp`, `thirdparty/sdl3` | Android bring-up |

## Recurring lessons (from RUN_LOG audits)
- Several "big wins" were later withdrawn because they compared **different scenes** (e.g. a 2,200-draw cutscene against 15,000-draw gameplay). Always check that the `draws/f` fingerprints match.
- On tile-based GPUs (Apple, Adreno), render-pass and dispatch counts didn't track frame time as strongly as expected. Measure GPU time per pass before chasing counts.
- Raw image-copy shortcuts for EDRAM resolves corrupted visuals (Run 092). Resolves must keep aliasing and exp-bias semantics.
- `--native_2x_msaa=false` makes things **slower**: 2x guest RTs become 4x host RTs.
- Frame times quantize to vblank multiples (16.7 / 33 / 50 / 67 ms). Use the histogram, not just p50.
