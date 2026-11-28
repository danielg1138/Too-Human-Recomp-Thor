# T-028 (probe P5): cost of the per-draw constants rebind in the geometry pass (H-DC1)

**Run:** Run 103ao   **Type:** **probe** (visuals broken; never shipped). Approved by the user 2026-11-27 ("Both, elision first"). Build tag `R103ao-probe-const`.
**Written by:** Claude Code, 2026-11-27

## Hypothesis → measurement
- **H-DC1:** the per-draw rebind of the constants descriptor set (set 1, 5 dynamic offsets; 2,042 per geometry pass, Run 103am) is the per-draw GPU cost (~5.8 µs/draw, Run 103al).
- `probe_geom_pass` on every main-RT guest pass: mode 1 = empty scissor (reference, no fragments; Run 103ak/al: ~13.1 ms); mode 4 = mode 1 + record only the first constants-only bind per pass (later draws keep the first draw's constants). The empty scissor in both arms removes the confound that wrong constants move geometry on/off screen.
- One launch, `--ab "probe_geom_pass=0,1,4"`. Verdict rules: mode 4's geometry pass ≤ 50% of mode 1's → H-DC1 confirmed as the main per-draw cost; ≥ 85% → rejected; between → partial.

## Change
`src/graphics/vulkan/command_processor.cpp` (file-static; started from the T-024 probe, re-applied by hand on top of T-027): pass flag in `PortRpSeqBegin`/`End`, empty scissor in `IssueDraw`, skip in the graphics descriptor-set bind loop (constants-only binds, set 1, count 1). Counter `[port-probe-geo] mode=… passes=… applied=… const_kept=… const_skipped=…`. Reverted after the run; patch `docs/history/probes/T-028_probe_constants_once.patch`.

## Sanity expectations
Mode 4: `const_skipped` ≈ 2,000+/f, `const_kept` ≈ main-RT passes/f; `[port-perf-dcb] big … first=[…,~1–42,…]` (set-1 binds ≈ passes). Mode 1 geometry pass ≈ 13.1 ms.

## Run
`bash scripts/android/thor_bench.sh const --tag R103ao-probe-const --attract 10 --ab "probe_geom_pass=0,1,4" --toml "perf_rp_seq_period_s = 2"`

## Act report (Claude Code, 2026-11-27)
- Re-applied the T-024 probe by hand (the archived patch conflicted with T-027), added mode 4. One run (`toohuman_074`), reverted, HEAD rebuilt and redeployed (APK libs `cmp` ok, no probe string). Sanity met (`const_skipped=3101/f`, geometry-pass set-1 binds 2). Result: Run 103ao.
