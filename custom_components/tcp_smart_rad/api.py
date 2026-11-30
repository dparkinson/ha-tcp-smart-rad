"""Async, account-scoped Firebase client. Never logs credentials or URLs."""

import asyncio
import json
import math
import time
from datetime import timedelta
from urllib.parse import quote

import aiohttp

from .const import API_KEY, DATABASE_URL


class ApiError(Exception):
    """Sanitized API error."""


class AuthenticationError(ApiError):
    """Account needs authentication."""


class PermissionError(ApiError):
    """Account does not have access to the requested data."""


class StreamRenewal(ApiError):
    """Stream should reconnect using a renewed token."""


def number(value):
    """Return finite numeric telemetry, never interpreting bool as a number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) else None


def linked_ids(installation):
    result = set()
    if isinstance(installation.get("devices"), dict):
        result.update(installation["devices"])
    zones = installation.get("zones", {})
    if isinstance(zones, dict):
        for zone in zones.values():
            if isinstance(zone, dict) and isinstance(zone.get("devices"), dict):
                result.update(zone["devices"])
    return result


class TcpApi:
    """Owns transient ID/refresh tokens; Home Assistant owns the HTTP session."""

    def __init__(self, session, email, password):
        self.session = session
        self.email = email
        self.password = password
        self.uid = None
        self._token = None
        self._refresh = None
        self._expires = 0
        self._auth_lock = asyncio.Lock()
        self._devices = set()

    async def _request(self, method, url, *, params=None, body=None, form=None, auth=False):
        try:
            async with self.session.request(
                method,
                url,
                params=params,
                json=body,
                data=form,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                if response.status in (400, 401, 403) and auth:
                    raise AuthenticationError("Account login or token refresh was rejected")
                if response.status == 401:
                    raise AuthenticationError("Session expired or database access was rejected")
                if response.status == 403:
                    raise PermissionError("Database access was denied")
                if response.status >= 400:
                    raise ApiError(f"Service returned HTTP {response.status}")
                return await response.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            raise ApiError("Unable to communicate with TCP Smart Rad") from None

    async def authenticate(self):
        async with self._auth_lock:
            if self._token and time.monotonic() < self._expires:
                return
            if self._refresh:
                result = await self._request(
                    "POST",
                    "https://securetoken.googleapis.com/v1/token",
                    params={"key": API_KEY},
                    form={"grant_type": "refresh_token", "refresh_token": self._refresh},
                    auth=True,
                )
                token, refresh, uid = result.get("id_token"), result.get("refresh_token"), result.get("user_id")
                expires = result.get("expires_in", 3600)
            else:
                result = await self._request(
                    "POST",
                    "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword",
                    params={"key": API_KEY},
                    body={"email": self.email, "password": self.password, "returnSecureToken": True},
                    auth=True,
                )
                token, refresh, uid = result.get("idToken"), result.get("refreshToken"), result.get("localId")
                expires = result.get("expiresIn", 3600)
            if not token or not refresh or not uid or (self.uid and self.uid != uid):
                raise AuthenticationError("Unexpected authentication response")
            try:
                lifetime = max(1, int(expires) - 60)
            except (ValueError, TypeError):
                raise AuthenticationError("Unexpected token expiry") from None
            self._token, self._refresh, self.uid = token, refresh, uid
            self._expires = time.monotonic() + lifetime

    async def _database(self, path, *, changes=None, **filters):
        await self.authenticate()
        params = {"auth": self._token, **{key: json.dumps(value) for key, value in filters.items()}}
        url = f"{DATABASE_URL}/{quote(path, safe='/')}.json"
        try:
            return await self._request("PATCH" if changes is not None else "GET", url, params=params, body=changes)
        except AuthenticationError:
            # Do not blindly retry writes: the request may have reached Firebase.
            self._expires = 0
            if changes is not None:
                raise
            await self.authenticate()
            params["auth"] = self._token
            return await self._request("GET", url, params=params)

    async def discover_devices(self):
        """Refresh account membership without fetching every device's state."""
        await self.authenticate()
        installations = await self._database("installations2", orderBy="userid", equalTo=self.uid)
        if installations is None:
            self._devices = set()
            return set()
        if not isinstance(installations, dict):
            raise ApiError("Unexpected installation format")
        ids = set()
        for installation in installations.values():
            if isinstance(installation, dict):
                ids.update(linked_ids(installation))
        # Only Firebase-safe device IDs from the authenticated account's links.
        ids = {key for key in ids if isinstance(key, str) and key and not any(c in key for c in "/.#$[]")}
        self._devices = ids
        return ids

    async def device(self, device_id):
        """Fetch one linked device for startup, fallback or command verification."""
        if device_id not in self._devices:
            raise ApiError("Device is not linked to this account")
        record = await self._database(f"devices/{device_id}")
        if record is None:
            return None
        if not isinstance(record, dict) or not isinstance(record.get("data"), dict):
            raise ApiError("Unexpected device format")
        return record

    async def devices(self):
        """Initial account discovery and state snapshot."""
        ids = await self.discover_devices()
        results = {}
        for device_id in sorted(ids):
            device = await self.device(device_id)
            if device is not None:
                results[device_id] = device
        self._devices = set(results)
        return results

    async def set_fields(self, device_id, changes):
        if device_id not in self._devices:
            raise ApiError("Device is not linked to this account")
        if not changes or set(changes) - {"temp", "power", "mode"}:
            raise ApiError("Unsupported control fields")
        if "power" in changes and not isinstance(changes["power"], bool):
            raise ApiError("Power must be a boolean")
        if "mode" in changes and changes["mode"] not in ("manual", "auto"):
            raise ApiError("Unsupported mode")
        if "temp" in changes and (number(changes["temp"]) is None or not 7 <= changes["temp"] <= 30):
            raise ApiError("Target must be between 7 and 30 degrees Celsius")
        await self._database(f"devices/{device_id}/data", changes=changes)

    async def stream_device(self, device_id):
        """Yield device-root put/patch events; caller owns reconnect lifecycle."""
        from .stream import events

        if device_id not in self._devices:
            raise ApiError("Device is not linked to this account")
        await self.authenticate()
        # Renew before token expiry, even if the server never sends auth_revoked.
        lifetime = max(1, min(3000, self._expires - time.monotonic()))
        url = f"{DATABASE_URL}/devices/{quote(device_id, safe='')}.json"
        try:
            async with asyncio.timeout(lifetime):
                async with self.session.request(
                    "GET",
                    url,
                    params={"auth": self._token},
                    headers={"Accept": "text/event-stream"},
                    allow_redirects=True,
                    timeout=aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=90),
                ) as response:
                    if response.status == 401:
                        self._expires = 0
                        raise StreamRenewal("Stream token needs renewal")
                    if response.status == 403:
                        raise PermissionError("Stream access denied")
                    if response.status != 200:
                        raise ApiError(f"Stream returned HTTP {response.status}")
                    if response.headers.get("Content-Type", "").split(";")[0] != "text/event-stream":
                        raise ApiError("Unexpected stream response type")
                    async for event, payload in events(response.content):
                        if event == "auth_revoked":
                            self._expires = 0
                            raise StreamRenewal("Stream token needs renewal")
                        if event == "cancel":
                            raise PermissionError("Stream permission revoked")
                        if event in ("put", "patch"):
                            yield event, payload
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            raise ApiError("Stream disconnected; polling remains available") from None

    async def history(self, device_id, now):
        """Read the latest completed hourly slot and today's aggregate, not full history."""
        if device_id not in self._devices:
            raise ApiError("Device is not linked to this account")
        root = f"history_statistics/{device_id}"
        result = {"hour": None, "hour_start": None, "today": None, "date": now.date().isoformat()}
        hour = now.replace(minute=0, second=0, microsecond=0)
        try:
            for offset in range(1, 6):
                period = hour - timedelta(hours=offset)
                record = await self._database(f"{root}/daily/{period:%Y/%m/%d}/energy/{period:%H}0000")
                if isinstance(record, dict) and record:
                    result["hour"] = record
                    result["hour_start"] = period.isoformat()
                    break
            today = await self._database(f"{root}/totals/energy/{now:%Y/%m/%d}")
            if isinstance(today, dict) and today:
                result["today"] = today
        except PermissionError:
            # Radiator controls remain usable on accounts without history permission.
            result["history_access"] = "denied"
        return result
