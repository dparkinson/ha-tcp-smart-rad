import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.tcp_smart_rad.api import ApiError, AuthenticationError, StreamRenewal, TcpApi
from custom_components.tcp_smart_rad.coordinator import TcpCoordinator
from custom_components.tcp_smart_rad.stream import apply_event, events


class Content:
    def __init__(self, data):
        self.lines = iter(data.splitlines(keepends=True))

    async def readline(self):
        return next(self.lines, b"")


async def test_sse_frames_and_multiline_json():
    content = Content(
        b': comment\r\nevent: keep-alive\r\ndata: null\r\n\r\nevent: patch\ndata: {"path":"/data",\ndata: "data":{"temp":18}}\n\n'
    )
    result = [item async for item in events(content)]
    assert result == [("keep-alive", None), ("patch", {"path": "/data", "data": {"temp": 18}})]


async def test_malformed_frame_does_not_echo_data():
    with pytest.raises(ApiError) as error:
        _ = [item async for item in events(Content(b"event: put\ndata: SECRET malformed\n\n"))]
    assert "SECRET" not in str(error.value)


def test_put_patch_replacement_deletion_and_no_mutation():
    original = {"data": {"temp": 7, "power": True, "nested": {"old": True}}, "firmware": {"version": 1}}
    updated = apply_event(
        original, "patch", {"path": "/data", "data": {"temp": 18, "nested": {"new": True}, "power": None}}
    )
    assert updated["data"] == {"temp": 18, "nested": {"new": True}}
    assert original["data"]["temp"] == 7
    updated = apply_event(updated, "patch", {"path": "/", "data": {"data/temp": 19}})
    assert updated["data"]["temp"] == 19
    assert apply_event(updated, "put", {"path": "/", "data": None}) is None
    assert apply_event(updated, "put", {"path": "/", "data": {"data": {"temp": 8}}}) == {"data": {"temp": 8}}


def test_array_child_updates():
    record = {"data": {"schedule": ["OOOO", "OOOO"]}}
    updated = apply_event(record, "put", {"path": "/data/schedule/1", "data": "CCCC"})
    assert updated["data"]["schedule"] == ["OOOO", "CCCC"]


async def test_push_notifies_without_rescheduling_poll_or_readback(tmp_path):
    coordinator = TcpCoordinator(HomeAssistant(str(tmp_path)), None, SimpleNamespace())
    coordinator._discovered_ids = {"r"}
    coordinator.data = {"r": {"data": {"temp": 7}, "history": {"hour": {"kw_h": 0.3}}}}
    with (
        patch.object(coordinator, "async_update_listeners") as notify,
        patch.object(coordinator, "async_set_updated_data") as reschedule,
    ):
        coordinator._stream_update("r", "put", {"path": "/", "data": {"data": {"temp": 18}}})
    assert coordinator.data["r"]["data"]["temp"] == 18
    assert coordinator.data["r"]["history"]["hour"]["kw_h"] == 0.3
    notify.assert_called_once()
    reschedule.assert_not_called()
    await coordinator.async_shutdown()


async def test_push_wins_over_inflight_poll(tmp_path):
    coordinator = None

    async def devices():
        coordinator._stream_update("r", "patch", {"path": "/data", "data": {"temp": 18}})
        return {"r": {"data": {"temp": 7}}}

    api = SimpleNamespace(devices=devices, history=AsyncMock(return_value={}))
    coordinator = TcpCoordinator(HomeAssistant(str(tmp_path)), None, api)
    coordinator._discovered_ids = {"r"}
    coordinator.data = {"r": {"data": {"temp": 7}}}
    result = await coordinator._async_update_data()
    assert result["r"]["data"]["temp"] == 18
    await coordinator.async_shutdown()


async def test_stream_reconnect_and_shutdown(tmp_path):
    connected = asyncio.Event()
    cancelled = asyncio.Event()
    calls = 0

    async def stream(device_id):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ApiError("Disconnected")
        try:
            connected.set()
            yield "patch", {"path": "/data", "data": {"temp": 19}}
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    coordinator = TcpCoordinator(HomeAssistant(str(tmp_path)), None, SimpleNamespace(stream_device=stream))
    coordinator._discovered_ids = {"r"}
    coordinator.data = {"r": {"data": {"temp": 7}}}
    real_sleep = asyncio.sleep

    async def short_sleep(delay):
        await real_sleep(0)

    with patch("custom_components.tcp_smart_rad.coordinator.asyncio.sleep", short_sleep):
        coordinator.async_start_streaming()
        await asyncio.wait_for(connected.wait(), 2)
        assert coordinator.data["r"]["data"]["temp"] == 19
        assert "r" in coordinator._stream_connected
        await coordinator.async_shutdown()
    assert cancelled.is_set()
    assert not coordinator._stream_tasks
    assert not coordinator._stream_connected
    assert calls == 2


async def test_reauth_is_requested_once(tmp_path):
    async def stream(device_id):
        raise AuthenticationError("Rejected")
        yield  # make this an async generator

    entry = SimpleNamespace(async_on_unload=Mock(), async_start_reauth=Mock(), pref_disable_polling=False)
    coordinator = TcpCoordinator(HomeAssistant(str(tmp_path)), entry, SimpleNamespace(stream_device=stream))
    coordinator._streams_started = True
    await coordinator._watch_device("a")
    await coordinator._watch_device("b")
    entry.async_start_reauth.assert_called_once()
    await coordinator.async_shutdown()


class StreamReply:
    status = 200
    headers = {"Content-Type": "text/event-stream; charset=utf-8"}

    def __init__(self, body):
        self.content = Content(body)
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True


async def test_stream_api_headers_and_revoked_token():
    response = StreamReply(b'event: auth_revoked\ndata: "secret reason"\n\n')
    session = SimpleNamespace(request=Mock(return_value=response))
    api = TcpApi(session, "email", "password")
    api.authenticate = AsyncMock()
    api._devices = {"r"}
    api._token = "TOKEN"
    api._expires = 999999999999
    with pytest.raises(StreamRenewal):
        _ = [item async for item in api.stream_device("r")]
    assert api._expires == 0
    assert response.closed
    kwargs = session.request.call_args.kwargs
    assert kwargs["headers"] == {"Accept": "text/event-stream"}
    assert kwargs["allow_redirects"] is True
    assert kwargs["params"] == {"auth": "TOKEN"}
