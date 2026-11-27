# Active Context (update after every run)

**As of:** 2026-11-26 (Claude Code is the primary agent; the Cline Plan/Act split is optional, see `.clinerules/10-workflow-roles.md`)
**Last completed run:** Run 103w, T-011 per-call counters compiled out (`toohuman_029.log`, build `R103w-telemoff`). Idle CP busy 28.2 → 28.1 ms (no measurable change). See `RUN_LOG.md`.
**Deployed build:** Android jniLibs and the installed APK match SDK commit `276c9fb` (tag `run-103w`, build `R103w-telemoff`). Clean baseline: T-008/T-009 per-call counters compiled out (`PORT_UPLOAD_TELEMETRY` / `PORT_LOCK_TELEMETRY` = 0).

## Where we are
Every 3D benchmark segment on the Thor is still **GPU-span-limited**. Latest numbers, Run 103v Arm A (T-010 on): bridge idle p50 50.0 ms, gpu 48.1, CP busy 28.3–28.7, histogram 9/87/4 %; combat p50 66.5 ms, gpu 60.6, 0 frames > 100 ms; no lock-bound frames anywhere. Older table (Run 103a, matches Run 102):
| Segment | draws/f | Frame p50 | GPU span | CP busy (excl. waits) | Presents/s vs guest frames/s |
|---|---|---|---|---|---|
| 0.1a opening cutscene | ~1,900 | 50.2 ms | 51.5 ms | 16.5–20.5 ms | 9.9 vs 19.8 |
| 0.1b bridge idle | 4,305 | 50.0 ms | 48.6 ms | 27.5–29.0 ms | 10.4 vs 20.3 |
| 0.1c bridge combat | 4,560–4,950 | 66.5 ms | 62.3 ms | 33–40 ms | 7.8 vs 15.6 |

- Main 2x RT `0x0C84000` is the largest GPU item (~28 ms idle, 32–39 ms combat). Fixed cost in every scene: `xfer` ~7 ms, resolves ~5–6.5 ms, ~5 ms gaps (Run 102).
- **H-C1 (CP co-bottleneck):** rejected for cutscene and idle; holds for combat (busy > 33 ms). The Run 104 trigger (busy > 30 ms) is met only in combat.
- **Confirmed:** painting runs on the UI thread (FIFO swapchain, `mode[ui=N guest=0]`); acquire/submit/present ≈ 0 ms.
- **H-PR1 fixed (Run 103p, confirmed):** the per-paint GPU wait was the swapchain-pipeline branch (`swapchain_format` was never stored). With T-004 every guest frame reaches the screen (idle ~20/s, was ~10). User: "notably smoother", ~20 FPS, but hitching every few seconds.
- **H-PR2 confirmed (Run 103q) and fixed (Run 103r, T-006):** present and graphics shared one queue mutex, and the CP's vkQueueSubmit waited 12–33 ms per frame behind a vsync-blocked vkQueuePresentKHR. Presenting on a second family-0 queue (cvar `vulkan_separate_present_queue`, default on) makes `sub_wait` 0.0. CP `pres` 18.9 → 7.1 and busy 43 → 28 ms (idle). Idle 67 ms frames 12% → 3%, >100 ms 10 → 1. The UI now paints once per guest frame; `req_lat` +10 ms.
- **User (Run 103r):** "maybe somewhat better", but still a hitch every few seconds.
- **H-PC1 and H-PC1b rejected (Run 103s):** idle 67 ms frames have normal GPU time (48.7 vs 48.2 ms; all 24 spike frames < 50 ms) and normal GPU idle gap (0.2–1.3 ms). The GPU is busy ~49 of every 50 ms (~1 ms slack). **What's left: H-PC1c**, vblank/interrupt phase. Measurement: VdSwap and GPU-completion times relative to the emulated vblank (new card).
- **Run 103(b) done (Run 103s):** top render-pass end site is `shm_up` (`VulkanSharedMemory::UploadRanges`): 38 of 82 ends/frame idle, 55 of 107 combat. Then `dump` 16–19, `rt_bar` 13–17, `rt_chg` 10, `tex_load` 4–7. Hypothesis (Run 106 target): moving uploads out of the main RT pass removes the combat pass doubling (`0x0C84000` 26 → 55 passes, 27.7 → 36.4 ms).
- **Combat long frames (>75 ms) are late submissions** (GPU gap 55 ms, GPU time normal), so CP/guest side, consistent with H-P2'.
- **H-UP1 confirmed (Run 103t):** the menu stutter and combat long frames are the CP blocked on `global_critical_region` (one process-wide recursive mutex, `src/core/mutex.cpp:16`) inside `SharedMemory::RequestRanges`. That's 60% of long-frame time in both; single waits are 160–200 ms, up to 570 ms per frame. Uploads, re-protect, pool and index conversion are all ≤ 3 ms on spikes (H-UP2/3/4 rejected; the game never converts indices). The other spike type is the CP spinning in `WAIT_REG_MEM` waiting on the guest.
- **H-UP1a confirmed for the menu (Run 103u, profiler + code):** the lock holder is a game thread in `NtQueryFullAttributesFile` → `VirtualFileSystem::ResolvePath` (takes the global lock for the whole call, `virtual_file_system.cpp:106`) → `HostPathDevice::ResolvePath` → `ListFiles` (`getdents64` on `/sdcard`). That was 70.7% of the 20 s menu capture, with the CP blocked on the lock 55% of it. In combat, the same path accounts for ~2.4 of 3.0 s of long-frame lock wait. Timed sites (file-read callbacks, access violations, heap) never held > 28 ms.
- **H-VFS1 confirmed and fixed (Run 103v, same-build A/B):** the game looks up `.zzz` files that don't exist in the game root (`engine.zzz`, `pla001_aug_*.zzz`, `zzzgroup.gNN`, mostly distinct names). Each miss listed the root (~140–166 ms on `/sdcard`) under the global lock. T-010's listing cache: menu frames > 100 ms 31 → 1, lock-bound frames 20 → 0 (menu) and 106 → 0 (whole run vs Run 103u), idle 67 ms frames 9% → 4%. Combat stays GPU-bound (~61 ms); its remaining > 75 ms frames aren't lock-bound. The same A/B also removed the Silicon Knights logo chug (logo frames > 100 ms 48 → 3). User: "by far the best performance we've seen yet", quick loading, attract → menu hitching gone.
- **Attract → main-menu stutter: resolved by T-010 (Run 103v).** Run 103s located it (frames 566–882 ms, CP blocked in bind/prim); Runs 103t/103u/103v traced it to the global lock held by VFS directory listings.
- **H-P2' (combat spikes 184–400 ms) largely superseded:** Runs 103t/103u showed they were waits on the global lock, and with T-010 Arm A combat has 0 frames > 100 ms in 60 s (12 > 75 ms, none lock-bound, `lockw` ≤ 11.7 ms). Whatever remains of the > 75 ms frames is unattributed.
- 30 FPS needs GPU ≤30 ms: −18 ms idle, −30 to −34 ms combat. H-PR1 has to be fixed for any GPU win to reach the screen.

## Next step
1. ~~T-011~~ done (Run 103w): idle CP busy 28.1 ms (IQR 27.7–28.5) vs 28.2 in Run 103v; histogram 8/87/4 %; 0 lock-bound frames. The counters were already cheap after T-010.
2. **Next: H-PC1c card** (vblank-relative timing of VdSwap / GPU completion) for the idle hitch. Then (d) `xfer` breakdown. After that, 105 (`xfer`) / 106 (render passes, start with `shm_up`) for GPU margin; 30 FPS needs GPU ≤ 30 ms (−18 ms idle, −32 ms combat).
2b. **Later, own run (user decision 2026-11-23, not bundled with the H-VFS1 fix): thermal measurement.** Add GPU load and GPU clock to `[port-perf-sys]` (first check whether the app can read the Adreno sysfs nodes on the Thor), and define a fixed thermal test (for example 5 min bridge idle from a cool start), because temperature varies ~10 °C between runs at the same load (idle 63–67 °C in Run 103r vs 72–78 °C in Run 103s). Hypothesis (not measured): heat is mostly the GPU busy ~48 of every 50 ms, plus the CP's `WAIT_REG_MEM` spin (CP thread 74–82% CPU vs ~28 ms of real work per frame; fix = M2c event wait). The user's priority list puts thermals above visual fidelity.
3. Persisted `VkPipelineCache` (boot/first-use stutter) deferred to Run 107 as its own run; needs a pipeline-creation counter first (Rule 2).
4. ~~Silicon Knights logo chug~~: resolved by T-010 (Run 103v A/B, user confirmed). Hypothesis (not measured): the video thread waited behind the VFS listings. The attract → menu stutter is resolved too.

## Open items / known issues
- **Thor lid sensor:** in Run 103q the device slept mid-run with `reason=lid_switch` / `SW_LID -> CLOSED` (logcat) while the user was pausing. The screen went black, and the game kept running headless with no surface. If it repeats, check the clamshell and any magnet nearby (case or controller). After a wake, check that the swapchain is recreated (not yet tested).
- The Mac SDK build is broken by stale PCHs after a macOS update (low priority; needs a clean reconfigure of `out/build/mac-arm64`).
- Gradle needs `JAVA_HOME` set to Homebrew `openjdk@21` (see `.clinerules/20-build-deploy.md`).

## Session handoff notes
_Delete each item once a RUN_LOG entry or card covers it._
- **Confirmed (code):** on Android only `CoarsePerfTimer` timers run. `ScopedPerfTimer` ones (`wait`, `ib`, `t0`, `const`, `oth`) are compiled out (`PORT_PERF_FINE_TIMERS` undefined), so those fields print 0.0 ms. Use coarse timers in new cards.
- **Code fact:** `WAIT_REG_MEM` spins on `sched_yield` (~18,700 iterations, ~10 ms per frame in 3D), so CP thread CPU% cannot separate work from waiting. A candidate for M2c (event wait) once it matters.
- **Code fact (2026-11-22, for the H-UP1a card):** the generated game code takes `global_critical_region` itself. `toohuman_pch.h:348-366` defines `REX_ENTER_GLOBAL_LOCK` / `REX_LEAVE_GLOBAL_LOCK` / `REX_CHECK_GLOBAL_LOCK`, which call `global_critical_region::mutex()` (out-of-line, `src/core/mutex.cpp:16`) and then `.lock()` / `.unlock()` inline, and they are used in 92 of the 479 generated files. So a lock holder can be game code, and game-side hold times can't be timed inside game code (no generated-code or header edits). Hypothesis: these macros are the translated PowerPC interrupt-disable sections.
- **Confirmed (2026-11-23, Run 103v):** `adb shell am start … --es args '…'` is ignored. `SDLActivity.getArguments()` reads a string array (`getStringArrayExtra`), so the game uses its built-in defaults plus `/sdcard/toohuman/user/toohuman.toml`. To set a cvar for one run, add it to the device `toohuman.toml` and restore the file afterwards (or use `--esa args a,b,…` and repeat all four defaults). `.clinerules/20-build-deploy.md` is updated.
- **Save hygiene (since Run 103v):** the game rewrites all four save files when the bridge loads. Before a run, check the device save md5 against `docs/history/save_backups/2026-11-23_thor_pre_run103v/` (SaveGame0 `193a7ae9…`, UserProfile `21d7df65…`); after the run, restore it with `adb push docs/history/save_backups/2026-11-23_thor_pre_run103v/B13EBABEBABEBABE /sdcard/toohuman/user/`.
- **Lid sensor slept the Thor again (Run 103v, 00:38:37, `reason=lid_switch`).** Check `adb logcat -d | grep SW_LID` when a run dies quietly.
- **Tooling:** read Thor logs only through `scripts/android/thor_log.py` (`pull`, `digest --all --from/--to`, `window`, `grep`).
