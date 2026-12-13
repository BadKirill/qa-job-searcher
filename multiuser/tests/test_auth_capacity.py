import asyncio

import pytest

from qa_job_bot.auth_capacity import LoginAdmission
from qa_job_bot.web_store import StoreError


async def test_login_admission_queues_checks_and_rejects_excess():
    admission = LoginAdmission(active=1, waiting=1)
    queued = asyncio.Event()
    checked = asyncio.Event()

    async def next_login():
        queued.set()
        async with admission.slot():
            checked.set()

    async with admission.slot():
        login = asyncio.create_task(next_login())
        await queued.wait()
        assert not checked.is_set()
        with pytest.raises(StoreError) as error:
            async with admission.slot():
                pytest.fail("A full login queue admitted an extra request")
        assert error.value.status == 503

    await asyncio.wait_for(login, timeout=1)
    assert checked.is_set()


async def test_login_admission_expires_pending_checks_and_recovers():
    admission = LoginAdmission(active=1, waiting=1, wait_seconds=0)
    async with admission.slot():
        with pytest.raises(StoreError) as error:
            async with admission.slot():
                pytest.fail("An expired login request acquired a check slot")
        assert error.value.status == 503

    async with admission.slot():
        assert not asyncio.current_task().cancelling()


async def test_login_admission_releases_capacity_after_waiter_cancellation():
    admission = LoginAdmission(active=1, waiting=1)
    queued = asyncio.Event()

    async def next_login():
        queued.set()
        async with admission.slot():
            return "checked"

    async with admission.slot():
        cancelled = asyncio.create_task(next_login())
        await queued.wait()
        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled
        queued.clear()
        replacement = asyncio.create_task(next_login())
        await queued.wait()
        assert not replacement.done()

    assert await asyncio.wait_for(replacement, timeout=1) == "checked"
