from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.climate import HVACMode
from homeassistant.exceptions import HomeAssistantError

from custom_components.tcp_smart_rad.binary_sensor import TcpFlag
from custom_components.tcp_smart_rad.climate import TcpClimate
from custom_components.tcp_smart_rad.diagnostics import async_get_config_entry_diagnostics
from custom_components.tcp_smart_rad.sensor import SENSORS, TcpSensor


@pytest.fixture
def coordinator():
    return SimpleNamespace(
        api=SimpleNamespace(uid="owner"),
        last_update_success=True,
        async_control=AsyncMock(),
        data={
            "radiator": {
                "data": {
                    "name": "Private Room",
                    "power": True,
                    "mode": "manual",
                    "temp": 7,
                    "temp_probe": 12.5,
                    "temp_calc": 21,
                    "um_min_temp": 7,
                    "um_max_temp": 25,
                    "um_password": "SECRET",
                    "is_alive": True,
                },
                "history": {
                    "hour": {"kw_h": 0.395, "effective_power": 372.9},
                    "hour_start": "2026-11-30T02:00:00+00:00",
                },
                "serialnumber": "PRIVATE",
            }
        },
    )


async def test_temperature_preserves_power_and_clamps_limits(coordinator):
    climate = TcpClimate(coordinator, "radiator")
    assert climate.current_temperature == 12.5
    assert climate.target_temperature == 7
    assert climate.hvac_mode == HVACMode.HEAT
    await climate.async_set_temperature(temperature=18)
    coordinator.async_control.assert_awaited_once_with("radiator", {"temp": 18, "mode": "manual"})
    with pytest.raises(HomeAssistantError):
        await climate.async_set_temperature(temperature=26)
    assert coordinator.async_control.await_count == 1


async def test_modes_and_power_commands(coordinator):
    climate = TcpClimate(coordinator, "radiator")
    await climate.async_set_hvac_mode(HVACMode.AUTO)
    coordinator.async_control.assert_awaited_with("radiator", {"power": True, "mode": "auto"})
    await climate.async_turn_off()
    coordinator.async_control.assert_awaited_with("radiator", {"power": False})
    coordinator.data["radiator"]["data"]["power"] = False
    assert climate.hvac_mode == HVACMode.OFF
    del coordinator.data["radiator"]
    assert not climate.available


def test_interval_sensors_have_no_cumulative_statistics(coordinator):
    sensors = {desc[0]: TcpSensor(coordinator, "radiator", desc) for desc in SENSORS}
    assert sensors["hour_energy"].native_value == 0.395
    assert sensors["hour_energy"].state_class is None
    assert sensors["hour_power"].native_value == 372.9
    assert sensors["hour_power"].state_class is None
    assert sensors["today_energy"].native_value is None
    assert sensors["hour_power"].extra_state_attributes["period_start"]


def test_missing_boolean_is_unknown(coordinator):
    sensor = TcpFlag(coordinator, "radiator", ("error_heating", "Fault", None))
    assert sensor.is_on is None
    coordinator.data["radiator"]["data"]["error_heating"] = False
    assert sensor.is_on is False


async def test_diagnostics_omit_personal_data(coordinator):
    result = await async_get_config_entry_diagnostics(None, SimpleNamespace(runtime_data=coordinator))
    text = str(result)
    assert "SECRET" not in text
    assert "Private Room" not in text
    assert "PRIVATE" not in text
    assert "owner" not in text
