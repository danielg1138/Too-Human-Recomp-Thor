#!/usr/bin/env bash
# Device-state snapshot for the Thor, taken before each run (session-drift hunt, Run 103z+).
# Usage: bash scripts/android/thor_snapshot.sh LABEL   -> port/out/thor-logs/snapshots/<time>_<LABEL>.txt
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT_DIR="$ROOT/port/out/thor-logs/snapshots"
mkdir -p "$OUT_DIR"
LABEL="${1:-snap}"
OUT="$OUT_DIR/$(date +%Y%m%d_%H%M%S)_${LABEL}.txt"

adb shell '
echo "== date / uptime"; date; uptime
echo "== battery"; dumpsys battery | grep -E "AC powered|USB powered|status|level|temperature"
echo "== settings"
for k in performance_mode fan_mode low_power dual_screen_display_mode; do
  echo "global $k=$(settings get global $k)"; echo "system $k=$(settings get system $k)"
done
echo "== cpufreq (policy: governor cur min max cap)"
for p in /sys/devices/system/cpu/cpufreq/policy*; do
  echo "$(basename $p): $(cat $p/scaling_governor 2>/dev/null) cur=$(cat $p/scaling_cur_freq 2>/dev/null) min=$(cat $p/scaling_min_freq 2>/dev/null) max=$(cat $p/cpuinfo_max_freq 2>/dev/null) cap=$(cat $p/scaling_max_freq 2>/dev/null)"
done
echo "== cpus online: $(cat /sys/devices/system/cpu/online)"
echo "== cpusets"; for c in top-app foreground background system-background restricted; do echo "$c=$(cat /dev/cpuset/$c/cpus 2>/dev/null)"; done
echo "== core_ctl (cpu: enable min max active)"
for c in 0 3 7; do d=/sys/devices/system/cpu/cpu$c/core_ctl; echo "cpu$c: $(cat $d/enable 2>/dev/null) min=$(cat $d/min_cpus 2>/dev/null) max=$(cat $d/max_cpus 2>/dev/null) active=$(cat $d/active_cpus 2>/dev/null)"; done
# 2026-11-28: paused CPUs and the core_ctl boost flag (boost-as-cause hypothesis rejected the same day).
echo "core_ctl paused=$(grep -c "Paused: 1" /sys/devices/system/cpu/cpu7/core_ctl/global_state 2>/dev/null) boost_on=$(grep -c "Boost: 1" /sys/devices/system/cpu/cpu7/core_ctl/global_state 2>/dev/null)"
echo "== walt tunables"; for f in /proc/sys/walt/*; do [ -f "$f" ] && echo "$(basename $f)=$(cat $f 2>/dev/null | tr "\t\n" "  " | head -c 100)"; done
echo "== gpu"; echo "gpuclk=$(cat /sys/class/kgsl/kgsl-3d0/gpuclk) busy=$(cat /sys/class/kgsl/kgsl-3d0/gpu_busy_percentage) max=$(cat /sys/class/kgsl/kgsl-3d0/max_gpuclk) pwrlevel=$(cat /sys/class/kgsl/kgsl-3d0/thermal_pwrlevel)"
echo "== thermal"
for z in /sys/class/thermal/thermal_zone*; do t=$(cat $z/type); case $t in cpu-1-9|gpuss-0|battery|skin*|*therm*) echo "$t $(cat $z/temp)";; esac; done
echo "== meminfo"; grep -E "MemTotal|MemFree|MemAvailable|Cached|SwapTotal|SwapFree" /proc/meminfo
echo "== loadavg"; cat /proc/loadavg
echo "== top (5 s sample, 20 processes)"; top -b -d 5 -n 2 -m 20 -s 3 -o PID,USER,%CPU,%MEM,NAME | tail -n 22
echo "== top threads (5 s sample, 15 threads)"; top -H -b -d 5 -n 2 -m 15 -s 2 -o TID,%CPU,CPU,NAME,CMD | tail -n 17
' > "$OUT" 2>&1
echo "$OUT"
