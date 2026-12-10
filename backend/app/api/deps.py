from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request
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


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def get_db(request: Request):
    with request.app.state.ctx.session_factory() as session:
        yield session


Db = Session
