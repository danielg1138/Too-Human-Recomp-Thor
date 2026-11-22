# T-003: Paint-path segment timers inside PaintAndPresentImpl ([port-perf-paint])

**Run:** Run 103(a) part 3   **Type:** instrumentation (no behavior change)
**Written by:** Claude Code, 2026-11-22

## Goal
Locate the ~96–128 ms that each UI-thread paint spends inside `VulkanPresenter::PaintAndPresentImpl` in 3D (Run 103a), outside the four calls T-002 already times (`await`, `acq`, `submit`, `qpres`, together ≤ 0.2 ms).
- **Hypothesis H-PR1:** the on-screen rate is half the guest rate because each paint blocks for about 2 guest frames. **Measurement:** wall time per consecutive segment of `PaintAndPresentImpl`, the two rare in-function GPU waits counted on their own, and thread CPU time for the whole call. That separates "blocked on GPU", "CPU work on the UI thread", "mutex contention with the CP thread" and "UI thread descheduled".

## Why this before a persisted VkPipelineCache
- H-PR1 halves the on-screen frame rate in every 3D segment (the user saw ~10 FPS most of the time). Until it is found, no GPU-side saving reaches the screen.
- A pipeline cache only affects boot and first-time shader stutter. The plan already schedules it in Run 107, after 103(c), and Rule 2 needs a pipeline-creation counter before it is worth doing. It stays its own later run.

## Files to read (only these ranges)
- `sdk/rexglue-sdk/src/ui/vulkan/vulkan_presenter.cpp`: 12-22, 60-73, 1543-1590, 1645-1662, 1700-1710, 1750-1758, 1843-1851, 2120-2172, 2245-2252
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: 419

Edit `vulkan_presenter.cpp` **from the bottom up** (V8 first, V1 last) so line numbers stay valid. Every edit **inserts** lines; keep all existing lines unless a step says "replace".

## Exact change: `src/ui/vulkan/vulkan_presenter.cpp`
Segments are consecutive. `port_t` is a checkpoint; each `PortPaintMark(seg, port_t)` adds `now - port_t` to `seg` and sets `port_t = now`.

V8. (~2249) Directly **before** `  VkPresentInfoKHR present_info;` insert:
```cpp
  PortPaintMark(kPortSegTail, port_t);
```

V7. (~2160-2168) Directly **before** `  if (execute_ui_drawers) {` insert:
```cpp
  PortPaintMark(kPortSegUpdate, port_t);
```
and directly **after** the line `  dfn.vkCmdEndRenderPass(draw_command_buffer);` (~2170) insert:
```cpp
  PortPaintMark(kPortSegUi, port_t);
```
(So `ui` = the UI drawers plus vkCmdEndRenderPass.)

V6. (~2125) Directly **before** the comment line `  // Release main target guest output image references that aren't needed` insert:
```cpp
  PortPaintMark(kPortSegGuest, port_t);
```

V5. Wrap the two rare awaits in the "image replace" paths. At ~1847 replace
```cpp
            paint_context_.submission_tracker.AwaitSubmissionCompletion(
                paint_context_.guest_output_image_paint_last_submission);
```
with
```cpp
            {
              uint64_t port_w = PortPresNowNs();
              paint_context_.submission_tracker.AwaitSubmissionCompletion(
                  paint_context_.guest_output_image_paint_last_submission);
              PortPaintNested(kPortSegImgWait, port_w, g_port_paint_imgwait_n);
            }
```
At ~1754 replace
```cpp
              paint_context_.submission_tracker.AwaitSubmissionCompletion(
                  paint_context_.guest_output_intermediate_image_last_submission);
```
with
```cpp
              {
                uint64_t port_w = PortPresNowNs();
                paint_context_.submission_tracker.AwaitSubmissionCompletion(
                    paint_context_.guest_output_intermediate_image_last_submission);
                PortPaintNested(kPortSegImgWait, port_w, g_port_paint_imgwait_n);
              }
```

V4. At ~1705 replace
```cpp
          paint_context_.submission_tracker.AwaitSubmissionCompletion(
              paint_context_.guest_output_image_paint_refs[guest_output_image_paint_ref_new_index]
                  .first);
```
with
```cpp
          {
            uint64_t port_w = PortPresNowNs();
            paint_context_.submission_tracker.AwaitSubmissionCompletion(
                paint_context_.guest_output_image_paint_refs[guest_output_image_paint_ref_new_index]
                    .first);
            PortPaintNested(kPortSegRefWait, port_w, g_port_paint_refwait_n);
          }
```
(`refwait` and `imgwait` are nested **inside** `guest`; they are not added again to the sum.)

V3. (~1651) Directly **before** `    uint32_t guest_output_mailbox_index;` (the 4-space one at ~1651, **not** the one at ~474 in CaptureGuestOutput) insert:
```cpp
    PortPaintMark(kPortSegAcquire, port_t);
```
and directly **after** the statement ending `&guest_output_properties, &guest_output_paint_config));` (~1653) insert:
```cpp
    PortPaintMark(kPortSegConsume, port_t);
```
(`acq_blk` = vkAcquireNextImageKHR plus render-pass setup; T-002's `acq` is the vkAcquire part.)

V2. In `PaintAndPresentImpl`:
- First line of the function body (before `// Begin the submission in place...`, ~1544) insert:
```cpp
  PortPaintScope port_paint_scope;
```
- Directly **after** the closing `}` of the `if (current_paint_submission_index >= paint_submission_count) {` block (~1554) insert:
```cpp
  uint64_t port_t = PortPresNowNs();
```
- Directly **after** the comment line `  // safe to return early from this function in case of an error.` (~1582) insert:
```cpp
  PortPaintMark(kPortSegReset, port_t);
```

V1. At global scope, directly **after** the closing `}` of `PortPresNowNs()` (~71) and **before** `namespace rex {`, insert:
```cpp
// Run 103(a) part 3 (T-003): paint-path segment timers, file-static only.
enum PortPaintSeg : int {
  kPortSegReset,    // vkResetCommandPool + vkBeginCommandBuffer
  kPortSegAcquire,  // vkAcquireNextImageKHR + render pass setup
  kPortSegConsume,  // ConsumeGuestOutput (config + consumer mutexes)
  kPortSegGuest,    // guest output descriptors/effects recording (contains the two waits below)
  kPortSegUpdate,   // completed-submission update, ref release, begin pass/clear
  kPortSegUi,       // ExecuteUIDrawersFromUIThread + vkCmdEndRenderPass
  kPortSegTail,     // vkEndCommandBuffer(s), fence acquisition, vkQueueSubmit
  kPortSegMainCount,
  kPortSegRefWait = kPortSegMainCount,  // nested in kPortSegGuest
  kPortSegImgWait,                      // nested in kPortSegGuest
  kPortSegCount
};
static std::atomic<uint64_t> g_port_paint_seg_ns[kPortSegCount] = {};
static std::atomic<uint64_t> g_port_paint_refwait_n{0};
static std::atomic<uint64_t> g_port_paint_imgwait_n{0};
static std::atomic<uint64_t> g_port_paint_n{0};
static std::atomic<uint64_t> g_port_paint_total_ns{0};
static std::atomic<uint64_t> g_port_paint_cpu_ns{0};
static std::atomic<uint64_t> g_port_paint_max_ns{0};
static std::atomic<uint64_t> g_port_paint_last_log_ns{0};

static inline uint64_t PortThreadCpuNs() {
#if defined(_WIN32)
  return 0;
#else
  timespec ts;
  if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts) != 0) {
    return 0;
  }
  return uint64_t(ts.tv_sec) * 1000000000ull + uint64_t(ts.tv_nsec);
#endif
}

static inline void PortPaintMark(PortPaintSeg seg, uint64_t& t) {
  uint64_t now = PortPresNowNs();
  g_port_paint_seg_ns[seg].fetch_add(now - t, std::memory_order_relaxed);
  t = now;
}

static inline void PortPaintNested(PortPaintSeg seg, uint64_t start,
                                   std::atomic<uint64_t>& count) {
  g_port_paint_seg_ns[seg].fetch_add(PortPresNowNs() - start, std::memory_order_relaxed);
  count.fetch_add(1, std::memory_order_relaxed);
}

// Times the whole PaintAndPresentImpl call (all return paths) and prints
// [port-perf-paint] about every 2 s from whichever thread paints.
struct PortPaintScope {
  uint64_t wall0 = PortPresNowNs();
  uint64_t cpu0 = PortThreadCpuNs();
  ~PortPaintScope() {
    uint64_t now = PortPresNowNs();
    uint64_t wall = now - wall0;
    g_port_paint_n.fetch_add(1, std::memory_order_relaxed);
    g_port_paint_total_ns.fetch_add(wall, std::memory_order_relaxed);
    g_port_paint_cpu_ns.fetch_add(PortThreadCpuNs() - cpu0, std::memory_order_relaxed);
    uint64_t prev_max = g_port_paint_max_ns.load(std::memory_order_relaxed);
    while (wall > prev_max && !g_port_paint_max_ns.compare_exchange_weak(
                                  prev_max, wall, std::memory_order_relaxed)) {
    }
    uint64_t last = g_port_paint_last_log_ns.load(std::memory_order_relaxed);
    if (!last) {
      g_port_paint_last_log_ns.compare_exchange_strong(last, now, std::memory_order_relaxed);
      return;
    }
    if (now - last < 2000000000ull ||
        !g_port_paint_last_log_ns.compare_exchange_strong(last, now, std::memory_order_relaxed)) {
      return;
    }
    uint64_t n = g_port_paint_n.exchange(0);
    float f = n ? float(n) : 1.0f;
    auto per_paint = [f](std::atomic<uint64_t>& a) {
      return float(a.exchange(0)) / 1000000.0f / f;
    };
    float total_ms = per_paint(g_port_paint_total_ns);
    float cpu_ms = per_paint(g_port_paint_cpu_ns);
    float max_ms = float(g_port_paint_max_ns.exchange(0)) / 1000000.0f;
    float seg_ms[kPortSegCount];
    float main_sum_ms = 0.0f;
    for (int i = 0; i < kPortSegCount; ++i) {
      seg_ms[i] = per_paint(g_port_paint_seg_ns[i]);
      if (i < kPortSegMainCount) {
        main_sum_ms += seg_ms[i];
      }
    }
    uint64_t refwait_n = g_port_paint_refwait_n.exchange(0);
    uint64_t imgwait_n = g_port_paint_imgwait_n.exchange(0);
    REXLOG_INFO(
        "[port-perf-paint] win={:.0f}ms n={} total={:.1f}ms cpu={:.1f}ms max={:.1f}ms | "
        "reset={:.1f} acq_blk={:.1f} consume={:.1f} guest={:.1f} (refwait={:.1f}#{} "
        "imgwait={:.1f}#{}) upd={:.1f} ui={:.1f} tail={:.1f} unacct={:.1f}",
        float(now - last) / 1000000.0f, n, total_ms, cpu_ms, max_ms, seg_ms[kPortSegReset],
        seg_ms[kPortSegAcquire], seg_ms[kPortSegConsume], seg_ms[kPortSegGuest],
        seg_ms[kPortSegRefWait], refwait_n, seg_ms[kPortSegImgWait], imgwait_n,
        seg_ms[kPortSegUpdate], seg_ms[kPortSegUi], seg_ms[kPortSegTail],
        total_ms - main_sum_ms);
  }
};
```
(17 `{}` placeholders, 17 arguments. Do not change the count.)

V0. In the include block (lines 12-21): directly **after** `#include <cstring>` add `#include <ctime>`.

Notes on V1-V8:
- `unacct` = T-002 `await` (start) + vkQueuePresentKHR and the return (end) + early-return paths. Expected ≈ 0.1–0.2 ms in 3D.
- All new state is file-static in the `.cpp`. Nothing in `include/`.

## Exact change: `src/graphics/command_processor.cpp`
G1. Line 419: change `build_tag=R103-instr` to `build_tag=R103-paint`. Nothing else in that file.

## Do not touch
- `port/generated/**`, `port/toohuman_manifest.toml`, anything under `sdk/rexglue-sdk/include/**`
- `src/ui/presenter.cpp` (T-002 timers stay as they are)
- The `CaptureGuestOutput` path (~471-674) and `RefreshGuestOutputImpl` (~1059)
- No reformatting, no other edits.

## Build / verify (from the project root; stop if a step fails twice)
1. `cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8 2>&1 | grep -E 'error:|Linking' | tail -n 5`
2. `grep -ac port-perf-paint sdk/rexglue-sdk/out/linux-arm64/librexruntime.so` (vulkan_presenter.cpp links into librexruntime, like T-002)
3. `grep -ac R103-paint sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so`
4. `git -C sdk/rexglue-sdk diff --stat`

Success = no `error:` lines; steps 2 and 3 print ≥ 1; step 4 lists only `src/ui/vulkan/vulkan_presenter.cpp` and `src/graphics/command_processor.cpp`.

## Thor run (after review and commit)
- Deploy per `.clinerules/20-build-deploy.md`. Smoke check: `python3 scripts/android/thor_log.py pull --expect-tag R103-paint`, and `[port-perf-paint]` lines appear in menus with `total` ≈ 16.8 ms and `n` ≈ 30 per 2 s.
- Same benchmark save and segments as Run 103a: 0.1a cutscene, 0.1b bridge idle, 0.1c bridge combat, plus a menu reference.
- Cross-check: per-paint `total` must match Run 103a's per-paint value (`paint_ui ms × refresh / paint count`, ~96 ms idle) within ~10%, or the timer placement is wrong.

## Decision rules (written before the run)
| Result in 3D | Reading | Next card |
|---|---|---|
| `refwait`/`imgwait` or `reset` holds most of `total`, `cpu` small | Blocked on GPU completion (H-PR1 "waits behind guest frames") | Remove or defer that wait (perf card, own run) |
| `consume` large | Contention on the guest-output mailbox/config mutex with the CP thread | Shorten the CP-side critical section |
| `guest` or `ui` large and `cpu` ≈ `total` | Real CPU work on the UI thread | Profile that block |
| `cpu` ≪ `total` and the time is spread over segments with no single wait | UI thread descheduled (CP thread spinning on `sched_yield`) | Thread priority/affinity experiment |
| Sum ≈ T-002 per-paint, but one plain Vulkan call segment (`tail`, `acq_blk`) large | Driver blocks inside that call | Split that segment further |

## Act report (2026-11-22, Claude Code, no Cline split)
- Files changed: `src/ui/vulkan/vulkan_presenter.cpp` (+131/-6), `src/graphics/command_processor.cpp` (build tag only).
- Build: `Linking ... librexruntime.so` and `librexgpu-xenos.so`, no `error:` lines. `grep -ac port-perf-paint librexruntime.so` = 1, `grep -ac R103-paint librexgpu-xenos.so` = 1. `diff --stat` lists only the two files.
- Anything unexpected: the card's placeholder count said 18; the line has 17 placeholders and 17 arguments (checked by counting). Card text corrected.

## Review (2026-11-22, Claude Code)
- V0-V8 and G1 all present, in the placements the card names. The consume marks are inside the PaintAndPresentImpl block (~1756), not CaptureGuestOutput. The guest mark sits right after the close of the `if (guest_output_image)` block.
- Hard constraints: no `include/` changes, all new state file-static in the `.cpp`, no generated code touched.
- Early returns: the segments marked so far are kept, the rest falls into `unacct`; `total`/`cpu` are always counted (RAII scope).
- SDK commit `1a25f8d`. Not deployed yet.
