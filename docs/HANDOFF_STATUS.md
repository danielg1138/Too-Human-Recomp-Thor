# *Too Human* (Xbox 360 -> Native ARM64) Model-Switch Handoff Document

**Date:** October 22, 2026  
**Last Tested Run:** Run 039 (`port/out/build/mac-arm64-release/logs/toohuman_039.log`)  
**Current Milestone:** Milestone 1 Achieved (Boot -> 48 kHz Stereo Audio -> Opening Cutscene -> Real-Time 3D Gameplay -> Flicker-Free Inventory/Equipment Menus)

---

## 1. Project Architecture & Fast Rebuild Workflow

### Key Directories & Files
- **Workspace Root:** `/Users/dangualtieri/Documents/Code Projects/too-human`
- **Recompiled Game Binary (DO NOT RECOMPILE):**
  - Binary: `port/out/build/mac-arm64-release/toohuman`
  - 479 generated C++ translation units: `port/generated/default/toohuman_recomp.0.cpp` .. `toohuman_recomp.478.cpp`
  - **CRITICAL CONSTRAINT:** Never re-run `rexglue codegen` or rebuild `toohuman` unless strictly necessary (rebuilding the 479 C++ files takes ~15 minutes). All runtime, kernel, CPU dispatch, memory, audio, and GPU fixes are made in the shared libraries (`librexruntime.dylib` and `librexgpu-xenos.dylib`), which rebuild in **~2 seconds**.
- **ReXGlue SDK Source & Build Directory:**
  - Source: `/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk`
  - CMake/Ninja Build Dir: `/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/out/build/mac-arm64`
  - Tracked Git Patch in Workspace: `patches/rexglue-runtime-patches.patch`
- **Logs Directory:**
  - `port/out/build/mac-arm64-release/logs/` (latest: `toohuman_039.log`)

### 2-Second SDK Rebuild & Deploy Commands
```bash
# 1. Build modified dylibs (takes ~2 seconds)
cmake --build /Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/out/build/mac-arm64 --target rexruntime rexgpu-xenos -j8

# 2. Copy dylibs into the game binary directory
cp /Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/out/build/mac-arm64/src/system/librexruntime.dylib \
   /Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/out/build/mac-arm64/src/graphics/librexgpu-xenos.dylib \
   "/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release/"

# 3. Sync patch file to workspace repository
git -C /Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk diff > "/Users/dangualtieri/Documents/Code Projects/too-human/patches/rexglue-runtime-patches.patch"
```

---

## 2. Summary of What Was Fixed in Run 039

1. **Inventory Menu Text/Color Flicker Completely Fixed (`xmemory.cpp`, `command_processor.cpp`):**
   - **Root Cause:** On Apple Silicon (`16 KB` host pages vs Xbox 360 `4 KB` guest pages), `PhysicalHeap::EnableAccessCallbacks` and `PhysicalHeap::TriggerCallbacks` only checked `page_table_[guest_page_first]` when deciding whether to protect a 16 KB host page with `kReadOnly` or re-enable `kReadWrite`. If subpage 0 was read-only while subpages 1–3 held dynamic UI vertex buffers, the CPU write-watch never fired or faulted in an infinite loop.
   - **Fix Applied:** Both functions now iterate across all four 4 KB guest subpages (`[guest_page_first, guest_page_last]`) within each 16 KB host page.
   - **Vertex Buffer Residency Sync:** Removed the early-out in `VulkanCommandProcessor::IssueDraw` and changed `clear_memory_page_state` default from `true` to `false` in `src/graphics/command_processor.cpp:42`.
2. **Fixed Unregistered Thunk `0x826E5350` (`mulli`, `op=7`) & XAudio Worker Loop Overhead (`function_dispatcher.cpp`, `runtime.cpp`):**
   - Added `op=7` (`mulli`), `op=8` (`subfic`), `op=12/13` (`addic`/`addic.`), `op=28/29` (`andi.`/`andis.`), and `op=31` indexed load/store/shift/multiply ops to `InvalidFunctionTrap`.
   - Hooked `sub_82A051C0` in `src/system/runtime.cpp:76-84` to fast-return when `r3 == 0`.
3. **Fixed `XThread::DeliverAPCs` Invalid `SystemHeapFree` & `RundownAPCs` Spin (`xthread.cpp`, `xboxkrnl_threading.cpp`).**

---

## 3. Issue 1: Inventory Menu Freeze After Extended Navigation (Root Cause & Fix)

### Exact Failure Sequence from `toohuman_039.log` (`21:01:13.562` on Thread `t6062791`)
```text
[2026-10-22 21:01:13.562] [error] [core] [t6062791] [port-discovery] unregistered function call: 0x00000000 (from lr=0x824FCF44)
[2026-10-22 21:01:13.562] [error] [core] [t6062791] [port-discovery] UNHANDLED instruction in 0x00000000 (from lr=0x824FCF44) at word[0]=0x00000000 (op=0)
[2026-10-22 21:01:13.562] [error] [core] [t6062791] [port-discovery] unregistered function call: 0x4123F690 (from lr=0x82804550)
[2026-10-22 21:01:13.562] [error] [core] [t6062791] [port-discovery] UNHANDLED instruction in 0x4123F690 (from lr=0x82804550) at word[0]=0x00000000 (op=0)
[2026-10-22 21:01:13.562] [warning] [sys] [t6062791] [port-diag] Recovering guest virtual fault: read of guest 0x00412402 (host 0x0000000300412402) on thread T10 (0xF8000074) lr=0x82801974 target=0x4123F690
...
[2026-10-22 21:01:13.563] [warning] [sys] [t6062791] [port-diag] Recovering guest virtual fault: write of guest 0x8225AEB5 (host 0x000000038225AEB5) on thread T10 (0xF8000074) lr=0x82808FE4 target=0x4123F690
[2026-10-22 21:01:13.563] [warning] [sys] [t6062791] [port-diag] Recovering guest virtual fault: write of guest 0x8225C000 (host 0x000000038225C000) on thread T10 (0xF8000074) lr=0x82808E54 target=0x4123F690
```

### Root Cause 1A — Fuzzy `+4`/`-4` Lookup in `ResolveIndirectFunction` (`src/system/function_dispatcher.cpp:757-765`)
- Look at `ResolveIndirectFunction`:
  ```cpp
  // Fuzzy entrypoint lookup (+4 and -4): catches prologue skips and adjustor offsets.
  if (PPCFunc* func = dispatcher->GetFunction(guest_address + 4)) {
    return func;
  }
  if (guest_address >= 4) {
    if (PPCFunc* func = dispatcher->GetFunction(guest_address - 4)) {
      return func;
    }
  }
  ```
- In *Too Human*, compiler-generated C++ virtual base adjustor thunks (such as `0x823E6960`: `addi r3, r3, 128; b target`, or `0x8251F2D0`: `lwz r11, -4(r3); subf r3, r11, r3; b target`) are **8 to 16 bytes long** and sit immediately adjacent to registered functions in `.text`.
- When an indirect call targets an 8-byte adjustor thunk at `registered_func - 4` or `registered_func + 4`, `ResolveIndirectFunction` matches the neighboring registered function via the `+4`/`-4` fuzzy lookup instead of running `InvalidFunctionTrap`!
- That skips the `this`-pointer adjustment (`addi r3, r3, ...`) or calls the wrong function entirely, corrupting the UI object array (`sub_824FCF00`) and the embedded Lua 5.0/5.1 VM stack (`sub_82804360` = `luaD_precall` at `lr=0x82804550`).

### Root Cause 1B — Redundant Sections 1–5 in `InvalidFunctionTrap` & Non-Code Target Handling (`src/system/function_dispatcher.cpp:140-201`)
- Section 5 (`// 5. Virtual call thunk`) checks `if (fn && fn != &InvalidFunctionTrap)`. When a vtable thunk (`0x824F6Bxx`) loads a target from a vtable that is *itself* an unregistered adjustor thunk (`0x823E6930`, `0x8251F2B0`, etc.), Section 5 fails and falls through to Section 7.
- Removing Sections 1–5 and letting all instructions execute through the unified Section 7 interpreter (with `s_trap_depth < 6`) ensures vtable-thunk -> adjustor-thunk -> target-function chains always execute cleanly.
- Additionally, if `InvalidFunctionTrap` is invoked with `addr < 0x82000000 || addr >= 0x84000000` (e.g., `0x00000000` or a corrupted heap pointer `0x4123F690`), it must return immediately without trying to decode instructions from non-code memory.

### Root Cause 1C — `Memory::AccessViolationCallback` (`src/system/xmemory.cpp:554-579`) Made the Read-Only XEX Image (`0x82000000..0x83FFFFFF`) Writable!
- When the corrupted Lua GC (`sub_82808D90` = `luaC_sweep`, `lr=0x82808E54`) attempted to write to `0x8225AEB5` and `0x8225C000` (inside `HeapType::kGuestXex`), `AccessViolationCallback` called `rex::memory::Protect(..., kReadWrite)` on the XEX `.rdata` section!
- Once `.rdata` vtables at `0x8225C000` were overwritten by `luaC_sweep`, the UI thread spun forever in `loc_82808E24..loc_82808E58`.

---

## 4. Issue 2: Remaining Framerate Bottlenecks (Root Causes & Fixes)

### Bottleneck 2A — Unwatched Page Desync in `PhysicalHeap::TriggerCallbacks` Forced Per-Draw `RequestRange`
- In Run 039, we removed `if (state.address == vfetch_constant.address && state.size == vfetch_constant.size) continue;` in `VulkanCommandProcessor::IssueDraw` (`src/graphics/vulkan/command_processor.cpp:4021-4031`) to fix the inventory text flicker.
- Removing that early-out forced `shared_memory()->RequestRange(...)` (which locks the global critical region mutex and scans page ranges) to run **for every vertex buffer on every draw call** (thousands of times per frame).
- **Why did the early-out cause flickering originally?**
  Look at `PhysicalHeap::TriggerCallbacks` (`src/system/xmemory.cpp:2269-2272`):
  1. When guest page `N` faults, `TriggerCallbacks` calls `SharedMemory::MemoryInvalidationCallback` with **only 1 system page (`16 KB`, `guest_page_first .. guest_page_last`)**.
  2. `SharedMemory` therefore only invalidates that **16 KB** page (and only calls `InvalidateVertexBufferResidency` for that 16 KB page).
  3. **Immediately afterward at line 2272**, `TriggerCallbacks` sets:
     ```cpp
     uint32_t unwatch_last =
         unwatch_exact_range ? guest_page_last : (guest_page_first + 64 * pages_per_system_page - 1);
     ```
     and calls `mprotect(..., kReadWrite)` on **64 system pages (`1 MB`)**!
  4. When the CPU writes dynamic vertices into the remaining 63 system pages (`1008 KB`), **no page fault occurs** (because the OS pages are already `kReadWrite`), so `SharedMemory` and `InvalidateVertexBufferResidency` are **never notified**!
- **The Fix (Restores High FPS AND Keeps Zero Flicker):**
  1. In `PhysicalHeap::TriggerCallbacks` (`src/system/xmemory.cpp:2272`), set `uint32_t unwatch_last = guest_page_last;` so `PhysicalHeap` only unprotects the exact 16 KB host page that `SharedMemory::MemoryInvalidationCallback` was notified about.
  2. Restore the `if (state.address == vfetch_constant.address && state.size == vfetch_constant.size) continue;` check in `VulkanCommandProcessor::IssueDraw` (`src/graphics/vulkan/command_processor.cpp:4021-4031`).

### Bottleneck 2B — `Hook_sub_82C45000` Sleeps `1 ms` (`1.5–2.5 ms` Actual on macOS) Per Call
- In `src/system/runtime.cpp:70`, `Hook_sub_82C45000` calls `rex::thread::Sleep(std::chrono::milliseconds(1))`.
- Replace with `rex::thread::MaybeYield()` (or only sleep every 64th call) to eliminate multi-millisecond stalls per frame.
