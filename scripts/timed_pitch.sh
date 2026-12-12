#!/usr/bin/env bash
# Start the app (camera and model wording on, demo speed) and rehearse the 4-minute pitch three times against the clock,
# with a scripted presenter and three simulated fans. Takes about 13 minutes.
#   bash scripts/timed_pitch.sh [words_per_minute]      (from the repo root; writes data/work/timed_pitch.txt)
cd "$(dirname "$0")/.." || exit 1
mkdir -p data/work
PORT=8766
WPM=${1:-140}
export JOIN_TOKEN=join-timed-pitch ORG_TOKEN=org-timed-pitch-12345678
.venv/Scripts/python.exe -m app.server --port $PORT --speed 10 --llm --site default > data/work/timed_pitch_server.log 2>&1 &
stop_server() {
  powershell -NoProfile -Command "Get-NetTCPConnection -State Listen -LocalPort $PORT -ErrorAction SilentlyContinue | ForEach-Object { \$p = Get-CimInstance Win32_Process -Filter \"ProcessId=\$(\$_.OwningProcess)\"; if (\$p.CommandLine -match 'app\.server --port $PORT') { Stop-Process -Id \$p.ProcessId -Force } }" 2>/dev/null
}
trap stop_server EXIT
for i in $(seq 1 60); do curl -s -o /dev/null "http://127.0.0.1:$PORT/api/fan/config?j=$JOIN_TOKEN" && break; sleep 1; done
: > data/work/timed_pitch.txt
fails=0; n=0
for clip in fan01_pexels-35340079_nova_k_demo_mild_plain.mp4 fan05_pexels-19679435_miru_demo_loud_plain.mp4 fan06_pexels-857173_ilea_demo_loud_plain.mp4; do
  n=$((n+1))
  echo "===== rehearsal $n ($clip)" >> data/work/timed_pitch.txt
  .venv/Scripts/python.exe scripts/timed_pitch.py "$ORG_TOKEN" "$JOIN_TOKEN" "data/fan/$clip" "http://127.0.0.1:$PORT" "$WPM" >> data/work/timed_pitch.txt 2>&1 || fails=$((fails+1))
done
echo "===== failed rehearsals: $fails of 3" >> data/work/timed_pitch.txt
grep -E "^=====|^TOTAL|^would take|^RESULT|MISSING|scene set" data/work/timed_pitch.txt
