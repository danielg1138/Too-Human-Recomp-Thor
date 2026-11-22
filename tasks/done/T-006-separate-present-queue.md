# T-006: Present from a second graphics-family queue (H-PR2 fix)

**Run:** Run 103r (present-queue fix, its own run)   **Type:** performance (visually invariant), behind a cvar
**Written by:** Claude Code, 2026-11-22

## Goal
Run 103q confirmed H-PR2 (`toohuman_019.log`). Present and graphics share family 0 queue 0, which is one `Queue` with one mutex (`shared_queue=1`). The CP thread's per-frame vkQueueSubmit spends almost all its time waiting for that mutex while the UI thread holds it through a vkQueuePresentKHR that blocks on vsync: `sub_wait` 12.5 of `submit` 12.6 ms (idle), 15.1 of 15.3 (combat), 33.1 of 33.2 (cutscene). Single waits reach 69–82 ms, and 83% of idle frames wait more than 1 ms. Family 0 has `avail=3 enabled=1`.
- **Fix:** enable a second queue in the graphics family and present on it (queue index 1). The present then holds only queue 1's mutex, so the CP's submits on queue 0 no longer wait behind it. It's behind a cvar (default on, read at device creation) so the old setup can be A/B tested from `toohuman.toml` with a relaunch.
- **Hypothesis to test:** removing the wait brings CP `pres` back to ~6–7 ms and removes the hitching. The 67 ms and >100 ms idle frames should drop. GPU-bound p50 (~50 ms idle) is expected to stay the same.
- **Hypothesis H-PR2c (risk):** the Adreno driver may serialize queues of one family internally. Then `sub_wait` drops but `sub_call` (or `ui_pres call`) grows by the same amount, or GPU span grows from context switching.

Rule 3 check: this doesn't touch shader translation or draw state. The same command buffers and semaphores go through the same family, and only the VkQueue used for present changes. The image is identical. The swapchain stays `VK_SHARING_MODE_EXCLUSIVE` (same family, no ownership transfer, `vulkan_presenter.cpp` ~1477).

Vulkan validity: semaphores work across queues of one device. The paint submit on queue 0 signals `present_semaphore`, and the present on queue 1 waits on it. Each VkQueue is externally synchronized by its own `Queue::mutex`. Swapchain calls (acquire, present) stay on the UI thread. The present-semaphore reuse rule (reuse after the paint submission's fence) is the same as today; see Risks.

## Files to read (only these ranges)
- `sdk/rexglue-sdk/src/ui/vulkan/vulkan_device.cpp`: 25-45 (cvars), 383-387, 418-430, 476-486 (queue counts), 818-832 (vkGetDeviceQueue loop)
- `sdk/rexglue-sdk/src/ui/vulkan/vulkan_presenter.cpp`: 72-92 (T-005 helpers), 1560-1564 (T-005 qinfo log), 2418-2432 (present)
- `sdk/rexglue-sdk/include/rex/ui/vulkan/device.h`: 244-280 (read only)
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: 422 (build tag)

## Exact change: `src/ui/vulkan/vulkan_device.cpp`
D2. Directly after the closing `}` of the sparse-binding `if` that follows the graphics-family `queues.resize(...)` (~483-486), insert:
```cpp
  // T-006: a second graphics-family queue for vkQueuePresentKHR, so a present
  // blocked on vsync doesn't hold the mutex the GPU command processor submits
  // through. Only when the family can present and exposes >= 2 queues.
  {
    QueueFamily& port_gfx = device->queue_families_[device->queue_family_graphics_compute_];
    if (REXCVAR_GET(vulkan_separate_present_queue) && port_gfx.may_support_presentation &&
        queue_families[device->queue_family_graphics_compute_].queueCount >= 2) {
      port_gfx.queues.resize(std::max(size_t(2), port_gfx.queues.size()));
    }
  }
```
(`queue_families` is the local `std::vector<VkQueueFamilyProperties>` from ~385. The existing loop at ~818 already calls vkGetDeviceQueue for every entry, and `max_enabled_queues_per_family` sizes the priority array, so nothing else is needed.)

D1. Directly after the `vulkan_require_geometry_shader` cvar definition (ends with `.lifecycle(rex::cvar::Lifecycle::kInitOnly);`, ~38), insert:
```cpp
REXCVAR_DEFINE_BOOL(vulkan_separate_present_queue, true, "UI/Vulkan",
                    "Present on a second graphics-family queue when the device has one (T-006), "
                    "so vsync-blocked presents don't stall GPU emulation submits; false = one "
                    "shared queue (old behavior)")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);
```

## Exact change: `src/ui/vulkan/vulkan_presenter.cpp` (bottom up)
P3. Present (~2420-2430). Change only the `AcquireQueue` call:
```cpp
    const VulkanDevice::Queue::Acquisition queue_acquisition = vulkan_device_->AcquireQueue(
        paint_context_.present_queue_family,
        PortPresentQueueIndex(vulkan_device_, paint_context_.present_queue_family));
```
Keep the T-005 timers (`port_q1`, `port_q2`, `PortQlockRecord`, `qpres`) as they are.

P2. T-005 qinfo log in `CreateSwapchainForVulkanSurface` (~1560-1562) becomes:
```cpp
  REXLOG_INFO(
      "[port-perf-qinfo] present_family={} graphics_family={} present_queue={} shared_queue={}",
      queue_family_index_present, queue_family_index_graphics_compute,
      PortPresentQueueIndex(vulkan_device, queue_family_index_present),
      (queue_family_index_present == queue_family_index_graphics_compute &&
       PortPresentQueueIndex(vulkan_device, queue_family_index_present) == 0)
          ? 1
          : 0);
```

P1. Directly after the `PortQlockRecord` function (T-005 block, ~90), insert:
```cpp
// T-006: queue index used for vkQueuePresentKHR. The device enables a second
// queue in the graphics family only with vulkan_separate_present_queue on.
static uint32_t PortPresentQueueIndex(const VulkanDevice* device, uint32_t family) {
  return device->queue_families()[family].queues.size() >= 2 ? 1 : 0;
}
```

## Exact change: `src/graphics/command_processor.cpp`
G1. `build_tag=R103q-qlock` → `build_tag=R103r-presentq`. Nothing else.

Constraints for this card:
- No `include/` change. `QueueFamily::queues` is a `std::vector`; adding an element changes no class layout.
- No new state. The queue index is derived from the device each call.

## Do not touch
- `include/rex/**`, `port/generated/**`, `port/toohuman_manifest.toml`
- Every other `AcquireQueue(..., 0)` (CP submit, refresher, paint submit, capture, sparse binding): they stay on queue 0.
- The T-005 timers, the swapchain sharing-mode code, the present mode.

## Build / verify (from the project root; stop if a step fails twice)
1. `cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8 2>&1 | grep -E 'error:|Linking' | tail -n 5`
2. `grep -ac vulkan_separate_present_queue sdk/rexglue-sdk/out/linux-arm64/librexruntime.so`
3. `grep -ac 'present_queue=' sdk/rexglue-sdk/out/linux-arm64/librexruntime.so`
4. `grep -ac R103r-presentq sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so`
5. `git -C sdk/rexglue-sdk diff --stat`

Success = no `error:` lines; steps 2-4 print ≥ 1; step 5 lists only `src/ui/vulkan/vulkan_device.cpp`, `src/ui/vulkan/vulkan_presenter.cpp`, `src/graphics/command_processor.cpp`.

## Thor run (after review and commit)
- Deploy per `.clinerules/20-build-deploy.md`; smoke check `thor_log.py pull --expect-tag R103r-presentq`. Expect `[port-perf-qinfo] family=0 ... avail=3 enabled=2` and `present_queue=1 shared_queue=0`. In menus the image must show, with no Vulkan errors (`Failed to present`, `device has been lost`, `VK_ERROR`).
- Same benchmark save and segments: 0.1a cutscene, 0.1b bridge idle, 0.1c bridge combat. Compare against Run 103q on matched `draws/f`.
- User visual check: is the hitching every few seconds gone or reduced? Any visual difference, tearing or flicker? (Expected: none.)
- Optional A/B in the same build: set `vulkan_separate_present_queue = false` in `/sdcard/toohuman/user/toohuman.toml`, relaunch, idle on the bridge ~30 s (`qinfo` should show `enabled=1 present_queue=0 shared_queue=1`), then remove the line.
- Keep the Thor's lid fully open (Run 103q slept on `lid_switch`).

## Decision rules (written before the run)
| Result (idle 0.1b unless noted) | Reading |
|---|---|
| `present_queue=1`, CP `sub_wait` ≈ 0, `pres` ≈ 6–7 ms, `sub_call` and `ui_pres call` unchanged, idle 67 ms frames < 12% and >100 ms ≈ 0 | **Fix works**; H-PR2 removed. If the user also sees less hitching, the hitching hypothesis is confirmed. Next: back to Run 103 (b)–(d) and the GPU-side work |
| `sub_wait` ≈ 0 but `sub_call` grows by ~the old wait | **H-PR2c**: the driver serializes the two queues. Revert to the cvar off; next try fewer presents (skip repaints with no new guest frame) |
| `sub_wait` ≈ 0, `pres` down, but the histogram and the user's hitching are unchanged | The lock wait wasn't the hitching cause; keep the fix if it's neutral and look at `[port-spike]` timestamps for the hitch source |
| GPU span or p50 worse by > 1 ms on matched scenes | A second queue costs GPU time (context switching); record it and weigh it against the pacing gain |
| Vulkan errors, black screen, or a crash at present | Revert with the cvar off and report; don't debug in the same run |

## Risks
- The present-semaphore reuse was already only "after the paint fence" (`vulkan_presenter.cpp` destructor comment ~329-337). With present on another queue, the fence of a later queue-0 submit no longer orders the present's semaphore wait. Hypothesis: harmless in practice, because the paint-submission ring is deeper than the swapchain image count and acquire throttles first. Watch for validation-style errors or flicker; the cvar is the fallback.

## Act report (2026-11-22, Claude Code)
- Files changed: `src/ui/vulkan/vulkan_device.cpp` (+15), `src/ui/vulkan/vulkan_presenter.cpp` (+17/-5), `src/graphics/command_processor.cpp` (build tag only).
- Build: both libs linked, no `error:` lines. `vulkan_separate_present_queue` in librexruntime.so: 4; `present_queue=`: 1; `R103r-presentq` in librexgpu-xenos.so: 1. `diff --stat` lists only the three card files.
- Anything unexpected: the first build failed at P1 (`unknown type name 'VulkanDevice'`). The T-005 helper block sits outside `namespace rex::ui::vulkan`. Fixed by writing the parameter type as `const rex::ui::vulkan::VulkanDevice*`. No other deviation.

## Review (2026-11-22, Claude Code)
- D1, D2, P1-P3, G1 applied as written, plus the namespace qualification above.
- `may_support_presentation` is set in the family loop (~418-430) before D2 runs, and `queue_families` (the `VkQueueFamilyProperties` vector) is in scope. The existing priority array (`max_enabled_queues_per_family`) and the vkGetDeviceQueue loop (~830) cover the second queue without changes.
- Cvar off: `queues.size()` stays 1, `PortPresentQueueIndex` returns 0, and every call is the same as in Run 103q.
- Cvar on: only the graphics family gets a second queue, so `PortPresentQueueIndex` can only return 1 for that family. Every other `AcquireQueue(..., 0)` site is unchanged. The swapchain stays `EXCLUSIVE` (same family).
- Hard constraints: no `include/` change, no new state, no generated code.
- SDK commit `0f8084b`. Not deployed yet (user asked to hold the Thor run).
