# Build & Deploy (exact commands)

Run all commands from the project root: `/Users/dangualtieri/Documents/Code Projects/too-human`.
Steps marked ⚠️ UNVERIFIED were pieced together from the old history and haven't been re-run since the handoff. Confirm them the first time you use them, then remove the mark.

## Android / Ayn Thor (primary target)
SDK build tree: `sdk/rexglue-sdk/out/build/android-arm64` (single-config Ninja, Release). Output goes to `sdk/rexglue-sdk/out/linux-arm64/` (yes, that name).
```bash
# 1. Incremental SDK build (seconds; verified 2026-11-21)
cmake --build sdk/rexglue-sdk/out/build/android-arm64 --target rexruntime rexgpu-xenos -j8

# 2. Copy into the APK's jniLibs and verify
cp sdk/rexglue-sdk/out/linux-arm64/librexruntime.so sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so port/android/app/src/main/jniLibs/arm64-v8a/
cp sdk/rexglue-sdk/out/linux-arm64/librexruntime.so sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so sdk/rexglue-sdk/out/install/android-arm64/lib/   # link_libmain.sh links against this copy
cmp sdk/rexglue-sdk/out/linux-arm64/librexruntime.so  port/android/app/src/main/jniLibs/arm64-v8a/librexruntime.so
cmp sdk/rexglue-sdk/out/linux-arm64/librexgpu-xenos.so port/android/app/src/main/jniLibs/arm64-v8a/librexgpu-xenos.so

# 3. Build and install the APK (package com.toohuman.recomp). Verified 2026-11-22 (Run 103a).
#    No JDK is on PATH: Homebrew's keg-only openjdk@21 is needed (Gradle 8.12 / AGP 8.7.3; JDK 27 is too new).
#    Check the APK's lib/arm64-v8a/librex*.so with unzip + cmp: the APK size can stay the same between builds.
(cd port/android && JAVA_HOME=/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home ./gradlew assembleDebug)
adb install -r port/android/app/build/outputs/apk/debug/app-debug.apk

# 4. Launch. No args needed: SDLActivity's built-in defaults are --game_data_root=/sdcard/toohuman/extracted
#    --user_data_root=/sdcard/toohuman/user --gpu_plugin=xenos --log_flush_interval=1, plus /sdcard/toohuman/user/toohuman.toml.
adb shell am force-stop com.toohuman.recomp
adb shell "am start -n com.toohuman.recomp/org.libsdl.app.SDLActivity"
```
- **Launch args (confirmed 2026-11-23, Run 103v):** `--es args '…'` is silently ignored, because `SDLActivity.getArguments()` reads a string array. To change a cvar for one run, add `name = value` to the device `toohuman.toml` (pull a copy first, push it back after). `--esa args a,b,c` works too, but it replaces all four defaults, so repeat them.
- Only relink `libmain.so` if `port/src/*.cpp` changed: `bash scripts/android/link_libmain.sh` (it needs `hooks.cpp.o` recompiled first in `port/out/build/android-arm64-release`; get the exact compile line with `ninja -C port/out/build/android-arm64-release -t commands CMakeFiles/toohuman.dir/src/hooks.cpp.o | tail -n 1`). Then copy `libmain.so` to jniLibs.
- Android run logs (verified 2026-11-21): `/sdcard/toohuman/user/logs/toohuman_NNN.log`.
- **Reading Thor logs: never read the raw ~2.5 MB log into context.** Use `scripts/android/thor_log.py` (parsing tested 2026-11-22 against the Run 102 log; the adb pull itself is not yet tested with the device):
  ```bash
  python3 scripts/android/thor_log.py pull --expect-tag R103-instr     # latest log -> port/out/thor-logs/, prints ~4 KB digest
  python3 scripts/android/thor_log.py digest LOG --all --from 00:38:05 --to 00:39:12   # one row per window in a range
  python3 scripts/android/thor_log.py window LOG 00:38:10              # every [port-perf*] line of one window (quote these in RUN_LOG)
  python3 scripts/android/thor_log.py grep LOG port-spike --from T --to T --limit 20
  ```
  The digest shows the build tag check, tag counts, unique discovery addresses, top spikes, and segments (consecutive windows in one draws/f band). Bridge idle (~4,300 d/f) and combat (~4,600 d/f) share a band, so split them with `--all --from/--to`. Next to each log it writes `NAME.summary.log` (only kept tags, prefix removed). Don't run it on files under `~/Snapshots/`; copy them first.
- Android runtime config on device: `/sdcard/toohuman/user/toohuman.toml` (reference copy in `port/android/toohuman_thor.toml`).
- Smoke check: the new log must show a `[port-build]` line from the new build and the expected new `[port-…]` markers. If it doesn't, the wrong .so is running.

## Mac (secondary host)
SDK build tree: `sdk/rexglue-sdk/out/build/mac-arm64` (**Ninja Multi-Config**, so always pass `--config Release`). Output: `sdk/rexglue-sdk/out/mac-arm64/Release/`.
```bash
cmake --build sdk/rexglue-sdk/out/build/mac-arm64 --config Release --target rexruntime rexgpu-xenos -j8
cp sdk/rexglue-sdk/out/mac-arm64/Release/librexruntime.dylib sdk/rexglue-sdk/out/mac-arm64/Release/librexgpu-xenos.dylib port/out/build/mac-arm64-release/
cp sdk/rexglue-sdk/out/mac-arm64/Release/librexruntime.dylib sdk/rexglue-sdk/out/mac-arm64/Release/librexgpu-xenos.dylib sdk/rexglue-sdk/out/install/mac-arm64/lib/
cmp sdk/rexglue-sdk/out/mac-arm64/Release/librexgpu-xenos.dylib port/out/build/mac-arm64-release/librexgpu-xenos.dylib

port/out/build/mac-arm64-release/toohuman \
  --game_data_root="/Users/dangualtieri/Documents/Code Projects/too-human/extracted" \
  --user_data_root="/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/mac-arm64-release/user"
```
- **KNOWN BROKEN (2026-11-21):** the Mac SDK build fails because a macOS update left stale precompiled headers ("PCH compiled for macosx26.0.0 but current target is macosx27.0.0"). The deployed Mac binaries still exist. Fixing this needs a clean reconfigure of the Mac tree. Not urgent while Android is the focus.
- Mac logs: `port/out/build/mac-arm64-release/logs/toohuman_NNN.log`
- Mac save game, check it's intact before launching: `port/out/build/mac-arm64-release/user/B13EBABEBABEBABE/4D5307DE/00000001/TH1_SaveGame0/savegame.txt`
- Relinking the Mac exe after a `hooks.cpp` change (never plain ninja): see `docs/HANDOFF_RUN_048_TO_049.md` §8.
