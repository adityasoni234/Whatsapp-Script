"""Entry point: `python main.py`.

Listens on 127.0.0.1:8000 by default (this computer only). For use from other devices set WA_HOST=0.0.0.0 — this is
refused unless a password is set (./set-password.sh or WA_PASSWORD). If a locally trusted certificate exists in
data/certs (see setup-https.sh) it also serves https://localhost:8443 for the Firebase-hosted page.
"""
import asyncio
import os
from pathlib import Path

import uvicorn

from app.main_app import create_app

app = create_app()
CFG = app.state.ctx.config
CERT_DIR = Path(__file__).resolve().parents[1] / "data" / "certs"


async def serve() -> None:
    if (CFG.host not in ("127.0.0.1", "localhost", "::1") and not CFG.has_login
            and os.environ.get("WA_LOCAL_PUBLISH") != "1"):   # Docker port published to this computer's loopback only
        raise SystemExit("Refusing to listen beyond this computer without a password. Run ./set-password.sh first "
                         "(or set WA_PASSWORD).")
    http = uvicorn.Server(uvicorn.Config(app, host=CFG.host, port=int(os.environ.get("WA_PORT", "8000")),
                                         log_level="info", proxy_headers=CFG.trust_proxy,
                                         forwarded_allow_ips="*" if CFG.trust_proxy else None))
    servers = [http.serve()]
    cert, key = CERT_DIR / "localhost.pem", CERT_DIR / "localhost-key.pem"
    if cert.exists() and key.exists():
        # lifespan="off": the app's background work is already started by the HTTP server above.
        https = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=int(os.environ.get("WA_TLS_PORT", "8443")),
                                              ssl_certfile=str(cert), ssl_keyfile=str(key), lifespan="off",
                                              log_level="info"))
        https.install_signal_handlers = lambda: None
        servers.append(https.serve())
    await asyncio.gather(*servers)


if __name__ == "__main__":
    asyncio.run(serve())
