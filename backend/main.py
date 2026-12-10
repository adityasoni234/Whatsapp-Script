"""Entry point: `python main.py` (binds to loopback only)."""
import os

import uvicorn

from app.main_app import create_app

app = create_app()

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("WA_PORT", "8000")), log_level="info")
