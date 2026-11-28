# T-042: PROBE, which part of the translated vertex shader costs ~3.3 µs per draw

**Run:** Runs 103bh + 103bi (done; see RUN_LOG)   **Type:** **probe** (breaks visuals; never shipped, reverted). The user asked for it ("Yes, pin it down", 2026-11-28). Build tag `R103bh-probe-vsstrip` (T-040/T-041 probe code + this).
**Written by:** Claude Code, 2026-11-28

## Background
Run 103bg: a trivial VS removes ~10.2 ms of main-RT GPU at 1 triangle per draw with no pixels. The Thor reports `maxStorageBufferRange: 134217728` (128 MB), so the translator splits the 512 MB shared memory into **4 SSBO bindings**. Every shared-memory load in a translated shader becomes a 4-way switch + phi (`LoadUint32FromSharedMemory`).

## Change
Startup cvar `probe_vs_strip` (translator, vertex shaders only, read at translation):
- bit 0: shared-memory loads return their address (no memory read, no switch).
- bit 1: float-constant reads return register r0 (no UBO read).
Values are non-constant, so the driver compiler can't fold away the ALU work.

## Launches (same build, `--cool`, each `--ab "probe_ladder=0,1"`, all with `vulkan_pipeline_cache_file = false`)
`probe_vs_strip` = 0, 1, 2, 3, in that order. Compare main-RT GPU in arm `1` (no pixels + 1 triangle; real VS 15.4, trivial VS 5.2 in Run 103bg).

## Rules
- **H-VS2 (vertex fetch: SSBO loads + 4-way binding switch):** strip=1 arm 1 ≤ strip=0 arm 1 − 4 ms → supported. Fix direction: one shared-memory binding (or a cheaper split), visually invariant.
- **H-VS1 (float-constant UBO reads):** strip=2 ≥ 4 ms below strip=0 → supported.
- **H-VS3 (shader ALU / size):** strip=3 still ≥ 5 ms above the trivial VS (5.2) → the remaining shader body is the cost.
