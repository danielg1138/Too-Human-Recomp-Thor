# T-015: `xfer` breakdown by destination, source and mode (plan item 103(d))

**Run:** Run 103aa (one plain run)   **Type:** instrumentation (game behavior and visuals unchanged)
**Written by:** Claude Code, 2026-11-27   **Build tag:** `R103aa-xfer`   **Status:** approved by user 2026-11-27, implemented (SDK `6591261`)

## Goal
`xfer` (render-target ownership transfers) costs **~7 ms of GPU time per frame in every scene** (idle 7.43 ms, 23 passes / 983 draws per frame; even the 323-draw title screen 6.6 ms). It's the second-largest GPU item after the main 2x RT `0x0C84000` (~28 ms), and idle is GPU-bound (kgsl busy 99% at 680 MHz, Run 103z-2). 30 FPS needs GPU ≤ 30 ms (−18 ms in idle). Today all transfer passes share one timing key (`0xFFFFFFFE`), so we can't tell which transfers cost what.

**Background (code reading, Hypothesis):** when the game reuses an EDRAM range for a render target with a different key (format, MSAA, pitch, color vs depth), `RenderTargetCache::Update` records `Transfer`s (source RT, tile range). `VulkanRenderTargetCache::PerformTransfersAndResolveClears` then opens **one transfer render pass per destination RT** (`render_target_cache.cpp` ~5263) and draws one quad set per sorted `TransferInvocation` (~5568). Resolve clears (the `Resolve` path, ~1581) use the same function and open a transfer pass too (~5576), so today's `xfer` number **includes resolve clears**.

**Question this card answers (Measurement):** which destination/source pairs make up the ~7 ms, how many of them repeat every frame, which `TransferMode`s they use, how many are resolve clears rather than copies, and how many tiles each moves. That picks the Run 105 target (for example, the same pair bounced every frame, or clears done as copies). Plan hypothesis for Run 105 (not measured): −3 to −6 ms.

## Files to read
- `sdk/rexglue-sdk/src/graphics/vulkan/render_target_cache.cpp`: `PerformTransfersAndResolveClears` (~4840–5620): the per-destination loop (~5067), `current_transfer_invocations_` build and sort (~5215–5224), the transfer pass (~5263), the draws (~5568), the resolve-clear pass (~5576). The caller in `Update` (~1672) and in the resolve path (~1581).
- `sdk/rexglue-sdk/src/graphics/vulkan/command_processor.cpp`: the transfer overload of `SubmitBarriersAndEnterRenderTargetCacheRenderPass` (~3982), which sets `g_port_perf_current_rt_key = 0xFFFFFFFE` (~4017); `s_gpu_timestamps` sub-range harvest (`sr.tag == 0xFFFFFFFEu` ~576) and `LogAndResetWindow` (~600–720, `xfer:` entry ~633).
- `sdk/rexglue-sdk/src/graphics/command_processor.cpp`: where `g_port_perf_current_rt_key` / `g_port_perf_last_update_rt_key` are defined (~117) and where `PortPerfLogGpuPasses(f_count)` is called in the window block (~1860).
- Headers, read only: `RenderTargetKey` (`include/rex/graphics/pipeline/render_target/cache.h` ~225, 26 bits used), `Transfer` (~304), `TransferMode` / `TransferShaderKey` / `TransferInvocation` (`include/rex/graphics/vulkan/render_target_cache.h` ~477, ~522, ~605).

## Exact change

### 1. Per-destination GPU timing tag
- New global in `src/graphics/command_processor.cpp`, next to `g_port_perf_current_rt_key` (a namespace-scope variable in a `.cpp`, not a class member): `std::atomic<uint32_t> g_port_perf_xfer_tag{0xFFFFFFFEu};` with `extern` declarations in the two Vulkan `.cpp` files that use it.
- In `PerformTransfersAndResolveClears`, right before each of the two `SubmitBarriersAndEnterRenderTargetCacheRenderPass(transfer_render_pass, …)` calls, store `0x80000000u | dest_rt_key.key` (transfer pass, ~5263) or `0xC0000000u | dest_rt_key.key` (resolve-clear pass, ~5576) into `g_port_perf_xfer_tag`.
- In the transfer overload (~4017), store `g_port_perf_xfer_tag.load()` into `g_port_perf_current_rt_key` instead of the literal `0xFFFFFFFEu`, then reset `g_port_perf_xfer_tag` to `0xFFFFFFFEu` (so a transfer pass entered from anywhere else still gets the old tag).
- Tags can't collide: RT keys use 26 bits, so `0x8…`/`0xC…` tags have bits 26–29 clear, unlike `0xFFFFFFFE` / `0xFFFFFFFF`.
- In the timestamp harvest (~576): count a sub-range as `xfer` when `sr.tag == 0xFFFFFFFEu || (sr.tag & 0x80000000u && sr.tag != 0xFFFFFFFFu)`. Same for `rec.xfer` (T-007 per-frame record).
- In `LogAndResetWindow`: **merge every xfer-tagged entry into one `xfer:` entry** before sorting, so `[port-perf-gpu-passes]` keeps its exact format and totals. Then print one new line from the unmerged xfer entries, sorted by time, top 10:
  ```
  [port-perf-xfer-gpu] total=7.43ms(23p/983d) | dst=rt[0x0C84000 b=0 p=8 2x d=0 fmt=3]:3.10ms(4p/400d) clr=rt[0x…]:0.40ms(2p/0d) ...
  ```
  `dst=` is a transfer pass, `clr=` a resolve-clear pass; the RT decode is the same as the existing `rt[…]` text. `total=` must equal the `xfer:` entry in `[port-perf-gpu-passes]` (check in the smoke test).

### 2. CPU-side transfer summary (what each pass moves)
All state file-static in `render_target_cache.cpp`, touched only on the CP thread (where `PerformTransfersAndResolveClears` runs).
- Per destination pass (keyed by the same tag as above), count per window: passes; invocations (draw groups); total tiles (`end_tiles − start_tiles` summed over `current_transfers`); the number of invocations per `TransferMode` (10 modes, print the non-zero ones by short name: `c2c`, `c2d`, `d2d`, `d2c`, `c2s`, `d2s`, `chd2d`, `dhd2d`, and so on, taken from the enum order); a `host_depth` count; stencil-bit draw count; and for resolve clears the cleared rectangle area in tiles.
- Per (source key → destination key) pair: count per window and tiles. Keep at most 64 pairs (a small `std::vector` with linear lookup is fine at ~23 passes per frame); count overflow as `pairs_dropped`.
- New function `void PortXferLogWindow(float f_count)` in `render_target_cache.cpp` (namespace `rex::graphics`, declared `extern` where called), called right after `PortPerfLogGpuPasses(f_count)` in the window block. It prints and resets:
  ```
  [port-perf-xfer] passes=23.0/f inv=31.0/f tiles=1200/f clr_passes=2.0/f pairs=12 dropped=0 | dst=rt[…]:4.0p/f inv=6.0 tiles=300 modes[c2c=6] hd=0 sb=0 | clr=rt[…]:2.0p/f tiles=600 | ...
  [port-perf-xfer-pairs] rt[src…]->rt[dst…]:4.0/f(300t) rt[…]->rt[…]:2.0/f(80t) ...
  ```
  (per-frame averages to one decimal; top 10 destinations by passes; top 12 pairs by count.)

### 3. Build tag
`R103z-place` → `R103aa-xfer`.

Constraints:
- No `include/` changes, no class-layout changes, no generated code. New state is file-static or a namespace-scope global in a `.cpp`.
- `[port-perf-gpu-passes]`, `[port-spike-gpu]` and all other existing lines keep their exact format and totals.
- The CPU-side counters are a few adds per transfer pass (~23 per frame) plus one small linear lookup; no new Vulkan commands, no extra timestamps (the existing per-pass timestamps already cover every transfer pass; `vulkan_per_pass_timestamps` defaults to true and the device `toohuman.toml` doesn't set it, checked 2026-11-27).
- No change to which transfers happen, their order, barriers, or render passes.

### 4. `thor_log.py`
Attach `port-perf-xfer`, `port-perf-xfer-gpu`, `port-perf-xfer-pairs` to the window like the other tags (the `window` command already prints every `[port-perf*]` line). No new digest columns.

## Do not touch
- `port/generated/**`, `toohuman_pch.h`, `port/toohuman_manifest.toml`, `include/rex/**`
- Transfer logic, sorting, merging, pipelines, render passes, barriers; the resolve path's behavior.

## Build / verify (run exactly; stop if a step fails twice)
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -c R103aa-xfer
```
```bash
strings sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so | grep -cE "port-perf-xfer(-gpu|-pairs)?\]"
```
Success = no `error:` lines, tag count 1, format count ≥ 3. Then deploy per `.clinerules/20-build-deploy.md`.

## Run 103aa plan (one arm, default config)
1. `bash scripts/android/thor_snapshot.sh run_103aa`; save md5 check; cool start (≤ ~41 °C `cpu-1-9`).
2. Launch. Smoke check after the shader compile: `build_tag=R103aa-xfer`; the three new lines once per window; `[port-perf-xfer-gpu] total` = the `xfer:` value in `[port-perf-gpu-passes]` (±0.05 ms); **`== session check` menu row FAST** (if SLOW: snapshot, force-stop, reboot, relaunch).
3. Route: attract (~60 s, untouched) → Start → Continue Campaign → **bridge idle ~105 s** → pause. (The title/attract screens are a useful second scene, since `xfer` is ~7 ms there too.) Pull the log, force-stop, restore the save.

## Success criteria (Hypothesis → Measurement)
| Check | Pass |
|---|---|
| New lines present, once per window | yes |
| `[port-perf-xfer-gpu] total` vs `xfer:` in `[port-perf-gpu-passes]` | equal (±0.05 ms) |
| `[port-perf-gpu-passes]` `xfer:` (idle) | ~7.4 ms, 23p/983d (unchanged from Run 103s–103z) |
| Idle p50 / gpu / CP busy | 50.0 / ~48 / ~27.5 (fast session) |
| `pairs_dropped` | 0 |
| Destinations covering ≥ 80% of idle `xfer` time | listed with source, mode, tiles, passes/frame |

**What decides Run 105 (not a verdict on a hypothesis; this is a breakdown):** for the destinations that make up ≥ 80% of the time: (a) pairs that repeat every frame with the same tiles (`N.0/f` with constant tiles) → candidates for skipping or caching; (b) resolve-clear passes (`clr=`) → candidates for a cheaper clear path; (c) depth ↔ color or host-depth modes → format-conversion cost; (d) many small passes → candidates for merging into one pass (the code's own TODO at ~5096). Pick the largest and write the Run 105 card.

## Act report (filled in after the edit)
- Files changed (SDK): `src/graphics/command_processor.cpp` (global `g_port_perf_xfer_tag`, `PortXferLogWindow` declaration and call after `PortPerfLogGpuPasses`, build tag `R103aa-xfer`); `src/graphics/vulkan/command_processor.cpp` (`PortIsXferTag` / `PortRtKeyText`; the transfer overload of `SubmitBarriersAndEnterRenderTargetCacheRenderPass` takes the tag with `exchange(0xFFFFFFFE)`; harvest and `LogAndResetWindow` merge xfer tags into the unchanged `xfer:` entry and print `[port-perf-xfer-gpu]`); `src/graphics/vulkan/render_target_cache.cpp` (file-static summary, `PortXferNotePair` / `PortXferNoteCopyPass` / `PortXferNoteClear` / `PortXferLogWindow`; tag + notes right before the transfer pass and the resolve-clear pass).
- Project: `scripts/android/thor_log.py` attaches the three new tags per window.
- Commands: Android build clean (no `error:`). `grep -c R103aa-xfer` = 1; format count = 3. jniLibs, install copy and APK libs match (`cmp`); APK installed.
- Deviation from the card: resolve-clear entries report the cleared area in guest pixels (`px=`, from the clear rectangle), not tiles.
- Unexpected: none.

## Review (Claude Code, 2026-11-27)
Matches the card. No `include/` or generated-code changes; new state is file-static or one namespace-scope atomic in a `.cpp`. No change to which transfers run, their order, barriers or passes: only a tag store and counters before the two pass entries. `[port-perf-gpu-passes]` keeps its format because all xfer tags merge into one `xfer:` entry (the smoke check compares it with `[port-perf-xfer-gpu] total`). Run 103aa pending.
