# T-053 & T-054: Lock-Free `RequestRanges` (`#757`) & Bulk Type-0 Register Writes (`#763`)

**Run:** Run 103cc (`R103cc-cp-fast` A/Bs → `R103cc-cp-fast-on` default on)   **Type:** performance (visually invariant)
**Backfilled:** 2026-12-26 from SDK commit `2f821f9`, `RUN_LOG.md`, and `docs/AUDIT_2026_12_23.md`

## Goal
Port two surgical upstream CP optimizations behind hot-reload cvars:
- **T-053 (`#757`, `shm_request_lockfree`):** lock-free `SharedMemory::RequestRanges` fast path when all requested pages are already valid (using `__atomic_load_n` / `__atomic_fetch_or` / `__atomic_fetch_and` on `system_page_flags_valid_`).
- **T-054 (`#763`, `cp_type0_bulk`):** bulk Type-0 register writes in `CommandProcessor::ExecutePacketType0`.

## Files changed
- `sdk/rexglue-sdk/src/graphics/shared_memory.cpp` (+39 / −2 lines): `shm_request_lockfree` (default `true` in `2f821f9`).
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp` (+9 / −1 lines): `cp_type0_bulk` (default `true` in `2f821f9`) and build tag `R103cc-cp-fast-on`.

## Verification & Result
- **In-launch A/Bs on bridge idle (4,305 d/f, SLOW sessions, build `R103cc-cp-fast`):**
  - `#763` (`cp_type0_bulk`, `toohuman_157.log`): CP busy 29.8 → 27.8 ms (**−2.0 ms**).
  - `#757` (`shm_request_lockfree`, `toohuman_158.log`): CP busy 29.9 → 26.5 ms (**−3.4 ms**).
- **Caveats recorded in 2026-12-23 audit:**
  1. Combined `R103cc-cp-fast-on` build has not yet been smoke-checked or playtested in combat/boss (scheduled in Plan v5 Phase 0.2–0.3).
  2. The `#757` lock-free fast path returns before T-030 page stamps, so `[port-shm-split]` hazard counters may undercount while `shm_request_lockfree = true`.
- **Status:** Default `on`, tagged `run-103cc` (`2f821f9` SDK / `cdf4783` project); combined verification pending Phase 0.2–0.3.
