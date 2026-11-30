"""Push-first state, fallback polling, and independent discovery/history schedules."""

import asyncio
import logging
import random
import time
from datetime import timedelta

from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ApiError, AuthenticationError, StreamRenewal
from .const import DISCOVERY_SECONDS, DOMAIN, HISTORY_SECONDS, POLL_SECONDS
from .stream import apply_event

LOGGER = logging.getLogger(__name__)


class TcpCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, api):
        super().__init__(hass, LOGGER, name=DOMAIN, config_entry=entry, update_interval=timedelta(seconds=POLL_SECONDS))
        self.api = api
        self._history = {}
        self._history_checked = 0
        self._history_date = None
        self._discovery_checked = None
        self._write_lock = asyncio.Lock()
        self._stream_tasks = {}
        self._stream_versions = {}
        self._stream_connected = set()
        self._discovered_ids = set()
        self._streams_started = False
        self._reauth_requested = False

    async def _async_update_data(self):
        try:
            versions = dict(self._stream_versions)
            snapshots = {}
            now_tick = time.monotonic()
            if self._discovery_checked is None:
                snapshots = await self.api.devices()
                self._discovered_ids = set(snapshots)
                self._discovery_checked = time.monotonic()
            else:
                previous_ids = set(self._discovered_ids)
                if now_tick - self._discovery_checked >= DISCOVERY_SECONDS:
                    self._discovered_ids = set(await self.api.discover_devices())
                    self._discovery_checked = time.monotonic()
                new_ids = self._discovered_ids - previous_ids
                # No device-state GETs for a connected stream, even if it is quiet.
                fallback_ids = self._discovered_ids - self._stream_connected
                for device_id in sorted(new_ids | fallback_ids):
                    snapshots[device_id] = await self.api.device(device_id)
            now = dt_util.now()
            if (
                time.monotonic() - self._history_checked >= HISTORY_SECONDS
                or self._history_date != now.date()
                or self._discovered_ids - self._history.keys()
            ):
                history = {}
                for device_id in sorted(self._discovered_ids):
                    try:
                        history[device_id] = await self.api.history(device_id, now)
                    except AuthenticationError:
                        raise
                    except ApiError:
                        history[device_id] = {}
                self._history = history
                self._history_checked = time.monotonic()
                self._history_date = now.date()
            # Copy the latest cache after awaits so pushes during discovery/history survive.
            result = {key: dict(value) for key, value in (self.data or {}).items() if key in self._discovered_ids}
            for key, device in snapshots.items():
                if versions.get(key, 0) != self._stream_versions.get(key, 0):
                    continue
                if device is not None:
                    result[key] = dict(device)
                else:
                    result.pop(key, None)
            for key, device in result.items():
                device["history"] = self._history.get(key, {})
            return result
        except AuthenticationError as exc:
            raise ConfigEntryAuthFailed(str(exc)) from None
        except ApiError as exc:
            raise UpdateFailed(str(exc)) from None

    def async_start_streaming(self):
        """Start after platform setup; the timer polls state only during outages."""
        self._streams_started = True
        self._sync_streams()

    def _async_refresh_finished(self):
        if self._streams_started:
            self._sync_streams()

    def _sync_streams(self):
        for device_id in set(self._stream_tasks) - self._discovered_ids:
            self._stream_tasks.pop(device_id).cancel()
            self._stream_connected.discard(device_id)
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
        self._stream_connected.add(device_id)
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
            finally:
                # EOF, cancellation, renewal, errors and permission changes all end this connection.
                self._stream_connected.discard(device_id)
            # CancelledError is deliberately not caught: unloading closes the HTTP response.
            await asyncio.sleep(delay + random.uniform(0, delay / 4))
            delay = min(60, delay * 2)

    async def async_shutdown(self):
        self._streams_started = False
        tasks = list(self._stream_tasks.values())
        self._stream_tasks.clear()
        self._stream_connected.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await super().async_shutdown()

    async def async_control(self, device_id, changes):
        async with self._write_lock:
            try:
                await self.api.set_fields(device_id, changes)
                version = self._stream_versions.get(device_id, 0)
                record = await self.api.device(device_id)
            except AuthenticationError as exc:
                self.config_entry.async_start_reauth(self.hass)
                raise HomeAssistantError(str(exc)) from None
            except ApiError as exc:
                raise HomeAssistantError(str(exc)) from None
            if record is not None and version == self._stream_versions.get(device_id, 0):
                self.data = {**self.data, device_id: {**record, "history": self._history.get(device_id, {})}}
                self.async_update_listeners()
            state = record.get("data", {}) if record else {}
            if any(state.get(key) != value for key, value in changes.items()):
                raise HomeAssistantError("Command sent, but cloud read-back differs; check the radiator")
