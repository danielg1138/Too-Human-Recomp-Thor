// toohuman - port-side function overrides
//
// Every recompiled guest function `sub_XXXXXXXX` is emitted as a *weak* symbol
// (see generated/default/toohuman_pch.h, DEFINE_REX_FUNC). A strong definition
// here replaces it at link time for ALL callers -- direct C++ calls from the
// generated translation units as well as the indirect-dispatch table -- while
// the original body stays reachable as `__imp__sub_XXXXXXXX`. Unlike
// FunctionDispatcher::SetFunction (indirect calls only), this cannot be
// bypassed. The generated sources are not modified or recompiled.
//
// Contents:
//   1. Guest setjmp/longjmp emulation for Lua (the codegen manifest does not
//      configure setjmp_address/longjmp_address, so the guest CRT longjmp at
//      0x82A566A0 is a literal translation that "returns" into noreturn code).
//   2. Lua error diagnostics + recovery for unprotected errors (lua_call with
//      no enclosing pcall), which would otherwise call panic + exit(1).
//   3. Guest exit() guard.
//
// Lua layout notes (Too Human ships a modified Lua 5.1 with float numbers):
//   TValue    : 8 bytes, tt (u32) @+0, value @+4.  LUA_TSTRING = 4.
//   TString   : len @+12, chars @+16.
//   lua_State : top @+8, base @+12, l_G @+16, ci @+20, stack @+28,
//               base_ci @+40, nCcalls (u16) @+46, allowhook (u8) @+49,
//               errorJmp @+80, errfunc @+84.   CallInfo.base @+0.
//   lua_longjmp: previous @+0, jmp_buf @+16, status @+1360.
//   Status codes: ERRRUN = 1, ERRSYNTAX = 3, ERRMEM = 4, ERRERR = 5.

#include <dlfcn.h>
#if !defined(__ANDROID__)
#include <execinfo.h>
#endif

#include <chrono>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
#include <atomic>
#include <thread>

#include <fmt/format.h>

#include <rex/logging.h>
#include <rex/ppc/context.h>
#include <rex/ppc/func.h>
#include <rex/thread.h>

// Original (always-unhooked) bodies emitted by the recompiler.
extern "C" REX_FUNC(__imp__sub_82A566A0);  // CRT longjmp
extern "C" REX_FUNC(__imp__sub_82803A18);  // luaG_errormsg
extern "C" REX_FUNC(__imp__sub_82804670);  // luaD_call
extern "C" REX_FUNC(__imp__sub_828096C8);  // luaF_close(L, level)
extern "C" REX_FUNC(__imp__sub_82803C48);  // luaD_seterrorobj(L, status, oldtop)
extern "C" REX_FUNC(__imp__sub_82803D70);  // restore_stack_limit(L)

namespace {

constexpr uint32_t kLuaErrRun = 1;

// ---------------------------------------------------------------------------
// Guest memory helpers (big-endian)
// ---------------------------------------------------------------------------
inline bool GuestPtrOk(uint32_t a) { return a >= 0x10000 && a < 0xE0000000; }
inline uint32_t Ld32(uint8_t* base, uint32_t a) {
  uint32_t v;
  std::memcpy(&v, base + a, 4);
  return __builtin_bswap32(v);
}
inline uint16_t Ld16(uint8_t* base, uint32_t a) {
  uint16_t v;
  std::memcpy(&v, base + a, 2);
  return __builtin_bswap16(v);
}
inline uint8_t Ld8(uint8_t* base, uint32_t a) { return base[a]; }
inline void St32(uint8_t* base, uint32_t a, uint32_t v) {
  v = __builtin_bswap32(v);
  std::memcpy(base + a, &v, 4);
}
inline void St16(uint8_t* base, uint32_t a, uint16_t v) {
  v = __builtin_bswap16(v);
  std::memcpy(base + a, &v, 2);
}
inline void St8(uint8_t* base, uint32_t a, uint8_t v) { base[a] = v; }

// ---------------------------------------------------------------------------
// Host exception types used to unwind recompiled frames
// ---------------------------------------------------------------------------
struct GuestLongjmp {
  uint32_t buf;
  int32_t val;
};
struct LuaUnprotected {
  uint32_t L;
};

// jmp_buf guest addresses that have a live host catcher on this thread.
thread_local std::vector<uint32_t> t_jmp_catchers;
// True while an outermost unprotected luaD_call catcher is active.
thread_local bool t_unprotected_catcher = false;

bool HasJmpCatcher(uint32_t buf) {
  for (auto it = t_jmp_catchers.rbegin(); it != t_jmp_catchers.rend(); ++it) {
    if (*it == buf) return true;
  }
  return false;
}

struct JmpCatcherScope {
  explicit JmpCatcherScope(uint32_t buf) { t_jmp_catchers.push_back(buf); }
  ~JmpCatcherScope() { t_jmp_catchers.pop_back(); }
};

struct UnprotectedCatcherScope {
  UnprotectedCatcherScope() { t_unprotected_catcher = true; }
  ~UnprotectedCatcherScope() { t_unprotected_catcher = false; }
};

// ---------------------------------------------------------------------------
// Diagnostics
// ---------------------------------------------------------------------------
std::string ReadLuaValue(uint8_t* base, uint32_t tv) {
  if (!GuestPtrOk(tv)) return "<bad TValue ptr>";
  uint32_t tt = Ld32(base, tv);
  uint32_t v = Ld32(base, tv + 4);
  if (tt == 4 && GuestPtrOk(v)) {
    uint32_t len = Ld32(base, v + 12);
    if (len < 8192) {
      return std::string(reinterpret_cast<const char*>(base + v + 16), len);
    }
    return fmt::format("<string len={} too long>", len);
  }
  return fmt::format("<non-string tt={} value=0x{:08X}>", tt, v);
}

std::string ReadLuaErrorMessage(uint8_t* base, uint32_t L) {
  if (!GuestPtrOk(L)) return "<bad lua_State>";
  uint32_t top = Ld32(base, L + 8);
  if (!GuestPtrOk(top)) return "<bad L->top>";
  return ReadLuaValue(base, top - 8);
}

void LogGuestBacktrace(const char* tag, uint8_t* base, const PPCContext& ctx) {
  uint32_t sp = ctx.r1.u32;
  REXSYS_ERROR("{}   guest lr=0x{:08X} sp=0x{:08X}", tag, static_cast<uint32_t>(ctx.lr), sp);
  for (int f = 0; f < 24 && GuestPtrOk(sp); ++f) {
    uint32_t next = Ld32(base, sp);
    if (next <= sp || next - sp > 0x100000 || !GuestPtrOk(next)) break;
    uint32_t lr = Ld32(base, next - 8);
    REXSYS_ERROR("{}   guest frame {:2}: sp=0x{:08X} saved_lr=0x{:08X}", tag, f, next, lr);
    sp = next;
  }
}

void LogHostBacktrace(const char* tag) {
#if !defined(__ANDROID__)
  void* frames[64];
  int n = backtrace(frames, 64);
  for (int i = 1; i < n; ++i) {
    Dl_info info{};
    if (dladdr(frames[i], &info) && info.dli_sname) {
      const char* name = info.dli_sname;
      // Recompiled guest functions are the useful part of the host stack.
      if (std::strncmp(name, "sub_", 4) == 0 || std::strncmp(name, "__imp__sub_", 11) == 0) {
        REXSYS_ERROR("{}   host frame {:2}: {}+0x{:X}", tag, i, name,
                     reinterpret_cast<uintptr_t>(frames[i]) -
                         reinterpret_cast<uintptr_t>(info.dli_saddr));
      }
    }
  }
#else
  (void)tag;
#endif
}

[[noreturn]] void ParkCurrentThread(const char* tag) {
  REXSYS_ERROR("{} parking this guest thread forever to avoid corrupt fallthrough", tag);
  for (;;) {
    rex::thread::Sleep(std::chrono::seconds(3600));
  }
}

}  // namespace

// ===========================================================================
// 1. setjmp/longjmp
// ===========================================================================

// CRT longjmp(jmp_buf, val). If a host catcher owns this buffer, unwind to it
// with a C++ exception. Otherwise there is no safe way to emulate it; log and
// fall back to the original translation (pre-existing behavior).
extern "C" REX_FUNC(sub_82A566A0) {
  uint32_t buf = ctx.r3.u32;
  int32_t val = ctx.r4.s32 ? ctx.r4.s32 : 1;
  if (HasJmpCatcher(buf)) {
    throw GuestLongjmp{buf, val};
  }
  REXSYS_ERROR("[port-sjlj] longjmp to jmp_buf 0x{:08X} with no host catcher (lr=0x{:08X})", buf,
               static_cast<uint32_t>(ctx.lr));
  LogGuestBacktrace("[port-sjlj]", base, ctx);
  LogHostBacktrace("[port-sjlj]");
  __imp__sub_82A566A0(ctx, base);
}

// luaD_rawrunprotected(L, f, ud) -> status. Host reimplementation of the guest
// function at 0x82803CF0 (the only Lua user of setjmp).
extern "C" REX_FUNC(sub_82803CF0) {
  const uint32_t L = ctx.r3.u32;
  const uint32_t f = ctx.r4.u32;
  const uint32_t ud = ctx.r5.u32;
  const PPCContext snap = ctx;

  // Same frame shape as the guest function: 1472 bytes, lua_longjmp at sp+80.
  const uint32_t sp = snap.r1.u32 - 1472;
  St32(base, sp, snap.r1.u32);  // back chain
  const uint32_t lj = sp + 80;
  const uint32_t buf = lj + 16;
  const uint32_t prev = Ld32(base, L + 80);
  St32(base, lj + 0, prev);
  St32(base, lj + 1360, 0);
  St32(base, L + 80, lj);

  {
    JmpCatcherScope scope(buf);
    try {
      ctx.r1.u32 = sp;
      ctx.r3.u64 = L;
      ctx.r4.u64 = ud;
      ctx.lr = 0x82803D50;
      PPCFunc* fn = rex::runtime::ResolveIndirectFunction(f);
      fn(ctx, base);
    } catch (const GuestLongjmp& e) {
      if (e.buf != buf) throw;  // belongs to an outer catcher
      // The thrower (luaD_throw, inlined at each site) already stored the
      // status at lj+1360 before calling longjmp.
    }
  }

  const uint32_t status = Ld32(base, lj + 1360);
  ctx = snap;  // restore r1, non-volatiles and lr exactly as the guest epilogue would
  St32(base, L + 80, prev);
  ctx.r3.u64 = status;
}

// ===========================================================================
// 2. Lua errors
// ===========================================================================

// luaG_errormsg(L): error value is at L->top - 1.
extern "C" REX_FUNC(sub_82803A18) {
  const uint32_t L = ctx.r3.u32;
  const uint32_t error_jmp = Ld32(base, L + 80);
  const std::string msg = ReadLuaErrorMessage(base, L);

  if (error_jmp != 0) {
    // Protected (pcall/resume): normal Lua control flow. The original body
    // calls the error handler, then longjmp -> our host catcher.
    REXSYS_WARN("[port-lua] protected Lua error (L=0x{:08X}): {}", L, msg);
    __imp__sub_82803A18(ctx, base);
    return;  // not reached when a catcher exists
  }

  REXSYS_ERROR("[port-lua] ==================== UNPROTECTED LUA ERROR ====================");
  REXSYS_ERROR("[port-lua] L=0x{:08X} caller lr=0x{:08X}", L, static_cast<uint32_t>(ctx.lr));
  REXSYS_ERROR("[port-lua] message: {}", msg);
  LogHostBacktrace("[port-lua]");
  LogGuestBacktrace("[port-lua]", base, ctx);
  REXSYS_ERROR("[port-lua] ===============================================================");

  if (t_unprotected_catcher) {
    throw LuaUnprotected{L};
  }
  ParkCurrentThread("[port-lua]");
}

// luaD_call(L, func, nresults). When entered with no protection (errorJmp ==
// NULL) and no outer catcher on this thread, act as an implicit lua_pcall
// boundary: an unprotected error unwinds to here, the Lua state is restored
// the same way lua_pcall (0x828022C8) does it, and the call "returns" nil
// results so the native caller continues.
extern "C" REX_FUNC(sub_82804670) {
  const uint32_t L = ctx.r3.u32;
  if (t_unprotected_catcher || Ld32(base, L + 80) != 0) {
    __imp__sub_82804670(ctx, base);
    return;
  }

  const PPCContext snap = ctx;
  const uint32_t func = ctx.r4.u32;
  const int32_t nresults = ctx.r5.s32;
  const uint32_t old_top_off = func - Ld32(base, L + 28);
  const uint32_t ci_off = Ld32(base, L + 20) - Ld32(base, L + 40);
  const uint16_t n_ccalls = Ld16(base, L + 46);
  const uint8_t allowhook = Ld8(base, L + 49);

  try {
    UnprotectedCatcherScope scope;
    __imp__sub_82804670(ctx, base);
    return;
  } catch (const LuaUnprotected& e) {
    if (e.L != L) {
      REXSYS_WARN("[port-lua] unprotected error from L=0x{:08X} caught at luaD_call of L=0x{:08X}",
                  e.L, L);
    }
  }

  // Recovery, mirroring lua_pcall's error path.
  ctx = snap;
  const uint32_t scratch_sp = snap.r1.u32 - 128;
  St32(base, scratch_sp, snap.r1.u32);
  ctx.r1.u32 = scratch_sp;

  const uint32_t oldtop = Ld32(base, L + 28) + old_top_off;
  ctx.r3.u64 = L;
  ctx.r4.u64 = oldtop;
  ctx.r5.u64 = oldtop;
  __imp__sub_828096C8(ctx, base);  // luaF_close(L, oldtop)

  ctx.r3.u64 = L;
  ctx.r4.u64 = kLuaErrRun;
  ctx.r5.u64 = oldtop;
  __imp__sub_82803C48(ctx, base);  // luaD_seterrorobj -> error msg at oldtop, top = oldtop+1

  St16(base, L + 46, n_ccalls);
  const uint32_t ci = Ld32(base, L + 40) + ci_off;
  St32(base, L + 20, ci);
  St32(base, L + 12, Ld32(base, ci + 0));
  St8(base, L + 49, allowhook);

  ctx.r3.u64 = L;
  __imp__sub_82803D70(ctx, base);  // restore_stack_limit

  if (nresults >= 0) {
    for (int32_t i = 0; i < nresults; ++i) {
      St32(base, oldtop + 8 * i, 0);  // nil
      St32(base, oldtop + 8 * i + 4, 0);
    }
    St32(base, L + 8, oldtop + 8 * nresults);
  }
  // LUA_MULTRET: leave the error message as the single result.

  REXSYS_ERROR("[port-lua] recovered from unprotected Lua error; luaD_call returned {} nil result(s)",
               nresults < 0 ? 1 : nresults);
  ctx = snap;
}

// ===========================================================================
// 3. exit()
// ===========================================================================

// CRT exit(code). Inlined luaD_throw sites with no errorJmp call panic then
// exit(1). If an unprotected-Lua catcher is active on this thread, unwind to
// it; otherwise exit is treated as fatal for this thread only.
extern "C" REX_FUNC(sub_82A4F310) {
  const uint32_t code = ctx.r3.u32;
  REXSYS_ERROR("[port-exit] guest exit({}) from lr=0x{:08X}", code, static_cast<uint32_t>(ctx.lr));
  LogHostBacktrace("[port-exit]");
  LogGuestBacktrace("[port-exit]", base, ctx);
  if (t_unprotected_catcher) {
    throw LuaUnprotected{0};
  }
  ParkCurrentThread("[port-exit]");
}

// ===========================================================================
// 4. Direct3D Ring Buffer Wait
// ===========================================================================

// sub_8274F120: D3D ring buffer spin wait iteration.
// On Xbox 360, this is a tight loop with db16cyc delays. On modern out-of-order
// ARM64 cores, this burns 100% of a core at ~3.2 GHz while waiting for the GPU
// to drain commands, causing severe thermal throttling and starving audio/IO.
// Yield cooperatively and sleep briefly when the GPU is backlogged.

extern "C" REX_FUNC(__imp__sub_8274F120);
extern "C" REX_FUNC(__imp__sub_8274F058);

namespace {
std::atomic<uint64_t> g_rb_wait_calls{0};
std::atomic<uint64_t> g_rb_wait_yields{0};
std::atomic<uint64_t> g_rb_wait_sleeps{0};
std::atomic<uint64_t> g_rb_wait_sleep_us{0};
std::atomic<std::chrono::steady_clock::time_point> g_last_rb_report{std::chrono::steady_clock::now()};

thread_local uint32_t t_rb_consecutive_spins = 0;
}  // namespace

extern "C" REX_FUNC(sub_8274F058) {
  t_rb_consecutive_spins = 0;
  __imp__sub_8274F058(ctx, base);
}

extern "C" REX_FUNC(sub_8274F120) {
  __imp__sub_8274F120(ctx, base);

  if (ctx.r3.u32 != 0) {
    ++g_rb_wait_calls;
    ++t_rb_consecutive_spins;

    // Yield for the first 8 spins to service fast GPU drains
    if (t_rb_consecutive_spins < 8) {
      ++g_rb_wait_yields;
      std::this_thread::yield();
    } else {
      // GPU is busy executing heavy command buffers; sleep 100 µs to relieve CPU pressure
      ++g_rb_wait_sleeps;
      g_rb_wait_sleep_us += 100;
      std::this_thread::sleep_for(std::chrono::microseconds(100));
    }

    auto now = std::chrono::steady_clock::now();
    auto last = g_last_rb_report.load(std::memory_order_relaxed);
    if (now - last >= std::chrono::seconds(2)) {
      if (g_last_rb_report.compare_exchange_strong(last, now)) {
        auto calls = g_rb_wait_calls.exchange(0);
        auto yields = g_rb_wait_yields.exchange(0);
        auto sleeps = g_rb_wait_sleeps.exchange(0);
        auto sleep_us = g_rb_wait_sleep_us.exchange(0);
        REXSYS_INFO("[port-perf-rb] calls={} yields={} sleeps={} sleep_ms={:.1f}",
                    calls, yields, sleeps, sleep_us / 1000.0);
      }
    }
  } else {
    t_rb_consecutive_spins = 0;
  }
}

