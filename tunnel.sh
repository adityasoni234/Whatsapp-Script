#!/usr/bin/env bash
# Makes the messenger reachable from anywhere (phone, other PCs) through a Cloudflare quick tunnel — no account needed.
# With a login created (open the app once and create one) the address is protected by username + password.
# Until then the printed link carries a secret key instead; anyone without it cannot use the app.
cd "$(dirname "$0")"
command -v cloudflared >/dev/null || brew install cloudflared
[ -f data/.api_token ] || { echo "Start the app first (./start.sh)."; exit 1; }
KEY=$(cat data/.api_token)
rm -f data/.tunnel_url
trap 'rm -f data/.tunnel_url' EXIT
echo "Starting tunnel…"
cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8000 2>&1 | while IFS= read -r line; do
  if [[ "$line" =~ https://[a-z0-9-]+\.trycloudflare\.com ]]; then
    url="${BASH_REMATCH[0]}"
    echo "$url" > data/.tunnel_url
    ./publish-tunnel.sh "$url"
    echo ""
    if [ -f data/.credentials ] || [ -n "$WA_PASSWORD" ]; then
      echo "  Open this on any device and log in with your username and password:"
      echo "  $url"
    else
      echo "  No login created yet — this link carries a secret key (create a login in the app to use a username instead):"
      echo "  $url/?key=$KEY"
    fi
    echo ""
  fi
done
