"""Shared polling and serialized device writes."""

import asyncio
import logging
import random
import time
from datetime import timedelta

from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ApiError, AuthenticationError, StreamRenewal
from .const import DOMAIN, HISTORY_SECONDS, POLL_SECONDS
from .stream import apply_event

LOGGER = logging.getLogger(__name__)


class TcpCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, api):
        super().__init__(hass, LOGGER, name=DOMAIN, config_entry=entry, update_interval=timedelta(seconds=POLL_SECONDS))
        self.api = api
        self._history = {}
        self._history_checked = 0
        self._history_date = None
        self._write_lock = asyncio.Lock()
        self._stream_tasks = {}
        self._stream_versions = {}
        self._discovered_ids = set()
        self._streams_started = False
        self._reauth_requested = False

    async def _async_update_data(self):
        try:
            versions = dict(self._stream_versions)
            devices = await self.api.devices()
            self._discovered_ids = set(devices)
            now = dt_util.now()
            if time.monotonic() - self._history_checked >= HISTORY_SECONDS or self._history_date != now.date():
                history = {}
                for device_id in devices:
                    try:
                        history[device_id] = await self.api.history(device_id, now)
                    except AuthenticationError:
                        raise
                    except ApiError:
                        history[device_id] = {}
                self._history = history
                self._history_checked = time.monotonic()
                self._history_date = now.date()
            result = {}
            for key, device in devices.items():
                # A pushed event arriving during a slow poll wins over that snapshot.
                if versions.get(key, 0) != self._stream_versions.get(key, 0):
                    device = (self.data or {}).get(key)
                if device is not None:
                    result[key] = {**device, "history": self._history.get(key, {})}
            return result
        except AuthenticationError as exc:
            raise ConfigEntryAuthFailed(str(exc)) from None
        except ApiError as exc:
            raise UpdateFailed(str(exc)) from None

    def async_start_streaming(self):
        """Start after platform setup; periodic polling keeps discovery/history fresh."""
        self._streams_started = True
        self._sync_streams()

    def _async_refresh_finished(self):
        if self._streams_started:
            self._sync_streams()

    def _sync_streams(self):
        for device_id in set(self._stream_tasks) - self._discovered_ids:
            self._stream_tasks.pop(device_id).cancel()
        for device_id in self._discovered_ids - self._stream_tasks.keys():
            self._stream_tasks[device_id] = self.hass.async_create_background_task(
                self._watch_device(device_id), f"TCP Smart Rad device stream {device_id}"
            )

    def _stream_update(self, device_id, event, payload):
        if device_id not in self._discovered_ids:
            return
        existing = (self.data or {}).get(device_id, {})
        # History is polled separately and must survive full device snapshots.
        record = {key: value for key, value in existing.items() if key != "history"}
        updated = apply_event(record, event, payload)
        if updated is not None and (not isinstance(updated, dict) or not isinstance(updated.get("data"), dict)):
            raise ApiError("Unexpected streamed device format")
        self._stream_versions[device_id] = self._stream_versions.get(device_id, 0) + 1
        data = dict(self.data or {})
        if updated is None:
            data.pop(device_id, None)
        else:
            data[device_id] = {**updated, "history": existing.get("history", {})}
        self.data = data
        # async_set_updated_data resets both polling and pending command read-back.
        # Notify without resetting those deadlines, so frequent pushes cannot starve them.
        self.async_update_listeners()

    async def _watch_device(self, device_id):
        delay = 1
        while self._streams_started:
            try:
                async for event, payload in self.api.stream_device(device_id):
                    self._stream_update(device_id, event, payload)
                    delay = 1
            except AuthenticationError:
                if not self._reauth_requested and self.config_entry is not None:
                    self._reauth_requested = True
                    self.config_entry.async_start_reauth(self.hass)
                return
            except StreamRenewal:
                pass
            except ApiError:
                LOGGER.debug("Device stream interrupted; reconnecting with polling fallback")
            # CancelledError is deliberately not caught: unloading closes the HTTP response.
            await asyncio.sleep(delay + random.uniform(0, delay / 4))
            delay = min(60, delay * 2)

    async def async_shutdown(self):
        self._streams_started = False
        tasks = list(self._stream_tasks.values())
        self._stream_tasks.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await super().async_shutdown()

    async def async_control(self, device_id, changes):
        async with self._write_lock:
            try:
                await self.api.set_fields(device_id, changes)
            except AuthenticationError as exc:
                self.config_entry.async_start_reauth(self.hass)
                raise HomeAssistantError(str(exc)) from None
            except ApiError as exc:
                raise HomeAssistantError(str(exc)) from None
            await self.async_request_refresh()
            if not self.last_update_success:
                raise HomeAssistantError("Command sent, but state refresh failed; check the radiator")
            state = self.data.get(device_id, {}).get("data", {})
            if any(state.get(key) != value for key, value in changes.items()):
                raise HomeAssistantError("Command sent, but cloud read-back differs; check the radiator")
