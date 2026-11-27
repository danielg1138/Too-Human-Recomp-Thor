# T-016: Split guest draws out of `xfer` (H-XF1)

**Run:** Run 103ab (same-build A/B)   **Type:** instrumentation (Arm A) + cvar-gated pass-split A/B (Arm B: visuals unchanged, GPU cost may change)
**Written by:** Claude Code, 2026-11-27   **Build tag:** `R103ab-xferguest`   **Status:** approved by user 2026-11-27 ("make the fix"), implemented (SDK `9e78479`)

## Goal
Run 103aa: the transfer passes into the 2x main depth `0x06842E0` record 958 draws/f (3.11 ms, 42% of `xfer`), but the transfer code can issue only ~6 for its 3 `d2d` invocations. `xfer` grows with scene draws (1.4 → 13 ms).

**H-XF1 (Hypothesis):** with dynamic rendering, the guest path `SubmitBarriersAndEnterRenderTargetCacheRenderPass(render_pass, framebuffer)` returns early when a pass with the same framebuffer is open. After a transfer into the main depth buffer, the guest's depth-only draws continue inside the transfer pass and keep its `xfer` timing tag.

**Measurement:** (A) CPU counters, no GPU change: draws issued by the transfer code, and guest draws issued while an `xfer`-tagged pass is open, per destination. (B) cvar `vulkan_xfer_pass_reuse = false`: the guest path ends an open transfer pass and begins its own pass (guest timing tag), which splits the GPU time and shows what the reuse saves on the tiler.

Why not a timestamp in the middle of the pass: it needs a new deferred command (header change), and mid-pass timestamps on Adreno may change how the pass is binned, so the measurement could change the cost it measures.

## Exact change
1. **`render_target_cache.cpp`, transfer draw counter:** declare `uint64_t port_xfer_draws = 0;` right before the transfer pass's `SubmitBarriersAndEnterRenderTargetCacheRenderPass` (after the T-015 block), increment it next to `command_buffer.CmdVkDraw(transfer_vertex_count, 1, 0, 0);`, and after the invocation loop call `rex::graphics::PortXferNoteDraws(dest_rt_key.key, port_xfer_draws)`. `PortXferNoteDraws` adds to a new `draws` field of the destination's `PortXferDest`; `[port-perf-xfer]` prints it as ` xd=N.N` after `sb=` for each `dst=` entry.
2. **`vulkan/command_processor.cpp`, guest draws in a transfer pass:** in `IssueDraw`, right after the guest `SubmitBarriersAndEnterRenderTargetCacheRenderPass(...)`, read `g_port_perf_current_rt_key`; if `PortIsXferTag(key)`, increment a file-static per-tag guest-draw count. In the guest overload's dynamic-rendering early return, count reuse events per tag the same way. Print once per window, right after `[port-perf-xfer-gpu]`:
   ```
   [port-perf-xfer-guest] reuse=3.0/f draws=952.0/f | rt[0x06842E0 …]:3.0p/f 952.0d/f ...
   ```
3. **Cvar** `vulkan_xfer_pass_reuse` (bool, default `true` = today's behavior). When `false`, the dynamic-rendering early return in the guest overload is skipped if the open pass carries an `xfer` tag, so the code ends that pass and begins the guest pass normally (with the guest timing key). Nothing else changes.
4. Build tag `R103aa-xfer` → `R103ab-xferguest`.

Constraints: no `include/` changes, no generated code; state is file-static; default behavior identical to Run 103aa (Arm A only adds counters).

## Run 103ab plan (two arms, same build, same session)
1. Snapshot, save md5, cool start. **Arm A (default):** smoke check (`build_tag`, the new line, session check FAST), route: attract ~60 s → Continue Campaign → bridge idle ~105 s → pause. Pull, force-stop, restore the save.
2. Cool-down gate (same as Run 103y). **Arm B:** append `vulkan_xfer_pass_reuse = false` to the device `toohuman.toml` (backup first), same route; check the user sees no visual difference. Pull, force-stop, restore the save and the original `toohuman.toml`.

## Success criteria / verdict rules
| Check | Arm A (reuse, default) | Arm B (no reuse) |
|---|---|---|
| `[port-perf-xfer-guest] draws` (idle) | ≈ 950/f if H-XF1 holds | ≈ 0 |
| `xd` (transfer-code draws) on `0x06842E0` | ≈ 3–6/f | same |
| `xfer` (idle) | ~7.4 ms | ≈ 4.3 ms if H-XF1 holds |
| Main-scene passes | unchanged | a new `rt[0x06842E0]` entry with ~950 d/f |
| Idle gpu / p50 | ~48 / 50.0 | recorded; the difference vs Arm A = cost (+) or saving (−) of not reusing the pass |
| Visuals | — | unchanged (user) |

**H-XF1 is confirmed** if Arm A counts ≈ 950 guest draws/f in transfer passes and Arm B moves them (and ~3 ms) out of `xfer` into a guest `rt[…]` entry. **Rejected** if the guest count in Arm A is ≈ 0.

## Act report
- Files changed (SDK): `render_target_cache.cpp` (`PortXferNoteDraws`, `draws` field, `xd=` in `[port-perf-xfer]`, counter at the transfer `CmdVkDraw`); `vulkan/command_processor.cpp` (cvar `vulkan_xfer_pass_reuse`, file-static `PortXferGuest` counts, `[port-perf-xfer-guest]` after `[port-perf-xfer-gpu]`, the guest overload's dynamic-rendering early return checks for an xfer tag, guest-draw counter in `IssueDraw`); `command_processor.cpp` (build tag `R103ab-xferguest`). Project: `thor_log.py` attaches `port-perf-xfer-guest`.
- Commands: Android build clean; `grep -c R103ab-xferguest` = 1; new strings present. jniLibs, install copy and APK libs match (`cmp`); APK installed.
- Unexpected: the early-return block exists in both overloads; only the guest overload (`render_pass, framebuffer`) was changed.

## Review (Claude Code, 2026-11-27)
Matches the card. Default (`vulkan_xfer_pass_reuse = true`) keeps the same control flow as Run 103aa, plus counters on the CP thread. With the cvar off, only the case "open pass is xfer-tagged and the guest framebuffer matches" changes: the code ends that pass and begins the guest pass through the normal path. No `include/` or generated-code changes. Run 103ab pending.

## Fix after Run 103ab Arm A (2026-11-27, SDK `3d1215e`)
Arm A (`toohuman_036.log`, build `R103ab-xferguest`) printed `[port-perf-xfer-guest] reuse=0.0/f draws=0.0/f` in idle: the check was blind. `RenderTargetCache::Update` stores the guest key into `g_port_perf_current_rt_key` (~1870) before the guest's `SubmitBarriersAndEnterRenderTargetCacheRenderPass`, so "is the current key an xfer tag" was always false (and the cvar could never take effect). Fix: a file-static `s_port_open_xfer_tag`, set when the transfer overload begins a pass and cleared when the guest overload begins one; the reuse check and the guest-draw counter use it. Build tag `R103ab2-xferguest`. Arm A's `xd=` counts were valid: `0x06842E0` `xd=3.0` vs 958 draws/f in its passes.
