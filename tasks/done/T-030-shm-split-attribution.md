# T-030: shm_up split attribution in the main RT (instrumentation)

**Run:** Run 103aq   **Type:** instrumentation (no behavior change; no approval needed under Process v3). Build tag `R103aq-shmsplit`.
**Written by:** Claude Code, 2026-11-27

## Goal
Run 103ap: ~18 binned 1–30-draw main-RT (`0x0C84000`) pass fragments per idle frame, begun and ended by `shm_up`, cost 6.79 ms/f (~4.5 ms fixed). Before designing a fix, measure for every `shm_up` split of a main-RT pass: who asked for the data (caller), how much (bytes, page ranges), whether the same ranges recur every frame, and whether hoisting the copy earlier would be safe (did the GPU use those pages earlier in the same submission / the same run of main-RT passes).

## Hypotheses this card measures (not tested yet)
- **H-SS1:** the splits are vertex-fetch uploads (`vtx`) of dynamic geometry the game rewrites every frame (write-watch invalidation), so the same ranges recur every frame.
- **H-SS2 (fix feasibility):** the uploaded pages are not used by any earlier GPU command in the same submission (or the same run of main-RT passes), so the `vkCmdCopyBuffer` can be moved to before the run without changing results. The data is copied into the upload buffer on the CPU at record time, and the deferred command buffer is replayed after recording, so only GPU-side order matters.

## Change
1. `src/graphics/port_upload_stats.h`: `PortShmCallerScope` is always on (a thread-local byte write per `RequestRange`; T-011 left it compiled out). Add the page-use API below.
2. `src/graphics/shared_memory.cpp` (file-static): `s_page_use_seq[]` (one `uint32_t` per 4 KB of `kBufferSize`), `s_use_seq` incremented per `RequestRanges` call. At the end of `RequestRanges` (after any upload), stamp every page of the merged ranges with the call's sequence number. Functions: `PortShmUseSeq()`, `PortShmPagesUsedSince(page_first, page_count, page_log2, seq)`.
3. `src/graphics/vulkan/shared_memory.cpp`, `UploadRanges`: just before `SubmitBarriers(true)` under `kRpSiteShmUpload`, call `PortShmSplitNote(ranges, page_size_log2())`.
4. `src/graphics/vulkan/command_processor.cpp` (file-static):
   - Open-pass key from `PortRpSeqBegin` / `PortRpSeqEnd` (set before their early return), draws in the open pass (counted in `IssueDraw`), pass ordinal in the frame.
   - Submission start sequence (`BeginSubmission` when a submission opens) and main-run start sequence (first main-RT pass after a non-main pass).
   - `PortShmSplitNote`: if a non-transfer main-RT pass is open, record a split: caller, ranges, pages, FNV hash of the range list, pages used earlier in the submission (`hz_sub`) and in the current main-RT run (`hz_run`), draws in the ended pass, pages also uploaded by a main split in the previous frame (`s_page_split_frame[]`). Other uploads are counted as `other` (non-main pass open) or `nopass`.
   - Frame end (`EndSubmission`, closing frame): compare the frame's split hashes with the previous frame's (`recur`), whole ordered list equal (`same`).
   - Window line (from the stats window, next to `[port-perf-dcb]`):
     `[port-shm-split] main=X/f other=X/f nopass=X/f | by caller vtx=… idx=… tex=… mexp=… res=… oth=… | pages/split p50=… p90=… max=… ranges/split p50=… kb/f=… | draws/ended-pass p50=… | recur_hash=…% recur_pages=…% frame_same=…% | hz_sub splits=…/f pages=…/f hz_run splits=…/f pages=…/f`
   - Event dump: every `perf_shm_split_dump_s` seconds (default 10, 0 = off), all main splits of one frame:
     `[port-shm-split-ev] frame=… k=… pass=… d=… caller=… n=… pages=… r=[0xADDR+pages,…] h=… prev=0|1 hz_sub=… hz_run=…`
5. Build tag `R103aq-shmsplit`.

## Sanity expectations (smoke check)
- Menu (2 draws/f): `main` ≈ 0/f.
- Bridge idle: `main` ≈ 18–20/f (Run 103ap trace: ~18 binned fragments; Run 103af: 20 of ~27 main-RT passes end at `shm_up`), and the caller counts sum to `main`.
- Event dump: `main` splits per frame listed with non-zero pages each.
- Overhead: idle p50 / gpu / CP busy within noise of Run 103an (50.0 / 48.0 / 26.6).

## Do not touch
- `port/generated/**`, `include/rex/**` class layouts. No change to what is recorded or replayed.

## Run
`bash scripts/android/thor_bench.sh shmsplit --tag R103aq-shmsplit --attract 10`

## Act report (Claude Code, 2026-11-27)
- Implemented as written. Files: `src/graphics/port_upload_stats.h` (caller scope always on; page-use API), `src/graphics/shared_memory.cpp` (page-use stamps, invalid-run extent), `src/graphics/vulkan/shared_memory.cpp` (one call), `src/graphics/vulkan/port_rp_site.h` (declaration), `src/graphics/vulkan/command_processor.cpp` (split records, frame/window logging, cvars `perf_shm_split`, `perf_shm_split_dump_s`), `src/graphics/command_processor.cpp` (window call, tag). No `include/` changes.
- v2 additions after the first run (`toohuman_077`): stamp vertex fetches that skip `RequestRanges` (in sync), so `hz_*` isn't a lower bound; `inv_run` / `covered` (contiguous invalid pages around each upload). Tag `R103aq2-shmsplit`.
- Sanity expectations met (Run 103aq): menu `main=0.0/f`; idle `main` 20.4–21.8/f, all `vtx`; `shm_up` 38.8 = main + other. Overhead: gpu unchanged, CP busy +0.7 ms vs Run 103an (hypothesis: stamping). Kept in the build.
- `scripts/android/thor_log.py` keeps `[port-shm-split*]` in summaries.
