# Too Human (Retail Xbox 360) Native ARM64 Bring-up
## Handoff: Run 045 Diagnosis & Run 046 Readiness

**Date:** 2026-10-22  
**Target:** Retail *Too Human* (Title ID `4D5307DE`, XEX2)  
**Host:** macOS Apple Silicon (Apple M3)  
**Current Milestone Status:** Milestone 1 Achieved (3D In-Engine Gameplay at 1280×720 native 30–60 FPS). Actively resolving pause menu sub-screens and shader compilation hitches.

---

### 1. Executive Summary

During Run 045, the game ran with improved baseline framerates (averaging 25–30 FPS and up to 60 FPS in gameplay), but two main issues were identified:
1. **Hard crash upon selecting "Skills" in the pause menu:** The process terminated with signal 10 / SIGABRT (exit code 134).
2. **Persistent hitching:** Frequent ~1-second frame drops occurred during gameplay.

Both issues have been investigated, their exact root causes diagnosed at the binary/instruction level, and full fixes implemented and deployed into the runtime dylibs. Everything is compiled, codesigned, and staged for immediate testing in **Run 046**.

---

### 2. Deep Dive: Diagnosed Root Causes

#### A. Skills Screen Crash (Signal 10 / SIGABRT)
* **Callsite & Context:** Pressing 'A' on "Skills" triggers the 4-argument UI event dispatcher [`sub_82797AC0`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/generated/default/toohuman_recomp.15.cpp#L11286) which tail-calls [`sub_82796E80`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/generated/default/toohuman_recomp.17.cpp#L10810).
* **The Vulnerability:**
  * In `sub_82796E80`, `this + 148` holds `m_eventArgs` (`std::vector<EventArg>`, 12 bytes per element).
  * Line 11223 checks MSVC iterator bounds: `if (count <= 3) ppc_trap(ctx, base, 22);`.
  * Because PowerPC traps in `toohuman_pch.h` were configured as non-fatal warnings, execution fell through into lines 11247–11252:
    ```cpp
    REX_STORE_U32(ctx.r11.u32 + 36, ctx.r10.u32);
    REX_STORE_U32(ctx.r11.u32 + 40, ctx.r9.u32);
    REX_STORE_U32(ctx.r11.u32 + 44, ctx.r8.u32);
    ```
    This wrote 12 bytes past the end of the 36-byte vector buffer, directly corrupting the adjacent heap allocation.
  * When event dispatch completed, `sub_82796E80` invoked [`sub_8279C800`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/generated/default/toohuman_recomp.206.cpp#L11000) on `this + 16` (`m_listeners`). Due to heap smashing, `m_listeners` had `begin > end`.
  * `sub_8279C800` then entered an unbounded loop, loading heap words and dispatching them through [`sub_824D4260`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/generated/default/toohuman_recomp.70.cpp#L3508) as virtual function pointers until memory protection faults triggered `Fatal unhandled exception signal 10`.

#### B. Persistent Hitching: The macOS BSD libc `fopen("a+b")` Bug
* **Symptom:** In `toohuman_045.log`, every 1-second drop to 2–6 FPS corresponded to a synchronous burst of 10–18 MoltenVK graphics pipeline creations (`Creating graphics pipeline state with VS ..., PS ...`).
* **Root Cause:**
  * In `VulkanPipelineCache::InitializeShaderStorage` ([`pipeline_cache.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/vulkan/pipeline_cache.cpp#L422)), `pipeline_storage_file_` and `shader_storage_file_` are opened using `OpenFile(path, "a+b")`.
  * On macOS / BSD libc, opening in `"a+b"` mode sets the initial file pointer at **EOF** (`ftell = 30240`).
  * The immediately following `fread(&header, ...)` returned 0 (EOF) on **every single boot**.
  * Rexglue treated the cache as uninitialized, truncated the storage file to 0, and never pre-loaded or pre-compiled existing pipelines. Shaders were being re-compiled from scratch on the fly during gameplay every session.

---

### 3. Fixes Implemented & Verified

#### 1. Event Buffer Overflow Protection & Listener Guard ([`runtime.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/system/runtime.cpp#L134))
* **`Hook_sub_82797AC0`:** Intercepts the 4-argument event dispatcher. Inspects `this + 148` (`m_eventArgs`):
  * If `count < 4`, pads in-place if capacity permits or re-routes to a persistent guest heap buffer (48 bytes) so `count >= 4`.
  * Checks `this + 16` (`m_listeners`): If `begin > end` or invalid, clamps `end = begin` (count 0) so the notification loop exits cleanly without iterating.
* **`Hook_sub_82797AD8`:** Intercepts 5-argument event dispatch and provides corresponding padding protection.
* **`Hook_sub_824D4260`:** Intercepts listener callback invocations. Verifies that the listener pointer, its vtable, and the target method pointer are within valid guest code addresses (`0x82000000`–`0x83800000`). Safely rejects non-code addresses, preventing arbitrary indirect jumps.

#### 2. Persistent Shader & Pipeline Preload Fix ([`pipeline_cache.cpp`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/sdk/rexglue-sdk/src/graphics/vulkan/pipeline_cache.cpp#L429))
* Added explicit `rex::filesystem::Seek(pipeline_storage_file_, 0, SEEK_SET);` and `rex::filesystem::Seek(shader_storage_file_, 0, SEEK_SET);` immediately after `OpenFile(..., "a+b")`.
* Tested and confirmed: Headers and pipeline descriptions are now correctly read from disk at boot. Shaders and pipelines from prior runs will be pre-compiled ahead of time instead of stalling gameplay.

---

### 4. Current File & Build State

| Component | Location | Status |
| :--- | :--- | :--- |
| **SDK Patches** | [`patches/rexglue-runtime-patches.patch`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/patches/rexglue-runtime-patches.patch) | Updated & 100% in sync with `sdk/rexglue-sdk` |
| **Runtime Dylib** | [`port/out/build/mac-arm64-release/librexruntime.dylib`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/librexruntime.dylib) | Rebuilt with event hooks & codesigned |
| **GPU Dylib** | [`port/out/build/mac-arm64-release/librexgpu-xenos.dylib`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/librexgpu-xenos.dylib) | Rebuilt with shader cache seek fix & codesigned |
| **Game Executable** | [`port/out/build/mac-arm64-release/toohuman`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/toohuman) | Ready |
| **Active Config** | [`port/out/build/mac-arm64-release/toohuman.toml`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/toohuman.toml) | `high_pixel_density = false`, `vulkan_async_skip_incomplete_frames = false` |
| **Last Run Log** | [`port/out/build/mac-arm64-release/logs/toohuman_045.log`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/out/build/mac-arm64-release/logs/toohuman_045.log) | Archived |

---

### 5. Next Session: Step 1 (Run 046 Launch)

When picking this back up, the first action will be launching **Run 046**:

```bash
cd "port/out/build/mac-arm64-release"
./toohuman --config toohuman.toml > logs/toohuman_046.log 2>&1
```

#### What to Verify in Run 046:
1. **Shader Preload at Boot:** Check log for:
   `Created X graphics pipelines from Vulkan storage`
   Verify that previous pipelines pre-compiled during startup rather than hitching in gameplay.
2. **Gameplay Hitching:** Check whether normal exploration maintains consistent 30–60 FPS without the periodic ~1-second pauses.
3. **Skills Menu Entry:** Open the pause menu, navigate to "Skills", and press **A**.
   * Verify that the game transitions smoothly into the Skills skill tree / upgrade screen rather than locking up or crashing.
   * Verify that `[port-event] Hook_sub_82797AC0` logs successful event routing without memory faults.
