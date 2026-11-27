# T-021 (probe P2): cap the host image height of the main-RT pitch class

**Run:** Run 103ah   **Type:** **probe** (behavior change, cvar-gated, default off; never shipped). Build tag `R103ah-probe-rth`.
**Written by:** Claude Code, 2026-11-27 (user: "Plan the RT-size probe")

## Goal
Run 103ag showed the Adreno driver sizes bins from the **attachment** (640×2048 → 13 bins of 672×160), not from `renderArea`. Every main-RT (`0x0C84000`, pitch 8, 2x) draw stays inside 640×720 (Run 103af).
- **H-RA2:** host images of 640×720 for the pitch-8 2x render targets cut bins per main-RT pass from 13 to ~5 and the binning stage (5.2 ms/f, Run 103ad).
- **H-DM1c / H-DM1b:** with a smaller attachment the driver may run the ~16 ms geometry pass (2,065 draws, 1.29 M vertices) binned instead of Direct.
This probe bounds that lever. It may look wrong anywhere a pitch-8 2x target uses rows ≥ 720 (other scenes, or EDRAM aliasing at the shared bases); that is acceptable for a probe and is part of what the visual check looks for.

## Files to read
- `sdk/rexglue-sdk/src/graphics/pipeline/render_target/cache.cpp`: `RenderTargetCache::GetRenderTargetHeight` (~850). The only source of host RT height. Callers: `Update` (height used / draw extent clamp, ~594), resolve clear rectangle (~1055), `GetOrCreateRenderTarget` (~1217); `vulkan/render_target_cache.cpp` image creation (~2283) and framebuffer `host_extent` (~2682).
- `include/rex/graphics/pipeline/render_target/cache.h:466–475` (the comment on why the height spans the whole EDRAM period). **Read only; no header change.**

## Exact change
1. Cvars (in `cache.cpp`): `REXCVAR_DEFINE_INT32(probe_rt_height_cap_rows, 0, "GPU", "T-021 probe: cap host RT height (guest pixel rows, before resolution scale) for targets matching probe_rt_height_cap_pitch / 2x MSAA; 0 = off")` and `REXCVAR_DEFINE_INT32(probe_rt_height_cap_pitch, 8, "GPU", "T-021 probe: pitch (tiles at 32 bpp) the cap applies to")`.
2. In `GetRenderTargetHeight`, after the existing computation: if the cap is > 0, `pitch_tiles_at_32bpp == probe_rt_height_cap_pitch` and `msaa_samples == xenos::MsaaSamples::k2X`, return `min(result, align_up(cap, 8))` (8 rows = one EDRAM tile at 2x MSAA, so the height stays a whole number of tiles). Read the cvar once per call (it is cheap; startup-only use is fine for a probe).
3. Log once at startup: `[port-probe-rth] cap_rows=… pitch=… msaa=2x` (only when the cap is on). Existing `[port-rp-seq-pass] area=` shows the new framebuffer height.
4. Nothing else: the cap reaches image creation, framebuffers, render area, transfers, resolves and dumps through the same function, so they stay consistent with each other.

## Do not touch
- `port/generated/**`, `port/toohuman_manifest.toml`, `include/rex/**` (no header change).
- Any other pitch / MSAA class; the swap pass.

## Measurement plan (automated, same as Run 103ag)
Same build `R103ah-probe-rth`, `thor_bench.sh --attract 10`; the cap is set per launch with `--toml` (applies at startup, so two-launch A/B):
| Arm | `probe_rt_height_cap_rows` | render-stage property | Purpose |
|---|---|---|---|
| A | 0 | 0 | baseline on this build (expect gpu ≈ 47.5) |
| B | 720 | 0 | clean GPU / frame time; bridge and attract screenshots |
| C | 720 | 1, 10 s trace at idle | bins and Direct/binned mode per main-RT pass vs Run 103ad / 103ag traces |

## Sanity expectations (smoke check)
- `[port-build] build_tag=R103ah-probe-rth`; Arm B/C print `[port-probe-rth] cap_rows=720 pitch=8 msaa=2x`.
- Arm B/C: main-RT (`0x0C84000`) and its depth (`0x06842E0`) passes print `area=640x720` in `[port-rp-seq-pass]`; other RTs unchanged (e.g. `0x0C08000` 1280×2048, `0x07042E0` 320×2048).
- Arm C trace: main-RT surfaces report height 720 and fewer than 13 bins.
- No crash, no `VK_ERROR` in the log. If the game crashes or the bridge never reaches 4,305 d/f, the probe answers "not safe as a cap" and Arm C is skipped.

## Verdict criteria
- Ceiling: idle GPU (B vs A), main-RT GPU (`main_gpu`), geometry-pass ms and mode (trace), binning stage total.
- Visuals: bridge and attract screenshots B vs A. Missing lighting/shadows, garbage, or black areas → note them; they tell us which other passes rely on rows ≥ 720 (or on the full EDRAM height through aliasing).
- If the ceiling is large and the bridge looks identical: a normal (non-probe) card designs a correct version (e.g. sizing host RTs from the observed used height per key, with re-creation when it grows), with its own A/B and a playtest checkpoint.

## Build / verify (run exactly; stop if a step fails twice)
```bash
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8
```
Success = no `error:` lines. Deploy per `.clinerules/20-build-deploy.md`; property 0 for Arms A/B.

## Act report
- Files changed (reverted after the run, archived as `docs/history/probes/T-021_probe_rt_height_cap.patch`): `src/graphics/pipeline/render_target/cache.cpp` (two cvars, cap in `GetRenderTargetHeight`, `[port-probe-rth]`), build tag `R103ah-probe-rth`. No header changes.
- Build ok; deployed, `cmp` ok; arms `toohuman_061` (aborted SLOW → reboot), `062`, `063`, `064`.
- Unexpected: bins dropped 13 → 5 but binning got more expensive and the geometry pass stayed Direct; GPU unchanged. The render-stage property reset after Arm C didn't take (fixed by hand).

## Review
Probe result in RUN_LOG Run 103ah: H-RA2 holds for bins but gives no GPU time; H-DM1b rejected. Code reverted; Thor back on `R103af-rpseq`, property 0.
