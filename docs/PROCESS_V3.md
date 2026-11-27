# Process v3: Faster Loops (retro of Runs 103a–103ab)

Written 2026-11-27 after a retro with the user. It changes **how we get data**, not how we interpret it. It sits next to [PLAN_THOR_30FPS_V2.md](PLAN_THOR_30FPS_V2.md): the plan says *what* to work on, this file says *how* we run experiments. The rules it changes are updated in `AGENTS.md` and `.clinerules/`.

## 1. Retro

### What worked (keep)
- **Hypothesis vs. Confirmed.** It caught three wrong beliefs: "`xfer` is a fixed ~7 ms" (it was 4.9 ms + a 2.7 ms guest depth pass, Run 103ab), "the code got slower" (it was device state, Run 103z-2), and the telemetry sampler on the CP thread (Run 103y).
- **Same-build A/Bs.** Every solid verdict came from one.
- **Real wins came out of it:** paint pipeline (H-PR1, every guest frame reaches the screen), separate present queue (H-PR2, CP busy 43 → 28 ms), VFS listing cache (H-VFS1, menu/logo stutter gone).

### What didn't
- **GPU time in bridge idle is 48 ms, the same as Run 102.** Every win so far was CPU, pacing or stutter. 30 FPS needs GPU ≤ 30 ms (−18 ms idle) and the GPU is 99% busy (kgsl, Run 103z-2).
- **We were rebuilding a GPU profiler one counter per run** (per-pass tags → destination split → guest-draw attribution: T-007, T-015, T-016).
- **Each run cost ~30 min and one user playthrough**, most of it waiting:

  | Step | Time |
  |---|---|
  | Snapshot + cool-down gate | 2–15 min |
  | Launch + shader compile | ~3 min |
  | User plays the route | ~4 min, plus waiting |
  | Pull, analysis, RUN_LOG, memory-bank, commits | ~10 min |
  | Card approval | one extra turn per card |

- **One avoidable lost run:** T-016's first Arm A had a blind counter. The menu window already showed `0` where `xfer` had guest draws; nobody checked a sanity expectation.

## 2. New process: two loops

**Inner loop (agent only, automated, many experiments per hour):**
1. **Automated benchmark** (`scripts/android/thor_bench.sh`, §3.1): launch → wait for the compile → button presses (skip intro, Start, Continue Campaign) → measure bridge idle → stop → restore the save → comparison table. No user needed.
2. **In-launch A/B** (§3.2): the switch under test flips every N windows (A B A B …) inside one launch. Session drift and heat cancel out, and there's one launch instead of two plus a cool-down.
3. **GPU profiler for GPU questions** (§3.3): an Android GPU Inspector (AGI) or Snapdragon Profiler frame capture answers "what does each pass cost, what does it load/store, why was it split" in one go. Our counters stay for A/B regression checks.
4. **Speed-of-light probes** (§3.4): short throwaway experiments that bound each lever's ceiling before we invest in careful work.

**Outer loop (user):** a playtest checkpoint after each confirmed win or batch of wins: visuals, feel, combat. Not every run.

## 3. Details

### 3.1 Automated benchmark
- Inputs via `adb shell input keyevent` (gamepad keycodes) at fixed delays, or a short sequence script. **Unknown:** whether SDL3 forwards these to the game's controller input. First task: a 5-minute test (status in §5).
- The script owns the checklist: snapshot, save md5, launch, `pull --expect-tag`, session check (abort and reboot if SLOW), smoke expectations, force-stop, save restore, toml restore.
- Combat stays manual (needs real play).

### 3.2 In-launch A/B
- A cvar such as `ab_period_windows = N` flips a global `PortAbArm()` flag every N windows. The change under test reads that flag. `[port-perf]` lines carry the current arm, so `thor_log.py` can split windows by arm.
- Use it for any change that can switch at runtime (most render-path changes can). Changes that only take effect at startup keep the two-launch A/B.

### 3.3 GPU profiler
- AGI (desktop app on the Mac, debug APK on the device) or Snapdragon Profiler. **Unknown:** whether either supports the Thor's Adreno 740 driver. Try once (~30 min).
- The deliverable is a short table per capture: passes, GPU time, load/store, draws; the same format as our RUN_LOG tables.

### 3.4 Speed-of-light probes
- Examples: skip the transfer draws, force 1x MSAA on the main RT, skip one post-processing pass, halve the main RT's draws.
- **Allowed to look wrong, never shipped, never combined with a real change, and labeled `probe` in the build tag and RUN_LOG.** Purpose: rank levers by how much GPU time they *could* give back.
- Expected outcome (Hypothesis): the visually-invariant levers add up to 5–10 ms in idle, which tells us early how much a visual trade-off has to buy.

## 4. Rule changes (adopted 2026-11-27, user)
| Rule | Before | Now |
|---|---|---|
| One change per run | Every run | **Behavior changes only.** Instrumentation without behavior change can be batched; when entering a new area, add every counter we'll likely need in one card. |
| Card approval | Every card | **Only behavior changes, visual changes, probes and codegen.** Instrumentation-only cards: write, implement, report. |
| Rule 3 (no visual edits with perf changes) | No exceptions | Unchanged for real changes. **Probes (§3.4) are a labeled exception**, measurement only. |
| Cool-down gate | Every arm | **Only for heat- or CPU-clock-sensitive tests.** Not needed for GPU-only comparisons or in-launch A/B (the GPU stays at 680 MHz). |
| Smoke check | Build tag, lines present | Also **one sanity expectation per new counter** (for example "non-zero on the menu"), written in the card. |
| RUN_LOG | Tables by hand | **Tables generated by script** from the logs; the verdict gets shorter. Hypothesis → Measurement → Result → Verdict stays. |
| Playtests | Every run | **Checkpoints** after confirmed wins; automated runs otherwise. |

Unchanged: Hypothesis vs. Confirmed, same-scene comparisons, Rule 6 hard ABI constraints, Rule 4 deploy checks, git checkpoints and tags, RUN_LOG before the next experiment.

## 5. Order of work
1. Test adb input injection (5 min). → see status below.
2. Write `thor_bench.sh` (automated idle benchmark).
3. Try an AGI capture of bridge idle (and combat once, manually).
4. Persisted `VkPipelineCache` (was Run 107): removes most of the ~3 min compile from every launch. Confirm with `pso_new` that the time is pipeline creation first.
5. In-launch A/B switch.
6. Speed-of-light probes, then the biggest lever. Run 106 (main-pass splits) is likely answered by step 3.
7. Optional: fix the Mac build (stale PCHs) for quick local logic checks.

## Status
- 2026-11-27: document written; rule changes adopted.
- 2026-11-27, step 1 done: **`adb shell input gamepad keyevent` does not reach the game** (virtual device; SDL ignores it). **Raw evdev events on the real controller do:** `sendevent /dev/input/eventN 1 <code> 1/0` + `0 0 0` (A = 304, B = 305, Start = 315; the node is "Odin Controller" in `getevent -pl`, `event9` today; the shell user is in the `input` group). Screenshots: `adb exec-out screencap -p -d <physical id of "Built-in Screen">`. Route: intro cutscene → A skips to attract → Start → main menu → A (Continue Campaign, top item) → bridge idle in ~12 s.
- 2026-11-27, step 2 done: **`scripts/android/thor_bench.sh LABEL [--tag T] [--toml "k = v"] [--attract S] [--idle S] [--cool]`** runs the whole idle benchmark unattended. First test (`toohuman_040.log`, build `R103ab2-xferguest`, label `firsttest`): launch 14:48:18, compile done 14:51:11, session check FAST (menu `proc_cpu` 128.4%), attract 14:51:56, Continue Campaign 14:53:03, bridge idle 14:53:15–14:54:57 (50 windows): p50 49.9 ms, gpu 47.8, CP busy 27.5, same as the manual fast runs (Run 103aa 49.9 / 47.9 / 27.3). Save restored (md5 ok), app stopped. Total ~6.5 min, no user input. Phase times in `port/out/thor-logs/<log>.bench.txt`, screenshots in `port/out/thor-logs/shots/`.
- 2026-11-27, step 4 done (before 3, user choice): **persisted `VkPipelineCache` (T-017, Run 103ac). Warm launch → first frame 16 s instead of 2–3 min;** the startup batch drops from 112–158 s to 1.1 s. An automated benchmark now takes ~4 min instead of ~6.5.
- 2026-11-27, step 3 done (Run 103ad): **AGI System Profile doesn't work on the Thor** (`traced_probes` crash-loops on this kernel; not fixable without root). **Driver render stages via our own Perfetto config work** (`scripts/android/perfetto/`): per-pass GPU time, render mode (binned/Direct), bins, attachment formats. First answer: one Direct-mode main-RT pass ≈ 16 ms per idle frame. AGI Frame Profiler not yet tried.
