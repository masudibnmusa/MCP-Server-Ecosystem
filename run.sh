#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

[ -f .env ] || { echo "Missing .env (copy .env.example to .env first)"; exit 1; }
if [[ ! -f data/sample_db/demo.sqlite || ! -f data/sample_calendar.ics ]]; then
    python -m data.seed
fi

startup_dir=$(mktemp -d)
ready_file="$startup_dir/ready"
python -m servers.internal_tools_server.server --transport http --port 8080 --ready-file "$ready_file" &
HTTP_PID=$!
cleanup() {
    kill "$HTTP_PID" 2>/dev/null || true
    wait "$HTTP_PID" 2>/dev/null || true
    rm -f -- "$ready_file"
    rmdir -- "$startup_dir"
}
trap cleanup EXIT

for ((attempt = 0; attempt < 100; attempt++)); do
    if ! kill -0 "$HTTP_PID" 2>/dev/null; then
        echo "Internal tools server exited before it was ready on port 8080." >&2
        exit 1
    fi
    [[ -f "$ready_file" ]] && break
    sleep 0.1
done
if [[ ! -f "$ready_file" ]]; then
    echo "Internal tools server was not ready on port 8080 within 10 seconds." >&2
    exit 1
fi

python -m agent.main "$@"
