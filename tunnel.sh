#!/usr/bin/env bash
# Makes the messenger reachable from anywhere (phone, other PCs) through a Cloudflare quick tunnel — no account needed.
# The printed link contains a long secret key; anyone WITHOUT the link cannot use the app. Keep the link private.
cd "$(dirname "$0")"
command -v cloudflared >/dev/null || brew install cloudflared
[ -f data/.api_token ] || { echo "Start the app first (./start.sh) so it creates its key."; exit 1; }
KEY=$(cat data/.api_token)
rm -f data/.tunnel_url
trap 'rm -f data/.tunnel_url' EXIT
echo "Starting tunnel…"
cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8000 2>&1 | while IFS= read -r line; do
  if [[ "$line" =~ https://[a-z0-9-]+\.trycloudflare\.com ]]; then
    url="${BASH_REMATCH[0]}"
    echo "$url" > data/.tunnel_url
    echo ""
    echo "  Your private link (open it on any device, once — it is remembered):"
    echo "  $url/?key=$KEY"
    echo ""
  fi
done
