#!/usr/bin/env bash
# q.sh "SQL;" ["SQL2;" ...] -> query results from the render-stage trace
T="/Users/dangualtieri/Documents/Code Projects/too-human/port/out/agi/${TRACE:-th_renderstages_bridge_idle.pftrace}"
printf '%s\n' "$@" | /Applications/AGI.app/Contents/MacOS/gapit perfetto -mode interactive "$T" 2>&1 | grep -v -E "^[0-9:.]+ [IWE]: |^Query:"
