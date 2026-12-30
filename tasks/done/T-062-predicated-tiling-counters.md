# T-062: Predicated-Tiling Packet Counters & `#757` Page-Use Stamp

## Goal
1. Prove or reject **H-TILE1** (`docs/AUDIT_2026_12_29.md` §3.3): does Too Human emit `PM4_EVENT_WRITE_EXT`, `PM4_SET_BIN_MASK*`, `PM4_SET_BIN_SELECT*`, and predicated draws at runtime?
2. Fix `#757` (`shm_request_lockfree`) skipping `s_page_use_seq` stamps in `SharedMemory::RequestRanges` so `hz_sub` hazard counts in `[port-shm-split]` are accurate for Step 4 (`T-065`).

## Implementation (Instrumentation Only — Zero Visual/Behavior Change)
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`:
  - Static CP-thread counters for `EVENT_WRITE_EXT`, `SET_BIN_MASK*`, `SET_BIN_SELECT*`, predicated Type-3 packets (`run`/`skip`), predicated vs. unpredicated draws (`PM4_DRAW_INDX`/`PM4_DRAW_INDX_2`), `bsel_or`, and `bmask_and`.
  - Print `[port-perf-tile]` once per 2 s window.
  - Bump `build_tag` to `R103cp-tilecnt`.
- `sdk/rexglue-sdk/src/graphics/shared_memory.cpp`:
  - Stamp `s_page_use_seq` on the `#757` lock-free fast path (`if (all_valid)`).

## Continue / Stop Rules
- **Continue to T-063 (left-tile probe, needs user OK):** `ext` ≈ tiled draws per frame and predicated draws > 0.
- **Stop (H-TILE1 rejected):** `ext == 0` → skip T-063/T-064, move to Step 4 (`T-065` vertex copy hoisting) and consider Option C (tile merge).
