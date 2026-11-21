#!/bin/bash
set -e

echo "=== Ensuring clean state ==="
adb shell am force-stop com.toohuman.recomp
sleep 1

echo "=== Initial Thermals ==="
adb shell "cat /sys/class/thermal/thermal_zone*/temp" 2>/dev/null | sort -n | tail -n 5

echo "=== Launching Too Human ==="
adb shell "am start -n com.toohuman.recomp/org.libsdl.app.SDLActivity --es args '--game_data_root=/sdcard/toohuman/extracted --user_data_root=/sdcard/toohuman/user'"

sleep 1
PID=$(adb shell pidof com.toohuman.recomp | tr -d ' \r\n')
echo "App PID: $PID"

if [ -z "$PID" ]; then
  echo "Failed to start com.toohuman.recomp"
  exit 1
fi

echo "=== Recording 12s simpleperf during title cards / boot ==="
adb shell "run-as com.toohuman.recomp simpleperf record -p $PID -g --duration 12 -o /data/data/com.toohuman.recomp/perf_title_cards_step1.data" &
PERF_PID=$!

sleep 4
echo "=== top -H snapshot during boot ==="
adb shell "top -H -p $PID -n 1 -m 12"

echo "=== Waiting for simpleperf capture to complete ==="
wait $PERF_PID

echo "=== Thermals after 12s boot ==="
adb shell "cat /sys/class/thermal/thermal_zone*/temp" 2>/dev/null | sort -n | tail -n 5

echo "=== Boot capture complete ==="
