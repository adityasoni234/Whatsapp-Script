from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse

from .api import auth, campaigns, cards, contacts, misc, templates
from .api.deps import AppContext
from .automation.base import WhatsAppAdapter
from .automation.engine import CampaignEngine
from .automation.playwright_adapter import PlaywrightWhatsAppAdapter
from .core.config import Config, load_config
from .core.logging import log, setup_logging
from .core.security import HostCheckMiddleware, is_loopback_host, require_token
from .database.db import make_engine, make_session_factory, run_migrations
from .services.events import EventBus
from .tenants import TenantManager
from .services.settings import get_settings

logger = logging.getLogger("wa.app")


def create_app(config: Config | None = None, adapter: WhatsAppAdapter | None = None,
               nav_gap: float | None = None, adapter_factory=None) -> FastAPI:
    cfg = config or load_config()
    setup_logging(cfg.log_dir)
    run_migrations(cfg.db_url)
    engine_db = make_engine(cfg.db_url)
    sf = make_session_factory(engine_db)
    injected = adapter is not None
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
        await app.state.tenants.shutdown()
        await engine.shutdown()
        await adapter.disconnect()
        engine_db.dispose()

    app = FastAPI(title="WhatsApp Web Sequential Messenger", lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.ctx = ctx
    if adapter_factory is None and not injected:
        adapter_factory = lambda c: PlaywrightWhatsAppAdapter(c.profile_dir, c.whatsapp_url, c.browser_channel)  # noqa: E731
    app.state.tenants = TenantManager(cfg, adapter_factory, nav_gap)
    app.add_middleware(CORSMiddleware, allow_origins=list(cfg.allowed_origins), allow_credentials=False, allow_private_network=True,
                       allow_methods=["*"], allow_headers=["X-API-Token", "Content-Type", "Authorization"])
    app.add_middleware(HostCheckMiddleware, allowed_hosts=cfg.allowed_hosts)


    api = APIRouter(prefix="/api", dependencies=[Depends(require_token)])
    for r in (contacts.router, templates.router, cards.router, campaigns.router, misc.router):
        api.include_router(r)
    app.include_router(api)
    app.include_router(auth.router, prefix="/api")  # public: login/status

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    dist: Path | None = cfg.frontend_dist
    if dist and (dist / "index.html").exists():
        index = (dist / "index.html").read_text(encoding="utf-8")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str, request: Request):
            target = (dist / path).resolve()
            if path and target.is_file() and dist.resolve() in target.parents:
                return FileResponse(target)
            # The token is embedded only in the page served to loopback Hosts (see HostCheckMiddleware).
            # The local api token is embedded only when there is no password (loopback-only mode). With a password
            # set the page is public and the user must log in.
            tag = '<meta name="wa-served" content="1">'          # "this page comes from the backend itself": same-origin API
            if not cfg.has_login and is_loopback_host(request):
                tag += f'<meta name="wa-token" content="{cfg.api_token}">'
            html = index.replace("<head>", "<head>" + tag, 1)
            return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    return app
