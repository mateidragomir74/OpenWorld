PY=../../.venv/Scripts/python.exe
$PY extract.py clean --every 5 --drift base
for d in dark bright warm cool; do $PY extract.py festival --every 15 --drift $d; done
