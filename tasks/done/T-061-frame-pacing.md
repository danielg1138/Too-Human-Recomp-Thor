# T-061: Even 30 FPS Frame Pacing (`gpu_frame_pace_fps`)

## Goal
Eliminate 16.7 / 33.3 ms (60↔30 FPS) judder in exploration areas where GPU < 33.3 ms (Interior: 8–14% `<=17 ms`; Cyberspace: 42% `<=17 ms`; Attract: ~22 ms GPU) without adding latency when GPU > 33.3 ms (Bridge / Combat / Boss).

## Hypothesis
- **H-PC2:** Enforcing a phase-locked minimum swap interval (`1e9 / gpu_frame_pace_fps` ns, default `30` = `33.333 ms`) in `CommandProcessor::ExecutePacketType3_SWAP` using `sleep_until(deadline - 1.5 ms)` + `yield` eliminates `<=17 ms` judder frames in <33 ms scenes, prevents post-spike 16.7 ms catch-up bursts, and adds 0.0 ms overhead on the bridge (`33.5 ms` GPU) and in combat/boss.

## Implementation
- File: `sdk/rexglue-sdk/src/graphics/command_processor.cpp`
- Hot-reload int cvar `gpu_frame_pace_fps` (default `30`; `0` = off).
- Phase-locked `steady_clock` deadline in `ExecutePacketType3_SWAP` right before `dt_ms` recording and `IssueSwap(...)`:
  - If `now < deadline`: `sleep_until(deadline - 1.5 ms)` then `yield` until `deadline`; `deadline += period`.
  - If `now >= deadline`: 0 ms wait; reset `deadline = now + period` (no 16.7 ms catch-up burst after a slow frame).
- Build tag: `R103cn-pace30`.

## Measurement
- In-launch A/B (`gpu_frame_pace_fps=0,30`, period 5) on Thor covering both **attract** (`~1,930 d/f`, GPU ~22 ms — tests judder elimination) and **bridge idle** (`4,305 d/f`, GPU ~33.5 ms — verifies 0.0 ms regression).
