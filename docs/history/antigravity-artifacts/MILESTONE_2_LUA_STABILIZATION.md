# Milestone 2 Achieved: Full UI & Lua Script Stabilization in Run 049

**Date:** October 27, 2026  
**Status:** Milestone 2 Complete – Gameplay & UI Menu System Fully Operational  
**Target:** *Too Human* (Retail XEX2, Title ID `4D5307DE`), statically recompiled ARM64 native on Apple Silicon (macOS) $\to$ Ayn Thor Max (Snapdragon 8 Gen 2 / 8 Elite Android).

---

## 1. Executive Summary

In Run 049, the single biggest gameplay and UI blocker in the project—the **Pause Menu $\to$ Skills Menu Crash (Exit Code 132 / SIGILL)**—has been completely resolved.

### Key Gameplay Validations Confirmed by User:
1. **Skills Menu Fully Functional:** Navigated into the Skills menu, viewed skill trees, and spent skill points successfully.
2. **All Pause Menus Verified:** Tested every other pause menu option (Inventory, Equipment, Status, Settings) with zero crashes, hangs, or graphical corruption.
3. **Clean Session Exit & Return:** Used the in-game "Quit" option from the pause menu, cleanly exiting back to the main splash screen.
4. **Smooth Performance:** Gameplay framerate maintained a steady ~30–35 FPS (`VdSwap rate: 35 swaps / 2s`) with MoltenVK/Vulkan presentation on Apple M3 and uninterrupted audio streaming.

---

## 2. Technical Post-Mortem: Why It Crashed vs. How It Was Fixed

### The Underlying Bug: Unwinding Failure in Recompiled Guest Code
When the user selected "Skills", the game's UI script triggered a minor layout notification:
```
[warning] [sys] [port-lua] protected Lua error (L=0x444402A0): 
[string "SK List Item"]:11: ListItem (Skill0 List Item) must have a List Navigation 2 parents up (as a child of its grand-parent)
```
- In retail *Too Human* on the Xbox 360, this script error was executed inside an enclosing protected call (`lua_pcall` / `luaD_rawrunprotected`).
- Lua raised the error via `luaD_throw` $\to$ `longjmp(errorJmp->b, 1)`.
- However, in ReXGlue's static recompilation, `toohuman_manifest.toml` lacked `setjmp_address` and `longjmp_address` entries. Consequently, CRT `longjmp` (`sub_82A566A0`) was compiled as a standard function that restored registers and **returned to its host caller** rather than performing a true stack unwind!
- Because `longjmp` returned into code compiled with `noreturn` semantics, the caller popped garbage off the stack, corrupting thread registers and leading to the previous Exit Code 132/134 crashes.

### The Solution: Strong Symbol Link-Time Overrides (`port/src/hooks.cpp`)
Because all 479 recompiled translation units declare guest functions as weak symbols (`DEFINE_REX_FUNC` in `toohuman_pch.h`), we implemented strong C++ overrides in `port/src/hooks.cpp`:

1. **Host Exception Unwinding for Guest `setjmp`/`longjmp`:**
   - [`sub_82A566A0`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/src/hooks.cpp#L183) (`longjmp`): When a host catcher is active, throws `GuestLongjmp{buf, val}`.
   - [`sub_82803CF0`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/src/hooks.cpp#L198) (`luaD_rawrunprotected`): Sets up a `JmpCatcherScope(buf)` and executes the guest function inside a `try / catch (const GuestLongjmp&)` block. When caught, it restores the snapshot `PPCContext` and returns `status = 1` (`LUA_ERRRUN`) directly.
2. **Implicit Protected Boundary for Unprotected Script Calls:**
   - [`sub_82804670`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/src/hooks.cpp#L272) (`luaD_call`): If an unprotected script call triggers an error, it intercepts `LuaUnprotected`, closes open upvalues (`luaF_close`), sets the error object (`luaD_seterrorobj`), restores CallInfo, and returns `nil` results cleanly to native C++ callers.
3. **Process Protection:**
   - [`sub_82A4F310`](file:///Users/dangualtieri/Documents/Code%20Projects/too-human/port/src/hooks.cpp#L345) (`exit`): Safely parks or unwinds rather than destroying the process.

---

## 3. Current System State

| Component | Status | Details |
|---|---|---|
| **CPU Execution** | Stable | Native ARM64 recompiled code running without exceptions. |
| **GPU / Vulkan** | Smooth | MoltenVK on Apple M3 running steady ~30–35 FPS; shader cache pre-compiles 6 threads on startup. |
| **Audio (APU)** | Stable | 6-channel XMA decoded audio streaming smoothly without hitching. |
| **Input** | Verified | Native USB Xbox Series controller and keyboard/mouse fully mapped and responsive. |
| **UI & Scripting** | 100% Fixed | All menus, skill upgrades, HUD, and quit/restart cycles verified functional. |

---

## 4. Next Objectives (Phase 1 Completion $\to$ Phase 2 Preparation)

1. **Extended Gameplay Validation (Combat & Level Transitions):**
   - Continue playing beyond the initial combat encounter into Level 1 (World Tree / Hall of Heroes).
   - Test cutscene playback, enemy combat AI, loot drops, and inventory management.
2. **Phase 2 Porting Assessment (Snapdragon 8 Gen 2 / 8 Elite Android):**
   - Review Linux/Android cross-compilation toolchain for ReXGlue runtime (`librexruntime.so` and `librexgpu-xenos.so`).
   - Validate Vulkan driver requirements on Qualcomm Adreno 740 / 830 (Turnip / proprietary driver compatibility).
