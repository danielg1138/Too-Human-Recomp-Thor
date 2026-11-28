# Tech Context

## Toolchain
- Host: macOS on Apple Silicon (M3), recently updated to a macOS 27 SDK (this broke the Mac SDK PCHs; see `.clinerules/20-build-deploy.md`).
- Build: CMake + Ninja. Mac SDK tree is **Ninja Multi-Config** (`--config Release`); Android SDK tree is single-config Release.
- Android: NDK at `/opt/homebrew/share/android-ndk`, API 31, `arm64-v8a`, `c++_shared`. The APK is a Gradle project in `port/android` (SDL3 Java activity `org.libsdl.app.SDLActivity`, package `com.toohuman.recomp`). Native libs are **prebuilt** and copied into `port/android/app/src/main/jniLibs/arm64-v8a/`. Gradle doesn't build them.
- Mac rendering uses Vulkan via MoltenVK. Android uses native Vulkan on Adreno.

## Repos and snapshots
| Thing | Location | VCS |
|---|---|---|
| Project (docs, port/src, android project, scripts) | project root | git, `main` → `origin` (`danielg1138/Too-Human-Recomp-Thor`). Forked from upstream; do not pull/merge upstream onto `main` |
| SDK | `sdk/rexglue-sdk` | git: `main` = upstream v0.10.0 (shallow); `too-human` = our work |
| SDL3 Android tweak | `sdk/rexglue-sdk/thirdparty/sdl3` | submodule, local branch `too-human` (local only, can't be pushed upstream) |
| Cumulative SDK patch | `patches/rexglue-runtime-patches.patch` | regenerate with `git -C sdk/rexglue-sdk diff main` |
| Frozen full copy at Run 102 | `~/Snapshots/too-human-2026-11-21-run102/` | APFS clone, don't modify |

Git tag `snapshot-run102` marks the handoff point in both repos.

## Path quirk (important)
The SDK used to live at `~/.gemini/antigravity/brain/0f3ee659-61f1-4679-a890-b51958562b3e/scratch/rexglue-sdk`. That path is now a **symlink** to `sdk/rexglue-sdk`. Every existing CMake cache, Ninja file, `port/CMakePresets.json`, and `scripts/android/link_*.sh` still uses the old absolute path. Re-rooting them would force a full 479-file rebuild, so they were left alone on purpose. Commands always refer to the new path.

## Telemetry tags (grep these in logs)
`[port-perf]` frame breakdown · `[port-perf-ab]` in-launch A/B arm per window (T-023) · `[port-perf-dcb]` replayed commands per main-RT pass (T-026) · `[port-perf-hist]` frame-time histogram · `[port-spike]` frames over 67 ms · `[port-perf-gpu-passes]` per-pass GPU timing (cvar `vulkan_per_pass_timestamps`) · `[port-perf-sys]` thermals/frequencies/thread CPU · `[port-perf-pkts]` PM4 packet timing · `[port-perf-vk]` / `[port-perf-barr]` Vulkan command-stream counts · `[port-perf-res]` / `[port-res-classify]` resolves · `[port-draw-dump]` draw state · `[port-discovery]` interpreter fallbacks · `[port-build]` build identity (use it to confirm the new binary is running) · `[port-lua]` / `[port-sjlj]` / `[port-exit]` hooks.cpp

Notable cvars added by us: `gpu_coarse_timers`, `vulkan_per_pass_timestamps`, `vulkan_coalesce_render_passes`, `clear_memory_page_state` (default false), `protect_zero`.
