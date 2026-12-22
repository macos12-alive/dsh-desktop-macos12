#!/usr/bin/env bash
# Measure GPU-process and renderer CPU seconds of DSH over a fixed duration.
#
# Usage: measure_frame_cost.sh <duration-seconds> <scenario>
#
# Process identification walks the process tree instead of matching --type= flags:
# other Electron applications use the same flags. The DSH main process is the one
# whose command line ends in DeepSeek Harness.app/Contents/MacOS/DeepSeek Harness and
# has no --type= argument; its direct children carry --type=gpu-process / --type=renderer.
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "usage: $0 <duration-seconds> <scenario>" >&2
  exit 2
fi

DURATION=$1
SCENARIO=$2

pids=$(python3 - <<'PY'
import subprocess
import sys

out = subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True).stdout.splitlines()
procs = []
for line in out:
    parts = line.split(None, 2)
    if len(parts) == 3:
        try:
            procs.append((int(parts[0]), int(parts[1]), parts[2].strip()))
        except ValueError:
            pass

mains = [p for p in procs if p[2].endswith("DeepSeek Harness.app/Contents/MacOS/DeepSeek Harness") and "--type=" not in p[2]]
if len(mains) != 1:
    print("expected one DSH main process, found %d: %s" % (len(mains), [p[0] for p in mains]), file=sys.stderr)
    sys.exit(1)
main = mains[0][0]
children = [p for p in procs if p[1] == main]
gpu = [p for p in children if "--type=gpu-process" in p[2]]
renderer = [p for p in children if "--type=renderer" in p[2]]
if len(gpu) != 1 or len(renderer) != 1:
    print("expected one gpu-process and one renderer under DSH main %d; gpu candidates: %s; renderer candidates: %s" % (main, [p[0] for p in gpu], [p[0] for p in renderer]), file=sys.stderr)
    sys.exit(1)
print(gpu[0][0], renderer[0][0], main)
PY
)

GPU_PID=$(echo "$pids" | awk '{print $1}')
RENDERER_PID=$(echo "$pids" | awk '{print $2}')
MAIN_PID=$(echo "$pids" | awk '{print $3}')

cpu_seconds() {
  raw=$(ps -p "$1" -o time= | tr -d ' ')
  awk -F: '{ if (NF == 3) printf "%.2f", $1*3600 + $2*60 + $3; else printf "%.2f", $1*60 + $2 }' <<< "$raw"
}

g0=$(cpu_seconds "$GPU_PID")
r0=$(cpu_seconds "$RENDERER_PID")
t0=$(python3 -c 'import time; print(time.time())')
sleep "$DURATION"
t1=$(python3 -c 'import time; print(time.time())')
g1=$(cpu_seconds "$GPU_PID")
r1=$(cpu_seconds "$RENDERER_PID")

MACOS_VERSION=$(sw_vers -productVersion)
GPU_MODEL=$(system_profiler SPDisplaysDataType 2>/dev/null | awk -F: '/Chipset Model/{gsub(/^[ \t]+/, "", $2); print $2; exit}')

python3 - "$SCENARIO" "$MAIN_PID" "$GPU_PID" "$RENDERER_PID" "$g0" "$g1" "$r0" "$r1" "$t0" "$t1" "$MACOS_VERSION" "$GPU_MODEL" <<'PY'
import sys
scenario, main, gpu, renderer, g0, g1, r0, r1, t0, t1, macos, model = sys.argv[1:13]
print("scenario: %s" % scenario)
print("main_pid: %s" % main)
print("gpu_pid: %s" % gpu)
print("renderer_pid: %s" % renderer)
print("gpu_cpu_seconds: %.2f" % (float(g1) - float(g0)))
print("renderer_cpu_seconds: %.2f" % (float(r1) - float(r0)))
print("elapsed_seconds: %.2f" % (float(t1) - float(t0)))
print("macos_version: %s" % macos)
print("gpu_model: %s" % model)
PY
