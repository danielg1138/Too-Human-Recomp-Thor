# T-004: Stop recreating the swapchain paint pipeline every paint (H-PR1a fix)

**Run:** Run 103p (paint-wait fix, its own run)   **Type:** performance (visually invariant) + 2 counters
**Written by:** Claude Code, 2026-11-22

## Goal
Run 103a-3 measured that each 3D paint spends ~88–119 ms of ~96–126 ms waiting for GPU completion in `imgwait`, once per paint, so the screen gets half the guest frames.
- **Hypothesis H-PR1a:** the wait is the swapchain-pipeline branch in `PaintAndPresentImpl` (~1959). `GuestOutputPaintPipeline::swapchain_format` (`include/rex/ui/vulkan/presenter.h:310`) is read there but never written anywhere in the SDK (upstream `main` too). So `swapchain_format (UNDEFINED) != swapchain_render_pass_format` is always true. Every paint waits for the previous paint's submission, destroys the final-effect pipeline and recreates it.
- **Fix:** after a successful `CreateGuestOutputPaintPipeline`, store the render pass format in `swapchain_format`, which is what the header comment says the field is for. Behind a cvar (default on) so the old behavior can be A/B tested from `toohuman.toml` without a rebuild.
- **Measurement:** two counters split the evidence. `pipe_wait#` counts waits in the pipeline branch only (so `imgwait# - pipe_wait#` is the intermediate-image branch), and `pipe_new#` counts pipeline creations in the paint path.

Rule 3 check: this does not touch Xenos shader translation or guest draw pipeline state. It is the presenter's own final blit pipeline, which today is rebuilt identically every paint. Keeping it is visually invariant.

## Files to read (only these ranges)
- `sdk/rexglue-sdk/src/ui/vulkan/vulkan_presenter.cpp`: 49-62, 72-125 (T-003 block), 1955-1980, 2238-2260 (T-003 log line)
- `sdk/rexglue-sdk/include/rex/ui/vulkan/presenter.h`: 302-311 (read only)
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: 419

Edit `vulkan_presenter.cpp` **from the bottom up** (F4 first, F1 last).

## Exact change: `src/ui/vulkan/vulkan_presenter.cpp`
F4. In `PortPaintScope::~PortPaintScope()` (T-003 block, ~72-125):
- Directly after `    uint64_t imgwait_n = g_port_paint_imgwait_n.exchange(0);` insert:
```cpp
    uint64_t pipewait_n = g_port_paint_pipewait_n.exchange(0);
    uint64_t pipenew_n = g_port_paint_pipenew_n.exchange(0);
```
- In the `REXLOG_INFO` call, change the last format string piece
  `"imgwait={:.1f}#{}) upd={:.1f} ui={:.1f} tail={:.1f} unacct={:.1f}",`
  to
  `"imgwait={:.1f}#{}) upd={:.1f} ui={:.1f} tail={:.1f} unacct={:.1f} | pipe_wait#{} pipe_new#{}",`
  and change the last argument line `        total_ms - main_sum_ms);` to
  `        total_ms - main_sum_ms, pipewait_n, pipenew_n);`
  (19 `{}` placeholders, 19 arguments.)

F3. Pipeline branch (~1959-1979). Make this block read exactly (two counter lines and one `else if` added; everything else unchanged):
```cpp
          if (swapchain_effect_pipeline.swapchain_pipeline != VK_NULL_HANDLE &&
              swapchain_effect_pipeline.swapchain_format !=
                  paint_context_.swapchain_render_pass_format) {
            g_port_paint_pipewait_n.fetch_add(1, std::memory_order_relaxed);
            {
              uint64_t port_w = PortPresNowNs();
              paint_context_.submission_tracker.AwaitSubmissionCompletion(
                  paint_context_.guest_output_image_paint_last_submission);
              PortPaintNested(kPortSegImgWait, port_w, g_port_paint_imgwait_n);
            }
            util::DestroyAndNullHandle(dfn.vkDestroyPipeline, device,
                                       swapchain_effect_pipeline.swapchain_pipeline);
          }
          if (swapchain_effect_pipeline.swapchain_pipeline == VK_NULL_HANDLE) {
            assert_true(CanGuestOutputPaintEffectBeFinal(swapchain_effect));
            assert_true(guest_output_paint_fs_[size_t(swapchain_effect)] != VK_NULL_HANDLE);
            g_port_paint_pipenew_n.fetch_add(1, std::memory_order_relaxed);
            swapchain_effect_pipeline.swapchain_pipeline = CreateGuestOutputPaintPipeline(
                swapchain_effect, paint_context_.swapchain_render_pass);
            if (swapchain_effect_pipeline.swapchain_pipeline == VK_NULL_HANDLE) {
              guest_output_flow.effect_count = 0;
            } else if (REXCVAR_GET(vulkan_present_keep_swapchain_pipeline)) {
              // T-004: remember the render pass format this pipeline was made
              // for, so it is only recreated when the format really changes.
              swapchain_effect_pipeline.swapchain_format =
                  paint_context_.swapchain_render_pass_format;
            }
          }
```

F2. T-003 block (~90): directly after `static std::atomic<uint64_t> g_port_paint_imgwait_n{0};` insert:
```cpp
static std::atomic<uint64_t> g_port_paint_pipewait_n{0};  // T-004: pipeline-branch waits only
static std::atomic<uint64_t> g_port_paint_pipenew_n{0};   // T-004: swapchain pipeline creations
```

F1. Directly after the `vulkan_allow_present_mode_fifo_relaxed` cvar (~60-61), insert:
```cpp

REXCVAR_DEFINE_BOOL(vulkan_present_keep_swapchain_pipeline, true, "UI/Vulkan",
                    "Keep the guest output swapchain pipeline between paints (T-004); "
                    "false recreates it every paint after a GPU wait (old behavior)");
```

## Exact change: `src/graphics/command_processor.cpp`
G1. Line 419: `build_tag=R103-paint` → `build_tag=R103p-paintfix`. Nothing else.

## Do not touch
- `include/rex/**` (the field already exists; no layout change), `port/generated/**`, `port/toohuman_manifest.toml`
- `src/ui/presenter.cpp`, the intermediate-image branch (~1863), any other `AwaitSubmissionCompletion`
- No other edits, no reformatting.

## Build / verify (from the project root; stop if a step fails twice)
1. `cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8 2>&1 | grep -E 'error:|Linking' | tail -n 5`
2. `grep -ac 'pipe_new#' sdk/rexglue-sdk/out/linux-arm64/librexruntime.so`
3. `grep -ac vulkan_present_keep_swapchain_pipeline sdk/rexglue-sdk/out/linux-arm64/librexruntime.so`
4. `grep -ac R103p-paintfix sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so`
5. `git -C sdk/rexglue-sdk diff --stat`

Success = no `error:` lines; steps 2-4 print ≥ 1; step 5 lists only `src/ui/vulkan/vulkan_presenter.cpp` and `src/graphics/command_processor.cpp`.

## Thor run (after review and commit)
- Deploy per `.clinerules/20-build-deploy.md`; smoke check `thor_log.py pull --expect-tag R103p-paintfix`. In menus expect `pipe_new#` 1 once and then 0, `pipe_wait#0`, `guest` CPU well under 1 ms (was 5.1–5.8).
- Same benchmark save and segments: 0.1a cutscene, 0.1b bridge idle, 0.1c bridge combat. Compare against Run 103a-3 on matched `draws/f`.
- User visual check: does on-screen smoothness change in idle and combat? (Expected if the hypothesis holds: steadier, closer to the guest's ~20 FPS in idle, with no visual difference in the image.)
- Optional A/B in the same build: set `vulkan_present_keep_swapchain_pipeline = false` in `/sdcard/toohuman/user/toohuman.toml`, relaunch, idle on the bridge for ~30 s, then set it back to true.

## Decision rules (written before the run)
| Result | Reading |
|---|---|
| Before/with cvar off: `pipe_wait#` = `imgwait#` = n | H-PR1a branch confirmed as the wait site |
| With fix: `imgwait#0`, `pipe_new#0` in steady 3D, paint `total` ≤ ~33 ms, `[port-perf-present]` `paint_ui` count ≈ `refresh` count | **H-PR1a confirmed**; H-PR1 fixed. Next: back to Run 103 (b)–(d) |
| With fix: `pipe_wait#0` but `imgwait#` still = n | The intermediate-image branch is also taken every paint; new card for that branch |
| With fix: waits gone but paints still ~2 guest frames | Another blocking point; check `acq_blk`/`tail` (FIFO/present backpressure) |
| GPU span or frame p50 worse by > 1 ms on matched scenes | More paints cost GPU time; record it and weigh against the on-screen gain |

## Act report (2026-11-22, Claude Code)
- Files changed: `src/ui/vulkan/vulkan_presenter.cpp` (+16/-2), `src/graphics/command_processor.cpp` (build tag only).
- Build: both libs linked, no `error:` lines. `pipe_new#` in librexruntime.so: 1; cvar name: 4; `R103p-paintfix` in librexgpu-xenos.so: 1. `diff --stat` lists only the two files.
- Anything unexpected: none.

## Review (2026-11-22, Claude Code)
- F1-F4 and G1 applied as written; 19 placeholders / 19 arguments (counted).
- The format is stored only after a successful create, and only with the cvar on. With the cvar off the code path is the same as before (field stays UNDEFINED).
- A real swapchain format change rebuilds the render pass with the new format (`vulkan_presenter.cpp` ~1007-1080), so the branch still fires and rebuilds the pipeline. A rebuilt render pass with the same format stays compatible with the old pipeline (Vulkan render pass compatibility depends on attachment formats/samples, not loadOp).
- Hard constraints: no `include/` change (the field already exists), file-static counters, cvar defined in the `.cpp`, no generated code.
- SDK commit `7190b4a`. Not deployed yet.
