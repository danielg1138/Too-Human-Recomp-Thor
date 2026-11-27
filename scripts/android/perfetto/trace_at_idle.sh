#!/usr/bin/env bash
# Wait for the bench script to reach bridge idle, then record 10 s of gpu.renderstages.
cd "/Users/dangualtieri/Documents/Code Projects/too-human"
B=${1:-port/out/agi/bench_own1.txt}
until grep -q -E "bridge idle from|ABORT" "$B" 2>/dev/null; do sleep 2; done
grep -q ABORT "$B" && { echo "bench aborted"; exit 1; }
sleep 10
echo "trace start $(adb shell date +%T)"
adb shell "perfetto --txt -c - -o /data/misc/perfetto-traces/th_renderstages.pftrace" < scripts/android/perfetto/gpu_renderstages.pbtxt 2>&1 | tail -3
echo "trace end $(adb shell date +%T)"
adb pull /data/misc/perfetto-traces/th_renderstages.pftrace "port/out/agi/${2:-th_renderstages_bridge_idle}.pftrace" 2>&1 | tail -1
