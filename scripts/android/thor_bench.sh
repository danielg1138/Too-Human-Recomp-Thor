#!/usr/bin/env bash
# Automated Thor idle benchmark (Process v3, docs/PROCESS_V3.md §3.1).
# Route: launch -> shader compile -> session check -> intro skip (A) -> attract -> Start ->
#        Continue Campaign (A) -> bridge idle -> pull log -> force-stop -> restore save (+ toml).
#
# Usage: bash scripts/android/thor_bench.sh LABEL [options]
#   --tag BUILD_TAG     expected [port-build] tag (checked; abort on mismatch)
#   --toml "k = v"      append a line to the device toohuman.toml for this run (restored after)
#   --attract S         seconds on the attract screen (default 60)
#   --idle S            seconds of bridge idle after the first 4,305 d/f window (default 100;
#                       with --ab: enough for 4 full cycles, arms x period x 2 s x 4 + 10)
#   --ab "cvar=v1,v2[,v3]"  T-023 in-launch A/B: cycle cvar through the values every --ab-period
#                       windows (via ab_cvar/ab_values/ab_period_windows in the toml; restored after)
#   --ab-period N       stats windows per arm (default 5)
#   --compile-wait S    cap for the shader compile before the first window (default 420)
#   --no-core-check     skip the pre-launch core_ctl check (paused cores = SLOW session)
#   --cool              wait until cpu-1-9 <= 41 C and gpuss-0 <= 40 C before launch (20 min cap)
#   --no-session-abort  continue even if the session check says SLOW
#   --no-launch         don't launch: wait (10 min cap) for the game to be started by someone else
#                       (AGI, so its capture layer is loaded), drive the same route, and hold bridge
#                       idle until the process exits or --idle S elapses; then pull and restore.
#   --attach            like --no-launch, but also accept a game that is already running
# Writes port/out/thor-logs/<log>.bench.txt (phase times) and screenshots under port/out/thor-logs/shots/.
# Input: raw evdev events on the real controller (adb `input` keyevents don't reach SDL's controller).
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
LABEL="${1:?usage: thor_bench.sh LABEL [options]}"; shift
TAG=""; TOML_EXTRA="log_max_file_size_mb = 64"; ATTRACT=60; IDLE=""; AB=""; AB_PERIOD=5; COOL=0; SESSION_ABORT=1; NO_LAUNCH=0; NO_LAUNCH_ATTACH=0; COMPILE_WAIT=420; CORE_CHECK=1; CUSTOM_SAVE=""; MIN_DPF=""
while [ $# -gt 0 ]; do
  case "$1" in
    --tag) TAG="$2"; shift 2 ;;
    --toml) TOML_EXTRA="$TOML_EXTRA
$2"; shift 2 ;;
    --attract) ATTRACT="$2"; shift 2 ;;
    --idle) IDLE="$2"; shift 2 ;;
    --ab) AB="$2"; shift 2 ;;
    --ab-period) AB_PERIOD="$2"; shift 2 ;;
    --compile-wait) COMPILE_WAIT="$2"; shift 2 ;;
    --save) CUSTOM_SAVE="$2"; shift 2 ;;
    --min-dpf) MIN_DPF="$2"; shift 2 ;;
    --no-core-check) CORE_CHECK=0; shift ;;
    --cool) COOL=1; shift ;;
    --no-session-abort) SESSION_ABORT=0; shift ;;
    --no-launch) NO_LAUNCH=1; shift ;;
    --attach) NO_LAUNCH=1; NO_LAUNCH_ATTACH=1; shift ;;
    *) echo "unknown option $1"; exit 64 ;;
  esac
done

if [ -n "$AB" ]; then  # T-023
  AB_CVAR="${AB%%=*}"; AB_VALUES="${AB#*=}"
  [ -n "$AB_CVAR" ] && [ "$AB_CVAR" != "$AB" ] && [ -n "$AB_VALUES" ] || { echo "--ab wants cvar=v1,v2"; exit 64; }
  AB_ARMS=$(echo "$AB_VALUES" | tr ',' '\n' | grep -c .)
  AB_TOML=$(printf 'ab_cvar = "%s"\nab_values = "%s"\nab_period_windows = %s' "$AB_CVAR" "$AB_VALUES" "$AB_PERIOD")
  TOML_EXTRA="${TOML_EXTRA:+$TOML_EXTRA
}$AB_TOML"
  [ -n "$IDLE" ] || IDLE=$(( AB_ARMS * AB_PERIOD * 2 * 4 + 10 ))
fi
[ -n "$IDLE" ] || IDLE=100

PKG=com.toohuman.recomp
DEFAULT_SAVE=docs/history/save_backups/2026-11-23_thor_pre_run103v/B13EBABEBABEBABE
SAVE_BACKUP="${CUSTOM_SAVE:-$DEFAULT_SAVE}"
DEV_USER=/sdcard/toohuman/user
SHOTS=port/out/thor-logs/shots
mkdir -p "$SHOTS"
TMP="$(mktemp -d)"
log() { echo "[bench $(date +%T)] $*"; }
dev_time() { adb shell date +%T | tr -d '\r'; }

# Save md5 of the run backup and default restore backup.
(cd "$SAVE_BACKUP" && find . -type f | sort | xargs md5 -r) | awk '{print $1}' > "$TMP/save_ref"
(cd "$DEFAULT_SAVE" && find . -type f | sort | xargs md5 -r) | awk '{print $1}' > "$TMP/save_default_ref"
save_ok() { adb shell "cd $DEV_USER/B13EBABEBABEBABE && find . -type f | sort | xargs md5sum" | awk '{print $1}' | diff -q - "${1:-$TMP/save_ref}" >/dev/null; }
backup_device_save() {
  # Auto-backup if device save differs from both the run save and the default bridge save.
  if ! save_ok "$TMP/save_ref" && ! save_ok "$TMP/save_default_ref"; then
    local bdir="docs/history/save_backups/$(date +%Y-%m-%d_%H%M%S)_thor_auto_backup"
    mkdir -p "$bdir"
    if adb pull "$DEV_USER/B13EBABEBABEBABE" "$bdir/" >/dev/null 2>&1; then
      log "auto-backed up modified device save -> $bdir"
    else
      log "WARNING: failed to auto-backup modified device save to $bdir"
    fi
  fi
}
push_save() { backup_device_save; adb shell "rm -rf $DEV_USER/B13EBABEBABEBABE" && adb push "$1" "$DEV_USER/" >/dev/null; }
restore_save() { adb shell "rm -rf $DEV_USER/B13EBABEBABEBABE" && adb push "$DEFAULT_SAVE" "$DEV_USER/" >/dev/null && save_ok "$TMP/save_default_ref" && log "save restored (md5 ok)" || log "SAVE RESTORE FAILED"; }
TOML_BACKUP=""
restore_toml() {
  if [ -n "$TOML_BACKUP" ]; then
    adb push "$TOML_BACKUP" "$DEV_USER/toohuman.toml" >/dev/null
    adb shell cat "$DEV_USER/toohuman.toml" | cmp -s - "$TOML_BACKUP" && log "toml restored" || log "TOML RESTORE FAILED"
  fi
}
cleanup() { adb shell am force-stop $PKG; restore_save; restore_toml; }
abort() { log "ABORT: $*"; cleanup; exit 2; }
# If the bench is killed (session end, Ctrl-C), still stop the game and restore save + toml.
trap 'log "killed: cleaning up"; cleanup; exit 130' INT TERM HUP

adb get-state >/dev/null 2>&1 || { echo "no device"; exit 1; }

# Controller node, found by name (the eventN number can change between boots).
EV=$(adb shell getevent -pl 2>/dev/null | tr -d '\r' | awk '/^add device/{dev=$4} /name:/ && /"Odin Controller"/{print dev; exit}')
[ -n "$EV" ] || { echo "Odin Controller not found"; exit 1; }
press() {  # $1 = evdev key code (304 A, 305 B, 315 Start)
  adb shell "sendevent $EV 1 $1 1; sendevent $EV 0 0 0; sleep 0.12; sendevent $EV 1 $1 0; sendevent $EV 0 0 0"
}
PHYS=$(adb shell dumpsys display | tr -d '\r' | grep -m1 'DisplayDeviceInfo{"Built-in Screen"' | sed -E 's/.*uniqueId="local:([0-9]+)".*/\1/')
shot() { adb exec-out screencap -p -d "$PHYS" > "$SHOTS/$1.png" 2>/dev/null; }
# Screenshot sanity (audit 2026-11-28): a correct bridge shot is ~2.4 MB; broken geometry
# (Run 103au, T-031) gave 180-560 KB. Probe builds (tag contains "probe") may drop pixels on purpose.
SHOT_MIN_BYTES=1500000; SHOT_WARN=""
check_shot() {
  local f="$SHOTS/$1.png" n
  n=$(stat -f %z "$f" 2>/dev/null || stat -c %s "$f" 2>/dev/null || echo 0)
  if [ "$n" -lt "$SHOT_MIN_BYTES" ]; then
    case "$TAG" in
      *probe*) log "screenshot $1.png is $n bytes (probe build: not judged)" ;;
      *) SHOT_WARN="$SHOT_WARN $1=$n"; log "WARNING: screenshot $1.png is only $n bytes (< $SHOT_MIN_BYTES): broken rendering? Open it before trusting this run." ;;
    esac
  fi
}

log "snapshot: $(bash scripts/android/thor_snapshot.sh "bench_$LABEL")"
# AGI/gapit leave the driver render-stage producer and the capture layer enabled (Run 103af: +4.6 ms GPU).
RSTAGE=$(adb shell getprop debug.graphics.gpu.profiler.perfetto | tr -d '\r')
LAYERS=$(adb shell settings get global gpu_debug_layers | tr -d '\r')
[ "$RSTAGE" = 1 ] && log "WARNING: debug.graphics.gpu.profiler.perfetto=1 (render stages on; +GPU time). Set it to 0 unless tracing."
[ "$LAYERS" != null ] && [ -n "$LAYERS" ] && log "WARNING: gpu_debug_layers=$LAYERS (AGI layer injection is on)"
save_ok || { log "pushing run save ($SAVE_BACKUP)"; push_save "$SAVE_BACKUP" && save_ok || abort "failed to push run save"; }

if [ -n "$TOML_EXTRA" ]; then
  TOML_BACKUP="$TMP/toohuman.toml.orig"
  adb shell cat "$DEV_USER/toohuman.toml" > "$TOML_BACKUP"
  cp "$TOML_BACKUP" "$TMP/toohuman.toml.run"; printf '%s\n' "$TOML_EXTRA" >> "$TMP/toohuman.toml.run"
  adb push "$TMP/toohuman.toml.run" "$DEV_USER/toohuman.toml" >/dev/null
  log "toml: appended '$TOML_EXTRA'"
fi

temps() { adb shell 'for z in /sys/class/thermal/thermal_zone*; do t=$(cat $z/type); case $t in cpu-1-9|gpuss-0) echo -n "$t=$(cat $z/temp) ";; esac; done' | tr -d '\r'; }
if [ "$COOL" = 1 ]; then
  end=$(( $(date +%s) + 1200 ))
  while [ $(date +%s) -lt $end ]; do
    r=$(temps); c=$(echo "$r" | sed -E 's/.*cpu-1-9=([0-9]+).*/\1/'); g=$(echo "$r" | sed -E 's/.*gpuss-0=([0-9]+).*/\1/')
    [ "$c" -le 41000 ] && [ "$g" -le 40000 ] && break; sleep 15
  done
fi
START_TEMPS=$(temps)

# Pre-launch core check (2026-11-28): every SLOW session so far started with Qualcomm core_ctl
# pausing the prime core and one mid core (cpu3 cluster active=3, cpu7 active=0; 4 of 4, none of
# 57 FAST runs). If cores are paused,
# abort before the launch instead of failing the session check 3 min later.
cores() { adb shell 'echo "$(cat /sys/devices/system/cpu/cpu3/core_ctl/active_cpus)/$(cat /sys/devices/system/cpu/cpu7/core_ctl/active_cpus)"' | tr -d '\r'; }
CORES_PRE=$(cores); CORES_FIX=none
# A load burst doesn't help (2026-11-28): unpinned spinners stay off the paused cores, and pinned
# ones (taskset f8) unpause them only while they run; core_ctl re-parks them right after.
if [ "$CORE_CHECK" = 1 ] && [ "$CORES_PRE" != "4/1" ]; then
  SB=$(adb shell "cat /proc/sys/walt/sched_boost 2>/dev/null" | tr -d '\r ')
  abort "core_ctl has paused cores (mid/prime active = $CORES_PRE, want 4/1; sched_boost=$SB, was 1 in all 86 fast snapshots and 0 in all 14 slow ones): check ClusterTune / boost setting, rerun (or pass --no-core-check)"
fi

latest_log() { adb shell "ls $DEV_USER/logs/" | tr -d '\r' | grep -E '^toohuman_[0-9]+\.log$' | sort | tail -1; }
last_before=$(latest_log)
if [ "$NO_LAUNCH" = 1 ]; then
  log "waiting for an external launch (AGI), 10 min cap ($START_TEMPS)"
  end=$(( $(date +%s) + 600 ))
  # A launch that happened before this point (e.g. during the snapshot) counts too.
  [ "$NO_LAUNCH_ATTACH" = 1 ] && adb shell pidof $PKG >/dev/null 2>&1 && last_before="(attach)"
  until [ "$(latest_log)" != "$last_before" ] && adb shell pidof $PKG >/dev/null 2>&1; do
    [ $(date +%s) -lt $end ] || abort "no external launch within 10 min"; sleep 3
  done
  T_LAUNCH=$(dev_time); log "external launch seen at $T_LAUNCH"
else
  adb shell am force-stop $PKG
  adb shell "am start -n $PKG/org.libsdl.app.SDLActivity" >/dev/null
  T_LAUNCH=$(dev_time); log "launched at $T_LAUNCH ($START_TEMPS)"
fi
sleep 5
LOGNAME=$(latest_log)
[ "$LOGNAME" != "$last_before" ] || { sleep 5; LOGNAME=$(latest_log); }
L="$DEV_USER/logs/$LOGNAME"
log "log: $LOGNAME"
alive() { adb shell pidof $PKG >/dev/null 2>&1; }
last_dpf() { adb shell "grep 'port-perf\]' $L | tail -1" | tr -d '\r' | sed -nE 's/.*draws=[0-9]+\(([0-9]+)\/f\).*/\1/p'; }
nwin() { adb shell "grep -c 'port-perf\]' $L" 2>/dev/null | tr -d '\r'; }

# 1. Shader compile: wait for the first window (--compile-wait, default 7 min).
end=$(( $(date +%s) + COMPILE_WAIT ))
while [ "$(nwin)" -lt 1 ] 2>/dev/null; do alive || abort "process died during compile"; [ $(date +%s) -lt $end ] || abort "no window after ${COMPILE_WAIT} s"; sleep 5; done
T_COMPILED=$(dev_time); log "first window at $T_COMPILED"
if [ -n "$TAG" ]; then
  adb shell "grep -m1 'port-build' $L" | grep -q "build_tag=$TAG " || abort "build tag is not $TAG"
fi

# 2. Session check on the logo/menu windows (~30 s), via the digest.
sleep 30
adb pull "$L" "$TMP/$LOGNAME" >/dev/null
SESSION=$(python3 scripts/android/thor_log.py digest "$TMP/$LOGNAME" | sed -n '/== session check/,/^$/p' | grep "menu (2 d/f)")
CORES_GAME=$(cores)
log "session: ${SESSION:-no menu row} | core_ctl mid/prime active=$CORES_GAME"
if echo "$SESSION" | grep -q SLOW && [ "$SESSION_ABORT" = 1 ]; then
  abort "session check SLOW: snapshot, reboot the Thor, rerun"
fi

# 3. Intro: wait for the cutscene (>= 1,500 d/f), then skip it with A.
end=$(( $(date +%s) + 120 ))
until [ "$(last_dpf)" -ge 1500 ] 2>/dev/null; do alive || abort "process died before the intro"; [ $(date +%s) -lt $end ] || abort "intro never started"; sleep 2; done
sleep 3; press 304; sleep 8; shot "${LOGNAME%.log}_attract"
T_ATTRACT=$(dev_time); log "attract from $T_ATTRACT (screenshot saved)"

# 4. Attract, then Start -> main menu -> A (Continue Campaign).
sleep "$ATTRACT"
press 315; sleep 5; shot "${LOGNAME%.log}_menu"; T_MENU=$(dev_time)
press 304; log "Continue Campaign at $(dev_time)"

# 5. Gameplay idle: wait for 4,305 d/f (or >= MIN_DPF when --min-dpf is set), then idle for $IDLE seconds.
end=$(( $(date +%s) + 120 ))
if [ -n "$MIN_DPF" ]; then
  until [ "$(last_dpf)" -ge "$MIN_DPF" ] 2>/dev/null; do alive || abort "process died while loading"; [ $(date +%s) -lt $end ] || abort "scene (>= $MIN_DPF d/f) not reached; see the menu screenshot"; sleep 3; done
else
  until [ "$(last_dpf)" = 4305 ]; do alive || abort "process died while loading"; [ $(date +%s) -lt $end ] || abort "bridge idle (4,305 d/f) not reached; see the menu screenshot"; sleep 3; done
fi
T_IDLE=$(dev_time); shot "${LOGNAME%.log}_bridge"; check_shot "${LOGNAME%.log}_bridge"; log "bridge idle from $T_IDLE"
if [ "$NO_LAUNCH" = 1 ]; then
  log "holding bridge idle for the capture (until the app exits or ${IDLE} s)"
  end=$(( $(date +%s) + IDLE ))
  while alive && [ $(date +%s) -lt $end ]; do sleep 5; done
  alive || log "app exited (capture finished?)"
else
  # Second shot mid-idle, so an in-launch A/B usually covers a second arm.
  sleep $(( IDLE / 2 )); shot "${LOGNAME%.log}_bridge2"; check_shot "${LOGNAME%.log}_bridge2"
  sleep $(( IDLE - IDLE / 2 ))
fi
T_END=$(dev_time)

# 6. Pull, stop, restore, summary.
python3 scripts/android/thor_log.py pull ${TAG:+--expect-tag "$TAG"} > "$TMP/pull.txt" 2>&1
cleanup
LOCAL="port/out/thor-logs/$LOGNAME"
cat > "${LOCAL%.log}.bench.txt" <<EOF
label=$LABEL
log=$LOGNAME
tag=${TAG:-unchecked}
toml_extra=$(echo "${TOML_EXTRA:-none}" | tr '\n' ';')
ab=${AB:-none} period=${AB:+$AB_PERIOD}
start_temps=$START_TEMPS
launch=$T_LAUNCH
compiled=$T_COMPILED
attract=$T_ATTRACT
menu=$T_MENU
idle_from=$T_IDLE
idle_to=$T_END
cores_pre=$CORES_PRE cores_after_burst=$CORES_FIX cores_in_menu=$CORES_GAME
shot_warn=${SHOT_WARN:-none}
EOF
log "phases: ${LOCAL%.log}.bench.txt"
python3 scripts/android/thor_log.py digest "$LOCAL" | sed -n '/== session check/,/^$/p'
python3 scripts/android/thor_log.py digest "$LOCAL" --all --from "$T_IDLE" --to "$T_END" | sed -n '/== windows/,$p' | head -3
python3 scripts/android/thor_log.py digest "$LOCAL" --from "$T_IDLE" --to "$T_END" | sed -n '/== segments/,/^$/p'
if [ -n "$AB" ]; then
  python3 scripts/android/thor_log.py digest "$LOCAL" --from "$T_IDLE" --to "$T_END" --by-arm | sed -n '/== by arm/,/^$/p'
fi
[ -n "$SHOT_WARN" ] && log "WARNING: small bridge screenshot(s):$SHOT_WARN (see $SHOTS)"
rm -rf "$TMP"
