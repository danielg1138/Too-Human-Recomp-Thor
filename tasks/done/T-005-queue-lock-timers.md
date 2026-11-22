# T-005: Split queue-lock wait from the Vulkan call (H-PR2)

**Run:** Run 103q (instrumentation only, its own run)   **Type:** instrumentation
**Written by:** Claude Code, 2026-11-22

## Goal
Run 103p fixed H-PR1a, but the CP thread now loses time in two places (idle, `toohuman_018.log` `15:40:44`): `submit=13.4ms` (vkQueueSubmit, was 0.1) and `pres=19.9ms` / `refr_impl=19.6ms` (RefreshGuestOutput, was 6.8). Cutscene: 33.0 / 39.1 ms. Idle 67 ms frames went 3% → 13%; the user sees hitching every few seconds.
- **Hypothesis H-PR2:** queue-lock contention. `VulkanDevice::Queue` has one `std::recursive_mutex` (`include/rex/ui/vulkan/device.h:244-262`), and the device creates only one queue per family (`src/ui/vulkan/vulkan_device.cpp:481-482`). The UI thread holds that lock through vkQueuePresentKHR (`vulkan_presenter.cpp:2398-2403`), which now blocks ~16 ms per paint (FIFO). The CP thread's vkQueueSubmit and the refresher's fence submit wait on the same lock, if present and graphics are the same family (preferred by the code at `vulkan_presenter.cpp:1278-1303`).
- **Alternative H-PR2b:** the lock is free and the Adreno driver itself blocks inside vkQueueSubmit while presentation is backed up.
- **Measurement:** at each queue-lock site, time from before `AcquireQueue` to lock held (`wait`) separately from the Vulkan call (`call`), plus a count of waits > 1 ms and the max wait. Log once which queue families exist and whether present and graphics share a queue.

No behavior change: only clock reads and relaxed atomics around existing code. No cvar.

## Files to read (only these ranges)
- `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp`: 100-110 (externs), 507-522 (`CoarsePerfTimer`), 6191-6198 (CP submit)
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: 120-127 (defs), 419 (build tag), 1584-1592 (`[port-perf-cp]` log)
- `sdk/rexglue-sdk/src/ui/presenter.cpp`: 280-305 (T-002 defs), 690-724 (`[port-perf-present]` log)
- `sdk/rexglue-sdk/src/ui/vulkan/vulkan_presenter.cpp`: 64-76 (externs), 1217-1229 (refresher fence submit), 1521-1527 (swapchain log), 2348-2365 (paint submit), 2396-2403 (present)
- `sdk/rexglue-sdk/src/ui/vulkan/vulkan_device.cpp`: 383-387, 495-511 (queue create infos)

Edit each file **from the bottom up** so line numbers above stay valid.

## Exact change A: CP vkQueueSubmit (`librexgpu-xenos`)
A1. `src/graphics/command_processor.cpp`, directly after `std::atomic<uint64_t> g_port_perf_swap_present_ns{0};` (~126) insert:
```cpp
std::atomic<uint64_t> g_port_perf_vk_submit_qwait_ns{0};      // T-005: queue lock wait
std::atomic<uint64_t> g_port_perf_vk_submit_qwait_max_ns{0};  // T-005: max single wait
std::atomic<uint64_t> g_port_perf_vk_submit_qwait_slow{0};    // T-005: waits > 1 ms
```
A2. Same file, `[port-perf-cp]` log (~1584-1592): directly before `REXGPU_INFO(` insert:
```cpp
        float cp_qwait_ms = (g_port_perf_vk_submit_qwait_ns.exchange(0) / 1000000.0f) / f_count;
        float cp_qwait_max_ms = g_port_perf_vk_submit_qwait_max_ns.exchange(0) / 1000000.0f;
        uint64_t cp_qwait_slow = g_port_perf_vk_submit_qwait_slow.exchange(0);
```
Append to the format string: `" | qlock[sub_wait={:.1f} sub_call={:.1f} slow#{} max={:.1f}]"` and to the arguments: `cp_qwait_ms, submit_ms - cp_qwait_ms, cp_qwait_slow, cp_qwait_max_ms` (`submit_ms` is already in scope, ~1438). `slow#` is a total for the window, not per frame.
A3. Same file, line 419: `build_tag=R103p-paintfix` → `build_tag=R103q-qlock`.
A4. `src/graphics/vulkan/command_processor.cpp`, directly after `extern std::atomic<uint64_t> g_port_perf_swap_present_ns;` (~107) insert the three matching `extern` lines, then this helper directly after the `CoarsePerfTimer` struct (~522):
```cpp
// T-005: add one queue-lock wait to the accumulators.
static inline void PortQlockAdd(uint64_t ns, std::atomic<uint64_t>& acc,
                                std::atomic<uint64_t>& max_acc, std::atomic<uint64_t>& slow) {
  acc.fetch_add(ns, std::memory_order_relaxed);
  if (ns > 1000000ull) slow.fetch_add(1, std::memory_order_relaxed);
  uint64_t prev = max_acc.load(std::memory_order_relaxed);
  while (ns > prev && !max_acc.compare_exchange_weak(prev, ns, std::memory_order_relaxed)) {
  }
}
```
A5. CP submit (~6191-6198) must read exactly (keep the existing timer, which still measures wait + call):
```cpp
    VkResult submit_result;
    {
      CoarsePerfTimer timer_submit(g_port_perf_vk_submit_ns);
      const bool port_qt = REXCVAR_GET(gpu_coarse_timers);
      const auto port_q0 =
          port_qt ? std::chrono::steady_clock::now() : std::chrono::steady_clock::time_point{};
      ui::vulkan::VulkanDevice::Queue::Acquisition queue_acquisition =
          vulkan_device->AcquireQueue(vulkan_device->queue_family_graphics_compute(), 0);
      if (port_qt) {
        PortQlockAdd(uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(
                                  std::chrono::steady_clock::now() - port_q0)
                                  .count()),
                     g_port_perf_vk_submit_qwait_ns, g_port_perf_vk_submit_qwait_max_ns,
                     g_port_perf_vk_submit_qwait_slow);
      }
      submit_result = dfn.vkQueueSubmit(queue_acquisition.queue(), 1, &submit_info, fence);
      ++g_port_perf_submits;
    }
```

## Exact change B: presenter sites (`librexruntime`)
Three sites, each with `wait` (ns), `call` (ns), count, slow count (> 1 ms) and max wait:
| Site | Thread | Name |
|---|---|---|
| Refresher fence-only submit, `RefreshGuestOutputImpl` (~1220) | CP | `refr` |
| Paint vkQueueSubmit(s) (~2353) | UI | `ui_sub` |
| vkQueuePresentKHR (~2399) | UI | `ui_pres` |

B1. `src/ui/presenter.cpp`, directly after `std::atomic<uint64_t> g_port_pres_qpresent_ns{0};` (~283) insert:
```cpp
// T-005: queue-lock wait vs Vulkan call, per site. [site][0=wait 1=call 2=count 3=slow 4=max_wait]
std::atomic<uint64_t> g_port_qlock[3][5] = {};
```
B2. Same file, `[port-perf-present]` block (~690-724): directly after the `REXLOG_INFO(...)` call that prints `[port-perf-present]` (still inside the `if (port_now - ...)` block) insert:
```cpp
      // T-005: [port-perf-qlock], per guest refresh like the line above.
      float qv[3][5];
      for (int s = 0; s < 3; ++s) {
        qv[s][0] = per_frame(g_port_qlock[s][0]);
        qv[s][1] = per_frame(g_port_qlock[s][1]);
        qv[s][2] = float(g_port_qlock[s][2].exchange(0));
        qv[s][3] = float(g_port_qlock[s][3].exchange(0));
        qv[s][4] = float(g_port_qlock[s][4].exchange(0)) / 1000000.0f;
      }
      REXLOG_INFO(
          "[port-perf-qlock] win={:.0f}ms refresh={} | refr#{:.0f} wait={:.1f} call={:.1f} "
          "slow#{:.0f} max={:.1f} | ui_sub#{:.0f} wait={:.1f} call={:.1f} slow#{:.0f} max={:.1f} | "
          "ui_pres#{:.0f} wait={:.1f} call={:.1f} slow#{:.0f} max={:.1f}",
          win_ms, n, qv[0][2], qv[0][0], qv[0][1], qv[0][3], qv[0][4], qv[1][2], qv[1][0],
          qv[1][1], qv[1][3], qv[1][4], qv[2][2], qv[2][0], qv[2][1], qv[2][3], qv[2][4]);
```
(17 placeholders, 17 arguments. `wait`/`call` are ms per guest refresh; `#`, `slow#` are window totals; `max` is the largest single wait in ms.)

B3. `src/ui/vulkan/vulkan_presenter.cpp`, directly after `extern std::atomic<uint64_t> g_port_pres_qpresent_ns;` (~71) insert:
```cpp
extern std::atomic<uint64_t> g_port_qlock[3][5];  // T-005, defined in presenter.cpp
enum PortQlockSite { kPortQlockRefr = 0, kPortQlockUiSub = 1, kPortQlockUiPres = 2 };
```
and directly after the `PortPresNowNs()` function (~76) insert:
```cpp
// T-005: record one lock wait (t0 -> t1) and one call (t1 -> t2) for a site.
static inline void PortQlockRecord(int site, uint64_t t0, uint64_t t1, uint64_t t2) {
  std::atomic<uint64_t>* q = g_port_qlock[site];
  uint64_t w = t1 - t0;
  q[0].fetch_add(w, std::memory_order_relaxed);
  q[1].fetch_add(t2 - t1, std::memory_order_relaxed);
  q[2].fetch_add(1, std::memory_order_relaxed);
  if (w > 1000000ull) q[3].fetch_add(1, std::memory_order_relaxed);
  uint64_t prev = q[4].load(std::memory_order_relaxed);
  while (w > prev && !q[4].compare_exchange_weak(prev, w, std::memory_order_relaxed)) {
  }
}
```
B4. Present (~2396-2403) must read exactly (`qpres` keeps measuring wait + call):
```cpp
  uint64_t port_qpres_start = PortPresNowNs();
  VkResult present_result;
  {
    const VulkanDevice::Queue::Acquisition queue_acquisition =
        vulkan_device_->AcquireQueue(paint_context_.present_queue_family, 0);
    uint64_t port_q1 = PortPresNowNs();
    present_result = dfn.vkQueuePresentKHR(queue_acquisition.queue(), &present_info);
    uint64_t port_q2 = PortPresNowNs();
    PortQlockRecord(kPortQlockUiPres, port_qpres_start, port_q1, port_q2);
    g_port_pres_qpresent_ns.fetch_add(port_q2 - port_qpres_start, std::memory_order_relaxed);
  }
```
B5. Paint submit (~2351-2365): directly after the `AcquireQueue(...)` statement insert `uint64_t port_q1 = PortPresNowNs();`. Directly after the closing `}` of the `if (ui_fence_acquisition.fence() != VK_NULL_HANDLE && ...)` block, still inside the lock scope, insert:
```cpp
      PortQlockRecord(kPortQlockUiSub, port_submit_start, port_q1, PortPresNowNs());
```
Keep the existing `g_port_pres_submit_ns` line as is.
B6. Refresher fence submit (~1217-1229) must read exactly:
```cpp
  {
    VulkanSubmissionTracker::FenceAcquisition fence_acqusition(
        guest_output_image_refresher_submission_tracker_.AcquireFenceToAdvanceSubmission());
    uint64_t port_q0 = PortPresNowNs();
    const VulkanDevice::Queue::Acquisition queue_acquisition =
        vulkan_device_->AcquireQueue(vulkan_device_->queue_family_graphics_compute(), 0);
    uint64_t port_q1 = PortPresNowNs();
    VkResult port_refr_result =
        dfn.vkQueueSubmit(queue_acquisition.queue(), 0, nullptr, fence_acqusition.fence());
    PortQlockRecord(kPortQlockRefr, port_q0, port_q1, PortPresNowNs());
    if (port_refr_result != VK_SUCCESS) {
      fence_acqusition.SubmissionSucceededSignalFailed();
    }
  }
```
B7. Swapchain creation log (~1521-1527): directly after that `REXLOG_INFO(...)` insert:
```cpp
  REXLOG_INFO("[port-perf-qinfo] present_family={} graphics_family={} shared_queue={}",
              queue_family_index_present, queue_family_index_graphics_compute,
              queue_family_index_present == queue_family_index_graphics_compute ? 1 : 0);
```
(Both use queue index 0, so the same family means the same `Queue` and the same mutex.)

## Exact change C: queue family inventory (`librexruntime`)
C1. `src/ui/vulkan/vulkan_device.cpp`, directly after the `for` loop that fills `queue_create_infos` (ends ~509) insert:
```cpp
  // T-005: which queues exist and which we use (a second queue is a possible H-PR2 fix).
  for (uint32_t i = 0; i < queue_family_count; ++i) {
    REXLOG_INFO("[port-perf-qinfo] family={} flags=0x{:X} avail={} enabled={}", i,
                uint32_t(queue_families[i].queueFlags), queue_families[i].queueCount,
                device->queue_families_[i].queues.size());
  }
```
Check first that the local `queue_families` (`std::vector<VkQueueFamilyProperties>`, ~385) and `queue_family_count` are still in scope there; if a later declaration shadows them, stop and report.

Constraints:
- No new members in `include/` headers; all new state is file-scope in `.cpp` files (`g_port_qlock` follows the T-002 `g_port_pres_*` pattern: defined in `presenter.cpp`, `extern` in `vulkan_presenter.cpp`, same library).
- Tag names start with `port-perf` so `thor_log.py` keeps them (`KEEP_RE`).

## Do not touch
- `include/rex/**`, `port/generated/**`, `port/toohuman_manifest.toml`
- The capture submit (`vulkan_presenter.cpp` ~734), the sparse-binding submit (`vulkan/command_processor.cpp` ~6123)
- Existing timers (`submit`, `qpres`, `refr_impl`) keep their meaning; no other edits, no reformatting.

## Build / verify (from the project root; stop if a step fails twice)
1. `cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8 2>&1 | grep -E 'error:|Linking' | tail -n 5`
2. `grep -ac 'port-perf-qlock' sdk/rexglue-sdk/out/linux-arm64/librexruntime.so`
3. `grep -ac 'port-perf-qinfo' sdk/rexglue-sdk/out/linux-arm64/librexruntime.so`
4. `grep -ac 'sub_wait=' sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so`
5. `grep -ac R103q-qlock sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so`
6. `git -C sdk/rexglue-sdk diff --stat`

Success = no `error:` lines; steps 2-5 print ≥ 1; step 6 lists only `src/graphics/command_processor.cpp`, `src/graphics/vulkan/command_processor.cpp`, `src/ui/presenter.cpp`, `src/ui/vulkan/vulkan_presenter.cpp`, `src/ui/vulkan/vulkan_device.cpp`.

## Thor run (after review and commit)
- Deploy per `.clinerules/20-build-deploy.md`; smoke check `thor_log.py pull --expect-tag R103q-qlock`. Expect the `[port-perf-qinfo]` lines once at boot (and again on each swapchain creation), and `[port-perf-qlock]` every ~2 s.
- Menus: `ui_pres` `call` ≈ 16 ms per paint (vsync), CP `sub_wait` small. Note the menu numbers as the baseline.
- Same benchmark save and segments: 0.1a cutscene, 0.1b bridge idle, 0.1c bridge combat. Match against Run 103p on `draws/f`. Frame p50 / GPU span should be unchanged (instrumentation only; > 1 ms change on matched scenes = the timers cost something, record it).
- User visual check: same hitching as Run 103p? (Expected: no change.)

## Decision rules (written before the run)
| Result (idle 0.1b, per guest frame) | Reading |
|---|---|
| `shared_queue=1`, CP `sub_wait` ≈ `submit` (~13 ms) and/or `refr wait` ≈ most of `refr_impl`, `ui_pres call` large, `ui_pres wait` small | **H-PR2 confirmed**: the CP waits for a lock held during a blocking present. Next (separate runs): present from its own queue (a second queue if `avail ≥ 2` in the graphics family, or another present-capable family), or stop repainting when no new guest frame is ready (halves lock-held time) |
| `sub_wait` ≈ 0 but `sub_call` ≈ 13 ms | H-PR2 rejected for the submit; **H-PR2b** (driver blocks inside vkQueueSubmit). Next: reduce presents (skip repaints without a new guest frame) and re-measure `sub_call` |
| `shared_queue=0` | Present uses another queue, so its lock can't block the CP; H-PR2 rejected. Look at `ui_sub` and the refresher instead |
| `ui_sub wait` or `ui_pres wait` large (UI waits on the CP) | Contention goes both ways; record it, it also delays paints |
| `slow#` / `max` high but averages small | Contention is bursty; compare `max` timestamps with `[port-spike]` lines for the hitching |

## Act report (2026-11-22, Claude Code)
- Files changed: `src/graphics/command_processor.cpp` (+11/-3), `src/graphics/vulkan/command_processor.cpp` (+23), `src/ui/presenter.cpp` (+17), `src/ui/vulkan/vulkan_presenter.cpp` (+30/-3), `src/ui/vulkan/vulkan_device.cpp` (+6).
- Build: both libs linked, no `error:` lines. `port-perf-qlock` in librexruntime.so: 1; `port-perf-qinfo`: 2 (device + swapchain sites); `sub_wait=` in librexgpu-xenos.so: 1; `R103q-qlock`: 1. `diff --stat` lists only the five card files.
- Anything unexpected: none. `queue_families` / `queue_family_count` are in scope at C1 (declared ~383-385, same function).

## Review (2026-11-22, Claude Code)
- A1-A5, B1-B7, C1 applied as written. `[port-perf-qlock]`: 17 placeholders / 17 arguments. `[port-perf-cp]`: 4 placeholders and 4 arguments added.
- `llvm-nm`: `g_port_qlock` is defined (`B`) in librexruntime.so and the three `qwait` counters are defined (`b`) in librexgpu-xenos.so, so no extern is left unresolved across libraries.
- The `ui_sub` wait starts at `port_submit_start`, which is taken before `AcquireQueue`, so it covers only the lock wait. `ui_sub call` includes the second fence-only submit, under the same lock.
- The CP qlock timer is gated on `gpu_coarse_timers` like `submit`, so `sub_call = submit - sub_wait` holds. Presenter timers are unconditional, as T-002's are.
- Behavior: same calls in the same order under the same locks. The refresher's `if` now tests a stored `VkResult`, which is equivalent.
- Hard constraints: no `include/` change, new state is file-scope in `.cpp` files, no generated code.
- SDK commit `36ddc5a`. Not deployed yet.
