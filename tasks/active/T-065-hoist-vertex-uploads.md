# T-065: Hazard-Free Vertex/Index Upload Hoisting (`vulkan_hoist_shm_uploads`)

## Goal
Eliminate main-RT `shm_up` render-pass splits (~20–35/f on bridge/exploration, up to 68/f in worst combat) WITHOUT speculative widening (unlike retired T-036). Upload the **exact** requested bytes at the **exact** moment they are requested into the existing staging pool, and hoist only the GPU `vkCmdCopyBuffer` + barrier ahead of the currently open `vkCmdBeginRenderPass` during `DeferredCommandBuffer::Execute`.

## Safety Guarantee
- Only hoists `kShmCallerVertex` and `kShmCallerIndex` uploads while inside an active Vulkan render pass.
- Checks `PortShmPagesUsedSince(first, count, page_log2, rp_start_use_seq) == 0` for every uploaded page range (using T-062's fixed `#757` fast-path page-use stamp!).
- Stamps `PortShmStampUse` on every hoisted destination range so a second upload to the same page inside the same render pass falls back to a normal `EndRenderPass()` split.
- Replays a pre-copy barrier → coalesced `vkCmdCopyBuffer` → post-copy barrier right before `dfn.vkCmdBeginRenderPass`.
- Hot-reload bool cvar `vulkan_hoist_shm_uploads` (**default `false`**).

## Measurement & Stop Rules
- In-launch A/B `vulkan_hoist_shm_uploads=false,true` on bridge (`3,229 d/f`), checking `rpend`, `shm_up`, GPU time, `0 VK_ERROR`, and bridge screenshots.
- **Continue if:** `>= 1 ms` GPU win on bridge (or big `rpend` collapse) + clean manual-launch playtests.
- **Stop if:** any corrupted geometry.

## Result (Run 103cu, `toohuman_184.log`, `R103cu-hoist-up`)
- **Bridge A/B (`vulkan_hoist_shm_uploads=false,true`, `3,228 d/f`, `gmhz=680`, `0 VK_ERROR`):**
  - `shm_up` splits: **`40.6 → 0.0/f`** (`rp` `#79 → #39`, Main RT `rt[0x0C84000]` `42p → 7p`).
  - `[port-perf-hoist]`: `ok=48.5/f copies=48.7/f skip_hz=0.0/f`.
  - GPU: **`30.5 → 29.0 ms` (−1.5 ms)** (Main RT `14.62 → 13.53 ms`, −1.09 ms); `p50/p90 = 33.3/33.3 ms`.
  - CP: `def_exec` **`4.89 → 2.95 ms` (−1.94 ms)**; net `def_exec + rest` **−0.83 ms**.
  - Screenshots (`bridge.png` Arm A, `bridge2.png` Arm B): visually clean.
- **Status:** Beats Audit §6 `>= 1.0 ms` GPU bar. Default remains `false` in `run-103cu` pending user playtest verification (zero geometry/cutscene glitches).
