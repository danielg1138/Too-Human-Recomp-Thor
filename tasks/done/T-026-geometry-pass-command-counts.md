# T-026: per-draw command counts in the geometry pass (instrumentation)

**Run:** Run 103am   **Type:** instrumentation (no behavior change; no approval needed under Process v3; user asked for it 2026-11-27). Build tag `R103am-dcb`.
**Written by:** Claude Code, 2026-11-27

## Goal
Run 103al: the geometry pass (2,065 draws) is per-draw/state-bound (~5.8 µs GPU per draw, ~12 ms with one triangle per draw). Count what the CP records between those draws, so the next probe removes the biggest item.

## Change (`src/graphics/vulkan/deferred_command_buffer.cpp`, file-static state; one call in `src/graphics/command_processor.cpp`)
- In `DeferredCommandBuffer::Execute` (replay, CP thread), after each command: count it by type when inside a main-RT (`0x0C84000`, non-transfer) guest pass. A command whose argument words equal the previous command of the same type in the same pass is counted as redundant (`red=`).
- Descriptor binds: sets bound vs sets whose handle changed, per set index; push-constant bytes.
- At pass end, passes with ≥ 1,000 draws go to the `big` accumulator (the geometry pass), others to `main_other`.
- Per window: `[port-perf-dcb] big N/f passes=… draws/pass=… | draw_i=… pipe=…(red=…) desc=… push=… scissor=… viewport=… barrier=… … | sets bound=… changed=… first=[…] changed_by_set=[…] push_bytes=…` (per-pass averages), and the same for `main_other`.

## Sanity expectations
- Bridge idle: `big 1.00/f`, `draws/pass=2065`; `pipe` ≈ 398 (T-019's `pipe=` count of pipeline changes; ours counts binds, so ≥ 398). Menu: `big 0.00/f`.
- GPU and CP busy unchanged within noise vs Run 103aj (gpu 47.7, busy 26.6–26.9); the counting adds one memcmp per replayed command.

## Run
`bash scripts/android/thor_bench.sh dcb --tag R103am-dcb --attract 10`

## Act report (Claude Code, 2026-11-27)
- Implemented as written (`deferred_command_buffer.cpp`: file-static counters, hook after each replayed command plus one in the descriptor-set case; `PortDcbLogWindow` called from the stats window). No header changes. Build clean; deployed (APK libs `cmp` ok). Sanity expectations met (Run 103am). Kept in the build.
