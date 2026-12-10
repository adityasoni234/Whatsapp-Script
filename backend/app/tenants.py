"""One isolated workspace per signed-in Google account: its own database, uploads, logs, campaign engine and its own
WhatsApp browser profile (so every person scans their own QR and never touches anyone else's chats or data)."""
from __future__ import annotations

import asyncio
import dataclasses
import logging
from typing import Callable

from .api.deps import AppContext
from .automation.base import WhatsAppAdapter
from .automation.engine import CampaignEngine
from .core.config import Config, _secure_dir
from .core.logging import log
from .database.db import make_engine, make_session_factory, run_migrations
from .services.events import EventBus
from .services.settings import get_settings

logger = logging.getLogger("wa.tenants")


def build_context(cfg: Config, adapter: WhatsAppAdapter, nav_gap: float | None = None):
    """Wires config → database → engine for one workspace. Returns (ctx, db_engine)."""
    run_migrations(cfg.db_url)
    engine_db = make_engine(cfg.db_url)
    sf = make_session_factory(engine_db)
    bus = EventBus()
    engine = CampaignEngine(sf, adapter, bus, lambda session: get_settings(session, cfg), media_dir=cfg.media_dir,
                            **({"nav_gap": nav_gap} if nav_gap is not None else {}))
    return AppContext(cfg, sf, adapter, engine, bus), engine_db


async def poll_status(ctx: AppContext) -> None:
    last = None
    while True:
        try:
            st = (await ctx.adapter.status()).as_dict()
            if st != last:
                last = st
                ctx.bus.publish({"type": "whatsapp", "status": st})
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(2)


class TenantManager:
    def __init__(self, base: Config, adapter_factory: Callable[[Config], WhatsAppAdapter] | None, nav_gap: float | None):
        self.base, self.factory, self.nav_gap = base, adapter_factory, nav_gap
        self._tenants: dict[str, tuple[AppContext, object, asyncio.Task]] = {}
        self._lock = asyncio.Lock()

    async def get(self, uid: str) -> AppContext:
        if uid in self._tenants:
            return self._tenants[uid][0]
        if self.factory is None:
            raise RuntimeError("multi-user mode is not available (no adapter factory)")
        async with self._lock:
            if uid in self._tenants:
                return self._tenants[uid][0]
            folder = self.base.users_dir / uid
            _secure_dir(folder)
            cfg = dataclasses.replace(self.base, data_dir=folder)
            _secure_dir(cfg.log_dir)
            _secure_dir(cfg.media_dir)
            ctx, engine_db = await asyncio.to_thread(build_context, cfg, self.factory(cfg), self.nav_gap)
            recovered = ctx.engine.recover_after_restart()
            if recovered:
                log(logger, logging.WARNING, "campaigns paused after restart", user=uid, ids=recovered)
            self._tenants[uid] = (ctx, engine_db, asyncio.create_task(poll_status(ctx)))
            return ctx

    async def shutdown(self) -> None:
        for ctx, engine_db, task in self._tenants.values():
            task.cancel()
            try:
                await ctx.engine.shutdown()
                await ctx.adapter.disconnect()
            except Exception:  # noqa: BLE001
                pass
            engine_db.dispose()
        self._tenants.clear()
