# Active Context (update after every run)

**As of:** 2026-11-22 (Claude Code is the primary agent; the Cline Plan/Act split is optional, see `.clinerules/10-workflow-roles.md`)
**Last completed run:** Run 103p, swapchain paint pipeline fix on the Thor (`toohuman_018.log`, build `R103p-paintfix`, card T-004). See `RUN_LOG.md`.
**Deployed build:** Android jniLibs and the installed APK match SDK commit `7190b4a` (tag `run-103p`).

## Where we are
Every 3D benchmark segment on the Thor is still **GPU-span-limited** (Run 103a matches Run 102):
| Segment | draws/f | Frame p50 | GPU span | CP busy (excl. waits) | Presents/s vs guest frames/s |
|---|---|---|---|---|---|
| 0.1a opening cutscene | ~1,900 | 50.2 ms | 51.5 ms | 16.5–20.5 ms | 9.9 vs 19.8 |
| 0.1b bridge idle | 4,305 | 50.0 ms | 48.6 ms | 27.5–29.0 ms | 10.4 vs 20.3 |
| 0.1c bridge combat | 4,560–4,950 | 66.5 ms | 62.3 ms | 33–40 ms | 7.8 vs 15.6 |

- Main 2x RT `0x0C84000` is the largest GPU item (~28 ms idle, 32–39 ms combat). Fixed cost in every scene: `xfer` ~7 ms, resolves ~5–6.5 ms, ~5 ms gaps (Run 102).
- **H-C1 (CP co-bottleneck):** rejected for cutscene and idle; holds for combat (busy > 33 ms). The Run 104 trigger (busy > 30 ms) is met only in combat.
- **Confirmed:** painting runs on the UI thread (FIFO swapchain, `mode[ui=N guest=0]`); acquire/submit/present ≈ 0 ms.
- **H-PR1 fixed (Run 103p, confirmed):** the per-paint GPU wait was the swapchain-pipeline branch (`swapchain_format` was never stored). With T-004 every guest frame reaches the screen (idle ~20/s, was ~10). User: "notably smoother", ~20 FPS, but hitching every few seconds.
- **Hypothesis H-PR2 (new, likely cause of the hitching):** queue-lock contention. The UI thread holds the queue's `recursive_mutex` through a vkQueuePresentKHR that now blocks (~16 ms per paint idle, ~59 ms cutscene), and the CP thread's vkQueueSubmit and refresher submit wait on it: CP `submit` 0.1 → 13.4 ms, `pres` 6.8 → 19.9 ms (idle). Idle 67 ms frames 3% → 13%, seven >100 ms frames. The UI also paints ~2x per guest frame (80 paints / 40 refreshes per 2 s).
- **Hypothesis H-P2':** combat spikes of 184–400 ms come from CP-side processing of newly streamed geometry. Needs 103(c).
- 30 FPS needs GPU ≤30 ms: −18 ms idle, −30 to −34 ms combat. H-PR1 has to be fixed for any GPU win to reach the screen.

## Next step
1. **T-005 (instrumentation only):** split queue-lock wait from the Vulkan call for CP vkQueueSubmit (`vulkan/command_processor.cpp:6195`), the refresher submit in `RefreshGuestOutputImpl`, and the UI submit/present; log whether the present queue is the graphics queue. Tests H-PR2. Possible fixes after that (separate runs): present from a separate queue if the device has one, or skip repaints when no new guest frame is ready.
2. Persisted `VkPipelineCache` (boot/first-use stutter) deferred to Run 107 as its own run; needs a pipeline-creation counter first (Rule 2).
3. Then the rest of Run 103: (b) forced render-pass ends by call site, (c) upload counters, (d) `xfer` breakdown. (e) is done.

## Open items / known issues
- The Mac SDK build is broken by stale PCHs after a macOS update (low priority; needs a clean reconfigure of `out/build/mac-arm64`).
- Gradle needs `JAVA_HOME` set to Homebrew `openjdk@21` (see `.clinerules/20-build-deploy.md`).

## Session handoff notes
_Delete each item once a RUN_LOG entry or card covers it._
- **Confirmed (code):** on Android only `CoarsePerfTimer` timers run. `ScopedPerfTimer` ones (`wait`, `ib`, `t0`, `const`, `oth`) are compiled out (`PORT_PERF_FINE_TIMERS` undefined), so those fields print 0.0 ms. Use coarse timers in new cards.
- **Code fact:** `WAIT_REG_MEM` spins on `sched_yield` (~18,700 iterations, ~10 ms per frame in 3D), so CP thread CPU% cannot separate work from waiting. A candidate for M2c (event wait) once it matters.
- **Tooling:** read Thor logs only through `scripts/android/thor_log.py` (`pull`, `digest --all --from/--to`, `window`, `grep`).
