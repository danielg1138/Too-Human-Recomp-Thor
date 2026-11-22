# Active Context (update after every run)

**As of:** 2026-11-22 (Claude Code is the primary agent; the Cline Plan/Act split is optional, see `.clinerules/10-workflow-roles.md`)
**Last completed run:** Run 103a-3, paint-path segment timers on the Thor (`toohuman_017.log`, build `R103-paint`, card T-003). See `RUN_LOG.md`.
**Deployed build:** Android jniLibs and the installed APK match SDK commit `1a25f8d` (tag `run-103a3`).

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
- **H-PR1 located (Run 103a-3, counter):** in 3D the screen gets about half the guest frames because each UI paint spends ~90 of ~96 ms (idle) / up to 119 of 126 ms (combat) waiting for GPU completion in an image-replace wait (`imgwait`) inside `PaintAndPresentImpl`, once per paint. UI-thread CPU is only ~6.5 ms per paint.
- **Hypothesis H-PR1a (code reading):** it is the swapchain-pipeline branch (`src/ui/vulkan/vulkan_presenter.cpp` ~1959). `GuestOutputPaintPipeline::swapchain_format` is never assigned (upstream bug too), so every paint waits for the previous paint, destroys and recreates the final-effect pipeline.
- **Hypothesis H-P2':** combat spikes of 184–400 ms come from CP-side processing of newly streamed geometry. Needs 103(c).
- 30 FPS needs GPU ≤30 ms: −18 ms idle, −30 to −34 ms combat. H-PR1 has to be fixed for any GPU win to reach the screen.

## Next step
1. **T-004 (performance, visually invariant, own run):** one line in `PaintAndPresentImpl`: set `swapchain_effect_pipeline.swapchain_format = paint_context_.swapchain_render_pass_format;` after a successful `CreateGuestOutputPaintPipeline`. Keep the T-002/T-003 timers. Expect `imgwait#` → 0, paint `total` → 16.7–33 ms, presents/s ≈ guest refreshes/s. Done: SDK `7190b4a`, `tasks/done/T-004-paint-pipeline-format.md` (cvar `vulkan_present_keep_swapchain_pipeline`, counters `pipe_wait#`/`pipe_new#`, build tag `R103p-paintfix`). Built, not deployed. Next: deploy as Run 103p.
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
