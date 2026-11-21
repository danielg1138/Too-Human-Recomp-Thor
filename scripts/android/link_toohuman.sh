#!/bin/bash
set -e
cd "/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/android-arm64-release"

/opt/homebrew/share/android-ndk/toolchains/llvm/prebuilt/darwin-x86_64/bin/clang++ \
  --target=aarch64-none-linux-android31 \
  --sysroot=/opt/homebrew/share/android-ndk/toolchains/llvm/prebuilt/darwin-x86_64/sysroot \
  -g -DANDROID -fdata-sections -ffunction-sections -funwind-tables -fstack-protector-strong \
  -no-canonical-prefixes -D_FORTIFY_SOURCE=2 -Wformat -Werror=format-security -O3 -DNDEBUG \
  -Wl,--build-id=sha1 -Wl,--no-undefined-version -Wl,--fatal-warnings -Wl,--no-undefined \
  -Qunused-arguments -Wl,--gc-sections -Wl,-u,JNI_OnLoad \
  -Xlinker --dependency-file=CMakeFiles/toohuman.dir/link.d \
  CMakeFiles/toohuman_recomp.dir/generated/default/toohuman_init.cpp.o \
  CMakeFiles/toohuman_recomp.dir/generated/default/toohuman_register.cpp.o \
  CMakeFiles/toohuman_recomp.dir/generated/default/toohuman_recomp.*.cpp.o \
  CMakeFiles/toohuman.dir/src/main.cpp.o \
  CMakeFiles/toohuman.dir/src/hooks.cpp.o \
  CMakeFiles/toohuman.dir/Users/dangualtieri/.gemini/antigravity/brain/0f3ee659-61f1-4679-a890-b51958562b3e/scratch/rexglue-sdk/out/install/android-arm64/share/rexglue/windowed_app_main_sdl.cpp.o \
  CMakeFiles/toohuman.dir/Users/dangualtieri/.gemini/antigravity/brain/0f3ee659-61f1-4679-a890-b51958562b3e/scratch/rexglue-sdk/out/install/android-arm64/share/rexglue/rex_app.cpp.o \
  -o toohuman \
  /Users/dangualtieri/.gemini/antigravity/brain/0f3ee659-61f1-4679-a890-b51958562b3e/scratch/rexglue-sdk/out/install/android-arm64/lib/librexruntime.so \
  /Users/dangualtieri/.gemini/antigravity/brain/0f3ee659-61f1-4679-a890-b51958562b3e/scratch/rexglue-sdk/out/install/android-arm64/lib/libspdlog.a \
  /Users/dangualtieri/.gemini/antigravity/brain/0f3ee659-61f1-4679-a890-b51958562b3e/scratch/rexglue-sdk/out/install/android-arm64/lib/libfmt.a \
  -pthread \
  /Users/dangualtieri/.gemini/antigravity/brain/0f3ee659-61f1-4679-a890-b51958562b3e/scratch/rexglue-sdk/out/install/android-arm64/lib/libSDL3.a \
  -lm -lOpenSLES -ldl -llog -landroid -latomic -lm

/opt/homebrew/bin/cmake -E copy_if_different \
  /Users/dangualtieri/.gemini/antigravity/brain/0f3ee659-61f1-4679-a890-b51958562b3e/scratch/rexglue-sdk/out/install/android-arm64/lib/librexruntime.so \
  "/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/android-arm64-release"

/opt/homebrew/bin/cmake -E copy_if_different \
  /Users/dangualtieri/.gemini/antigravity/brain/0f3ee659-61f1-4679-a890-b51958562b3e/scratch/rexglue-sdk/out/install/android-arm64/lib/libTracyClient.so \
  "/Users/dangualtieri/Documents/Code Projects/too-human/port/out/build/android-arm64-release"

echo "LINK SUCCESSFUL"
