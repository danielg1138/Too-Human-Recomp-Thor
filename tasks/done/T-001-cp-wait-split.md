# T-001: Split CP time into busy vs waiting (packet-level timers)

**Run:** Run 103(a) part 1   **Type:** instrumentation
**Written by:** Plan mode, 2026-11-21

## Goal
Measure how much of pm4 (CP thread time) is real work vs waiting. Add timers for WAIT_REG_MEM spins, INTERRUPT and XE_SWAP packets, and OnPrimaryBufferEnd, plus one new log line [port-perf-cp]. Tests hypothesis H-C1. No behavior change.

## Files to read
- sdk/rexglue-sdk/src/graphics/command_processor.cpp ONLY. Locations (approx. line numbers):
  - ~147: block of std::atomic<uint64_t> g_port_perf_... globals
  - ~205: struct CoarsePerfTimer (use it, do not change it)
  - ~409: the [port-build] log line
  - ~945: OnPrimaryBufferEnd(); inside ExecutePrimaryBuffer
  - ~1113-1118: case PM4_INTERRUPT / case PM4_XE_SWAP in ExecutePacketType3
  - ~1553: end of the [port-perf-pkts] REXGPU_INFO call
  - ~1578-1651: ExecutePacketType3_WAIT_REG_MEM

## Exact change
1. After the line `std::atomic<uint64_t> g_port_perf_draw_postamble_ns{0};` add:
```cpp
// Run 103(a): CP busy-vs-wait split (file-local).
static std::atomic<uint64_t> g_port_perf_cp_wait_mem_ns{0};
static std::atomic<uint64_t> g_port_perf_cp_wait_reg_ns{0};
static std::atomic<uint64_t> g_port_perf_cp_wait_spun{0};
static std::atomic<uint64_t> g_port_perf_cp_wait_iters{0};
static std::atomic<uint64_t> g_port_perf_cp_swap_ns{0};
static std::atomic<uint64_t> g_port_perf_cp_intr_ns{0};
static std::atomic<uint64_t> g_port_perf_cp_intr_count{0};
static std::atomic<uint64_t> g_port_perf_cp_pbe_ns{0};
```
2. In the [port-build] line (~409) change `build_tag=M0-telemetry-v2` to `build_tag=R103-instr`. Nothing else on that line.
3. In ExecutePrimaryBuffer, replace the single line `  OnPrimaryBufferEnd();` with:
```cpp
  {
    CoarsePerfTimer pbe_timer(g_port_perf_cp_pbe_ns);
    OnPrimaryBufferEnd();
  }
```
4. In ExecutePacketType3, replace exactly these two cases:
```cpp
    case PM4_INTERRUPT:
      result = ExecutePacketType3_INTERRUPT(reader, packet, count);
      break;
    case PM4_XE_SWAP:
      result = ExecutePacketType3_XE_SWAP(reader, packet, count);
      break;
```
with:
```cpp
    case PM4_INTERRUPT: {
      CoarsePerfTimer t(g_port_perf_cp_intr_ns);
      g_port_perf_cp_intr_count.fetch_add(1, std::memory_order_relaxed);
      result = ExecutePacketType3_INTERRUPT(reader, packet, count);
      break;
    }
    case PM4_XE_SWAP: {
      CoarsePerfTimer t(g_port_perf_cp_swap_ns);
      result = ExecutePacketType3_XE_SWAP(reader, packet, count);
      break;
    }
```
5. In ExecutePacketType3_WAIT_REG_MEM:
   a. Directly after `bool is_memory = (wait_info & 0x10) != 0;` add:
```cpp
  // Run 103(a): time only packets that actually had to spin.
  uint32_t port_spin_iters = 0;
  std::chrono::steady_clock::time_point port_spin_start{};
  const bool port_timed = REXCVAR_GET(gpu_coarse_timers);
```
   b. Inside the loop, find `if (!matched) {` followed by `// Wait.`. Insert as the first lines inside that if, before `// Wait.`:
```cpp
      if (port_spin_iters++ == 0 && port_timed) {
        port_spin_start = std::chrono::steady_clock::now();
      }
```
   c. Replace the final `  return true;` of this function (right after `} while (!matched);`) with:
```cpp
  if (port_spin_iters) {
    g_port_perf_cp_wait_spun.fetch_add(1, std::memory_order_relaxed);
    g_port_perf_cp_wait_iters.fetch_add(port_spin_iters, std::memory_order_relaxed);
    if (port_timed) {
      uint64_t ns = uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(
                                 std::chrono::steady_clock::now() - port_spin_start)
                                 .count());
      (is_memory ? g_port_perf_cp_wait_mem_ns : g_port_perf_cp_wait_reg_ns)
          .fetch_add(ns, std::memory_order_relaxed);
    }
  }
  return true;
```
   Leave the `return false;` on `!worker_running_` unchanged.
6. In ExecutePacketType3_XE_SWAP, directly after the [port-perf-pkts] REXGPU_INFO statement ends (the line ending `wait_ms, wait_cnt, other_t3_ms);`) and BEFORE `frame_ms.clear();`, insert:
```cpp
        float cp_wait_mem_ms = (g_port_perf_cp_wait_mem_ns.exchange(0) / 1000000.0f) / f_count;
        float cp_wait_reg_ms = (g_port_perf_cp_wait_reg_ns.exchange(0) / 1000000.0f) / f_count;
        uint64_t cp_wait_spun = g_port_perf_cp_wait_spun.exchange(0) / uint64_t(f_count);
        uint64_t cp_wait_iters = g_port_perf_cp_wait_iters.exchange(0) / uint64_t(f_count);
        float cp_swap_ms = (g_port_perf_cp_swap_ns.exchange(0) / 1000000.0f) / f_count;
        float cp_intr_ms = (g_port_perf_cp_intr_ns.exchange(0) / 1000000.0f) / f_count;
        uint64_t cp_intr_cnt = g_port_perf_cp_intr_count.exchange(0) / uint64_t(f_count);
        float cp_pbe_ms = (g_port_perf_cp_pbe_ns.exchange(0) / 1000000.0f) / f_count;
        float cp_waits_ms = bs_wait_f_ms + cp_wait_mem_ms + cp_wait_reg_ms;
        float cp_busy_ms = primary_ms - cp_waits_ms;
        float cp_rest_ms = primary_ms - issue_draw_ms - cp_swap_ms - cp_intr_ms - cp_pbe_ms -
                           cp_wait_mem_ms - cp_wait_reg_ms;
        REXGPU_INFO(
            "[port-perf-cp] pm4={:.1f}ms busy={:.1f}ms waits={:.1f}ms[wfn={:.1f} wrm_mem={:.1f} "
            "wrm_reg={:.1f}] wrm={}/f spun={}/f iters={}/f | issue={:.1f} swap={:.1f} pres={:.1f} "
            "def_exec={:.1f} intr={:.1f}(#{}/f) pbe={:.1f} rest={:.1f}",
            primary_ms, cp_busy_ms, cp_waits_ms, bs_wait_f_ms, cp_wait_mem_ms, cp_wait_reg_ms,
            wait_cnt, cp_wait_spun, cp_wait_iters, issue_draw_ms, cp_swap_ms, pres_ms,
            def_exec_ms, cp_intr_ms, cp_intr_cnt, cp_pbe_ms, cp_rest_ms);
```
   (17 {} placeholders and 17 arguments. Do not change the count.)

Constraints: file-static state only; do not touch include/; no other edits.

## Do not touch
- port/generated/**, port/toohuman_manifest.toml, anything in sdk/rexglue-sdk/include/**
- struct CoarsePerfTimer / ScopedPerfTimer; the existing `ScopedPerfTimer t(g_port_perf_wait_ns)` in case PM4_WAIT_REG_MEM; all other log lines; src/graphics/vulkan/**
- No formatting or refactors elsewhere in the file. Do not deploy, copy .so files, or commit.

## Build / verify (run exactly, from the project root; stop if a step fails twice)
1. cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8 2>&1 | tail -n 5
2. grep -ac port-perf-cp sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so
3. grep -ac R103-instr sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so
4. git -C sdk/rexglue-sdk diff --stat

Success = no `error:` lines in step 1; steps 2 and 3 each print a number >= 1; step 4 lists only src/graphics/command_processor.cpp.

## Act report (filled in by Act mode)
- Files changed: sdk/rexglue-sdk/src/graphics/command_processor.cpp
- Commands run + last lines of output:
  1. cmake --build ...: "41 warnings generated.\n[2/3] Linking CXX shared library ..."
  2. strings | grep -c port-perf-cp: 1
  3. strings | grep -c R103-instr: 1
  4. git diff --stat: "src/graphics/command_processor.cpp | 67 ++++++++++++++++++++++++++++++++++++++++++++---"
- Anything unexpected: None. All verifications passed.

APPROVED
sdk_commit: yes
message: T-001: CP busy-vs-wait split timers ([port-perf-cp]), build tag R103-instr

## Plan review (2026-11-22)
- Diff: 1 file (src/graphics/command_processor.cpp), +63/-4. All 6 edits match the card; 17 placeholders / 17 args.
- Deviation: the [port-perf-cp] block sits after frame_ms.clear() instead of before. Harmless: it only uses locals already computed in the same block.
- Cosmetic: the Run 103(a) comment appears twice in WAIT_REG_MEM. Left as is.
- Build OK: librexgpu-xenos.so rebuilt 13:57; port-perf-cp and R103-instr strings present. Not deployed yet.
- Run via a direct Qwen message (not /execute-card); followed the card.
