import asyncio
from contextlib import asynccontextmanager

from qa_job_bot.web_store import StoreError

LOGIN_ACTIVE_LIMIT = 4
LOGIN_QUEUE_LIMIT = 24
LOGIN_QUEUE_TIMEOUT = 3


def login_busy() -> StoreError:
    return StoreError("Проверка входа занята. Попробуйте ещё раз через несколько секунд.", 503)


class LoginAdmission:
    def __init__(
        self,
        active: int = LOGIN_ACTIVE_LIMIT,
        waiting: int = LOGIN_QUEUE_LIMIT,
        wait_seconds: float = LOGIN_QUEUE_TIMEOUT,
    ) -> None:
        self._slots = asyncio.Semaphore(active)
        self._limit = active + waiting
        self._wait_seconds = wait_seconds
        self._admitted = 0

    @asynccontextmanager
    async def slot(self):
        if self._admitted >= self._limit:
            raise login_busy()
        self._admitted += 1
        try:
            try:
                async with asyncio.timeout(self._wait_seconds):
                    await self._slots.acquire()
            except TimeoutError:
                raise login_busy() from None
            try:
                yield
            finally:
                self._slots.release()
        finally:
            self._admitted -= 1
