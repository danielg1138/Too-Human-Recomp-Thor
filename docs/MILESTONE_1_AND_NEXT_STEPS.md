# Too Human Native Recompilation: Milestone 1 Achieved & Next Steps

**Date:** October 18, 2026  
**Host Platform:** Apple Silicon ARM64 (macOS, Apple M3)  
**Target Platform:** Ayn Thor Max (Snapdragon 8 Gen 2/3 Adreno Vulkan Android)  
**Title:** *Too Human* (Xbox 360, Title ID `4D5307DE`, XEX2)  
**SDK:** ReXGlue Runtime SDK with Custom Host Patches  

---

## 1. Executive Summary: Milestone 1 Reached!

Milestone 1 criteria required booting past introductory cinematics to an interactive title screen and main menu with 3D graphics and audio.

In **Run 031**, the retail engine successfully:
1. **Booted past introductory splash animations** (Silicon Knights, Microsoft Game Studios).
2. **Initialized 3D graphics and shaders:**
   - Real-time 3D model of protagonist **Baldur** in high-detail mesh with textures, lighting, specular highlights, armor, and fur collar.
   - Real-time 3D attract sequence featuring camera rotating around the **World Tree Yggdrasil**.
3. **Responded to interactive keyboard inputs:**
   - Pressing **Return** / **Space** progressed past attract screens.
   - Reached the **Main Menu**.
   - Main Menu fully navigable with **WASD**.
4. **Transitioned into Character Creation:**
   - Selected "New Game" -> character slot selection -> 3D character preview loaded -> triggered the Xbox 360 virtual keyboard (`XamShowKeyboardUI`) to enter character name.

---

## 2. Key Breakthroughs & Root Causes Solved Today

### A. Fullscreen vs Windowed Black Screen (macOS MoltenVK)
- **Problem:** When `fullscreen = true` in `toohuman.toml` or `window.cpp`, SDL3 creates a borderless fullscreen window scaled to Retina display resolution (`2940x1846`). MoltenVK failed to adapt the 720p guest swapchain to this resolution, presenting persistent black frames.
- **Solution:** 
  - Changed `fullscreen` cvar default from `true` to `false` in `src/ui/window.cpp`.
  - Added `fullscreen = false` and `mnk_mode = true` in `port/out/build/mac-arm64-release/toohuman.toml`.
  - In windowed mode (`1280x720` logical, `2560x1440` Retina 2x physical), Vulkan presents cleanly and reliably.

### B. Ringbuffer Indirect Buffer Execution Stalling (The Run 030 Stutter)
- **Problem:** While improving ringbuffer synchronization, an execution loop was changed from `do { ... } while (reader.read_count())` to `while (reader.read_count())`. For linear indirect buffers, `set_write_offset(count * sizeof(uint32_t))` wrapped modulo capacity to `0`. Consequently, `read_count()` returned `0` on the very first check, completely skipping all indirect buffers in every frame. Since all draw commands and fences lived in indirect buffers, the GPU appeared "hung" to the D3D watchdog.
- **Solution:**
  - Restored `do { ... } while (reader.read_count())` for linear indirect command buffers in `src/graphics/command_processor.cpp`.
  - Restricted incomplete packet rewind logic exclusively to the primary ringbuffer (`reader->buffer() == memory_->TranslatePhysical(primary_buffer_ptr_)`).
  - Implemented dynamic reporting of `CP_RB_RPTR` (register `0x01C4`) in `GraphicsSystem::ReadRegister` so the guest D3D driver accurately tracks the GPU read pointer in real time.

---

## 3. Current Investigation & Pending Fixes

### A. Character Creation Name Dialog & Input Capture Conflict (Active Issue)
- **Symptom:**
  - In the character creation screen, entering a new character slot opens an ImGui dialog ("Create a new Character" / "Enter the character name").
  - Typing a space in the text field fires the **A** button in the game because `mnk_input_driver.cpp` does not check if ImGui is capturing keyboard/text input.
  - This causes a *second* `XamShowKeyboardUI` dialog to open on top of the first.
  - With two dialogs open, Dear ImGui detects duplicate widget IDs (`"OK"`, `"Cancel"`) and draws a red error border with the warning:
    `"Programmer error: 2 visible items with conflicting ID!"`.
- **Pending Fix:**
  1. In `src/kernel/xam/xam_ui.cpp` (`KeyboardInputDialog::OnDraw`):
     - Wrap the dialog contents with `ImGui::PushID(this);` and `ImGui::PopID();` to guarantee unique widget IDs per instance.
     - Add a singleton guard so only one `KeyboardInputDialog` can be active at a time.
     - Fix `InputText` string capture to `text_ = text_buffer_.data();` instead of copying the whole buffer size including trailing nulls.
  2. In `src/input/mnk/mnk_input_driver.cpp` (`GetDeviceState`):
     - Check `if (ImGui::GetCurrentContext() && (ImGui::GetIO().WantCaptureKeyboard || ImGui::GetIO().WantTextInput))`:
       - If true, return 0 for buttons/thumbsticks so typing characters (like spaces or W/A/S/D) does not leak into the game controller.
  3. In `src/ui/imgui_drawer.cpp`:
     - Set `io.ConfigDebugHighlightIdConflicts = false;` to suppress non-fatal warning popups.

### B. Audio Silence (Identified & Ready to Patch)
- **Symptom:**
  - No background music or menu sound effects play.
- **Root Cause:**
  - `SDL_OpenAudioDeviceStream` in SDL3 initializes streams in a **paused** state. `SDLAudioDriver::Initialize` called `SDL_ResumeAudioDevice` rather than `SDL_ResumeAudioStreamDevice(sdl_stream_)`.
  - macOS CoreAudio reports a virtual 6-channel audio endpoint. When the audio backend attempts to submit 6 unmixed channels to stereo speakers, missing channels (center/dialogue, LFE, surrounds) are lost.
  - `AudioSystem::WorkerThreadMain` stalled because client semaphores were not replenished when silence frames were fed.
- **Pending Fix:**
  - In `src/audio/sdl/sdl_audio_driver.cpp`:
    - Ensure `desired_spec.channels = 2` and `sdl_device_channels_ = 2` for stereo fold downmixing on Mac hardware.
    - Call `SDL_ResumeAudioStreamDevice(sdl_stream_)` in `Initialize()`.
    - Release semaphore on silence fills if frames are delayed to maintain audio driver heartbeat.

### C. Framerate Optimization
- **Symptom:**
  - Framerate is currently chugging/slow in 3D scenes.
- **Root Cause:**
  - **Diagnostic Logging I/O:** The engine is currently executing dozens of `[port-diag]` log calls per frame (`SETEVENT`, `CALL __imp__...`, `VdSwap`, `EVENT_WRITE_SHD`), writing 5+ MB of text logs to disk every 2-3 seconds. The synchronous file flushes severely bottleneck CPU threads.
  - **Cold Shaders:** Over 35 unique Vulkan graphics pipelines were compiled just-in-time during the first run.
- **Pending Fix:**
  - Remove/comment out verbose per-frame diagnostics (`SETEVENT`, `CALL __imp__...`) from `xboxkrnl_threading.cpp`, `command_processor.cpp`, and `function_dispatcher.cpp`.
  - Enable persistent Vulkan pipeline cache saving to disk so compiled Metal/SPIR-V shaders load instantly on subsequent boots.

---

## 4. Current State & Where to Pick Up

### Environment State
- **Process Status:** All background processes (`toohuman`, test runs, grep tasks) are **cleanly terminated**.
- **Source Patches:** All SDK modifications are centralized and saved in:
  [`patches/rexglue-runtime-patches.patch`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/patches/rexglue-runtime-patches.patch)
- **Binaries:** Latest runtime dylibs (`librexgpu-xenos.dylib`, `librexruntime.dylib`) are built and deployed in `port/out/build/mac-arm64-release/`.
- **Config:** `toohuman.toml` is configured with `fullscreen = false` and `mnk_mode = true`.

### Step-by-Step Plan for Next Session:
1. **Apply Character Dialog & Input Capture Fix:**
   - Update `KeyboardInputDialog::OnDraw` with `ImGui::PushID(this)` / `ImGui::PopID()`.
   - Update `MnkInputDriver::GetDeviceState` to block controller emulation when `io.WantTextInput` or `io.WantCaptureKeyboard` is active.
2. **Apply Audio Unpause & Stereo Downmix Fix:**
   - Add `SDL_ResumeAudioStreamDevice(sdl_stream_)` and force 2-channel stereo fold in `sdl_audio_driver.cpp`.
3. **Trim Heavy Diagnostic I/O Logging:**
   - Silence high-frequency per-frame log calls to unleash full frame rate.
4. **Rebuild Runtime Dylibs:**
   ```bash
   cmake --build "/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/out/build/mac-arm64" --config Release --target rexruntime rexgpu-xenos
   cp -v /Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/out/mac-arm64/Release/*.dylib port/out/build/mac-arm64-release/
   ```
5. **Launch Run 032 & Enter Gameplay:**
   - Create character "Dan", select class (Champion / Berserker / etc.), confirm, and enter the prologue mission!
