#!/usr/bin/env bash
# Usage: ./scripts/try_prompt.sh "3 clips from MrBeast's newest video" [server]
set -e
PROMPT="$1"; SERVER="${2:-http://127.0.0.1:7860}"
BODY=$(python3 -c 'import json,sys;print(json.dumps({"prompt":sys.argv[1]}))' "$PROMPT")
JOB=$(curl -s -X POST "$SERVER/jobs" -H 'Content-Type: application/json' -d "$BODY")
echo "$JOB"
ID=$(echo "$JOB" | python3 -c 'import sys,json;print(json.load(sys.stdin)["job_id"])')
while true; do
  S=$(curl -s "$SERVER/jobs/$ID")
  ST=$(echo "$S" | python3 -c 'import sys,json;j=json.load(sys.stdin);print(j["status"], j["progress"], "-", j["message"])')
  echo "$ST"
  case "$ST" in queued*|running*) sleep 5;; *) echo "$S" | python3 -m json.tool; break;; esac
done
