# Using the messenger from other devices

The messenger must run on one always-on computer (your PC or a cloud server) because it drives the Chrome window
that is logged in to WhatsApp. Everything else — phones, other PCs, the Firebase page — is just a remote control.

## Run everything in Docker on this computer (leaves port 8000 alone)
```bash
docker compose -f docker-compose.local.yml up -d --build     # app at http://127.0.0.1:8080
WA_DATA_DIR=docker-data WA_UPSTREAM=http://127.0.0.1:8080 ./tunnel.sh   # optional: reach it from anywhere
```
Chromium runs inside the container on a virtual display, so no browser window opens on your Mac: log in to WhatsApp by
scanning the QR code shown on the **Connect WhatsApp** page. Data lives in `./docker-data` (a Docker-side WhatsApp login
is separate from any login you had in a local Chrome window, so scan once). Stop with `docker compose -f docker-compose.local.yml down`.

## Quickest without Docker: one command, no password (private link)
```bash
./start.sh        # in one terminal
./tunnel.sh       # in another: prints your private link
```
Open the printed link once on any device (phone, other PC); it is remembered there. The link contains a long secret key —
anyone **without** it gets nothing; anyone **with** it can use your messenger, so don't share it. The address changes each
time `./tunnel.sh` restarts (the key stays the same; to change the key delete `data/.api_token` and restart).
The Connect page also shows the link and the WhatsApp QR code, so you can log in to WhatsApp from your phone.
The computer running the messenger must stay on while you use it.

## Optional: password instead of / on top of the link
**For direct network exposure (not the tunnel) set a password first.** The app refuses to listen beyond the local computer without one.

```bash
./set-password.sh        # or set WA_PASSWORD in the environment
```

## Option A — your own PC + Tailscale (private, free, recommended)
1. Install Tailscale on the PC that runs the messenger and on each phone/PC you want to use it from; sign in to the same account.
2. Start the app: `./start.sh`
3. On the PC, publish it privately with HTTPS: `tailscale serve --bg --https=443 http://127.0.0.1:8000`
4. Tell the app its Tailscale name and restart: `WA_ALLOWED_HOSTS=<pc-name>.<tailnet>.ts.net ./start.sh`
5. On any device in your tailnet open `https://<pc-name>.<tailnet>.ts.net`, log in with the password.
Keep the PC awake and online while campaigns run.

## Option B — cloud server (Docker)
1. A small Linux VPS with Docker and a domain name pointing at it.
2. `cp .env.example .env`, fill in `DOMAIN` and `WA_PASSWORD`.
3. `docker compose up -d --build` — Caddy obtains the HTTPS certificate automatically.
4. Open `https://<domain>`, log in, go to **Connect WhatsApp → Launch**, and scan the QR code shown on the page.
Data (database, WhatsApp login, cards) lives in the `messenger-data` volume; back it up.
Note: WhatsApp may treat a data-centre address more suspiciously than your home connection.

## Using the Firebase-hosted page against a remote backend
Open the Firebase page, enter the backend address (e.g. `https://messenger.example.com`) and the password.
For this the backend must allow that page: set `WA_ALLOWED_ORIGINS=https://whatsapp-d8c76.web.app`
(already the default in `start.sh`). The address and login are remembered in that browser.

## Environment variables
| Variable | Meaning |
|---|---|
| `WA_PASSWORD` | Login password (alternatively `./set-password.sh`) |
| `WA_HOST` | Interface to listen on; `0.0.0.0` for remote use (needs a password) |
| `WA_ALLOWED_HOSTS` | Host names the server answers to (comma-separated) |
| `WA_ALLOWED_ORIGINS` | `https://…` pages allowed to call the API from a browser |
| `WA_TRUST_PROXY` | `1` behind a reverse proxy so the login throttle sees real client addresses |
| `WA_NO_SANDBOX` | `1` when Chromium runs as root in Docker (set in the image) |
