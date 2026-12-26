# Step 3.1 Audit: Bridge Resolves & `xfer` Ownership Transfers (Go/No-Go for D2)

> **Sources:** `toohuman_165.log` (`R103ch-resaudit`, `perf_res_classify_period_s = 10`, bridge idle `4,305 d/f`, sample `#111` at `15:44:16.355`), `toohuman_163.log` (`15:14:55` bridge `xfer`), `toohuman_160.log` (`14:45:59` boss `xfer`), and SDK `vulkan/render_target_cache.cpp` + `vulkan/texture_cache.cpp`. Items marked **Hypothesis** are unmeasured.

---

## 1. Bridge Resolve Classification (19 Resolves/Frame, `toohuman_165.log` Sample `#111`)

| # | Type | Src → Dst Format | Dim / MSAA | Base Addr | Size | Usage | Step 3.4 Candidate? |
|---|---|---|---|---|---|---|---|
| `00` | DPTH | `kD24FS8` → `k_24_8_FLOAT` | `1176x456` 1X | `0x1DE10000` | 3,732 KB | `TEXTURE (2048x1024 k_24_8_FLOAT)` | ❌ No — partial shadow atlas update |
| `01` | DPTH | `kD24FS8` → `k_24_8_FLOAT` | `640x720` 2X | `0x1E610000` | 3,600 KB | `TEXTURE (1280x720 k_24_8_FLOAT)` | ❌ No — left half of 2-tile MSAA resolve |
| `02` | COLR | `k_2_10_10_10_FLOAT` → `k_16_16_16_16_FLOAT` | `640x720` 2X | `0x1E9A8000` | 7,200 KB | `TEXTURE (1280x720 k_16_16_16_16_FLOAT)` | ❌ No — left half of 2-tile MSAA resolve |
| `03` | COLR | `k_2_10_10_10_FLOAT` → `k_8` | `640x720` 2X | `0x1DD20000` | 900 KB | `TEXTURE (1280x720 k_8)` | ❌ No — left half of 2-tile MSAA resolve |
| `04` | DPTH | `kD24FS8` → `k_24_8_FLOAT` | `640x720` 2X | `0x1E624000` | 3,600 KB | `NONE` *(right half of `01`, ends `0x1E9A8000`)* | ❌ No — second tile of `01` (NOT unused!) |
| `05` | COLR | `k_2_10_10_10_FLOAT` → `k_16_16_16_16_FLOAT` | `640x720` 2X | `0x1E9D0000` | 7,200 KB | `NONE` *(right half of `02`, ends `0x1F0D8000`)* | ❌ No — second tile of `02` (NOT unused!) |
| `06` | COLR | `k_2_10_10_10_FLOAT` → `k_8` | `640x720` 2X | `0x1DD25000` | 900 KB | `NONE` *(right half of `03`, ends `0x1DE06000`)* | ❌ No — second tile of `03` (NOT unused!) |
| **`07`** | **COLR** | `k_2_10_10_10_FLOAT` → **`k_16_16_16_16_FLOAT`** | **`1280x720` 1X** | **`0x1E9A8000`** | **7,360 KB** | **`TEXTURE (1280x720 k_16_16_16_16_FLOAT)`** | ✅ **YES — full-screen 1X** |
| **`08`** | **COLR** | `k_2_10_10_10_FLOAT` → **`k_2_10_10_10`** | **`1280x720` 1X** | **`0x1E9A8000`** | **3,680 KB** | **`TEXTURE (1280x720 k_2_10_10_10)`** | ✅ **YES — full-screen 1X** |
| `09–11` | COLR | `k_2_10_10_10_FLOAT` → `k_2_10_10_10` | `320x184` 1X | `0x1DD20000` | 240 KB × 3 | `TEXTURE (320x180 k_2_10_10_10)` | 🟡 Defer — small (720 KB total) |
| **`12`** | **COLR** | `k_2_10_10_10_FLOAT` → **`k_2_10_10_10`** | **`1280x720` 1X** | **`0x1E9A8000`** | **3,680 KB** | **`TEXTURE (1280x720 k_2_10_10_10)`** | ✅ **YES — full-screen 1X** |
| `13–15` | COLR | `k_8_8_8_8` → `k_8_8_8_8` | `320x184` 1X | `0x1DD20000` | 240 KB × 3 | `TEXTURE (320x180 k_8_8_8_8)` | 🟡 Defer — small (720 KB total) |
| `16` | COLR | `k_8_8_8_8` → `k_8_8_8_8` | `320x184` 1X | `0x1DD5C000` | 240 KB | `NONE / CPU_READBACK` | ❌ No — small / unbound |
| **`17`** | **COLR** | `k_2_10_10_10_FLOAT` → **`k_2_10_10_10`** | **`1280x720` 1X** | **`0x1E9A8000`** | **3,680 KB** | **`TEXTURE (1280x720 k_2_10_10_10)`** | ✅ **YES — full-screen 1X** |
| `18` | COLR | `k_2_10_10_10_FLOAT` → `k_2_10_10_10` | `1280x720` 2X | `0x1F0D8000` | 3,680 KB | `SWAP / PRESENT` | ❌ No — swapchain present |

### Key Findings from the Bridge Resolve Table
1. **Resolves `07`, `08`, `12`, `17` are the exact prime targets:**
   - All four are **full-screen `1280x720`, `1X` MSAA** (no MSAA resolve required) and match the exact `1280x720` host texture dimensions.
   - Together they account for **18.4 MB out of ~39.3 MB (`46.8%`)** of all texture-bound resolve bytes per frame.
   - Targeting the **~3.7 ms texture reload path** (`2.04 ms` `tex` dispatches + `~1.73 ms` untimed buffer-to-image copy gap confirmed in Run 103cg), skipping reloads for `07`, `08`, `12`, `17` has an estimated ceiling of **~1.7 ms GPU** (**Hypothesis**, proportional to reloaded bytes).
2. **Audit's tile-split warning confirmed:** Resolves `04`–`06` (`NONE / CPU_READBACK`) are the right halves of the `640x720` 2X tiled resolves `01`–`03` (their extents end at the exact end of the `1280x720` textures). None of them may be skipped.
3. **Format-reuse aliasing safety rule (mandatory — prevents Run 092 corruption):**
   - Address `0x1E9A8000` alternates every frame between `k_16_16_16_16_FLOAT` (`02`/`05`, `07`) and `k_2_10_10_10` (`08`, `12`, `17`).
   - Any direct host-texture write to `0x1E9A8000` **must**:
     1. Match exact guest `(base_address, width, height, texture_format)` — never blindly write to a different format at the same address.
     2. Invalidate any *other* cached host textures overlapping `[extent_start, extent_start + extent_length)` (so a stale `k_16_16_16_16_FLOAT` texture isn't sampled after `08` writes `k_2_10_10_10`, and vice versa).
     3. Apply the resolve's **exponent bias (`exp_bias`)** and format conversion (`k_2_10_10_10_FLOAT` → `k_16_16_16_16_FLOAT` or `k_2_10_10_10`) accurately in the copy/compute shader (not a raw `vkCmdCopyImage`, which broke Run 092).
     4. Flip existing `direct_host_resolve` default from `true` → `false` (`render_target/cache.cpp:60`) **first**, before adding any code to `TryResolveCopyDirectly`.
4. **Separate option (single-pass RT→shared-memory shader replacing `dump + cpy`):**
   - `dump + cpy` costs `4.5–5.1 ms` across all 19 resolves (~`0.24 ms` per resolve). Converting `07`/`08`/`12`/`17` alone would only touch ~`1.0 ms` of `dump + cpy` minus replacement cost (~`0.4–0.6 ms`). Skipping the **~3.7 ms texture reload** is the higher-ROI first step.

---

## 2. Non-Guest-Depth `xfer` Audit (`toohuman_163` Bridge & `toohuman_160` Boss)

Total `xfer` is `7.19 ms` (bridge) / `9.43 ms` (boss). Subtracting the guest depth pass (`rt[0x06842E0 b=736 p=8 2x d=1 fmt=1]`: `2.44 ms` / `958 d/f` bridge, `3.19 ms` / `1,805 d/f` boss) leaves **`4.75 ms` (bridge) / `6.24 ms` (boss)** of real EDRAM ownership-transfer copies:

| Destination RT | Bridge | Boss | Passes / Tiles | Modes & Dominant Sources |
|---|---|---|---|---|
| `0x07042E0` (`b=736 p=8 4x d=1`) | **1.30 ms** | **1.28 ms** | 3p / 4,208t | `d2d=5, chd2d=2, chdc2d=1` ← from `0x06842E0` (2x depth), `0x0C84000` (2x color!), `0x070D000` |
| `0x060D000` (`b=0 p=26 1x d=1`) | **0.70 ms** | **0.75 ms** | 2p / 2,816–3,654t | `d2d=1–2, chd2d=1–3` ← from `0x0C88000` / `0x0006800` (color!) & `0x07082D0` / `0x070D000` |
| `0x0C84000` (`b=0 p=8 2x d=0`) | **0.66 ms** | **0.65 ms** | 3p / 2,160t | `c2c=1, d2c=2` ← **2×/f `d2c` from `0x07042E0` (depth→color!)** |
| `0x07082D0` (`b=720 p=16 4x d=1`) | **0.56 ms** | **0.55 ms** | 1p / 2,048t | `d2d=3, chd2d=1` ← from `0x07042E0` |
| `0x070D000` (`b=0 p=26 4x d=1`) | **0.46 ms** | **0.45 ms** | 1p / 2,048t | `d2d=1` ← from `0x060D000` (1x↔4x ping-pong!) |
| `0x0C88000` (`b=0 p=16 2x d=0`) | **0.43 ms** | **0.49 ms** | 1p | ← from `0x06082D0` / `0x07042E0` |
| `0x0D04000` (`b=0 p=8 4x d=0`) | **0.28 ms** | **0.27 ms** | 1p / 736t | `d2c=1` ← from `0x060D000` (depth→color!) |
| `0x0C08000` (`b=0 p=16 1x d=0`) | **0.19 ms** | *(in boss: `0x0006800` 0.63 + `0x0306800` 0.37)* | 1–3p | `d2c` / `c2d` cross-aspect transfers! |

### Top `xfer` Reduction Hypothesis for Step 3.5
- **Cross-aspect (`d2c` and `c2d`) ownership transfers** (copying raw 24-bit depth bits into HDR color RTs `0x0C84000` / `0x0D04000` / `0x0C08000` / `0x0006800`, or color bits into depth RTs `0x07042E0` / `0x060D000` / `0x0306800`) account for **~1.5–2.5 ms/f** across bridge and boss.
- **Hypothesis:** Too Human never intentionally reinterprets raw depth bits as HDR color bits (or vice versa) in these passes — these transfers occur because a new pass binds an EDRAM tile range without an explicit resolve-clear, even though its full-screen draw overwrites every pixel (or depth-writes without reading prior values).
- **Safe test for Step 3.5:** Behind a default-off cvar, skip `d2c`/`c2d` cross-aspect ownership transfers (or elide transfers when the destination is a full-screen unblended overwrite) and verify with bridge A/B + screenshots + combat/boss playtest.

---

## 3. Recommendation (Go / No-Go for Decision D2)

- **Step 3.4 (Targeted direct host resolve skipping texture reload): CONDITIONAL GO** — specifically scoped to the **4 full-screen `1280x720 1X` color resolves (`07`, `08`, `12`, `17`)** at `0x1E9A8000` (`46.8%` of reloaded bytes, **~1.7 ms Hypothesis**), using a compute/graphics shader with proper `exp_bias` + format conversion, strict `(addr, width, height, format)` matching, overlapping-texture invalidation, and `direct_host_resolve` flipped to default `false` first.
- **Step 3.5 (`xfer` cross-aspect `d2c`/`c2d` reduction): GO** — clean, isolated, **~1.5–2.5 ms Hypothesis**, easy to gate behind a default-off cvar and A/B in-launch.
- **Next per Plan v5 order:** Before coding Step 3.4 (**D2**), run **Step 3.2** (2-launch trivial VS probe with ladder, needs **D3b**) and **Step 3.3** (T-036 `#757` fix + instrumentation + fix, needs **D3c**).
