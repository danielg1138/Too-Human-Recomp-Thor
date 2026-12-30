# Progress

## Plan status (current plan: `docs/PLAN_THOR_30FPS_V5.md`, 2026-12-23; supersedes V2/V3/V4)
| Phase | Status |
|---|---|
| M0–M1 measurement & attribution | ✅ Done (`M0-telemetry-v2`, Run 102–103) |
| Run 103 CPU/present/VFS/pcache fixes | ✅ Done (T-004, T-006, T-010, T-013, T-017) |
| Shader & GPU wins (T-044, T-050, T-051, T-052) | ✅ Done (default on; bridge GPU 47.9 → 36.1 ms, ~9 GB RAM saved) |
| CP surgical ports (T-053 `#757`, T-054 `#763`) | ✅ Done (`R103cc-cp-fast-on` verified in Run 103cd: bridge CP 25.4 ms, boss CP 41.1 ms −10.5 ms, visually clean) |
| Plan v5 Phase 1 (measurement hygiene: heavy save, `sched_boost`, per-draw timer overhead) | ✅ Done (Runs 103ce–103cf: `gpu_per_draw_timers=false` −4.8 ms bridge CP; `playtest_154` = 4,003 d/f) |
| Plan v5 Phase 2 (Probe 2.2 trivial PS, Counter 2.3 VS tfetch signs, conditional VS `9C5C` spec) | ✅ Done (Runs 103cf–103cg: `vs_tex_draws=0.0/f` closed VS tfetch; Probe 2.2 proved 5.26 ms remaining Main-RT PS shader cost) |
| Plan v5 Phase 3 (RT copy: non-guest-depth `xfer` skip T-060, Smart-fan playtest) | ✅ Done (`R103cm-xfer2-on`: `vulkan_xfer_skip_cross_aspect=2` default on; T-036 retired `0`; bridge `33.5 ms` / `94.8% <=34ms`, boss `44.9 ms` GPU / `28.9 ms` CP) |
| Plan v5 Phase 4 (conditional CP) | ⏭️ Skipped (boss CP already `28.9 ms`!) |
| Plan v5 Phase 5 (30/20 FPS pacing + M3 validation + Audit 12-29) | ✅ **Done (`m3-thor-validated`, `R103cw-m3-final`)** — T-064 v2 + T-065 default on: bridge `29.0 ms` GPU (`33.3/33.3 ms`), Tram/GRNDL-1 playtest **`98.6% <=34 ms` expl**, **`98.2% <=50 ms` heavy** (`62.3% <=34 ms`), worst 10 s **`21.4 fps`** |
| Plan v5 Phase 6 (optional polish: `#788`/`#753` hitches, Ch. 2+ thunks) | Optional future work |

## What works (confirmed)
- Mac: boot, audio, cutscenes, 3D gameplay, menus without flicker.
- Thor: same flow. Sustained gameplay at ~63–72°C. Audio-worker spin, compiler oversubscription, and ring-buffer spin fixed (F1–F3).

## Run history
Full run table (Runs 001–102) and audits: `RUN_LOG.md`. Older narrative: `DEVLOG.md`, `docs/`, `docs/history/`.

## Task log
| Card | Result | Commit/tag |
|---|---|---|
| — | Handoff snapshot | `snapshot-run102` (both repos) |
| T-001 | `[port-perf-cp]` CP busy/wait split | SDK `6df3324` |
| T-002 | `[port-perf-present]` presenter timers (review fixes applied) | SDK `71c4306` |
| — | `scripts/android/thor_log.py` log digest | project `e388d81` |
| Run 103a | Deployed + benchmark (`toohuman_016.log`) | `run-103` (both repos) |
| T-003 | `[port-perf-paint]` paint-path segment timers | SDK `1a25f8d` |
| Run 103a-3 | Deployed + benchmark (`toohuman_017.log`), H-PR1 located in `imgwait` | `run-103a3` (both repos) |
| T-004 | Keep swapchain paint pipeline (H-PR1a fix) + `pipe_wait#`/`pipe_new#` | SDK `7190b4a` |
| Run 103p | Deployed + benchmark (`toohuman_018.log`), H-PR1a confirmed, H-PR2 found | `run-103p` (both repos) |
| T-005 | Queue-lock wait vs call timers (`[port-perf-qlock]`, `qlock[]`, `[port-perf-qinfo]`), tag `R103q-qlock` | SDK `36ddc5a` |
| Run 103q | Deployed + benchmark (`toohuman_019.log`), H-PR2 confirmed (CP submit = queue-lock wait) | `run-103q` (both repos) |
| T-006 | Present from a second graphics-family queue (H-PR2 fix), cvar `vulkan_separate_present_queue`, tag `R103r-presentq` | SDK `0f8084b` |
| Run 103r | Deployed + benchmark (`toohuman_021.log`), lock wait gone, idle 67 ms frames 12% → 3% | `run-103r` (both repos) |
| T-007 | Per-frame GPU time on spike frames (`[port-spike-gpu]`, `[port-perf-gpuf]`) + render-pass ends by call site (`[port-perf-rpend]`), tag `R103s-gpuframe` | SDK `ad7e186` |
| Run 103s | Deployed + benchmark (`toohuman_022.log`), H-PC1 rejected, top rp-end site `shm_up`, menu stutter located | `run-103s` (both repos) |
| T-008 | Shared-memory upload + index-conversion counters (`[port-perf-up]`, new `[port-spike]` fields), tag `R103t-upload` | SDK `70d8074` |
| Run 103t | Deployed + benchmark (`toohuman_023.log`), H-UP1 confirmed (CP blocked on the global lock), timer overhead ~2–4 ms idle | `run-103t` (both repos) |
| T-009 | Lock hold timers by site (`[port-lock]`, `[port-lock-hold]`) + contended-only CP lock timer, tag `R103u-lockhold` | SDK `9fe5a95` |
| Run 103u | Deployed + benchmark + simpleperf (`toohuman_024.log`, `run103u_perf_*.data`), lock holder = `VirtualFileSystem::ResolvePath` directory listing for missing files | `run-103u` (both repos) |
| T-010 | mtime-checked directory-listing cache for VFS misses (H-VFS1 fix) + `[port-vfs]`/`[port-vfs-miss]`, cvar `vfs_dir_listing_cache`, tag `R103v-vfscache` | SDK `33f5b4e` |
| Run 103v | Deployed + A/B (`toohuman_026.log` cache on, `toohuman_028.log` cache off), H-VFS1 confirmed and fixed: menu > 100 ms frames 31 → 1, lock-bound frames 106 → 0 | `run-103v` (both repos) |
| T-011 | Compile out T-008/T-009 per-call counters (`PORT_UPLOAD_TELEMETRY` / `PORT_LOCK_TELEMETRY`, default 0), tag `R103w-telemoff` | SDK `276c9fb` |
| Run 103w | Deployed + benchmark (`toohuman_029.log`), idle CP busy 28.2 → 28.1 ms (no measurable change), clean baseline | `run-103w` (both repos) |
| T-012 | Vblank-phase telemetry (`[port-vbl]`, `[port-vbl-frame]`), tag `R103x-vblank` | SDK `92a6327` |
| Run 103x | Deployed + benchmark (`toohuman_030.log`), CP swap vblank-gated, guest 2 frames ahead, 44/69 idle 4-vblank frames follow the telemetry window | `run-103x` (both repos) |
| T-013 | `[port-perf-sys]` sampler on a worker thread (cvar `perf_sys_sampler_async`), `[port-perf-win]` timer, tag `R103y-sysasync` | SDK `d5a2c14` |
| Run 103y | Same-build A/B (`toohuman_031.log` async, `toohuman_032.log` inline), H-PC1d confirmed: window-adjacent 4-vblank frames 45 → 8; session base rate higher than Run 103x | `run-103y` (both repos) |
| T-014 | Core placement + GPU clock telemetry (`[port-perf-topo]`, `[port-perf-cpcpu]`, `[port-perf-place]`, `[port-perf-gpuclk]`, cvar `perf_sys_place_hz`), `thor_log.py` `cp7%`/`gmhz`, tag `R103z-place` | SDK `f19435b` |
| Run 103z | Deployed + benchmark (`toohuman_033.log`), H-SD1 partly supported: CP 86% on prime, placement explains ≲ 1 ms; guest threads on mid cores; GPU 680 MHz / busy 99% | `run-103z` (both repos) |
| Run 103z-2 | Same build after a reboot (`toohuman_034.log`): fast session (CP busy 27.4, 67 ms frames 1.1%); drift confirmed as device state; guest threads 0 → 17–20% on prime; `thor_snapshot.sh` added | `run-103z2` (both repos) |
| T-015 | `xfer` breakdown: per-destination GPU tag (`[port-perf-xfer-gpu]`), per-destination/mode summary (`[port-perf-xfer]`), source→destination pairs (`[port-perf-xfer-pairs]`), tag `R103aa-xfer` | SDK `6591261` |
| Run 103aa | Deployed + benchmark (`toohuman_035.log`), `xfer` split: 2x main depth 42% with 958 guest-like draws/f (H-XF1), real transfers ≈ 4.3 ms (depth ping-pong on base 736) | `run-103aa` (both repos) |
| T-016 | Guest draws in transfer passes (`[port-perf-xfer-guest]`, `xd=`), cvar `vulkan_xfer_pass_reuse`; fix for the blind counter (`3d1215e`), tag `R103ab2-xferguest` | SDK `9e78479`, `3d1215e` |
| Run 103ab | Same-build A/B (`toohuman_037` reuse, `toohuman_038` no reuse): H-XF1 confirmed, real `xfer` 4.9 ms, reuse saves 0.4 ms (stays default) | `run-103ab` (both repos) |
| T-017 | Persisted `VkPipelineCache` + `[port-pso-startup]` / `[port-pso-cache]`, cvar `vulkan_pipeline_cache_file`; `VK_INCOMPLETE` retry fix, tag `R103ac2-pcache` | SDK `574bcdc`, `995b324` |
| Run 103ac | Automated (`thor_bench.sh`), cold / warm / off: startup batch 112 / 1.1 / 158 s, launch → first frame 2:02 / 0:16 / 2:48; idle unchanged | `run-103ac` (both repos) |
| T-018 | AGI capture attempt → driver render-stage trace via own Perfetto config (`scripts/android/perfetto/`) | `run-103ad` |
| T-019 | Ordered render-pass sequence dump (`[port-rp-seq]`, `[port-rp-seq-pass]`, cvar `perf_rp_seq_period_s`), tag `R103af-rpseq` | SDK `a7a486b`, `run-103af` |
| T-023 | In-launch A/B switch (`ab_cvar` / `ab_values` / `ab_period_windows`, `[port-perf-ab]`, `ab=` in `[port-rp-seq]`), `thor_log.py --by-arm` / `rpseq`, `thor_bench.sh --ab`, tag `R103aj-ab` | SDK `10fdd7c`, `run-103aj` |
| T-024 | **Probe** P3 v2 on every main-RT guest pass, in-launch A/B/C (`R103ak-probe-geo2`, reverted; patch archived) | `run-103ak` |
| T-025 | **Probe** P4, first triangle per main-RT draw, in-launch A/B/C (`R103al-probe-tri`, reverted; patch archived) | `run-103al` |
| T-026 | Replayed-command counts per main-RT pass (`[port-perf-dcb]`), tag `R103am-dcb` | SDK `fda4a4d`, `run-103am` |
| T-027 | Redundant index-bind elision, cvar `vulkan_elide_redundant_index_binds` (default off; no gain, Run 103an), tag `R103an-ibelide` | SDK `5ae3100`, `run-103an` |
| T-028 | **Probe** P5, constants set bound once per main-RT pass (`R103ao-probe-const`, reverted; patch archived) | `run-103ao` |
| T-029 | Render-stage traces paired with rp-seq (`pair_rpseq.py`) + one-triangle probe (`R103ap-probe-tri-rs`, reverted; patch archived) | `run-103ap` |
| T-030 | shm_up split attribution in the main RT (`[port-shm-split]`, `[port-shm-split-ev]`, cvars `perf_shm_split`, `perf_shm_split_dump_s`), tags `R103aq-shmsplit` / `R103aq2-shmsplit` | SDK (this commit), `run-103aq` |
| T-031 | Vertex upload-ahead in aligned blocks (cvar `shm_vertex_upload_block_kb`, default 0; `[port-shm-ahead]`), tag `R103ar-vtxblock`; Run 103ar: −0.9 ms GPU, H-SS3 partial | SDK (this commit), `run-103ar` |
| T-032 | GPU gap attribution between timed sub-ranges (`[port-gpu-gap]`, `[port-gpu-gap-ev]`, cvar `perf_gpu_gap_dump_s`), sub-range cap 256; T-031 default on; tag `R103as-gpugap` | SDK (this commit), `run-103as` |
| T-033 | Resolve → texture attribution (`[port-tex-load]`, `[port-tex-load-ev]`), tags `R103at-texres` / `R103at2-texres`; `thor_bench.sh` cleans up on kill | SDK (this commit), `run-103at` |
| T-034 | Dump redundancy counter (`[port-dump]`, ~1 redundant/f), **reverted**; the "25–35% slower build" (Run 103au) was broken rendering from T-031 (correction 2026-11-28); tag `R103au2-nodump` after revert | SDK revert commit, `run-103au` |
| T-035 | **Probe** CPU memory streaming vs GPU (`R103av-probe-mem`, reverted; patch archived): +8.1 ms GPU at ~27 GB/s | `run-103av` |
| Runs 103aw–103az | Playtests: broken bridge / missing sword with T-031 on, correct with it off (same flow, build, boot) | `run-103aw` … `run-103az` |
| Run 103ba | Combat + boss playtest, T-031 off: no visual faults; boss arena 8,164 d/f, GPU ~71 ms | `run-103ba` |
| — | T-031 default off (`shm_vertex_upload_block_kb` 64 → 0), tag `R103bb-t031off` (Run 103bb, gpu 47.9) | SDK `1affcc9`, `run-103bb` |
| T-036 | T-031 stale-vertex fix (H-T31a), card written, **parked** (worth ~0.9 ms) | `tasks/active/` |
| T-037–T-040 | **Probes** (reverted, patches archived): per-draw state, fragment scaling, state ladder, bare draws + `[port-draw-kind]` | `run-103bc` … `run-103bf` |
| T-041 | **Probe** trivial VS: translated VS costs ~10 ms/f on the main RT (~3.3 µs/draw) | `run-103bg` |
| T-042 | **Probe** VS strip: fetch ~4.4 ms (binding switch ~2.9), constants ~0.6, rest ~5.2 ms | `run-103bh`, `run-103bi` |
| — | Audit `docs/AUDIT_2026_11_28.md` reviewed; RUN_LOG 103au/103av corrected; memory bank pruned; `thor_bench.sh` screenshot check | project (this commit) |
| T-043 | Driver shader stats per pipeline (`[port-pso-stats]`, cvar `vulkan_pipeline_stats`, `scripts/android/pso_stats.py`), `thor_bench.sh --compile-wait`, tag `R103bj-psostats`; Run 103bj: switch = 4 loads per dword, scratch rare | SDK (this commit), `run-103bj` |
| T-044 | Shared-memory loads via non-uniform descriptor indexing (cvar `vulkan_shared_memory_nonuniform`, default off), tag `R103bk-shmnu`; Run 103bk: −2.0 ms GPU (2 pairs), VS texture reads ÷ 4 | SDK (this commit), `run-103bk` |
| Run 103bl | User playtest T-044 on: "Looked fine"; boss GPU 63.3 (vs 70.6), boss CP busy 45–59 ms | `run-103bl` |
| — | T-044 default on, tag `R103bm-shmnu-on` (Run 103bm, gpu 45.5) | SDK (this commit), `run-103bm` |
| Run 103bn | Timestamp-cost A/B: ≤ ~0.2 ms, timestamps stay on | `run-103bn` |
| T-045 | Split guest registers (cvar `vulkan_spirv_split_registers`, default off) + Vulkan `dump_shaders`, tag `R103bo-splitregs`; Run 103bo: −0.5 ms (inconclusive), PS scratch 46 → 26 | SDK (this commit), `run-103bo` |
| T-046 | Main-RT draws per VS/PS hash (`[port-shader-draws]`, cvar `perf_shader_draws_period_s`), `shader_draws.py`, tag `R103bp-shaderdraws`; Run 103bp: no scratch VS drawn on the bridge; ~40× code expansion | SDK (this commit), `run-103bp` |
| T-047 | Driver IR dump (cvar `vulkan_pipeline_ir_dump`), tag `R103bq-psoir`; Run 103bq: driver returns no IR; SPIR-V: tfetch ~36 %, mul checks ~15 % of top PS | SDK (this commit), `run-103bq` |
| T-048 | **Probe** tfetch without sign handling (reverted, patch archived), tag `R103br-probe-tfetch`; Run 103br: −4.5 ms GPU, p50 34 ms | `run-103br` |
| T-049 | Texture sign counter (`[port-tex-signs*]`) + option C cvar `vulkan_spirv_tfetch_allow_flatten` (no effect), tag `R103bs-tsigns`; Run 103bs: unsigned + gamma only, 1 combo per PS | SDK (this commit), `run-103bs` |
| T-050 | PS texture-fetch sign specialization (`vulkan_spirv_tfetch_specialize`, default on since `R103bw-tfspec-on`): −3.0/−3.1 ms bridge GPU, 0 sign mismatches, playtest visually clean (Runs 103bt–103bw) | SDK `fe4ce56`, `run-103bw` |
| Run 103bx | `H-CAP1` ClusterTune ON vs. OFF on `playtest_119` (~5,150 d/f): −4.3 ms CP busy at +8–14 °C (max 87.6 °C) → keep cap on | `run-103by` |
| T-051 | Skip eager `.xpso` startup pipeline pre-creation (`vulkan_skip_xpso_startup_prewarm`, default on, `R103by-skipxpso`): recovered ~9 GB driver/kgsl RAM | SDK `692a99a`, `run-103by` |
| T-052 | VS+PS fast multiply + native `OpDot` (`vulkan_spirv_fast_mul`, default on since `R103cb-fastmul-on`): −5.8 ms bridge GPU (Probe 2.1), 327/327 `spirv-val`, 12-min playtest visually clean (Runs 103bz–103cb) | SDK `64212d7`/`185800f`, `run-103cb` |
| T-053 / T-054 | Upstream `#757` (`shm_request_lockfree`, −3.4 ms bridge CP) + `#763` (`cp_type0_bulk`, −2.0 ms bridge CP), default on in `R103cc-cp-fast-on` | SDK `2f821f9`, `run-103cc` |
| Run 103cd | Combined `R103cc-cp-fast-on` smoke check (`toohuman_159`) + combat/boss/Cyberspace playtest (`toohuman_160.1`/`160`): boss CP busy 51.6 → 41.1 ms (−10.5 ms), boss p50 66.3 → 50.1 ms, GPU confirmed #1 bottleneck everywhere, visually clean (D1) | `run-103cd` (both repos) |
| T-055 / Run 103ce | Separate `gpu_per_draw_timers` cvar A/B (`toohuman_161`): **−4.8 ms** bridge CP busy (`24.8 → 20.0 ms`, `1.11 µs/draw`, ~−9 ms projected in boss) → defaulted `false` (`R103ce-drawtimers-off`) | SDK `def98c7`+, `run-103ce` |
| T-056 / Run 103cf | Phase 1.1 `playtest_154` save (`4,003 d/f`) + Counter 2.3 `[port-vs-tex-signs]` (`toohuman_163`): `vs_tex_draws = 0.0/f` → Phase 2.3 VS tfetch spec closed | SDK `db30fa4`, `run-103cg` |
| T-057 / Run 103cg | **Probe 2.2** trivial PS (`toohuman_164`, reverted, patch archived): total GPU −10.0 ms, **Main RT −5.26 ms** (`17.58 → 12.32 ms`) = entire remaining Main-RT PS shader ceiling | `run-103cg` (both repos) |
| T-058 / Run 103ch | Step 3.0 (`thor_bench.sh` auto-backup, `thor_log.py` session check) + Step 3.1 bridge 19-resolve & `xfer` audit (`toohuman_165`, `docs/AUDIT_STEP3_1_RESOLVE_XFER.md`) | SDK `3ef2f84`, `run-103ch` |
| T-059 / Run 103ci | Step 3.2 **Probe** trivial VS + ladder (`toohuman_166`/`167`, reverted, patch archived): Main RT `17.34 ms` = `~8.4 ms` VS + `5.2 ms` PS + `~3.7 ms` floor; fill ≈ 0–1 ms on bridge | `run-103ci` (both repos) |
| T-036 / Run 103cj | Step 3.3 `#757` fast-path fix + H-T31a proof (`unwatched=40 / stale_hits=363`) + writable-page clip fix (`unwatched=0 / stale_hits=0`, **−1.1 ms GPU**, **−1.2 ms CP** on bridge; retired to `0` in Run 103cm after `H-T31b` streamed-vertex corruption in `toohuman_172`) | SDK `b0d82bf`, `run-103cj` |
| T-060 / Runs 103ck–103cm | Cross-aspect `xfer` skip (`vulkan_xfer_skip_cross_aspect = 2`, default on in `R103cm-xfer2-on`): **−2.4 ms** bridge GPU (`xfer` `7.24 → 4.91 ms`), boss GPU `49.9 → 44.9 ms`, boss CP `41.1 → 28.9 ms`; isolation playtest (`173`) + default smoke (`174`: `33.5 ms` GPU, `p50/p90 33.2/34.0`, `94.8% <=34 ms`) visually clean | `run-103cm` (both repos) |
| T-061 / Run 103cn | Phase 5.1 phase-locked 30 FPS swap pacer (`gpu_frame_pace_fps = 30` default on in `R103cn-pace30`): attract **99.9% dead-flat 33.3 ms** (`p50/p90/1%_low = 33.3/33.3/33.3 ms`, `<=17 ms` `36.5% → 0.0%`); steady bridge `96.6% <=34 ms`, `p90` `34.0 → 33.5 ms` | `run-103cn` (both repos) |
| **M3 / Run 103co** | **Phase 5.2 M3 27-min Smart-fan playtest (`toohuman_176.log`, audited `docs/AUDIT_2026_12_29.md`):** partly met (exploration `86.5% <=34ms`, active tram `81.6% <=50ms`, worst 10 s `17.5 fps`; 77/131 tram w parked); rollback tag `m3-thor-30-20fps` kept | `run-103co` / `m3-thor-30-20fps` |
| T-062 / Run 103cp | Audit 12-29 Step 1 (`R103cp-tilecnt`): **`H-TILE1` confirmed** (`ext=2,045/f`, `draws pred_run=4,167/f` = 96.4% of bridge draws, `pred_skip=8/f`); `#757` fast-path stamp fixed (`hz_sub=2.9–5.3/f`) | `run-103cp` (both repos) |
| T-063 / Run 103cq | Audit 12-29 Step 2 (**Probe**, reverted; patch archived): **`H-TILE2` confirmed** (`max_x=632` skipped 2,045/f Tile-2 draws: **−10.6 ms GPU @ 680**, **−7.9 ms CP**, `p50/p90 = 33.3/33.3 ms`) | `run-103cq` |
| T-064 / Runs 103cr–103ct | Audit 12-29 Step 3 (**`R103ct-tilebounds2`**, `vulkan_tile_bounds_mode = 1` default): self-verifying CPU screen bounds + cutscene-quad guard + behind-camera culling — bridge **−1,076 draws/f**, **30.5 ms GPU** (−3.1 ms), **18.7 ms CP**, **`96.4% <=34 ms`** (`1%_low 33.5 ms`); tram/GRNDL-1/Aesir City validated | `run-103ct` (both repos) |
| T-065 / Runs 103cu–103cw | Audit 12-29 Step 4 (**`R103cw-m3-final`**, `vulkan_hoist_shm_uploads = true` default): hazard-free vertex/index upload hoisting ahead of `CmdVkBeginRendering`/`CmdVkBeginRenderPass` — bridge **−1.5 ms GPU (`29.0 ms`)**, **−1.94 ms `def_exec`**, `#79 → #39` RPs (`42p → 7p` Main RT). Tram/GRNDL-1 playtest (`103cv`) passed all §7 M3 bars (`98.6% <=34 ms` expl, `98.2% <=50 ms` heavy, `21.4 fps` worst 10 s); default smoke (`103cw`) clean | `run-103cw` / `m3-thor-validated` (both repos) |
