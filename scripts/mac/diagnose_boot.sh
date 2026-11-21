#!/bin/bash
set -e

echo "=== Step 1: Pre-launch thermal check ==="
adb shell "cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -n 5"

echo "=== Step 2: Clearing logcat ==="
adb logcat -c

echo "=== Step 3: Launching com.toohuman.recomp ==="
adb shell am start -n com.toohuman.recomp/org.libsdl.app.SDLActivity

sleep 2
PID=$(adb shell pidof com.toohuman.recomp | tr -d '\r\n')
echo "App launched with PID: $PID"

if [ -z "$PID" ]; then
    echo "ERROR: Failed to find PID for com.toohuman.recomp"
    exit 1
fi

echo "=== Step 4: Starting 12-second simpleperf recording during title cards ==="
(
    sleep 4
    echo "=== Thread CPU Usage Snapshot (top -H) ==="
    adb shell "top -H -n 1 -b -p $PID" || true
    echo "=== Thermal Check mid-run ==="
    adb shell "cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -n 5" || true
) &

adb shell "run-as com.toohuman.recomp simpleperf record -p $PID -g --duration 12 -o /data/data/com.toohuman.recomp/perf_title_cards.data"

echo "=== Step 5: Post-run thermal check ==="
adb shell "cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -n 5"

echo "=== Diagnostic Run Complete ==="
