import asyncio
import shutil
from pathlib import Path
from unittest.mock import AsyncMock, patch

from homeassistant import loader
from homeassistant.config_entries import ConfigEntries, ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry, device_registry, entity_registry
from homeassistant.setup import async_setup_component


async def test_actual_platform_setup_and_unload(tmp_path):
    source = Path(__file__).resolve().parents[1] / "custom_components" / "tcp_smart_rad"
    shutil.copytree(
        source, tmp_path / "custom_components" / "tcp_smart_rad", ignore=shutil.ignore_patterns("__pycache__")
    )
    hass = HomeAssistant(str(tmp_path))
    loader.async_setup(hass)
    await hass.config.async_set_time_zone("Europe/London")
    hass.config_entries = ConfigEntries(hass, {})
    entry = ConfigEntry(
        version=1,
        minor_version=1,
        domain="tcp_smart_rad",
        title="TCP Smart Rad",
        data={"email": "test@example.com", "password": "not-real"},
        options={},
        source="user",
        unique_id="test-owner",
        discovery_keys={},
        subentries_data=[],
    )
    await area_registry.async_load(hass)
    await device_registry.async_load(hass)
    await entity_registry.async_load(hass)
    await hass.config_entries.async_initialize()
    hass.config_entries._entries[entry.entry_id] = entry
    devices = {
        "radiator": {"data": {"name": "Test radiator", "power": True, "mode": "manual", "temp": 7, "temp_probe": 12.5}}
    }
    stream_cancelled = asyncio.Event()

    async def stream(self, device_id):
        try:
            # Simulate another app changing the target after initial discovery.
            yield "patch", {"path": "/data", "data": {"temp": 18}}
            await asyncio.Event().wait()
        finally:
            stream_cancelled.set()

    with (
        patch("custom_components.tcp_smart_rad.async_get_clientsession", return_value=None),
        patch("custom_components.tcp_smart_rad.api.TcpApi.devices", AsyncMock(return_value=devices)),
        patch("custom_components.tcp_smart_rad.api.TcpApi.history", AsyncMock(return_value={})),
        patch("custom_components.tcp_smart_rad.api.TcpApi.authenticate", AsyncMock()),
        patch("custom_components.tcp_smart_rad.api.TcpApi.stream_device", stream),
    ):
        assert await async_setup_component(hass, "tcp_smart_rad", {})
        await hass.async_block_till_done()
        assert entry.state == ConfigEntryState.LOADED
        climates = hass.states.async_all("climate")
        assert len(climates) == 1
        assert climates[0].state == "heat"
        assert climates[0].attributes["current_temperature"] == 12.5
        assert climates[0].attributes["temperature"] == 18
        assert len(hass.states.async_all("sensor")) >= 5
        assert len(hass.states.async_all("binary_sensor")) == 5
        coordinator = entry.runtime_data
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert stream_cancelled.is_set()
        assert not coordinator._stream_tasks
    await hass.async_stop()
