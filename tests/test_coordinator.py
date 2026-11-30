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
    api = SimpleNamespace(set_fields=AsyncMock())
    coordinator = TcpCoordinator(hass, None, api)
    coordinator.data = {"r": {"data": {"power": True}}}
    coordinator.last_update_success = True
    with patch.object(coordinator, "async_request_refresh", AsyncMock()):
        with pytest.raises(HomeAssistantError, match="cloud read-back differs"):
            await coordinator.async_control("r", {"power": False})
    await coordinator.async_shutdown()
