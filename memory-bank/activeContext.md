# Active Context (update after every run)

**As of:** 2026-11-22 (Claude Code is the primary agent; the Cline Plan/Act split is optional, see `.clinerules/10-workflow-roles.md`)
**Last completed run:** Run 103a, CP busy/wait split + presenter timers on the Thor (`toohuman_016.log`, build `R103-instr`). See `RUN_LOG.md`.
**Deployed build:** Android jniLibs and the installed APK match SDK commit `71c4306` (tag `run-103`).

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
- **Hypothesis H-PR1 (new, likely the biggest felt problem):** in 3D the screen gets about half the guest frames (~10 FPS in bridge idle). Each UI paint takes ≈ 2 guest frames (~96–128 ms) inside `VulkanPresenter::PaintAndPresentImpl`, outside the four timed calls. It scales with GPU frame time, so plausibly it blocks on GPU work queued behind guest frames. In menus paints are 16.8 ms (vsync).
- **Hypothesis H-P2':** combat spikes of 184–400 ms come from CP-side processing of newly streamed geometry. Needs 103(c).
- 30 FPS needs GPU ≤30 ms: −18 ms idle, −30 to −34 ms combat. And H-PR1, if true, has to be fixed for any GPU win to reach the screen.

## Next step
1. **User visual check of H-PR1: done.** It wavered between ~10 and ~20 FPS, ~10 more often (recorded in RUN_LOG Run 103a).
2. **T-003 (Run 103(a) part 3, instrumentation only), done (SDK `1a25f8d`, `tasks/done/T-003-paint-path-timers.md`), built, not deployed. Next: deploy and run it as Run 103(a) part 3 with build tag `R103-paint`.** Finer timers inside `VulkanPresenter::PaintAndPresentImpl` (`src/ui/vulkan/vulkan_presenter.cpp`) to locate the ~100 ms per paint: guest-output mailbox/consume, any fence or semaphore waits, UI drawers, command recording.
3. Persisted `VkPipelineCache` (boot/first-use stutter) deferred to Run 107 as its own run; needs a pipeline-creation counter first (Rule 2).
4. Then the rest of Run 103: (b) forced render-pass ends by call site, (c) upload counters, (d) `xfer` breakdown. (e) is done: discovery lines are deduplicated per address (61 unique in `toohuman_016.log`).

## Open items / known issues
- The Mac SDK build is broken by stale PCHs after a macOS update (low priority; needs a clean reconfigure of `out/build/mac-arm64`).
- Gradle needs `JAVA_HOME` set to Homebrew `openjdk@21` (see `.clinerules/20-build-deploy.md`).

## Session handoff notes
_Delete each item once a RUN_LOG entry or card covers it._
- **Confirmed (code):** on Android only `CoarsePerfTimer` timers run. `ScopedPerfTimer` ones (`wait`, `ib`, `t0`, `const`, `oth`) are compiled out (`PORT_PERF_FINE_TIMERS` undefined), so those fields print 0.0 ms. Use coarse timers in new cards.
- **Code fact:** `WAIT_REG_MEM` spins on `sched_yield` (~18,700 iterations, ~10 ms per frame in 3D), so CP thread CPU% cannot separate work from waiting. A candidate for M2c (event wait) once it matters.
- **Tooling:** read Thor logs only through `scripts/android/thor_log.py` (`pull`, `digest --all --from/--to`, `window`, `grep`).
