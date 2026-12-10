from __future__ import annotations

import asyncio


class EventBus:
    """In-process pub/sub feeding the SSE endpoint."""

    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def publish(self, event: dict) -> None:
        for q in list(self._subs):
            if q.full():
                try:
                    q.get_nowait()  # drop oldest; clients always receive the latest snapshot
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(event)
