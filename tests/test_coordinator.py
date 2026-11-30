from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError

from custom_components.tcp_smart_rad.api import ApiError, AuthenticationError
from custom_components.tcp_smart_rad.coordinator import TcpCoordinator


async def test_refresh_auth_failure_requests_reauth(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    api = SimpleNamespace(devices=AsyncMock(side_effect=AuthenticationError("Rejected")))
    coordinator = TcpCoordinator(hass, None, api)
    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()
    await coordinator.async_shutdown()


async def test_history_failure_does_not_hide_temperature(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    api = SimpleNamespace(
        devices=AsyncMock(return_value={"r": {"data": {"temp_probe": 12}}}),
        history=AsyncMock(side_effect=ApiError("Unavailable")),
    )
    coordinator = TcpCoordinator(hass, None, api)
    data = await coordinator._async_update_data()
    assert data["r"]["data"]["temp_probe"] == 12
    assert data["r"]["history"] == {}
    await coordinator.async_shutdown()


async def test_write_readback_failure_is_not_silent(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    api = SimpleNamespace(set_fields=AsyncMock(), device=AsyncMock(return_value={"data": {"power": True}}))
    coordinator = TcpCoordinator(hass, None, api)
    coordinator.data = {"r": {"data": {"power": True}}}
    coordinator.last_update_success = True
    with patch.object(coordinator, "async_request_refresh", AsyncMock()):
        with pytest.raises(HomeAssistantError, match="cloud read-back differs"):
            await coordinator.async_control("r", {"power": False})
    await coordinator.async_shutdown()


def scheduled_api():
    return SimpleNamespace(
        devices=AsyncMock(return_value={"r": {"data": {"temp": 7}}}),
        discover_devices=AsyncMock(return_value={"r"}),
        device=AsyncMock(return_value={"data": {"temp": 8}}),
        history=AsyncMock(return_value={"hour": {"kw_h": 0.1}}),
        set_fields=AsyncMock(),
    )


async def test_healthy_quiet_stream_has_no_minute_http_reads(tmp_path):
    api = scheduled_api()
    coordinator = TcpCoordinator(HomeAssistant(str(tmp_path)), None, api)
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=100):
        coordinator.data = await coordinator._async_update_data()
    coordinator._stream_connected.add("r")
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=160):
        result = await coordinator._async_update_data()
    assert result["r"]["data"]["temp"] == 7
    api.devices.assert_awaited_once()
    api.discover_devices.assert_not_awaited()
    api.device.assert_not_awaited()
    assert api.history.await_count == 1
    await coordinator.async_shutdown()


async def test_disconnected_stream_polls_until_reconnected(tmp_path):
    api = scheduled_api()
    coordinator = TcpCoordinator(HomeAssistant(str(tmp_path)), None, api)
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=100):
        coordinator.data = await coordinator._async_update_data()
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=160):
        coordinator.data = await coordinator._async_update_data()
    api.device.assert_awaited_once_with("r")
    assert coordinator.data["r"]["data"]["temp"] == 8
    coordinator._stream_update("r", "patch", {"path": "/data", "data": {"temp": 9}})
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=220):
        result = await coordinator._async_update_data()
    assert result["r"]["data"]["temp"] == 9
    assert api.device.await_count == 1
    await coordinator.async_shutdown()


async def test_discovery_and_history_refresh_without_reading_healthy_device(tmp_path):
    api = scheduled_api()
    coordinator = TcpCoordinator(HomeAssistant(str(tmp_path)), None, api)
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=100):
        coordinator.data = await coordinator._async_update_data()
    coordinator._stream_connected.add("r")
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=1000):
        await coordinator._async_update_data()
    api.discover_devices.assert_awaited_once()
    api.device.assert_not_awaited()
    assert api.history.await_count == 2
    await coordinator.async_shutdown()


async def test_new_device_is_read_and_removed_device_is_dropped(tmp_path):
    api = scheduled_api()
    coordinator = TcpCoordinator(HomeAssistant(str(tmp_path)), None, api)
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=100):
        coordinator.data = await coordinator._async_update_data()
    coordinator._stream_connected.add("r")
    api.discover_devices.return_value = {"new"}
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=1000):
        result = await coordinator._async_update_data()
    assert set(result) == {"new"}
    api.device.assert_awaited_once_with("new")
    await coordinator.async_shutdown()


async def test_command_verification_reads_only_target_device(tmp_path):
    api = scheduled_api()
    api.device.return_value = {"data": {"power": False}}
    coordinator = TcpCoordinator(HomeAssistant(str(tmp_path)), None, api)
    coordinator.data = {"r": {"data": {"power": True}}}
    coordinator._stream_connected.add("r")
    await coordinator.async_control("r", {"power": False})
    api.device.assert_awaited_once_with("r")
    api.devices.assert_not_awaited()
    api.discover_devices.assert_not_awaited()
    assert coordinator.data["r"]["data"]["power"] is False
    await coordinator.async_shutdown()


async def test_fallback_reads_only_disconnected_radiator(tmp_path):
    api = scheduled_api()
    api.devices.return_value = {"r": {"data": {"temp": 7}}, "other": {"data": {"temp": 10}}}
    coordinator = TcpCoordinator(HomeAssistant(str(tmp_path)), None, api)
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=100):
        coordinator.data = await coordinator._async_update_data()
    coordinator._stream_connected.add("r")
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=160):
        await coordinator._async_update_data()
    api.device.assert_awaited_once_with("other")
    await coordinator.async_shutdown()


async def test_history_schedule_does_not_force_discovery(tmp_path):
    api = scheduled_api()
    coordinator = TcpCoordinator(HomeAssistant(str(tmp_path)), None, api)
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=100):
        coordinator.data = await coordinator._async_update_data()
    coordinator._stream_connected.add("r")
    coordinator._discovery_checked = 900
    with patch("custom_components.tcp_smart_rad.coordinator.time.monotonic", return_value=1000):
        await coordinator._async_update_data()
    api.discover_devices.assert_not_awaited()
    api.device.assert_not_awaited()
    assert api.history.await_count == 2
    await coordinator.async_shutdown()
