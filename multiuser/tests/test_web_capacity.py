import asyncio

import httpx
import pytest
from sqlalchemy.dialects.postgresql import insert
from starlette.requests import ClientDisconnect
from test_accounts import api_world as api_world

from qa_job_bot import event_stream, posting_routes
from qa_job_bot import pg_schema as s
from qa_job_bot.event_stream import EventConnections, EventStream
from qa_job_bot.posting_details import check_result
from qa_job_bot.source_http import SourceClient
from qa_job_bot.web import COOKIE

ORIGIN = "http://testserver"
PREVIEW = "/api/manual-jobs/preview"
POSTING = "https://careers.example.test/opening"


def request_headers(client):
    return {
        "cookie": f"{COOKIE}={client.cookies[COOKIE]}",
        "origin": client.headers["origin"],
        "x-csrf-token": client.headers["x-csrf-token"],
    }


async def test_event_limits_keep_accounts_separate_and_release_on_disconnect(
    api_world, monkeypatch
):
    admin, member, app, admin_id, member_id = api_world
    monkeypatch.setattr(event_stream, "ACCOUNT_STREAM_LIMIT", 1)
    monkeypatch.setattr(event_stream, "PROCESS_STREAM_LIMIT", 1)
    with app.state.database.transaction() as connection:
        for user_id, revision in [(admin_id, 7), (member_id, 23)]:
            connection.execute(
                insert(s.revisions)
                .values(user_id=user_id, revision=revision)
                .on_conflict_do_update(index_elements=["user_id"], set_={"revision": revision})
            )

    async def open_stream(client, expected_revision):
        headers = {"host": "testserver", **request_headers(client)}
        scope = {
            "type": "http",
            "asgi": {"spec_version": "2.3"},
            "method": "GET",
            "scheme": "http",
            "path": "/api/events",
            "query_string": b"",
            "headers": [(key.encode(), value.encode()) for key, value in headers.items()],
        }
        requests, responses = asyncio.Queue(), asyncio.Queue()
        requests.put_nowait({"type": "http.request", "body": b"", "more_body": False})
        task = asyncio.create_task(app(scope, requests.get, responses.put))
        try:
            async with asyncio.timeout(5):
                start, event = await responses.get(), await responses.get()
            assert start["status"] == 200
            assert (b"content-type", b"text/event-stream; charset=utf-8") in start["headers"]
            assert b"event: change" in event["body"]
            assert f'"revision":{expected_revision}'.encode() in event["body"]
        except BaseException:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            raise
        return requests, task

    async def disconnect(requests, task):
        await requests.put({"type": "http.disconnect"})
        await asyncio.wait_for(task, 5)

    requests, task = await open_stream(admin, 7)
    try:
        async with (
            asyncio.timeout(5),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN) as client,
        ):
            own = await client.get("/api/events", headers=request_headers(admin))
            other = await client.get("/api/events", headers=request_headers(member))
            anonymous = await client.get("/api/events")
        assert (own.status_code, own.json()["code"], own.headers["Retry-After"]) == (
            429,
            "rate_limited",
            "30",
        )
        assert (other.status_code, other.json()["code"]) == (503, "unavailable")
        assert anonymous.status_code == 401
    finally:
        await disconnect(requests, task)
    requests, task = await open_stream(member, 23)
    await disconnect(requests, task)


@pytest.mark.parametrize("closed", [False, True])
async def test_event_stream_releases_slots_and_closes_generator_when_send_stops(
    closed, monkeypatch
):
    monkeypatch.setattr(event_stream, "ACCOUNT_STREAM_LIMIT", 1)
    connections = EventConnections()
    finished = asyncio.Event()

    async def body():
        try:
            yield "event: change\ndata: {}\n\n"
        finally:
            finished.set()

    async def send(message):
        if closed and message["type"] == "http.response.body":
            raise OSError("stream closed")

    async def receive():
        return {"type": "http.disconnect"}

    scope = {"type": "http", "asgi": {"spec_version": "2.4"}}
    stream = EventStream(body(), connections, "owner")
    if closed:
        with pytest.raises(ClientDisconnect):
            await stream(scope, receive, send)
    else:
        await stream(scope, receive, send)
    assert finished.is_set()
    assert connections.reserve("owner") == 200
    connections.release("owner")


@pytest.fixture
def preview_world(monkeypatch, request):
    monkeypatch.setattr(posting_routes, "POSTING_PREVIEW_SLOTS", 1)
    return request.getfixturevalue("api_world")


async def test_busy_preview_preserves_paste_and_quota_then_accepts_new_fetch(
    preview_world, monkeypatch
):
    _, member, app, _, _ = preview_world
    started, finish = asyncio.Event(), asyncio.Event()

    async def fetch(url, _factory):
        started.set()
        await finish.wait()
        return check_result("open", "Прочитано", url, {"title": "Designer"})

    monkeypatch.setattr(posting_routes, "fetch_public_posting", fetch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=request_headers(member)
    ) as client:
        active = asyncio.create_task(client.post(PREVIEW, json={"url": POSTING}))
        try:
            await asyncio.wait_for(started.wait(), 5)
            busy = await client.post(PREVIEW, json={"url": POSTING})
            assert busy.status_code == 200
            assert busy.json()["job"] is None
            assert busy.json()["posting"]["status"] == "unconfirmed"
            assert "занята" in busy.json()["posting"]["evidence"]
            pasted = await client.post(PREVIEW, json={"text": "Title: Designer"})
            assert pasted.json()["job"]["title"] == "Designer"
        finally:
            finish.set()
            first = await asyncio.wait_for(active, 5)
        assert first.json()["job"]["title"] == "Designer"
        for _ in range(3):
            assert (await client.post(PREVIEW, json={"url": POSTING})).status_code == 200
        assert (await client.post(PREVIEW, json={"url": POSTING})).status_code == 429


async def test_preview_deadline_closes_upstream_client_and_frees_capacity(
    preview_world, monkeypatch
):
    _, member, app, _, _ = preview_world
    monkeypatch.setattr(posting_routes, "POSTING_PREVIEW_TIMEOUT", 0.05)
    response_closed = asyncio.Event()
    blocked = asyncio.Event()

    class SlowResponse(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"<!doctype html>"
            await blocked.wait()

        async def aclose(self):
            response_closed.set()

    def respond(_request):
        if response_closed.is_set():
            return httpx.Response(404)
        return httpx.Response(200, stream=SlowResponse(), headers={"content-type": "text/html"})

    app.state.source_client_factory = lambda: SourceClient(transport=httpx.MockTransport(respond))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=request_headers(member)
    ) as client:
        timed_out = await asyncio.wait_for(client.post(PREVIEW, json={"url": POSTING}), 5)
        assert timed_out.status_code == 200
        assert timed_out.json()["job"] is None
        assert timed_out.json()["posting"]["status"] == "unconfirmed"
        assert "слишком долго" in timed_out.json()["posting"]["evidence"]
        assert response_closed.is_set()
        next_request = await client.post(PREVIEW, json={"url": POSTING})
        assert next_request.status_code == 200
        assert (
            next_request.json()["posting"]["evidence"]
            == "Не удалось прочитать страницу объявления."
        )
