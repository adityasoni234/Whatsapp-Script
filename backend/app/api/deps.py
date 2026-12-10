from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from ..automation.base import WhatsAppAdapter
from ..automation.engine import CampaignEngine
from ..core.config import Config
from ..services.events import EventBus


@dataclass
class AppContext:
    config: Config
    session_factory: sessionmaker
    adapter: WhatsAppAdapter
    engine: CampaignEngine
    bus: EventBus


async def get_ctx(request: Request) -> AppContext:
    """The workspace of whoever is signed in: the owner's main one, or the signed-in person's own private one."""
    from ..core.security import OWNER, request_user
    uid = request_user(request) or OWNER
    if uid == OWNER:
        return request.app.state.ctx
    return await request.app.state.tenants.get(uid)


def get_db(ctx: AppContext = Depends(get_ctx)):
    with ctx.session_factory() as session:
        yield session


Db = Session
