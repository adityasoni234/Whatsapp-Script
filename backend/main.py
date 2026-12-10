"""Entry point: `python main.py` (binds to loopback only).

Always serves http://127.0.0.1:8000. If a locally trusted certificate exists in data/certs (see setup-https.sh) it
also serves https://localhost:8443, which is what the Firebase-hosted page needs (browsers block https pages from
calling plain-http addresses).
"""
import asyncio
import os
from pathlib import Path

import uvicorn

from app.main_app import create_app

app = create_app()
CERT_DIR = Path(__file__).resolve().parents[1] / "data" / "certs"


async def serve() -> None:
    http = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=int(os.environ.get("WA_PORT", "8000")), log_level="info"))
    servers = [http.serve()]
    cert, key = CERT_DIR / "localhost.pem", CERT_DIR / "localhost-key.pem"
    if cert.exists() and key.exists():
        # lifespan="off": the app's background work is already started by the HTTP server above.
        https = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=int(os.environ.get("WA_TLS_PORT", "8443")),
                                              ssl_certfile=str(cert), ssl_keyfile=str(key), lifespan="off", log_level="info"))
        https.install_signal_handlers = lambda: None
        servers.append(https.serve())
    await asyncio.gather(*servers)


if __name__ == "__main__":
    asyncio.run(serve())
