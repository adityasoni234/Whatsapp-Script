#!/usr/bin/env bash
# Publishes the current tunnel address to the Firebase-hosted page (/backend.json) so it finds the messenger by itself.
# Safe to publish: the address alone grants nothing — a login (Google / username) is still required.
cd "$(dirname "$0")"
URL="$1"; [ -n "$URL" ] || exit 0
command -v firebase >/dev/null || { echo "  (firebase CLI not found: open $URL directly, or paste it on the hosted page)"; exit 0; }
mkdir -p frontend/public frontend/dist
printf '{"url":"%s"}\n' "$URL" | tee frontend/public/backend.json > frontend/dist/backend.json
firebase deploy --only hosting --project "${WA_FIREBASE_PROJECT:-whatsapp-d8c76}" >/dev/null 2>&1 \
  && echo "  Hosted page updated: https://${WA_FIREBASE_PROJECT:-whatsapp-d8c76}.web.app now points at this tunnel." \
  || echo "  (could not update the hosted page; paste $URL there instead)"
