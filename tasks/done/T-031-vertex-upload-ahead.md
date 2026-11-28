# T-031: vertex upload-ahead in aligned blocks (fewer main-RT shm_up splits)

**Run:** Run 103ar   **Type:** performance (visually invariant by construction), behavior change → **needs the user's OK**. Build tag `R103ar-vtxblock`.
**Written by:** Claude Code, 2026-11-27

## Goal
Run 103aq: the ~21 main-RT `shm_up` splits per idle frame are all vertex-fetch uploads, median one 4 KB page, each ending a pass with median 1 draw. They come from clusters of adjacent invalid vertex pages that the game's draws request one at a time; 16.3 of ~21.8 splits/f lie inside the invalid run around an earlier split's upload. If a vertex request uploads the invalid pages of its whole aligned 64 KB block, the later requests find their pages valid, don't upload, and don't end the pass. Offline estimate from 10 dumped frames: ~21 → ~6 splits/f.

## Hypothesis (H-SS3, not tested)
Uploading the invalid neighbours of a vertex request in one go removes ~15 main-RT pass fragments per idle frame, worth −2 to −3.5 ms GPU per frame (~15 × 0.15–0.23 ms fixed cost per fragment, Run 103ap), with CP cost ≤ +0.3 ms (≤ ~0.5 MB/f extra memcpy).

**Pre-set rule:** B's main-RT splits ≤ 10/f and frame GPU ≥ 1.0 ms lower than A → confirmed; GPU within ±0.3 ms → rejected (fragments not the cost, or merged passes cost the same); in between → partial. Visual check: bridge screenshots of both arms identical.

## Why it's visually invariant
`RequestRanges` only uploads pages that are **invalid** (the GPU copy is stale; guest memory is authoritative), and `UploadRanges` re-arms the write watch before copying (`MakeRangeValid`). Uploading an invalid page earlier gives the GPU the same bytes a later request would have uploaded; if the CPU writes the page again in between, the watch invalidates it and the later request uploads it again, as today. GPU order is kept by the existing `Use(kTransferDestination)` barrier, so earlier draws in the submission still read the old contents (Run 103aq: no split page was used earlier in its main-RT run, `hz_run = 0`).

## Change
1. `src/graphics/shared_memory.cpp`, `SharedMemory::RequestRanges`: new hot-reload cvar `shm_vertex_upload_block_kb` (int, default 0 = off; read per call). When it's > 0 and the caller tag is `kShmCallerVertex`, widen each requested range to the enclosing aligned block (power of two, ≥ page size, clamped to `kBufferSize`) in the first loop, before sorting / merging / `EnsureHostGpuMemoryAllocated`. Nothing else changes: the existing scan uploads only the invalid pages of the widened range.
2. Counter: `[port-shm-ahead] block_kb=… widened=…/f extra_pages=…/f` (pages uploaded outside the originally requested ranges) in the window log.
3. Build tag `R103ar-vtxblock`. T-030 counters stay on (both arms pay them).

## Sanity expectations
- Arm A (`0`): `[port-shm-split] main` ≈ 21/f as in Run 103aq; `widened=0`.
- Arm B (`64`): `main` ≤ ~8/f, `covered` small, `kb/f` of uploads up (≤ ~1 MB/f); `[port-perf-rpend] shm_up` drops by ~15/f; `rpseq --by-arm` main-RT passes per frame drop by ~15. No `VK_ERROR`, no validation messages.
- Screenshots of the bridge in both arms identical.

## Run
`bash scripts/android/thor_bench.sh vtxblock --tag R103ar-vtxblock --attract 10 --ab "shm_vertex_upload_block_kb=0,64" --toml "perf_rp_seq_period_s = 2"`

## Do not touch
- `port/generated/**`, `include/rex/**` class layouts. Texture / index / memexport / resolve requests unchanged.

## Act report (Claude Code, 2026-11-27)
- Implemented as written: `src/graphics/shared_memory.cpp` (cvar `shm_vertex_upload_block_kb`, widening in the first loop of `RequestRanges`, counters), `src/graphics/port_upload_stats.h` (`PortShmAheadTake`), `src/graphics/vulkan/command_processor.cpp` (`[port-shm-ahead]` after `[port-shm-split]`), build tag. No `include/` changes. Build clean; APK libs `cmp` ok.
- Run 103ar: sanity expectations met (A `widened=0`, ~20 main splits; B ~6 main splits, `shm_up` 38 → 20.5, main-RT passes 27 → 12.5, screenshots normal). GPU −0.9 ms: H-SS3 partial. Cvar stays default 0 pending the user's decision.

## Follow-up (Claude Code, 2026-11-28)
- **Not visually invariant in practice.** User playtests showed a broken sword mesh with T-031 on (Run 103ay), and correct rendering with it off (Run 103az). Default set back to 0 in Run 103bb (build `R103bb-t031off`). The "watch is re-armed" argument above misses pages that aren't writable when they are uploaded (no watch is installed on them); see `tasks/active/T-036-t031-stale-vertex-fix.md`.
