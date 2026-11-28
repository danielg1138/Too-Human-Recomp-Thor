# T-027: elide redundant index-buffer binds (performance, visually invariant)

**Run:** Run 103an   **Type:** performance (visually invariant by construction). Approved by the user 2026-11-27 ("Both, elision first"). Build tag `R103an-ibelide`.
**Written by:** Claude Code, 2026-11-27

## Hypothesis → measurement
- **H-DC2:** the 1,435 byte-identical index-buffer binds per geometry pass (Run 103am, of 2,036) cost GPU time (state re-emission in the driver's Direct mode).
- Change: in `VulkanCommandProcessor::IssueDraw`, skip `CmdVkBindIndexBuffer` when buffer, offset and index type equal the last bind recorded in the current submission. The tracked state is reset at `BeginSubmission` (one deferred command buffer per submission, replayed once into a fresh `VkCommandBuffer`); no other code binds index buffers in that command buffer. Vulkan keeps the index-buffer binding across pipeline binds and render passes, so output is identical.
- Cvar `vulkan_elide_redundant_index_binds` (default **false** until confirmed), read per draw; in-launch A/B `false,true`, period 5, 8 cycles.
- Verdict rules: geometry pass (`rpseq --by-arm`) faster by ≥ 0.5 ms with non-overlapping ranges → confirmed, make it the default; < 0.3 ms → rejected (H-DC2 not a lever), keep the code off or remove it.

## Sanity expectations
- `[port-perf-ib] elide=1 … elided≈1,450+/f` in idle in arm B, `elided=0` in arm A; `[port-perf-dcb] big … ib=` drops from 2,036 to ~600 with `red≈0` in arm B.
- Bridge screenshot normal.

## Run
`bash scripts/android/thor_bench.sh ibelide --tag R103an-ibelide --attract 10 --ab "vulkan_elide_redundant_index_binds=false,true" --toml "perf_rp_seq_period_s = 2" --idle 170`

## Act report (Claude Code, 2026-11-27)
- Implemented as written in `src/graphics/vulkan/command_processor.cpp` (file-static last-bind state, reset at `BeginSubmission`; `[port-perf-ib]`). One A/B run (`toohuman_073`): sanity expectations met (elided 2,847/f, geometry `ib` 614, `red` 0). Verdict: H-DC2 rejected; default stays off.
