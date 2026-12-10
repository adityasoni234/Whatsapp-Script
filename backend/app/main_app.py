from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse

from .api import campaigns, contacts, misc, templates
from .api.deps import AppContext
from .automation.base import WhatsAppAdapter
from .automation.engine import CampaignEngine
from .automation.playwright_adapter import PlaywrightWhatsAppAdapter
from .core.config import Config, load_config
from .core.logging import log, setup_logging
from .core.security import HostCheckMiddleware, require_token
from .database.db import make_engine, make_session_factory, run_migrations
from .services.events import EventBus
from .services.settings import get_settings

logger = logging.getLogger("wa.app")


def create_app(config: Config | None = None, adapter: WhatsAppAdapter | None = None,
               nav_gap: float | None = None) -> FastAPI:
    cfg = config or load_config()
    setup_logging(cfg.log_dir)
    run_migrations(cfg.db_url)
    engine_db = make_engine(cfg.db_url)
    sf = make_session_factory(engine_db)
    adapter = adapter or PlaywrightWhatsAppAdapter(cfg.profile_dir, cfg.whatsapp_url, cfg.browser_channel)
    bus = EventBus()

    def settings_fn(session):
        return get_settings(session, cfg)

    engine = CampaignEngine(sf, adapter, bus, settings_fn, media_dir=cfg.media_dir, **({"nav_gap": nav_gap} if nav_gap is not None else {}))
    ctx = AppContext(cfg, sf, adapter, engine, bus)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        recovered = engine.recover_after_restart()
        if recovered:
            log(logger, logging.WARNING, "campaigns paused after restart", ids=recovered)

        async def poll_status():
            last = None
            while True:
                try:
                    st = (await adapter.status()).as_dict()
                    if st != last:
                        last = st
                        bus.publish({"type": "whatsapp", "status": st})
                except Exception:  # noqa: BLE001
                    pass
                await asyncio.sleep(2)

        task = asyncio.create_task(poll_status())
        yield
        task.cancel()
        await engine.shutdown()
        await adapter.disconnect()
        engine_db.dispose()

    app = FastAPI(title="WhatsApp Web Sequential Messenger", lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.ctx = ctx
    app.add_middleware(CORSMiddleware, allow_origins=list(cfg.allowed_origins), allow_credentials=False,
                       allow_methods=["*"], allow_headers=["X-API-Token", "Content-Type"])
    app.add_middleware(HostCheckMiddleware, allowed_hosts=cfg.allowed_hosts)

    @app.middleware("http")
    async def private_network(request, call_next):  # Chrome asks before a public https page may reach 127.0.0.1
        resp = await call_next(request)
        if request.headers.get("access-control-request-private-network") and request.headers.get("origin") in cfg.allowed_origins:
            resp.headers["Access-Control-Allow-Private-Network"] = "true"
        return resp

    api = APIRouter(prefix="/api", dependencies=[Depends(require_token)])
    for r in (contacts.router, templates.router, campaigns.router, misc.router):
        api.include_router(r)
    app.include_router(api)

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    dist: Path | None = cfg.frontend_dist
    if dist and (dist / "index.html").exists():
        index = (dist / "index.html").read_text(encoding="utf-8")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            target = (dist / path).resolve()
            if path and target.is_file() and dist.resolve() in target.parents:
                return FileResponse(target)
            # The token is embedded only in the page served to loopback Hosts (see HostCheckMiddleware).
            html = index.replace("<head>", f'<head><meta name="wa-token" content="{cfg.api_token}">', 1)
            return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    return app
