# Handoff Report: Run 048 Diagnostics & Roadmap for Run 049

**Document Version:** 1.0  
**Date:** October 23, 2026 (Run 048 concluded)  
**Target Binary:** *Too Human* (Retail XEX2, Title ID `4D5307DE`), statically recompiled ARM64 native on Apple Silicon (macOS) $\to$ Ayn Thor Max (Snapdragon 8 Gen 2 / 8 Elite Android).

---

## 1. Executive Summary & Current State

### Achievements in Recent Runs (046 - 048)
1. **Controller Input Verified (USB Xbox Series Controller):**
   - The user connected an Xbox Series controller via USB to macOS.
   - Tested in Run 048; menu navigation and character controls worked smoothly and reliably without input latency or dropping events.
2. **Shader Hitching & Log Spam Completely Eliminated:**
   - Pre-compiling shaders across 6 worker threads using fixed persistent pipeline storage in `pipeline_cache.cpp` solved gameplay frame hitching.
   - Framerate holds steady at ~25-30 FPS with regular presentation swaps (`VdSwap rate: 24-25 swaps/2s`).
   - Fixed `EnsureEventArgsCapacity` in `runtime.cpp` to stop flagging empty event listener arrays, eliminating megabytes of per-frame disk I/O log spam.
3. **Audio Streaming Solid:**
   - Background audio and music stream continuously on APU thread `t6275513` without underruns (`SDLAudioDriver::SubmitFrame #21001 queued_count=2`).

### The Remaining Blocker
- **Crash on Pause Menu $\to$ "Skills" (Exit Code 132 / SIGILL):**
  - When the user presses 'A' on "Skills" in the pause menu, thread T10 triggers a Lua script error.
  - Lua calls `exit(1)`.
  - When CRT `_doexit` was intercepted in `xboxkrnl_rtl.cpp`, returning from `_doexit` corrupted thread T10's stack frames because the calling PowerPC code was compiled with `noreturn` semantics and had no function epilogue.
  - The thread fell through into destroyed stack memory, causing bogus multi-hundred-megabyte heap allocations, corrupt container destructor traversals, and a fatal SIGILL.

---

## 2. In-Depth Root Cause Analysis

### A. The Exit Call Chain
From `toohuman_048.log:5202`:
```
[2026-10-23 22:43:52.237] [warning] [sys] [t6276012] [port] *** INTERCEPTED CRT _doexit on thread T10 from lr=0x82803B40 (exit code r3=2200347112) - preventing process destruction! ***
```

1. **`sub_82803B40` (`toohuman_recomp.0.cpp:12063`):**
   - This is Lua 5.1's `luaG_runerror(lua_State *L, const char *fmt, ...)`.
   - It formats the script error message using `luaO_pushvfstring` and calls `sub_82803A18`.
2. **`sub_82803A18` (`toohuman_recomp.11.cpp:11791`):**
   - This is Lua 5.1's `luaG_errormsg(lua_State *L)`.
   - Checks `L->errorJmp` (offset 80):
     ```cpp
     loc_82803B00:
         ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 80); // L->errorJmp
         ctx.cr6.compare<uint32_t>(ctx.r11.u32, 0, ctx.xer);
         if (ctx.cr6.eq) goto loc_82803B24; // NULL -> UNPROTECTED PANIC
     ```
   - In Too Human, UI button callbacks are executed directly via `lua_call` without an enclosing `lua_pcall`. Therefore, `L->errorJmp == NULL`.
   - Execution jumps to `loc_82803B24`:
     ```cpp
     loc_82803B24:
         ctx.r11.u64 = REX_LOAD_U32(ctx.r31.u32 + 16); // L->l_G (global_State*)
         ctx.r3.u64  = ctx.r31.u64;                    // r3 = L
         ctx.r11.u64 = REX_LOAD_U32(ctx.r11.u32 + 40); // G->panic
         ctx.ctr.u64 = ctx.r11.u64;
         ctx.lr      = 0x82803B38;
         REX_CALL_INDIRECT_FUNC(ctx.ctr.u32);          // calls G->panic(L)
         ctx.r3.s64  = 1;
         ctx.lr      = 0x82803B40;
         sub_82A4F310(ctx, base);                      // exit(1)
     } // NO EPILOGUE! PowerPC compiler omitted lwz r12, -8(r1) / addi r1, r1, 96 / blr
     ```
3. **`sub_82A4F310` (`toohuman_recomp.186.cpp:18302`):**
   - Calls `sub_82A4F1B0` (`_doexit(code, quick=0, retflag=0)`).
4. **`sub_82A4F1B0` (`toohuman_recomp.23.cpp:18365`):**
   - Calls `sub_82A583D0` (`_lock(8)`), which calls `sub_82A58290`, which calls `__imp__RtlEnterCriticalSection(&crt_lock)`.
   - On hardware, if `retflag == 0`, `sub_82A4F1B0` calls `__imp__KeBugCheck(0)` to halt the system.

### B. Why Bypassing `exit(1)` Caused the Cascading Crash
In `xboxkrnl_rtl.cpp:441-450`, the previous implementation set `retflag = 1` and returned `X_STATUS_SUCCESS`.
- Returning from `_doexit` allowed execution to flow:
  `sub_82A4F1B0` $\to$ `sub_82A4F310` $\to$ line 11958 of `sub_82803A18`.
- Because `sub_82803A18` has **no epilogue**, `r1` (guest stack pointer) remained decremented by 96 bytes, `r31` was not restored, and `lr` was not loaded from the stack.
- The C++ host caller popped garbage off the stack. Thread T10 then executed broken stack frames, trying to allocate `0x76010000` bytes (endian-flipped `0x00000176 = 374` bytes), looping over garbage pointers in `sub_82996BF8`, and dying with SIGILL.

### C. Why `function_dispatcher_->SetFunction()` Did Not Hook `sub_82803A18`
- Calls to `sub_82803A18(ctx, base)` and `sub_82803B40(ctx, base)` across the 479 recompiled C++ files are **direct function calls**, not indirect calls (`REX_CALL_INDIRECT_FUNC`).
- Direct function calls resolve at link-time directly to the weak symbol `sub_82803A18` in the main executable.
- On macOS (Mach-O two-level namespace), dynamic libraries cannot override weak symbols defined in the main executable without runtime interposing (`DYLD_INTERPOSE`).
- `function_dispatcher_->SetFunction()` only modifies the indirect call jump table (`REX_LOOKUP_FUNC`), so direct calls completely bypassed the hook!

### D. Why the Guest Stack Dumper Was Silent in Run 048
In `xboxkrnl_rtl.cpp:407`:
```cpp
uint32_t cur_sp = ctx.r1.u32 + 112;
for (int f = 0; f < 10 && cur_sp >= 0x10000 && cur_sp < 0x30000000; ++f) { ... }
```
- The check enforced `cur_sp < 0x30000000`.
- On Xbox 360 / rexglue, guest thread stacks live in high virtual memory (`0x70000000 - 0x7EFFFFFF`). Thread T10's stack is at `0x70047000`.
- Because `0x70047000 >= 0x30000000`, the loop exited on the very first check without logging anything!
- Changing `0x30000000` to `0x80000000` immediately allows full stack traces to be logged.

---

## 3. Actionable Solution for Run 049

### Step 1: Fix `xboxkrnl_rtl.cpp` (`_doexit` Handler)
Modify `sdk/rexglue-sdk/src/kernel/xboxkrnl/xboxkrnl_rtl.cpp:392-454`:

1. **Fix Stack Walker Bounds:**
   Change `cur_sp < 0x30000000` to `cur_sp < 0x80000000`.
2. **Extract the Lua Error Message:**
   In `sub_82803A18`, `r31` is saved at `sp + 80`. That is `lua_State* L`.
   Read `L->top` from `*(uint32_t*)(L + 8)`.
   The error message `TValue` is at `L->top - 16`. If type is string (4), read `const char* str = ((TString*)val)->str` and log it!
3. **DO NOT RETURN into `sub_82A4F1B0`:**
   Instead, release the CRT critical section lock so other threads don't deadlock:
   ```cpp
   // Release crt_lock if acquired
   RtlLeaveCriticalSection_entry(critical_section_address);
   ```
   Then cleanly suspend or terminate thread T10:
   ```cpp
   REXSYS_ERROR("[port] Safely suspending thread T{} to prevent corrupt exit fallthrough", tid);
   rex::thread::Sleep(rex::chrono::Duration::kForever);
   ```
   *Result:* The main game loop and audio/video threads stay 100% alive, and the exact Lua error string is logged!

### Step 2: Intercept the Lua Panic Indirect Call
In `toohuman_recomp.11.cpp:11951`:
`REX_CALL_INDIRECT_FUNC(ctx.ctr.u32)` is called with `ctx.lr == 0x82803B38`.
In `function_dispatcher.cpp:696` (`ResolveIndirectFunction`):
If `ctx.lr == 0x82803B38`:
- Intercept the call.
- Extract `L = ctx.r3.u32`.
- Log the Lua error string.

---

## 4. Build, Synchronize & Run Workflow

### 1. Build the Updated Runtime
```bash
cmake --build "/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/out/build/mac-arm64" --target rexruntime -j8
```

### 2. Deploy the Dylib to the App Directory
```bash
cp "/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk/out/mac-arm64/Release/librexruntime.dylib" \
   "/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release/librexruntime.dylib"
```

### 3. Synchronize Git Diff & Patch File
Always keep `patches/rexglue-runtime-patches.patch` in sync:
```bash
git -C "/Users/dangualtieri/Documents/Code Projects/too-human/sdk/rexglue-sdk" diff > "/Users/dangualtieri/Documents/Code Projects/too-human/patches/rexglue-runtime-patches.patch"
```

### 4. Launch Run 049
```bash
cd "/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release"
./toohuman --config="toohuman.toml" --game_data_root="extracted" --user_data_root="user" --log_file="logs/toohuman_049.log"
```

---

## 5. Summary of Architecture Rules & Constraints
1. **Never Recompile the 479 C++ Code Units:**
   - `port/generated/default/toohuman_recomp.*.cpp` and `toohuman_pch.h` are static.
   - All runtime adjustments must live in `sdk/rexglue-sdk` (`librexruntime.dylib`).
2. **Always Launch with Full Flags:**
   - `--config="toohuman.toml" --game_data_root="extracted" --user_data_root="user" --log_file="logs/toohuman_XXX.log"`
3. **Always Keep `patches/rexglue-runtime-patches.patch` Synchronized.**

---

## 6. Review Corrections (added after independent review, Oct 23 23:00)

Verified correct: the fallthrough mechanism (`sub_82803A18` has no epilogue after `exit(1)`), the `luaG_runerror` → `luaG_errormsg` → `exit` chain, and that the patch file matches the SDK working tree.

The plan in Section 3 had four problems:

1. **Step 2 doesn't work as written.** `REX_CALL_INDIRECT_FUNC` only calls `ResolveIndirectFunction` when the table entry is **null**. `G->panic` is a registered function, so a check on `ctx.lr == 0x82803B38` inside `ResolveIndirectFunction` would never run. Instead: read `G->panic` (`*(*(L+16)+40)`) once, then `SetFunction` on *that* address (indirect calls do use the table).
2. **"Release the CRT lock" is wrong.** The intercept runs at the top of `RtlEnterCriticalSection_entry`, before the lock is taken. Don't acquire it, and don't call Leave.
3. **"Game stays alive" is an untested guess.** `VdSwap` is called from host thread `t6276104`, not T10, so rendering is on a different thread. But T10 (`ExCreateThread start=8296CEA8`) runs the UI Lua and may be the game-logic thread, and the renderer may wait on it. Expect a clean **freeze** rather than a running game. Parking the thread is a way to diagnose, not a fix.
4. **Lua layout is assumed.** Check `sizeof(TValue)`: it's 16 if `lua_Number` is double, 8 if the game uses float. Read the type at the candidate offsets and only print when `tt == 4` (string). The `TString` string data starts at +16.

### The bigger finding: most runtime.cpp hooks are partly or fully bypassed
`FunctionDispatcher::SetFunction` only redirects **indirect** calls. Number of generated files that make direct calls to each hooked function:

| Hook | Direct-call files | Effect |
|---|---|---|
| 82809AE8 (luaD_throw logger) | 32 | mostly bypassed |
| 82A4F310 (exit guard) | 7 | mostly bypassed |
| 8279C800, 82809A50 | 5 each | partly bypassed |
| 82A4F138 | 2 | partly bypassed |
| 82996BF8, 82796E80, 82A051C0 | 1 each | partly bypassed |
| 82803A18, 82803B40 | many | bypassed (confirmed in Run 048) |
| 824D4260, 82797AC0/AD8, 82C389A8, 82C45000 | 0 | effective |

**Better way to hook:** `toohuman_pch.h` deliberately makes every `sub_XXXX` a *weak* symbol so it can be overridden. A *strong* definition (`REX_HOOK_RAW(sub_82803A18)` from `rex/hook.h`) in a new file such as `port/src/hooks.cpp`, added to `TOOHUMAN_SOURCES` in `port/CMakeLists.txt`, replaces the function for **all** direct calls at link time. That means compiling one small file and relinking, with no changes to the 479 generated files, so it stays within the constraint. The original body can still be called through `__imp__sub_82803A18`.

### Revised next steps (Run 049)
1. Add `port/src/hooks.cpp` with a strong `sub_82803A18`. Log the Lua error string and a guest backtrace (stack bound `< 0x80000000`). **Recovery:** if `L->errorJmp != 0`, call `__imp__` (normal `longjmp` path). If it is NULL, *don't* call exit. Instead, unwind to the nearest guest `lua_call`/script-dispatch frame. If that turns out to be too hard, park the thread as a fallback.
2. Move the hooks that matter (`82A4F310`, `82996BF8`, `82809AE8`) to strong overrides as well.
3. **The real goal is the error message.** The Lua error is almost certainly a side effect of a port bug (a stubbed XAM/profile/content API, a missing asset, or a mistranslated function). Once the message is captured, track down that root cause rather than suppressing the error.

---

## 7. Research Findings (Oct 23 23:06, verified against the generated code)

**Root cause, and it affects the whole system: guest `setjmp`/`longjmp` are broken.**
- Guest `setjmp` = `0x82EC5460`, guest `longjmp` = `0x82A566A0`. The manifest sets neither `setjmp_address` nor `longjmp_address`, so codegen translated them instruction by instruction. `longjmp` restores registers, then just *returns* to its host caller instead of unwinding. **Any** Lua error, even one inside `pcall`, will therefore corrupt the thread. Four non-Lua functions also use setjmp: `82B2C118`, `82BEDEE0`, `82BED910`, `82B2BFB8`.

**Lua build layout (modified Lua 5.1, float numbers):**
- `TValue` = 8 bytes: `tt` (u32) at +0, value at +4. String `tt`=4; `TString` text at +16, len at +12. *(The old runtime.cpp reader assumed tt at +4, which is wrong.)*
- `lua_State`: top +8, base +12, l_G +16, ci +20, stack +28, base_ci +40, nCcalls (u16) +46, allowhook (u8) +49, errorJmp +80, errfunc +84. `G->panic` = `*(l_G+40)`. `CallInfo.base` at +0.
- `lua_longjmp`: previous +0, jmp_buf +16, status +1360.

**Function map:**
| Addr | Function |
|---|---|
| 82803CF0 | luaD_rawrunprotected (only Lua user of setjmp) |
| 828022C8 | lua_pcall (luaD_pcall inlined) |
| 828048F8 | lua_resume |
| 82804670 | luaD_call(L, func, nresults) |
| 82803A18 | luaG_errormsg (luaD_throw inlined → longjmp or panic+exit) |
| 82803B40 | luaG_runerror |
| 828096C8 | luaF_close(L, level) |
| 82803C48 | luaD_seterrorobj(L, status, oldtop) |
| 82803D70 | restore_stack_limit(L) |
| 82809AE8 / 82809A50 | Lua **lexer** error paths (previously mislabeled luaD_throw / panic) |

**Other:** `VdSwap` runs on host thread t6276104, not T10.

### Implementation plan (being carried out)
`port/src/hooks.cpp`, using strong overrides of the weak `sub_*` symbols:
1. `sub_82A566A0` (longjmp): if this thread has a registered catcher for the buffer, throw a C++ `GuestLongjmp`. Otherwise log and fall back to the original.
2. `sub_82803CF0` (rawrunprotected): host reimplementation. Link a guest `lua_longjmp` into `L->errorJmp`, call `f` inside try/catch, restore the PPCContext snapshot when it catches, and return the status.
3. `sub_82803A18` (errormsg): log the message plus host/guest backtraces. If errorJmp ≠ 0, run the original (which longjmps, i.e. throws). If NULL, throw `LuaUnprotected`, caught by the outermost `sub_82804670` (luaD_call) wrapper, which does a pcall-style restore (luaF_close, seterrorobj, nCcalls/ci/base/allowhook, restore_stack_limit, nil results).
4. `sub_82A4F310` (exit): throw `LuaUnprotected` if a catcher exists. Otherwise log and park the thread.
5. Remove the runtime.cpp SetFunction hooks these replace (82803A18, 82803B40, 82809A50, 82809AE8, 82A4F310).

---

## 8. Implementation Status (Oct 27 18:20) — DONE, ready for Run 049

- **`port/src/hooks.cpp`** (new; added to `TOOHUMAN_SOURCES`): strong overrides of `sub_82A566A0` (longjmp → C++ throw), `sub_82803CF0` (rawrunprotected, host try/catch), `sub_82803A18` (errormsg: log + throw/park), `sub_82804670` (luaD_call: implicit pcall boundary for unprotected errors), and `sub_82A4F310` (exit: throw or park). Log tags: `[port-lua]`, `[port-sjlj]`, `[port-exit]`.
- **runtime.cpp:** the legacy SetFunction hooks for 82809A50, 82809AE8, 82A4F310, 82803B40 and 82803A18 are disabled with `kLegacyLuaHooks = false`. **xboxkrnl_rtl.cpp:** stack-walk bound raised to `0xE0000000`. Dylib rebuilt and deployed; patch file synced.

> [!WARNING]
> **Do NOT run `ninja`/`cmake --build` in `port/out/build/mac-arm64-release`.** `toohuman_manifest.toml` has a timestamp 0.8 s newer than `generated/default/codegen.build.stamp`, so Ninja will **re-run codegen and recompile all 479 TUs**. Instead, rebuild the exe by hand:
> ```bash
> cd port/out/build/mac-arm64-release
> ninja -t commands CMakeFiles/toohuman.dir/src/hooks.cpp.o | tail -n 1 > /tmp/compile_hooks.sh
> ninja -t commands toohuman | tail -n 1 > /tmp/link.sh
> sh /tmp/compile_hooks.sh && sh /tmp/link.sh
> ```
> Backup of the previous exe: `toohuman.pre-hooks.bak`.
