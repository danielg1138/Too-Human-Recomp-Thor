# T-036: find and fix the T-031 broken-mesh bug (vertex upload widening)

**Run:** not started   **Type:** correctness investigation, then a behavior change → **needs the user's OK before any run with T-031 on**.
**Written by:** Claude Code, 2026-11-28

## Background
- T-031 (`shm_vertex_upload_block_kb`) widens vertex-fetch requests to aligned 64 KB blocks. It saved ~0.9 ms of GPU per frame at idle (Run 103ar).
- In user playtests (manual launcher start), Baldur's back-mounted sword was missing and drawn as a long dark line (Run 103ay). With T-031 off, in the same flow, build and boot, it rendered correctly (Run 103az). The heavily broken bridge in Run 103aw (T-031 on, SLOW device state) is probably the same bug.
- The bench route (fixed button timing) never showed it (Runs 103ar–103ax).
- Since Run 103bb the default is 0 (off).

## Hypothesis H-T31a (from code reading only, not tested)
The T-031 card claimed widening is visually invariant because `UploadRanges` → `MakeRangeValid` re-arms the write watch. But `PhysicalHeap::EnableAccessCallbacks` (`src/system/xmemory.cpp`, ~line 2177) installs a write watch only on pages that are currently writable. It does nothing for pages that are no-access (not yet allocated or committed) or read-only.

So the widened block can mark neighbouring pages "valid" (uploading whatever is there, e.g. zeros) without any write watch. When the game later allocates or commits that memory and writes a vertex buffer there (e.g. when the sword mesh streams in), no invalidation fires: `Alloc` doesn't trigger callbacks; only `Release`, `Decommit` and `Protect`-to-writable do, and those only for pages that have callbacks set. The GPU keeps the stale bytes, and the mesh is drawn from garbage.

That timing depends on allocation order, which would explain why the bench route misses it.

## Measurement to prove or disprove (instrumentation only, T-031 forced on)
1. In `RequestRanges`, for each widened page outside the originally requested range that gets uploaded, look up the guest page protection in the physical heap. Count pages that are not writable: `[port-shm-ahead] unwatched=…/f`.
2. Log the first N such pages (`[port-shm-ahead-ev] page=… prot=…`). Then, on later vertex requests, count requests that hit a page from that set which was still marked valid and never invalidated: `stale_hits`.
3. Run the user's manual flow (launcher start → bridge) with T-031 on. H-T31a is supported if `unwatched > 0` and `stale_hits > 0` coincide with the broken sword; rejected if `unwatched == 0` throughout.

## Candidate fix (only if H-T31a holds)
Clip widening to the contiguous run of pages that are writable in the guest page table, so every page T-031 marks valid also has a write watch. Then check:
- the same idle A/B as Run 103ar (keep ≥ 0.5 ms of the gain)
- several user manual-flow launches with no broken meshes
- a boss arena visit (8,164 d/f)

## Do not touch
- `port/generated/**`, `include/rex/**` class layouts. Keep the default at 0 until the user has playtested the fix.
