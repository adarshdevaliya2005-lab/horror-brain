#!/bin/sh
cd "$(dirname "$0")" || exit 1
[ -d .venv ] || python3 -m venv .venv || exit 1
.venv/bin/python -m pip install -q -r requirements.txt || exit 1
PORT=$(.venv/bin/python -c 'import socket
for port in range(8000, 8020):
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", port)):
            print(port); break')
echo "Horror Brain is at http://127.0.0.1:$PORT (Ctrl+C to stop)"
exec .venv/bin/python -m uvicorn app:app --port "$PORT"
