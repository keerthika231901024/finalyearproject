from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from datetime import datetime
from typing import Any

ALL = "*"  # monitor channel: receives every event of every workflow


class EventBus:
    def __init__(self, keep: int = 300) -> None:
        self._queues: dict[str, list[asyncio.Queue]] = defaultdict(list)
        self.recent: deque[dict[str, Any]] = deque(maxlen=keep)

    async def publish(self, workflow_id: str, payload: dict[str, Any]) -> None:
        event = {"at": datetime.now().isoformat(timespec="seconds"), "channel": workflow_id, **payload}
        self.recent.append(event)
        for queue in list(self._queues[workflow_id]):
            await queue.put(payload)
        if workflow_id != ALL:
            for queue in list(self._queues[ALL]):
                await queue.put(event)

    def subscribe(self, workflow_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue()
        self._queues[workflow_id].append(queue)
        return queue

    def unsubscribe(self, workflow_id: str, queue: asyncio.Queue) -> None:
        if workflow_id in self._queues and queue in self._queues[workflow_id]:
            self._queues[workflow_id].remove(queue)
