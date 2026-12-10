#!/usr/bin/env bash
# One-time: makes https://localhost:8443 trusted by your browsers so the Firebase-hosted page can reach this app.
# macOS will ask for your password once (to trust the local certificate authority).
set -euo pipefail
cd "$(dirname "$0")"
command -v mkcert >/dev/null || brew install mkcert
mkcert -install
mkdir -p data/certs
mkcert -cert-file data/certs/localhost.pem -key-file data/certs/localhost-key.pem localhost 127.0.0.1
echo "Done. Restart with ./start.sh — the app will also listen on https://localhost:8443"
