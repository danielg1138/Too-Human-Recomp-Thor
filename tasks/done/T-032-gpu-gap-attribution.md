# T-032: GPU time between timed sub-ranges, attributed by content (instrumentation)

**Run:** Run 103as   **Type:** instrumentation (no behavior change; no approval needed under Process v3). Build tag `R103as-gpugap`. Also ships the T-031 default flip (`shm_vertex_upload_block_kb` 0 → 64, user OK 2026-11-27).
**Written by:** Claude Code, 2026-11-27

## Goal
Run 103ar arm A, idle: frame GPU 47.7 ms (one submission per frame, 0.5 ms idle between frames), timed sub-ranges `rp=37.8 dump=1.9 cpy=1.5 tex=1.8 oth=0.1` = 43.1 ms. So ~4.6 ms/f of the submission is in no timed sub-range. Only render passes and compute dispatches are timed; buffer/image copies (shared-memory uploads, texture uploads), blits, resolves, image clears and pipeline barriers between them are not. In arm B the frame GPU dropped 0.9 ms while the pass sum rose 0.3 ms, so the T-031 gain came out of this untimed time. Find what it is.

## Hypotheses (not tested)
- **H-GAP1:** most of the ~4.6 ms is pipeline-barrier stalls at pass boundaries (the GPU drains before the next pass; on a tiler each barrier may be a full flush).
- **H-GAP2:** a measurable part is untimed transfer work: `vkCmdCopyBuffer` (shared-memory uploads, ~40/f), `vkCmdCopyBufferToImage` (texture uploads), clears, blits.

## Change (no extra timestamps, so the measured GPU work is unchanged)
1. `src/graphics/vulkan/command_processor.cpp`, `GpuTimestampManager`:
   - `kMaxSubRangesPerSlot` 128 → 256 (arm A had 78 passes + ~48 dispatches per frame, close to the cap; query pool 64 × 514 queries).
   - Gap content: while no sub-range is open, replayed commands are counted into a pending `GapContent` (barrier batches, image barriers, buffer barriers, `CopyBuffer`, `CopyBufferToImage`, `CopyImage`, `Blit`/`Resolve`, `ClearColorImage`/`ClearDepthStencilImage`, other). `RecordSubBegin` moves it into the new sub-range (`pre`); `RecordEnd` stores the tail's.
   - Harvest (frame-marked submissions only): lead = first start − submission start; gap_i = start_i − end_{i−1} (negative = overlap, summed separately); tail = submission end − last end. Each gap is classed by content, first match: `img` (image copy / blit / resolve / image clear), `buf` (buffer copy), `bar` (barriers only), `empty`; and by boundary: `rp>rp` (same RT key), `rp>rp'` (other key), `rp>disp`, `disp>rp`, `disp>disp`.
   - Window line: `[port-gpu-gap] frames=… span=…ms timed=…ms untimed=…ms | lead=… tail=… gaps=… overlap=… | content img=N/ms buf=N/ms bar=N/ms empty=N/ms | boundary rp>rp=… rp>rp'=… rp>disp=… disp>rp=… disp>disp=… | top: <prev>><next> …` (per-frame averages; `top` = the 6 largest boundary pairs by key, ms/f and count/f).
   - Event dump every `perf_gpu_gap_dump_s` (default 10, 0 = off): every gap ≥ 20 µs of one frame: `[port-gpu-gap-ev] frame=… i=… prev=… next=… gap=…ms bar=… ib=… bb=… cpybuf=… cpyimg=… blit=… clr=… oth=…`.
2. `src/graphics/vulkan/deferred_command_buffer.cpp`, `Execute`: call `PortPerfGpuGapNote(type, n_img, n_buf)` for barriers, copies, blits, resolves, image clears, other non-draw commands (no-op while a sub-range is open).
3. `src/graphics/shared_memory.cpp`: `shm_vertex_upload_block_kb` default 64 (T-031).
4. Build tag `R103as-gpugap`.

## Sanity expectations
- Idle: `span` ≈ `[port-perf] gpu` (~47 ms with T-031 on); `timed` ≈ the `[port-perf-gpu-passes]` sum (~42–43 ms); `untimed` = span − timed ≈ 4 ms, and `lead + tail + gaps − overlap` ≈ `untimed` (within 0.2 ms).
- `buf` gaps/f ≈ the number of shared-memory uploads not inside a pass (order of 20–40/f); `sub_overflow=0` in rp-seq.
- Overhead: GPU and CP busy within noise of Run 103ar arm B (46.9 / 26.6).
- Menu: small numbers, no crash.

## Run
`bash scripts/android/thor_bench.sh gpugap --tag R103as-gpugap --attract 10`

## Do not touch
- `port/generated/**`, `include/rex/**` class layouts. No change to what is recorded or replayed.

## Act report (Claude Code, 2026-11-27)
- Implemented as written: `GpuTimestampManager` (`GapContent`, `GapNote`, `HarvestGaps`, `LogGapWindow`, cap 256, cvar `perf_gpu_gap_dump_s`) in `src/graphics/vulkan/command_processor.cpp`; hooks in `DeferredCommandBuffer::Execute` (barrier, buffer copy, buffer→image copy, image copy, blit, resolve, image clear, query-pool commands); T-031 default 64; tag `R103as-gpugap`. No `include/` changes. Build clean; APK libs `cmp` ok.
- Sanity expectations met (Run 103as): span 46.71 = `[port-perf] gpu` 46.7; timed 44.76 = pass-line sum 44.75; lead + tail + gaps = untimed exactly; `buf` 20.4/f; `sub_overflow=0`; menu small (span 4.2). Overhead: gpu 46.7 / busy 26.1 vs Run 103ar B 46.9 / 26.6. Kept in the build.
