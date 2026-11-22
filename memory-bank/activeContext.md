# Active Context (update after every run)

**As of:** 2026-11-22 (Claude Code is the primary agent; the Cline Plan/Act split is optional, see `.clinerules/10-workflow-roles.md`)
**Last completed run:** Run 103q, queue-lock wait timers on the Thor (`toohuman_019.log`, build `R103q-qlock`, card T-005). See `RUN_LOG.md`.
**Deployed build:** Android jniLibs and the installed APK match SDK commit `36ddc5a` (tag `run-103q`).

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
- **H-PR2 confirmed (Run 103q, counter):** present and graphics share one queue (`shared_queue=1`, family 0 queue 0, one mutex). The CP's per-frame vkQueueSubmit is almost entirely lock wait while the UI thread holds the lock through a blocking vkQueuePresentKHR: `sub_wait` 12.5 of `submit` 12.6 ms (idle), 15.1 of 15.3 (combat), 33.1 of 33.2 (cutscene); single waits up to 69–82 ms; 83% of idle frames wait > 1 ms. UI side and refresher fence submit wait 0.0. The swap submit runs inside the refresher, so this wait is the whole `pres` increase since T-004. Family 0 has `avail=3 enabled=1`. Hypothesis: this causes the hitching (not yet proven).
- **Hypothesis H-P2':** combat spikes of 184–400 ms come from CP-side processing of newly streamed geometry. Needs 103(c).
- 30 FPS needs GPU ≤30 ms: −18 ms idle, −30 to −34 ms combat. H-PR1 has to be fixed for any GPU win to reach the screen.

## Next step
1. **Run 103r (T-006 built and committed, SDK `0f8084b`, not deployed yet):** deploy `R103r-presentq` and run the benchmark. **T-006 (performance, visually invariant, own run):** present from a second queue: enable 2 queues in family 0 (`vulkan_device.cpp` ~481) and use queue index 1 for vkQueuePresentKHR in `vulkan_presenter.cpp` (~2420), ideally behind a cvar for A/B. Success = CP `sub_wait` ≈ 0, `pres` back to ~6–7 ms, fewer 67 ms / >100 ms idle frames, and the user sees less hitching. A second, separate option: skip repaints with no new guest frame (UI paints ~2× per guest frame).
2. Persisted `VkPipelineCache` (boot/first-use stutter) deferred to Run 107 as its own run; needs a pipeline-creation counter first (Rule 2).
3. Then the rest of Run 103: (b) forced render-pass ends by call site, (c) upload counters, (d) `xfer` breakdown. (e) is done.

## Open items / known issues
- **Thor lid sensor:** in Run 103q the device slept mid-run with `reason=lid_switch` / `SW_LID -> CLOSED` (logcat) while the user was pausing. The screen went black, and the game kept running headless with no surface. If it repeats, check the clamshell and any magnet nearby (case or controller). After a wake, check that the swapchain is recreated (not yet tested).
- The Mac SDK build is broken by stale PCHs after a macOS update (low priority; needs a clean reconfigure of `out/build/mac-arm64`).
- Gradle needs `JAVA_HOME` set to Homebrew `openjdk@21` (see `.clinerules/20-build-deploy.md`).

## Session handoff notes
_Delete each item once a RUN_LOG entry or card covers it._
- **Confirmed (code):** on Android only `CoarsePerfTimer` timers run. `ScopedPerfTimer` ones (`wait`, `ib`, `t0`, `const`, `oth`) are compiled out (`PORT_PERF_FINE_TIMERS` undefined), so those fields print 0.0 ms. Use coarse timers in new cards.
- **Code fact:** `WAIT_REG_MEM` spins on `sched_yield` (~18,700 iterations, ~10 ms per frame in 3D), so CP thread CPU% cannot separate work from waiting. A candidate for M2c (event wait) once it matters.
- **Tooling:** read Thor logs only through `scripts/android/thor_log.py` (`pull`, `digest --all --from/--to`, `window`, `grep`).
