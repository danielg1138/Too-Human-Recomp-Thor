# T-055: Separate Per-Draw Timer Switch (`gpu_per_draw_timers`)

**Run:** Run 103ce (Plan v5 Phase 1.3)   **Type:** instrumentation
**Written by:** Antigravity, 2026-12-26

## Goal
Add a hot-reload cvar `gpu_per_draw_timers` (default `true`) that disables the 10 per-draw `CoarsePerfTimer` scopes inside `VulkanCommandProcessor::IssueDraw` while keeping `gpu_coarse_timers` enabled for frame-level `pm4`, `busy`, `waits`, `def_exec`, and `pres`. This directly measures the **Hypothesis** that per-draw timer overhead accounts for a meaningful share of the ~7.2 ms unaccounted gap inside boss `issue` (`27.2 − 20.0 ms` in Run 103cd).

## Files to read
- `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp` (`CoarsePerfTimer` L1367, `IssueDraw` L5362–5977)
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp` (`build_tag` L832)

## Exact change
1. In `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp`:
   - Define `REXCVAR_DEFINE_BOOL(gpu_per_draw_timers, true, "GPU", ...)` with `.lifecycle(rex::cvar::Lifecycle::kHotReload)`.
   - Add `struct PerDrawPerfTimer` right after `CoarsePerfTimer` taking `(std::atomic<uint64_t>& acc, bool enabled)`.
   - In `IssueDraw`, compute `const bool per_draw_timers = REXCVAR_GET(gpu_coarse_timers) && REXCVAR_GET(gpu_per_draw_timers);` once at entry, and switch the 10 per-draw `CoarsePerfTimer` scopes (`timer_total`, `timer_pre`, `t(pre_sub)`, `timer_prim`, both `timer_tex`, `timer_rt`, `timer_pipe`, `timer_bind`, `timer_draw`) to `PerDrawPerfTimer(..., per_draw_timers)`.
2. In `sdk/rexglue-sdk/src/graphics/command_processor.cpp`:
   - Bump `build_tag` to `R103ce-drawtimers`.

Constraints:
- No changes to `include/` headers or `port/generated/**`.
- Sanity expectation: with `gpu_per_draw_timers = true` (default), `issue` and sub-timers match Run 103cd; with `gpu_per_draw_timers = false`, `issue=0.0` (and sub-timers `0.0`) while `pm4`, `busy`, `waits`, `def_exec`, and `pres` continue reporting normally.

## Build / verify
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
Success = clean build, `.so` copied & `cmp` verified, APK built & installed, in-launch A/B `gpu_per_draw_timers=true,false` on bridge (+ heavy route).
