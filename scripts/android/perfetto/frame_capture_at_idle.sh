#!/usr/bin/env bash
# AGI frame capture (gapit CLI, no UI) of one bridge-idle frame (Run 103ae, T-018 follow-up).
# Starts gapit (it launches the game with the spy layer), runs thor_bench.sh --no-launch to drive the
# route, and sends <enter> to gapit's -start-defer prompt 10 s into bridge idle.
cd "/Users/dangualtieri/Documents/Code Projects/too-human"
OUT=port/out/agi; TRIG=$OUT/gapit_trigger.txt; : > "$TRIG"
B=$OUT/bench_frame1.txt; G=$OUT/gapit_frame1.txt; rm -f "$B" "$G"
tail -f "$TRIG" | /Applications/AGI.app/Contents/MacOS/gapit trace -api vulkan -serial 3767dd3c \
  -start-defer -capture-frames 1 -out "$OUT/frame_bridge_idle.gfxtrace" \
  "android.intent.action.MAIN:com.toohuman.recomp/org.libsdl.app.SDLActivity" > "$G" 2>&1 &
GPID=$!
bash scripts/android/thor_bench.sh frame_cap --tag R103ac2-pcache --no-launch --no-session-abort --idle 900 > "$B" 2>&1 &
BPID=$!
until grep -q -E "bridge idle from|ABORT" "$B" 2>/dev/null; do kill -0 $GPID 2>/dev/null || { echo "gapit exited early"; tail -20 "$G"; kill $BPID; exit 1; }; sleep 2; done
grep -q ABORT "$B" && { echo "bench aborted"; grep "bench " "$B" | tail -3; kill $GPID; exit 1; }
sleep 10; echo "trigger at $(adb shell date +%T)"; echo >> "$TRIG"
# Wait for gapit to finish writing the capture (30 min cap).
end=$(( $(date +%s) + 1800 )); while kill -0 $GPID 2>/dev/null && [ $(date +%s) -lt $end ]; do sleep 5; done
echo "gapit done at $(adb shell date +%T)"; pkill -f "tail -f $TRIG"
adb shell am force-stop com.toohuman.recomp; wait $BPID
ls -l "$OUT/frame_bridge_idle.gfxtrace" 2>&1; tail -15 "$G"
