# Active Context (update after every run)

**As of:** 2026-11-21 (handoff from Antigravity to Cline: Claude in Plan mode, Qwen in Act mode)
**Last completed run:** Run 102, M0/M1 baseline on the Thor (`toohuman_015_full.log`, build `M0-telemetry-v2`)
**Deployed build:** the Android jniLibs exactly match SDK commit `snapshot-run102`. No source edits since.

## Where we are
Every 3D benchmark segment on the Thor is **GPU-span-limited**:
| Segment | draws/f | Frame p50 | GPU span |
|---|---|---|---|
| 0.1a opening cutscene | 1,557–2,287 | 49.8–50.9 ms | 46.8–56.8 ms |
| 0.1b bridge idle | 4,305 | 49.8–50.1 ms | 48.0–48.3 ms |
| 0.1c bridge combat | 4,450–4,800 | 66.1–66.6 ms | 59.4–64.3 ms |

- Main 2x RT `0x0C84000` is the largest GPU item (~28 ms idle, 32–39 ms combat).
- **Fixed overhead in every scene:** `xfer` RT ownership transfers ~7 ms, resolves ~5–6.5 ms, and ~5 ms of unattributed gaps between passes.
- **Hypothesis H-C1:** the CP thread is a co-bottleneck (≤40 ms idle / ≤50 ms combat of non-wait work). Unproven.
- **Hypothesis H-P2':** combat spikes of 184–400 ms come from CP-side processing of newly streamed geometry (they co-occur with `io_reads` and high `prim`/`bind`). Not interpreter-related.
- 30 FPS needs GPU ≤30 ms: −18 ms idle, −30 to −34 ms combat.

## Next step: Run 103 (instrumentation only, no behavior change)
From `docs/PLAN_THOR_30FPS_V2.md` → "Revised M2 order":
- (a) **CP split:** time wait packets (`WAIT_REG_MEM`), the `ib` remainder, swapchain acquire vs present, and `def_exec`, to get *CP busy ms/frame excluding waits*.
- (b) **Forced render-pass ends by call site:** UploadRanges / texture load / dump / resolve copy / guest-DMA copy / other.
- (c) **Upload counters:** shared-memory upload bytes/calls and primitive-processor conversions per frame.
- (d) **`xfer` breakdown:** per transfer, src→dst key, MSAA, format, depth/color, clear vs copy.
- (e) Count of unique `port-discovery` addresses.

Suggested split into cards: one card per item (a)–(e), each adding a counter and log output behind existing perf logging. Then one Android build/deploy card. The user runs the benchmark segments and supplies the log.

## Open items / known issues
- The Mac SDK build is broken by stale PCHs after a macOS update (low priority; needs a clean reconfigure of `out/build/mac-arm64`).
- One Android deploy step isn't verified yet (`./gradlew assembleDebug` + `adb install -r`). Log pull path (`/sdcard/toohuman/user/logs/toohuman_NNN.log`) and config (`port/android/toohuman_thor.toml`) are verified. Confirm Gradle install on first use and update `.clinerules/20-build-deploy.md`.
- Rebuilding `librexruntime.so` from the committed source gives a binary that differs from the deployed one. Hypothesis: only the embedded build/version string. Check `[port-build]` in the first new log.

## Session handoff notes
_Plan session 1 (2026-11-22). Delete each item once a RUN_LOG entry or card covers it._
- **Confirmed (code + Run 102 log):** on Android only `CoarsePerfTimer` timers run. `ScopedPerfTimer` ones (`wait`, `ib`, `t0`, `const`, `oth`) are compiled out (`PORT_PERF_FINE_TIMERS` undefined), hence `wait=0.0ms(#558)`. T-001 adds coarse wait timers.
- **Arithmetic (Run 102 idle):** `pm4` 48.3 = `issue` 26.2 (incl. `wfn` 7.7) + `pres` 8.2 + ~13.9 ms untimed. T-001 `[port-perf-cp]` splits the untimed part.
- **Code fact:** `WAIT_REG_MEM` spins on `sched_yield`, so CP thread CPU% (79%) cannot separate work from waiting.
- **Hypothesis:** swapchain is FIFO (presentation mode 2), so the presenter uses kUIThreadOnRequest (src/ui/presenter.cpp:1316). Acquire/present likely run on the UI thread, not CP. Measure in T-002.
- **Confirmed:** Run 103(e) answered. [port-discovery] is deduplicated per address (function_dispatcher.cpp:154). Run 102 log: 60 lines = 60 unique addresses. No card needed.
- **Workflow lesson (seen 3x):** Qwen goes off-script when it has to decide (invented cards, tags, RUN_LOG edits). Scripts in scripts/cline/ work. For code cards, send Qwen a direct message with explicit line ranges; T-001 worked that way.
- **Done:** T-002 presenter/paint-thread timers ([port-perf-present]) committed 2026-11-22 after review fixes (restored `<cctype>`, indent). Built, not deployed.
- **Workflow lesson:** Qwen turned "add X after Y" into "replace Y with X" (T-002 P6). In cards, say explicitly "keep line Y; insert X on the next line".
- **Done:** `scripts/android/thor_log.py` (pull/digest/window/grep), documented in `.clinerules/20-build-deploy.md`. Parsing reproduces the Run 102 quoted lines; adb pull not yet tested with the device.
- **Run 103a deployed 2026-11-22 14:53** (SDK `71c4306`). Smoke check (`toohuman_016.log`): `build_tag=R103-instr`, `[port-perf-cp]` and `[port-perf-present]` print in every window, 0 non-discovery errors, 21 unique discovery addresses at boot. RUN_LOG entry waits for the benchmark playtest in the same session.
- **Early data, hypothesis only (first ~20 s of cutscene, ~1,900 d/f, not the benchmark):** CP `busy` ≈ 16–20 ms, `waits` ≈ 36 ms (`wfn` 28 + `wrm_mem` 9.6), so H-C1 looks unlikely. `mode[ui=38 guest=0]`: paint runs on the UI thread. **In 3D, the UI thread paints only ~9/s at ~110 ms per paint while the guest refreshes ~18/s**, and await/acquire/submit/present are all ≈0. In menus it paints 60/s at 16.8 ms (vsync). Hypothesis H-PR1: the displayed frame rate in 3D is about half the guest frame rate, and the time goes into an untimed part of `VulkanPresenter::PaintAndPresentImpl`. Measurement: the user's visual check plus finer timers inside PaintAndPresentImpl (candidate T-003).
- **Next:** user plays benchmark segments 0.1a/0.1b/0.1c, then `thor_log.py pull --expect-tag R103-instr`, then the RUN_LOG Run 103 entry.
