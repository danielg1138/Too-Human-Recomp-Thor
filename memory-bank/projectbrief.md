# Project Brief

**What:** A native port of the Xbox 360 game *Too Human* (USA, Title ID `4D5307DE`), made by static recompilation. The PowerPC executable (`default.xex`) is translated into 479 C++ files by the ReXGlue codegen and linked against the ReXGlue runtime, a Xenia-derived HLE kernel plus a Xenos→Vulkan GPU emulator.

**Target:** Ayn Thor Max Android handheld (Snapdragon 8 Gen 2, Adreno 740, 16 GB RAM, 60/120 Hz panel). Mac M3 is the bring-up and debug host.

**Owner's priorities (decided 2026-11-08):**
1. A stable, responsive **30 FPS** is the minimum. 40 FPS on the 120 Hz panel would be welcome.
2. Performance and thermals beat visual fidelity. Lowering MSAA, cheaper post-processing, and simpler shaders are all approved, once data shows they matter, and always in separate runs from pure performance changes.
3. Regenerating codegen to register interpreter-fallback functions is approved in principle, but **ask first**.
4. Benchmark saves: `docs/history/save_backups/2026-11-08_benchmark_quiet_combat` (primary: idle + nearby combat) and `2026-11-08_combat_on_load`.

**Milestones reached:**
- M1 (Mac): boot → audio → opening cutscene → real-time 3D gameplay → menus without flicker.
- M2: Lua/longjmp stabilization via `port/src/hooks.cpp`.
- Android bring-up: runs on the Thor. Fixes for the audio-worker spin, compiler-thread oversubscription, and ring-buffer spin (Runs 098–101).
- M0/M1 of the 30 FPS plan: benchmark segments plus attribution telemetry (Run 102).
