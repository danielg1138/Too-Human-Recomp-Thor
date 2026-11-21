# *Too Human* (Xbox 360 -> Native ARM64) Model-Switch Handoff Document

**Date:** October 22, 2026  
**Last Tested Run:** Run 039 (`toohuman_039.log`)  
**Current Milestone:** Milestone 1 Achieved (Boot -> 48 kHz Stereo Audio -> Opening Cutscene -> Real-Time 3D Gameplay -> Flicker-Free Inventory/Equipment Menus)

![Run 039 Inventory Menu — Flicker-Free Rendering](/Users/dangualtieri/Documents/Code Projects/too-human/docs/history/antigravity-artifacts/user_uploaded/media_1792717363490_6d09afa1.png)

---

## 1. Project Architecture & Fast Rebuild Workflow

### Key Directories & Files
- **Workspace Root:** `/Users/dangualtieri/Documents/Code Projects/too-human`
- **Recompiled Game Binary (DO NOT RECOMPILE):**
  - Binary: [`port/out/build/mac-arm64-release/toohuman`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/toohuman)
  - 479 generated C++ translation units: [`port/generated/default/toohuman_recomp.0.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/generated/default/toohuman_recomp.0.cpp) .. `toohuman_recomp.478.cpp`
  - **CRITICAL CONSTRAINT:** Never re-run `rexglue codegen` or rebuild `toohuman` unless strictly necessary (rebuilding the 479 C++ files takes ~15 minutes). All runtime, kernel, CPU dispatch, memory, audio, and GPU fixes are made in the shared libraries (`librexruntime.dylib` and `librexgpu-xenos.dylib`), which rebuild in **~2 seconds**.
- **ReXGlue SDK Source & Build Directory:**
  - Source: `/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk`
  - CMake/Ninja Build Dir: `/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/out/build/mac-arm64`
  - Tracked Git Patch in Workspace: [`patches/rexglue-runtime-patches.patch`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/patches/rexglue-runtime-patches.patch)
- **Logs Directory:**
  - `/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release/logs/` (latest: [`toohuman_039.log`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/logs/toohuman_039.log))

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
   - **Root Cause:** On Apple Silicon (`16 KB` host pages vs Xbox 360 `4 KB` guest pages), [`PhysicalHeap::EnableAccessCallbacks`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/xmemory.cpp#L2154-L2186) and [`PhysicalHeap::TriggerCallbacks`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/xmemory.cpp#L2320-L2337) only checked `page_table_[guest_page_first]` when deciding whether to protect a 16 KB host page with `kReadOnly` or re-enable `kReadWrite`. If subpage 0 was read-only (e.g. a shader/constant allocation) while subpages 1–3 held dynamic UI vertex buffers, the CPU write-watch never fired or faulted in an infinite loop.
   - **Fix Applied:** Both functions now iterate across all four 4 KB guest subpages (`[guest_page_first, guest_page_last]`) within each 16 KB host page.
   - **Vertex Buffer Residency Sync:** Removed the broken early-out in [`VulkanCommandProcessor::IssueDraw`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp#L4021-L4031) that skipped `RequestRange` when the guest reused the same ring-buffer address for updated UI text vertices, and changed `clear_memory_page_state` default from `true` to `false` in [`src/graphics/command_processor.cpp:42`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/command_processor.cpp#L42).
2. **Fixed Unregistered Thunk `0x826E5350` (`mulli`, `op=7`) & XAudio Worker Loop Overhead (`function_dispatcher.cpp`, `runtime.cpp`):**
   - Added `op=7` (`mulli`), `op=8` (`subfic`), `op=12/13` (`addic`/`addic.`), `op=28/29` (`andi.`/`andis.`), and `op=31` indexed load/store/shift/multiply ops to [`InvalidFunctionTrap`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/function_dispatcher.cpp#L469-L715).
   - Hooked `sub_82A051C0` in [`src/system/runtime.cpp:76-84`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/runtime.cpp#L76-L84) to fast-return when `r3 == 0`.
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

We traced this to **three interacting bugs**:

### Root Cause 1A — `InvalidFunctionTrap` Early-Out on `0x00000000` & Non-Executable Heap Addresses (`0x4123F690`) Zeroed `ctx.r3` and Triggered Bogus `luaD_poscall`
- In *Too Human*, the inventory/equipment screen is driven by an embedded **Lua 5.0/5.1 VM** (`sub_82804360` = `luaD_precall` in [`toohuman_recomp.73.cpp:12507-12532`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/generated/default/toohuman_recomp.73.cpp#L12507-L12532), `sub_82808D90` = `luaC_sweep` in [`toohuman_recomp.96.cpp:12290-12370`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/generated/default/toohuman_recomp.96.cpp#L12290-L12370), `sub_82801974` = `luaH_get`).
- At `lr=0x82804550`, [`sub_82804360`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/generated/default/toohuman_recomp.73.cpp#L12507-L12519) (`luaD_precall`) executes a Lua C-Closure call:
  ```cpp
  ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 12); // r11 = L->base
  ctx.r3.u64  = ctx.r31.u64;                    // r3  = L (lua_State*)
  ctx.r11.u64 = REX_LOAD_U32(ctx.r11.u32 - 4);  // r11 = cl (Closure* at L->base - 1)
  ctx.r11.u64 = REX_LOAD_U32(ctx.r11.u32 + 12); // r11 = cl->c.f
  ctx.ctr.u64 = ctx.r11.u64;
  ctx.lr = 0x82804550;
  REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);
  ```
- Why did `cl` (`*(L->base - 4)`) or `cl->c.f` (`*(cl + 12)`) resolve to `0x4123F690` (a heap pointer in `v40000000`)?
  Because just prior on the same thread, an unregistered C++ virtual base adjustor thunk was called via a vtable thunk (`0x824F6Bxx`), and **look at `InvalidFunctionTrap` in [`src/system/function_dispatcher.cpp:140-201`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/function_dispatcher.cpp#L140-L201)**:
  1. When a vtable thunk (`0x824F6B48` etc.) loads `target` from a vtable and `target` is ALSO an unregistered adjustor thunk (such as `0x823E6930`, `0x8251F2B0`, `0x823E45B8`, `0x823E1D88`), `ResolveIndirectFunction(target)` returns `&InvalidFunctionTrap`.
  2. Section 5 (`if (fn && fn != &InvalidFunctionTrap)`) refuses to call `fn`, falling through to Section 7 (`// 7. Generic leaf instruction`).
  3. In Section 7 (`bctr` at line 276 and `b target` at line 303), it sets `ctx.last_indirect_target = target` and calls `fn(ctx, base)` (re-entering `InvalidFunctionTrap` at `s_trap_depth == 2`).
  4. **Wait:** Look at [`ResolveIndirectFunction`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/function_dispatcher.cpp#L757-L765):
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
     **BINGO! Look at `0x8251F2B0` (`toohuman_039.log` line 69) and `0x823E15B8` (line 42) and `0x823E1D88` (line 52) and `0x823E6930` (line 53)!**
     In the XEX binary, compiler-generated C++ virtual base adjustor thunks are packed **back-to-back every 8 or 12 bytes** right before a real registered function (or after a registered function)!
     - Suppose an adjustor thunk is at `0x8251F2C8` (`lwz r11, -4(r3); subf r3, r11, r3; b 0x8251EF18`), and a registered function starts at `0x8251F2CC` (`guest_address + 4`) or `0x8251F2C4` (`guest_address - 4`)!
     - Or suppose an adjustor thunk is 8 bytes long (`addi r3, r3, -8; b target`, like `0x823E59C8`) and sits at `registered_func - 4` or `registered_func + 4`!
     - Because `ResolveIndirectFunction(guest_address)` blindly checks `GetFunction(guest_address + 4)` and `GetFunction(guest_address - 4)` **before** checking if `guest_address` is a thunk, calling an adjustor thunk at `registered_func - 4` **skips the adjustor thunk entirely and jumps straight into `registered_func` with an unadjusted `r3` (`this` pointer)!**
     - Even worse: if an adjustor thunk is at `registered_func + 4`, `GetFunction(guest_address - 4)` calls the **wrong function** (`registered_func - 4`) with the **wrong `this` pointer**!

> [!CAUTION]
> **Critical Discovery (`ResolveIndirectFunction` +/-4 Fuzzy Lookup Bug):**
> In [`src/system/function_dispatcher.cpp:757-765`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/function_dispatcher.cpp#L757-L765), `ResolveIndirectFunction` does a fuzzy `+4` and `-4` lookup on every indirect call!
> Look at `0x8251F2B0` in `toohuman_039.log` line 69:
> `0x8251F2B0`: `8163FFFC 7C6B1850 4BFFD828 00000000` (16 bytes)
> `0x8251F2C0`: `8163FFFC 7C6B1850 4BFFB080 00000000` (16 bytes)
> `0x8251F2D0`: `8163FFFC 7C6B1850 4BFFEF18 00000000` (16 bytes)
> `0x8251F2E0`: `7D8802A6 4852F71D 9421FF50 ...` (`sub_8251F2E0`, a real registered function!).
> Now look at `0x823E6930` in `toohuman_039.log` line 53:
> `0x823E6930`: `8163FFFC 7C6B1850 38630080 481F05BC` (16 bytes)
> `0x823E6940`: `8163FFFC 7C6B1850 8183FFB0 818C0010 7C636214 38630008 4BFFFF58 00000000` (32 bytes)
> `0x823E6960`: `38630080 480EFC84` (8 bytes: `addi r3, r3, 128; b ...`)
> `0x823E6968`: `38630080 480EFE4C` (8 bytes: `addi r3, r3, 128; b ...`)
> `0x823E6970`: `38630080 480EFE74` (8 bytes: `addi r3, r3, 128; b ...`)
> `0x823E6978`: `38630080 481F057C` (8 bytes: `addi r3, r3, 128; b ...`)
> `0x823E6980`: `8163FFFC 7C6B1850 38630080 480EF96C` (16 bytes)
> `0x823E6990`: `80630008 81630000 816B090C 7D6903A6 4E800420` (20 bytes)
> When two 8-byte thunks are adjacent to a registered function, `guest_address + 4` or `guest_address - 4` hits a completely different function! **The fuzzy `+4`/`-4` lookup in `ResolveIndirectFunction` MUST BE REMOVED!**

### Root Cause 1B — `InvalidFunctionTrap` Must Not Zero `ctx.r3` When `addr` Is Outside the XEX Code Range (`0x82000000..0x83FFFFFF`) and `luaD_precall` (`sub_82804360`) Safety
- When `InvalidFunctionTrap` is called with `addr == 0` or a non-XEX address (`addr < 0x82000000 || addr >= 0x84000000`), it should immediately return `ctx.r3.s64 = 0` without trying to read/execute 64 words of `0x00000000` from guest memory.

### Root Cause 1C — `Memory::AccessViolationCallback` (`src/system/xmemory.cpp:554-579`) Unprotected the Read-Only XEX Image (`HeapType::kGuestXex`, `0x82000000..0x83FFFFFF`) as `kReadWrite`!
- Look at [`src/system/xmemory.cpp:554-579`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/xmemory.cpp#L554-L579):
  ```cpp
  if (heap->heap_type() != memory::HeapType::kGuestPhysical) {
    ...
    if (rex::memory::Protect(reinterpret_cast<void*>(page_base), host_page_size,
                             rex::memory::PageAccess::kReadWrite, nullptr)) {
  ```
- When a stray write fault occurred in the XEX image (`0x8225AEB5`, `0x8225C000`, etc., which belong to `HeapType::kGuestXex`), `AccessViolationCallback` changed the page protection of the read-only `.rdata` vtable pages in the XEX binary to `kReadWrite`!
- Once `luaC_sweep` (`0x82808E54`) overwrote the `.rdata` vtables at `0x8225C000`, every subsequent vtable lookup in the game read corrupted pointers and spun infinitely in `luaC_sweep` (`loc_82808E24`..`loc_82808E58` in [`toohuman_recomp.96.cpp:12309-12343`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/generated/default/toohuman_recomp.96.cpp#L12309-L12343))!
- **Wait:** Why shouldn't `HeapType::kGuestXex` ever be unprotected on write? Well, on ARM64 POSIX, if a guest instruction tries to write to read-only XEX `.rdata`/`.text` (`is_write && heap->heap_type() == memory::HeapType::kGuestXex`), making `.rdata` writable corrupts the executable's vtables and constants forever! Instead, if we must recover from a rogue write to `kGuestXex`, or better yet, prevent the rogue pointer in the first place (by fixing Root Cause 1A!), `.rdata` stays intact. (Note: if an ARM64 `STR` faults on `kGuestXex` and we don't advance `pc` or map a scratch page, re-executing the `STR` would fault again unless `ucontext_t` advances `pc += 4`! In `ExceptionHandlerCallback` on macOS ARM64, advancing `mcontext->__ss.__pc += 4` on an ignored write to read-only `kGuestXex` cleanly skips the rogue store without corrupting `.rdata`!).

---

## 4. Issue 2: Remaining Framerate Bottlenecks (Root Causes & Fixes)

While Run 039 significantly improved framerate and eliminated the UI flicker, framerate is still below full playable speed due to three specific bottlenecks:

### Bottleneck 2A — `Hook_sub_82C45000` Sleeps `1 ms` (Actual `1.5–2.5 ms` on macOS) Per Call
- Look at [`src/system/runtime.cpp:65-72`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/runtime.cpp#L65-L72):
  ```cpp
  static void Hook_sub_82C45000(PPCContext& ctx, uint8_t* base) {
    ...
    rex::thread::Sleep(std::chrono::milliseconds(1));
    ctx.r3.s64 = 0;
  }
  ```
- `sub_82C45000` is called frequently during frame synchronization. On macOS, `Sleep(1ms)` (`nanosleep`) has timer slack that sleeps **1.5–2.5 ms** per call.
- **Fix:** Replace `rex::thread::Sleep(std::chrono::milliseconds(1))` with `std::this_thread::yield()` (or only sleep `100 us` every 16th call on the same thread) and remove the per-60-calls `REXSYS_INFO` log spam.

### Bottleneck 2B — Write-Watch Unwatch Range Clamping in `PhysicalHeap::TriggerCallbacks` (`src/system/xmemory.cpp:2272-2285`)
- Every frame, the CPU writes dynamic geometry and UI vertices into physical memory (`0xA0000000` / `0xE0000000`), triggering POSIX `SIGBUS` write-watch faults handled by `PhysicalHeap::TriggerCallbacks`.
- By design, when `unwatch_exact_range == false`, `TriggerCallbacks` attempts to unwatch up to **64 system pages (`1 MB` on 16 KB page hosts)** at once (`unwatch_last = std::min(guest_page_first + 64 * pages_per_system_page - 1, ...)`), so a 512 KB dynamic vertex upload only triggers **1 signal fault** instead of **32 signal faults**!
- **However**, look at [`src/system/xmemory.cpp:2270-2283`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/xmemory.cpp#L2270-L2283):
  - `SharedMemory::GlobalWatchCallback` returns `{0, 0xFFFFFFFF}` when `unwatch_exact_range == false`, which leaves the 1 MB unwatch range intact.
  - **Wait:** Look at line 2272 of [`src/system/xmemory.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/xmemory.cpp#L2272):
    ```cpp
    uint32_t unwatch_last =
        unwatch_exact_range ? guest_page_last : (guest_page_first + 64 * pages_per_system_page - 1);
    ```
    In `SharedMemory::MemoryInvalidationCallback` ([`src/graphics/shared_memory.cpp:509`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/shared_memory.cpp#L509)), `SharedMemory` only marks the ranges inside its internal fire-watches as modified when `MemoryInvalidationCallback` is called!
    Wait: look at what `PhysicalHeap::TriggerCallbacks` passes to `callback.first(...)` at [`src/system/xmemory.cpp:2269-2270`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/xmemory.cpp#L2269-L2270):
    ```cpp
    std::pair<uint32_t, uint32_t> callback_unwatch_range = callback.first(
        std::move(global_lock_locked_once), (guest_page_first << page_shift_) + heap_base_,
        ((guest_page_last - guest_page_first + 1) << page_shift_), unwatch_exact_range);
    ```
    Look closely!
    1. `TriggerCallbacks` calls `SharedMemory::MemoryInvalidationCallback` with **ONLY 1 system page (`16 KB`)** (`guest_page_first .. guest_page_last`)!
    2. So `SharedMemory` only un-watches (`UnwatchRange`) **16 KB** in its internal `fire_watches_` list!
    3. Then `TriggerCallbacks` sets `unwatch_last = guest_page_first + 64 * pages_per_system_page - 1` (**1 MB**), and calls `mprotect(..., kReadWrite)` on the entire **1 MB** of host pages (`[unwatch_first, unwatch_last]`)!
    4. **WHAT HAPPENS NEXT?!**
       Because `SharedMemory` was only told that the first **16 KB** faulted, `SharedMemory` STILL thinks the remaining **1008 KB** (`pages 1..63` of that 1 MB) are clean and watched on the GPU!
       AND on the next `IssueDraw` -> `RequestRange`, `SharedMemory` only re-uploads and re-enables write-watch on the **16 KB** page that was reported to `MemoryInvalidationCallback`, leaving the other **1008 KB** unprotected or stale, OR when `SharedMemory` requests a range in those 1008 KB, it thinks `need_callback` is already false!
- **WAIT A SECOND! Read that again!**
  Let's verify [`src/graphics/shared_memory.cpp:497-517`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/shared_memory.cpp#L497-L517) and [`src/system/xmemory.cpp:2268-2337`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/xmemory.cpp#L2268-L2337)!
  In `SharedMemory::GlobalWatchCallback`:
  ```cpp
  if (!exact_range) {
    length = std::min(length, uint32_t(kSystemPageCount - offset_base));
    return std::make_pair<uint32_t, uint32_t>(0, UINT32_MAX);
  }
  ```
  When `SharedMemory` registers `MemoryInvalidationCallback`, it uses `WatchRange` in `SharedMemory`. When `TriggerCallbacks` runs with `unwatch_exact_range == false`, `TriggerCallbacks` unprotects `[unwatch_first, unwatch_last]` (up to 1 MB) in the OS page table (`page_table_[i].current_protect |= kMemoryProtectWrite`), **even though `SharedMemory` only invalidated the single 16 KB page `[guest_page_first, guest_page_last]`!**
  That explains why we had to remove the early-out in `IssueDraw` in Run 039 (`RequestRange` wasn't seeing subsequent pages in the 1 MB range as invalidated by `SharedMemory`!), AND why `IssueDraw` was calling `EnableAccessCallbacks` on every draw call!
  - If `TriggerCallbacks` clamps `unwatch_last` to `guest_page_last` (or notifies `callback.first` of the actual `[unwatch_first, unwatch_last]` range), then `SharedMemory` and `PhysicalHeap` stay 100% synchronized!
  - And once `SharedMemory` and `PhysicalHeap` are 100% synchronized (because `TriggerCallbacks` only unprotects the exact `guest_page_first .. guest_page_last` 16 KB host page that `SharedMemory::MemoryInvalidationCallback` invalidated), **we can restore the fast-path in `VulkanCommandProcessor::IssueDraw` so it does NOT re-scan and re-upload untouched vertex buffers on every single draw call!**

> [!IMPORTANT]
> **Why Framerate Was Low in Run 039:**
> In Run 039, to stop the inventory text from flickering, we removed:
> ```cpp
> if (state.address == vfetch_constant.address && state.size == vfetch_constant.size) {
>   continue;
> }
> ```
> in [`VulkanCommandProcessor::IssueDraw`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp#L4021-L4031).
> Removing that early-out forced `shared_memory()->RequestRange(physical_address, size)` to run **for every vertex buffer binding on every single draw call in the frame** (thousands of times per frame, locking the global critical region mutex every time!).
> **Why did the original early-out cause flickering before?**
> Because in [`PhysicalHeap::TriggerCallbacks`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/xmemory.cpp#L2272), when page `N` faulted, `TriggerCallbacks` only told `SharedMemory::MemoryInvalidationCallback` (which calls `InvalidateVertexBufferResidency`) that page `N` (`16 KB`) was modified — **but then `TriggerCallbacks` unprotected 64 system pages (`1 MB`, pages `N..N+63`) in the OS via `mprotect`!**
> When the CPU subsequently wrote to vertex buffers in pages `N+1 .. N+63`, **NO page fault occurred** (because `TriggerCallbacks` had already unprotected them!), so `SharedMemory::MemoryInvalidationCallback` and `InvalidateVertexBufferResidency` were **NEVER CALLED** for pages `N+1 .. N+63`!
>
> **The True Fix (Solves BOTH Flickering AND Framerate!):**
> 1. In [`PhysicalHeap::TriggerCallbacks`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/xmemory.cpp#L2272), change:
>    ```cpp
>    uint32_t unwatch_last = guest_page_last;
>    ```
>    (or pass the full `[unwatch_first, unwatch_last]` range to `SharedMemory::MemoryInvalidationCallback` so `SharedMemory` invalidates the entire unwatched range!).
> 2. Restore the `if (state.address == vfetch_constant.address && state.size == vfetch_constant.size) continue;` fast-path in [`VulkanCommandProcessor::IssueDraw`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp#L4021-L4031)!
>    Because every unwatched page is now guaranteed to notify `SharedMemory` -> `InvalidateVertexBufferResidency` (which resets `vertex_buffer_states_`), `IssueDraw` will skip `RequestRange` on static vertex buffers (restoring high FPS!) while ALWAYS re-syncing modified dynamic UI/text vertex buffers (keeping zero flicker!).

---

## 5. Step-by-Step Action Plan for the Next Model

### Step 1: Fix the Unwatched Page Desync & Restore `IssueDraw` Fast-Path (Major FPS Boost + Zero Flicker)
1. Open [`src/system/xmemory.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/xmemory.cpp#L2265-L2285).
2. In `PhysicalHeap::TriggerCallbacks`, at line 2272, change:
   ```cpp
   uint32_t unwatch_last =
       unwatch_exact_range ? guest_page_last : (guest_page_first + 64 * pages_per_system_page - 1);
   ```
   to:
   ```cpp
   uint32_t unwatch_last = guest_page_last;
   ```
   *(Why: `callback.first` on lines 2269-2270 was only notified of `[guest_page_first, guest_page_last]`. Unprotecting 64 system pages while only telling `SharedMemory` about 1 system page caused `SharedMemory` and `VulkanCommandProcessor::vertex_buffer_states_` to miss writes to the other 63 system pages!)*
3. Open [`src/graphics/vulkan/command_processor.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp#L4020-L4031).
4. In `VulkanCommandProcessor::IssueDraw`, restore the residency check before `shared_memory()->RequestRange`:
   ```cpp
   VertexBufferState& state = vertex_buffer_states_[register_index];
   if (state.address == vfetch_constant.address && state.size == vfetch_constant.size) {
     continue;
   }
   ```
   Because `InvalidateVertexBufferResidency` resets `vertex_buffer_states_` whenever any watched page faults, and `TriggerCallbacks` no longer silently unprotects extra pages behind `SharedMemory`'s back, static meshes won't call `RequestRange` on every draw call, while dynamic UI text buffers will still invalidate and re-upload on every modification.

### Step 2: Fix the Inventory Menu Freeze (`function_dispatcher.cpp` & `xmemory.cpp`)
1. Open [`src/system/function_dispatcher.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/function_dispatcher.cpp):
   - **Remove the broken `+4`/`-4` fuzzy lookup in `ResolveIndirectFunction` (lines 757–765):**
     C++ virtual base adjustor thunks in *Too Human* are 8 to 16 bytes long and sit immediately adjacent to registered functions. Returning `GetFunction(guest_address + 4)` or `GetFunction(guest_address - 4)` causes calls to unregistered 8-byte thunks to jump into the neighboring function without adjusting `r3` (`this`), corrupting the Lua/UI state!
   - **Remove redundant hardcoded Sections 1–5 in `InvalidFunctionTrap` (lines 140–201):**
     Section 5 (`// 5. Virtual call thunk`) failed whenever a vtable entry pointed to an unregistered adjustor thunk (`fn == &InvalidFunctionTrap`). Letting all thunks run through the unified Section 7 interpreter (which chains up to `s_trap_depth < 6` when `target` is another unregistered thunk) handles vtable-thunk -> adjustor-thunk -> target-function chains cleanly.
   - **Early-out in `InvalidFunctionTrap` if `addr < 0x82000000 || addr >= 0x84000000`:**
     At the top of `InvalidFunctionTrap` (right after logging), if `addr < 0x82000000 || addr >= 0x84000000`, set `ctx.r3.s64 = 0; return;` immediately without attempting to decode instructions from `0x00000000` or heap memory (`0x4123F690`).
2. Open [`src/system/xmemory.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/xmemory.cpp#L554-L579):
   - In `Memory::AccessViolationCallback`, do **not** mark `HeapType::kGuestXex` (`0x80000000..0x9FFFFFFF`) writable when `is_write` is true! Or if a rogue write hits `kGuestXex`, never allow it to overwrite `.rdata` vtables (`0x82000000..0x823FFFFF`).

### Step 3: Remove 1 ms Sleep Stall in `Hook_sub_82C45000` (`runtime.cpp`)
1. Open [`src/system/runtime.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/runtime.cpp#L65-L72).
2. Replace `rex::thread::Sleep(std::chrono::milliseconds(1));` with `rex::thread::MaybeYield();` (or only sleep 1 ms every 64th consecutive call) and reduce log frequency from `cnt % 60 == 0` to `cnt % 5000 == 0`.

### Step 4: Rebuild Dylibs, Sync Patch, and Test Run 040
Run the 3 commands in **Section 1** above and launch `toohuman` to verify both the higher framerate and stable inventory navigation.
