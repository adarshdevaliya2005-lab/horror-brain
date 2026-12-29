#!/bin/bash
# Mac: double-click this file to start Horror Brain.
cd "$(dirname "$0")" || exit 1

new_enough() { "$1" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; }

if ! new_enough .venv/bin/python; then
  PYTHON=""
  for p in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
           /opt/homebrew/bin/python3 /usr/local/bin/python3 \
           "$HOME/anaconda3/bin/python3" "$HOME/miniconda3/bin/python3" \
           /opt/anaconda3/bin/python3 /opt/miniconda3/bin/python3 \
           /opt/homebrew/anaconda3/bin/python3 "$(command -v python3)"; do
    if [ -x "$p" ] && new_enough "$p"; then PYTHON="$p"; break; fi
  done
  if [ -z "$PYTHON" ]; then
    echo "I need Python 3.10 or newer. Install it from https://www.python.org/downloads/"
    echo "Then double-click this file again."
    exit 1
  fi
  echo "First run: setting up with $PYTHON"
  "$PYTHON" -m venv --clear .venv || exit 1
fi

echo "Checking libraries (the first time takes a few minutes)..."
.venv/bin/python -m pip install -q -r requirements.txt || { echo "Setup failed. Copy the error above to Claude."; exit 1; }

PORT=$(.venv/bin/python -c 'import socket
for port in range(8000, 8020):
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", port)):
            print(port); break')
URL=http://127.0.0.1:$PORT
( for _ in $(seq 60); do curl -s -o /dev/null "$URL" && open "$URL" && break; sleep 1; done ) &
echo "Horror Brain is at $URL. Close this window to stop it."
exec .venv/bin/python -m uvicorn app:app --port "$PORT"
