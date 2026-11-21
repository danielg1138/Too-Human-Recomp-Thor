# Too Human Static Recompilation — Handoff & Resume Guide

**Date**: October 17, 2026  
**Target Hardware**: Ayn Thor Max (ARM64 Android handheld, Adreno Vulkan)  
**Host Bringup Platform**: macOS (Darwin arm64, Apple Silicon M3)  
**SDK Base**: ReXGlue SDK v0.10.0-dev (Vulkan / MoltenVK backend)  
**Current Milestone**: Milestone 1 — Boot to Title Screen (Nearing completion)

---

## 1. Project Overview & Architecture

This project statically recompiles the retail Xbox 360 title *Too Human* (USA, Title ID `4D5307DE`, XEX2) into native C++ targeting Android and ARM64 platforms.

- **Recompiled Code**: 479 C++ files across 238 translation units in `port/generated/default/`. The binary is linked against the ReXGlue runtime.
- **Runtime Components**:
  - `librexruntime.dylib`: Guest kernel, threading, memory manager, filesystem HLE.
  - `librexgpu-xenos.dylib`: PM4 command processor, microcode translator, Vulkan/MoltenVK renderer.
- **Golden Rule**: **Never recompile the 12-minute C++ game code unless the manifest changes.** All active development and fixes are in the ReXGlue SDK runtime dylibs, which rebuild in **2–3 seconds**.

---

## 2. Directory Layout & Key Paths

| Component | Absolute Path |
|---|---|
| Project Root | `/Users/dangualtieri/Documents/Code Projects/too-human` |
| Extracted Game ISO | `/Users/dangualtieri/Documents/Code Projects/too-human/extracted` |
| Recompiled Port | `/Users/dangualtieri/Documents/Code Projects/too-human/port` |
| Port Build Directory | `/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release` |
| SDK Source Directory | `/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk` |
| SDK Installed Dylibs | `/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/out/install/mac-arm64` |
| SDK Cumulative Patch | `/Users/dangualtieri/Documents/Code Projects/too-human/patches/rexglue-runtime-patches.patch` |
| Diagnostic Logs | `/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release/logs/` |

---

## 3. Current Live Status & Discovery (Run 018)

### What Works:
1. **Full Boot Pipeline**:
   - The engine spawns all 27 guest threads.
   - TLS, CRT, memory heaps, XAM, and input devices initialize cleanly.
   - Metal/MoltenVK creates a 2940x1846 Retina swapchain window.
2. **First 8 Frames Rendered**:
   - Thread 16 successfully renders frames 1 through 8 via `VdSwap`.
   - These frames are completely black (`has_nonzero=false`) because the Unreal Engine 3 startup movie player fades in from black for the intro movies (`sk_valkrye_logo.wmv`, `MSGS_Logo...`, `Dolby...`).

### The Root Cause of the Black Screen Freeze:
1. **Thread 16 Frame Buffer Limiting**:
   - At Frame 8/9, Thread 16 enters `sub_82C46270` (`toohuman_recomp.73.cpp:23771`).
   - It calls method 80 (`sub_82C389A8` in `toohuman_recomp.22.cpp:22758`), which checks `lwz r10, 368(r31)`.
   - Offset `368` holds the count of in-flight frame buffers (max 3). If `*(r31 + 368) >= 3`, it returns `0x8000000A` (`E_PENDING`), and Thread 16 calls `sub_82C45000` (`KeWaitForSingleObject(0x404a9a94)`).
2. **GPU Completion Interrupt Dropped**:
   - `*(r31 + 368)` is decremented and `0x404a9a94` is signaled by GPU completion callback `sub_82C37090` (method 92), inserted into the PM4 stream via `IDirect3DDevice9::InsertCallback` (`sub_82746ED0`).
   - In `sdk/rexglue-sdk/src/graphics/command_processor.cpp`:
     ```cpp
     void CommandProcessor::ExecuteIndirectBuffer(uint32_t ptr, uint32_t count) {
       SCOPE_profile_cpu_f("gpu");
       memory::RingBuffer reader(memory_->TranslatePhysical(ptr), count * sizeof(uint32_t));
       reader.set_write_offset(count * sizeof(uint32_t));
       do {
         if (!ExecutePacket(&reader)) {
           REXGPU_ERROR("**** INDIRECT RINGBUFFER: Failed to execute packet.");
           break; // <--- ABORTS REMAINING BUFFER!
         }
       } while (reader.read_count());
     }
     ```
   - In Run 018, an unexpected packet header triggers:
     - `ExecutePacketType3 overflow (read count 00000028, packet count 00007D28)`
     - `Unimplemented GPU OPCODE: 0x00 COUNT: 1`
   - Because `ExecutePacket` returns `false`, `ExecuteIndirectBuffer` executes `break;` and discards the remainder of the indirect buffer.
   - The fences and completion callbacks later in that buffer are never executed, leaving `*(r31 + 368) >= 3` and Thread 16 permanently blocked on `0x404a9a94`!

---

## 4. Step-by-Step Instructions to Resume

### Step 1: Patch `command_processor.cpp`
Open `/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/src/graphics/command_processor.cpp`:

1. In `ExecuteIndirectBuffer` (around line 652):
   Change:
   ```cpp
     do {
       if (!ExecutePacket(&reader)) {
         REXGPU_ERROR("**** INDIRECT RINGBUFFER: Failed to execute packet.");
         assert_always();
         break;
       }
     } while (reader.read_count());
   ```
   To:
   ```cpp
     do {
       if (!ExecutePacket(&reader)) {
         REXGPU_ERROR("**** INDIRECT RINGBUFFER: Failed to execute packet, advancing 4 bytes.");
         reader.AdvanceRead(sizeof(uint32_t));
       }
     } while (reader.read_count());
   ```

2. In `ExecutePacketType3` (around line 891, `default:` case):
   Change:
   ```cpp
     default:
       REXGPU_INFO("Unimplemented GPU OPCODE: 0x{:02X}\t\tCOUNT: {}\n", opcode, count);
       assert_always();
       reader->AdvanceRead(count * sizeof(uint32_t));
       break;
   ```
   To:
   ```cpp
     default:
       REXGPU_INFO("Unimplemented GPU OPCODE: 0x{:02X}\t\tCOUNT: {}\n", opcode, count);
       reader->AdvanceRead(count * sizeof(uint32_t));
       result = true; // Prevent aborting indirect buffer
       break;
   ```

3. In `ExecutePacketType3` (around line 747, overflow check):
   Change:
   ```cpp
     if (reader->read_count() < count * sizeof(uint32_t)) {
       REXGPU_ERROR("ExecutePacketType3 overflow (read count {:08X}, packet count {:08X})",
                    reader->read_count(), count * sizeof(uint32_t));
       return false;
     }
   ```
   To:
   ```cpp
     if (reader->read_count() < count * sizeof(uint32_t)) {
       REXGPU_ERROR("ExecutePacketType3 overflow (read count {:08X}, packet count {:08X})",
                    reader->read_count(), count * sizeof(uint32_t));
       reader->AdvanceRead(reader->read_count());
       return true; // Consume rest of buffer and resynchronize
     }
   ```

### Step 2: Recompile the Runtime Libraries
Run this command from any terminal:
```bash
SDK_DIR="/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk"
PORT_BUILD="/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release"

cmake --build "$SDK_DIR/out/mac-arm64/Release" --target rexgpu-xenos rexruntime
cmake --install "$SDK_DIR/out/mac-arm64/Release"
cp "$SDK_DIR/out/install/mac-arm64/lib/"*.dylib "$PORT_BUILD/"
```
*(Build time: ~2 to 3 seconds)*

### Step 3: Run the Game and Inspect
```bash
cd "/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release"
./toohuman \
  --game_data_root="/Users/dangualtieri/Documents/Code Projects/too-human/extracted" \
  --user_data_root="/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release/user" \
  --gpu_plugin=xenos \
  > logs/toohuman_resume.log 2>&1
```

### Step 4: Verify Title Screen
- Watch `logs/toohuman_resume.log`: `VdSwap` should advance past frame 8.
- The completion interrupts should unblock Thread 16.
- If intro cutscenes finish or the Start button is triggered, `sub_82C46270` will jump to `loc_82C46C44` -> `loc_82C466AC`, booting into the retail Title Screen menu!

---

## 5. Notes on Moving to Android (Ayn Thor Max)

Once Milestone 1 is verified on the macOS host:
- The Ayn Thor Max runs an ARM64 Android kernel with Qualcomm Snapdragon Adreno 740/750 GPU supporting Vulkan 1.3 natively.
- ReXGlue uses standard CMake cross-compilation with the Android NDK (`CMAKE_TOOLCHAIN_FILE=$ANDROID_NDK/build/cmake/android.toolchain.cmake`, `ANDROID_ABI=arm64-v8a`).
- MoltenVK is replaced by the device's native Adreno `libvulkan.so`.
- All runtime patches in `patches/rexglue-runtime-patches.patch` apply cleanly to the Android target.
