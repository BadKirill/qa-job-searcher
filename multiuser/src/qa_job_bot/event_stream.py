from collections import Counter
from collections.abc import AsyncGenerator
from contextlib import aclosing
from threading import Lock

from fastapi.responses import JSONResponse, StreamingResponse
from starlette.types import Receive, Scope, Send

ACCOUNT_STREAM_LIMIT = 4
PROCESS_STREAM_LIMIT = 24


class EventConnections:
    def __init__(self) -> None:
        self._lock = Lock()
        self._by_account: Counter[str] = Counter()
        self._total = 0

    def reserve(self, account_id: str) -> int:
        with self._lock:
            if self._by_account[account_id] >= ACCOUNT_STREAM_LIMIT:
                return 429
            if self._total >= PROCESS_STREAM_LIMIT:
                return 503
            self._by_account[account_id] += 1
            self._total += 1
            return 200

    def release(self, account_id: str) -> None:
        with self._lock:
            self._total -= 1
            self._by_account[account_id] -= 1
            if not self._by_account[account_id]:
                del self._by_account[account_id]


class EventStream(StreamingResponse):
    def __init__(
        self, content: AsyncGenerator[str, None], connections: EventConnections, account_id: str
    ) -> None:
        super().__init__(
            content, media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )
        self.events = content
        self.connections = connections
        self.account_id = account_id

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        status = self.connections.reserve(self.account_id)
        if status != 200:
            detail, code = (
                ("Открыто слишком много вкладок с обновлениями.", "rate_limited")
                if status == 429
                else ("Обновления временно перегружены.", "unavailable")
            )
            response = JSONResponse(
                {"detail": detail, "code": code}, status_code=status, headers={"Retry-After": "30"}
            )
            await response(scope, receive, send)
            return
        try:
            async with aclosing(self.events):
                await super().__call__(scope, receive, send)
        finally:
            self.connections.release(self.account_id)
