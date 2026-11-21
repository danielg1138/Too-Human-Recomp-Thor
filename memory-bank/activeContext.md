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
