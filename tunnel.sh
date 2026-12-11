#!/usr/bin/env bash
# Makes the messenger reachable from anywhere (phone, other PCs) through a Cloudflare quick tunnel — no account needed.
# With a login created (open the app once and create one) the address is protected by username + password.
# Until then the printed link carries a secret key instead; anyone without it cannot use the app.
cd "$(dirname "$0")"
DATA="${WA_DATA_DIR:-data}"; UPSTREAM="${WA_UPSTREAM:-http://127.0.0.1:8000}"   # Docker: WA_DATA_DIR=docker-data WA_UPSTREAM=http://127.0.0.1:8080
export WA_DATA_DIR="$DATA"
command -v cloudflared >/dev/null || brew install cloudflared
[ -f $DATA/.api_token ] || { echo "Start the app first (./start.sh)."; exit 1; }
KEY=$(cat $DATA/.api_token)
rm -f $DATA/.tunnel_url
trap 'rm -f $DATA/.tunnel_url' EXIT
echo "Starting tunnel…"
cloudflared tunnel --no-autoupdate --url $UPSTREAM 2>&1 | while IFS= read -r line; do
  if [[ "$line" =~ https://[a-z0-9-]+\.trycloudflare\.com ]]; then
    url="${BASH_REMATCH[0]}"
    [[ "$url" == "https://api.trycloudflare.com" ]] && continue   # cloudflared's own API host, not our tunnel
    echo "$url" > $DATA/.tunnel_url
    ./publish-tunnel.sh "$url"
    echo ""
    if [ -f $DATA/.credentials ] || [ -f $DATA/.allowed_emails ] || [ -n "$WA_PASSWORD" ]; then
      echo "  Open this on any device and log in with your username and password:"
      echo "  $url"
    else
      echo "  No login created yet — this link carries a secret key (create a login in the app to use a username instead):"
      echo "  $url/?key=$KEY"
    fi
    echo ""
  fi
done
