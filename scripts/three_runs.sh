#!/usr/bin/env bash
# Start the app (camera and model wording on) and walk the whole demo path three times in a row, timed.
#   bash scripts/three_runs.sh        (from the repo root; writes data/work/three_runs.txt)
cd "$(dirname "$0")/.." || exit 1
mkdir -p data/work
export JOIN_TOKEN=join-three-runs ORG_TOKEN=org-three-runs-12345678
.venv/Scripts/python.exe -m app.server --port 8765 --speed 10 --llm --site default > data/work/three_runs_server.log 2>&1 &
SERVER=$!
# Git Bash's $! is not the Windows process id of python, so stop the server by the port it listens on.
stop_server() {
  kill $SERVER 2>/dev/null
  powershell -NoProfile -Command "Get-NetTCPConnection -State Listen -LocalPort 8765 -ErrorAction SilentlyContinue | ForEach-Object { \$p = Get-CimInstance Win32_Process -Filter \"ProcessId=\$(\$_.OwningProcess)\"; if (\$p.CommandLine -match 'app\.server --port 8765') { Stop-Process -Id \$p.ProcessId -Force } }" 2>/dev/null
}
trap stop_server EXIT
for i in $(seq 1 60); do curl -s -o /dev/null "http://127.0.0.1:8765/api/fan/config?j=$JOIN_TOKEN" && break; sleep 1; done
: > data/work/three_runs.txt
fails=0
n=0
for clip in fan01_pexels-35340079_nova_k_demo_mild_plain.mp4 fan05_pexels-19679435_miru_demo_loud_plain.mp4 fan06_pexels-857173_ilea_demo_loud_plain.mp4; do
  n=$((n+1)); t0=$(date +%s)
  echo "===== run $n ($clip)" >> data/work/three_runs.txt
  .venv/Scripts/python.exe scripts/demo_check.py "$ORG_TOKEN" "$JOIN_TOKEN" "data/fan/$clip" >> data/work/three_runs.txt 2>&1 || fails=$((fails+1))
  echo "===== run $n took $(( $(date +%s) - t0 )) s" >> data/work/three_runs.txt
done
echo "===== failed runs: $fails of 3" >> data/work/three_runs.txt
grep -E "^=====|steps passed|^FAIL" data/work/three_runs.txt
