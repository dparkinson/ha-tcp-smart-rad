import asyncio
import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from custom_components.tcp_smart_rad.api import (
    ApiError,
    AuthenticationError,
    PermissionError,
    TcpApi,
    linked_ids,
    number,
)


class Reply:
    def __init__(self, value, status=200):
        self.value, self.status = value, status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def json(self, **kwargs):
        return self.value


class Session:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return next(self.replies)


def signed_session(*replies):
    return Session(
        [Reply({"idToken": "TOKEN", "refreshToken": "REFRESH", "localId": "owner", "expiresIn": 3600}), *replies]
    )


async def test_discovery_is_account_filtered_and_read_only():
    session = signed_session(
        Reply({"home": {"zones": {"room": {"devices": {"radiator": True, "bad/id": True}}}}}),
        Reply({"data": {"name": "Room", "temp": 7}}),
    )
    api = TcpApi(session, "email", "PASSWORD")
    assert list(await api.devices()) == ["radiator"]
    assert [call[0] for call in session.calls] == ["POST", "GET", "GET"]
    params = session.calls[1][2]["params"]
    assert json.loads(params["equalTo"]) == "owner"
    assert json.loads(params["orderBy"]) == "userid"


async def test_membership_discovery_does_not_fetch_device_state():
    session = signed_session(Reply({"home": {"devices": {"radiator": True}}}))
    api = TcpApi(session, "email", "password")
    assert await api.discover_devices() == {"radiator"}
    assert [call[0] for call in session.calls] == ["POST", "GET"]
    assert "installations2.json" in session.calls[-1][1]


async def test_refresh_replaces_expired_token():
    session = signed_session(
        Reply({"id_token": "NEW", "refresh_token": "NEXT", "user_id": "owner", "expires_in": "3600"})
    )
    api = TcpApi(session, "email", "password")
    await api.authenticate()
    api._expires = 0
    await api.authenticate()
    assert api._token == "NEW"
    assert session.calls[-1][2]["data"] == {"grant_type": "refresh_token", "refresh_token": "REFRESH"}


async def test_concurrent_auth_uses_one_login():
    session = signed_session()
    api = TcpApi(session, "email", "password")
    await asyncio.gather(api.authenticate(), api.authenticate())
    assert len(session.calls) == 1


async def test_control_is_scoped_and_patch_only():
    session = signed_session(Reply({"temp": 18}))
    api = TcpApi(session, "email", "password")
    with pytest.raises(ApiError):
        await api.set_fields("unlinked", {"power": False})
    api._devices = {"radiator"}
    await api.set_fields("radiator", {"temp": 18, "mode": "manual"})
    assert session.calls[-1][0] == "PATCH"
    assert session.calls[-1][2]["json"] == {"temp": 18, "mode": "manual"}
    for changes in ({"um_password": "x"}, {"temp": float("nan")}, {"power": 1}, {"temp": 31}, {"mode": "unknown"}):
        with pytest.raises(ApiError):
            await api.set_fields("radiator", changes)


async def test_errors_do_not_leak_credentials():
    api = TcpApi(Session([Reply({"error": "PASSWORD TOKEN"}, 400)]), "email", "PASSWORD")
    with pytest.raises(AuthenticationError) as error:
        await api.authenticate()
    assert "PASSWORD" not in str(error.value)
    assert "TOKEN" not in str(error.value)


async def test_history_does_not_guess_live_power():
    api = TcpApi(Session([]), "email", "password")
    api._devices = {"radiator"}
    api._database = AsyncMock(side_effect=[None, {"kw_h": 0.395, "effective_power": 372.9}, {"kw_h": 0.5}])
    history = await api.history("radiator", datetime(2026, 11, 30, 3, tzinfo=timezone.utc))
    assert history["hour"]["effective_power"] == 372.9
    assert history["hour_start"].startswith("2026-11-30T01:00")
    assert history["today"] == {"kw_h": 0.5}
    assert all(call.args[0].startswith("history_statistics/radiator/") for call in api._database.call_args_list)


async def test_missing_history_permission_preserves_controls():
    api = TcpApi(Session([]), "email", "password")
    api._devices = {"radiator"}
    api._database = AsyncMock(side_effect=PermissionError("Denied"))
    assert (await api.history("radiator", datetime.now(timezone.utc)))["history_access"] == "denied"


def test_invalid_numeric_telemetry():
    assert number(True) is None
    assert number(float("inf")) is None
    assert number(12.5) == 12.5
    assert linked_ids({"zones": {"r": {"devices": {"one": True}}}, "devices": {"two": True}}) == {"one", "two"}
