"""Verified temperature, power and schedule controls."""

from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACMode
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError

from .api import number
from .entity import TcpEntity, setup_entities


async def async_setup_entry(hass, entry, async_add_entities):
    setup_entities(entry, async_add_entities, lambda c, d: [TcpClimate(c, d)])


class TcpClimate(TcpEntity, ClimateEntity):
    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    if not hasattr(ClimateEntity, "native_temperature_unit"):
        _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 0.5
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT, HVACMode.AUTO]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.TURN_ON | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator, device_id):
        super().__init__(coordinator, device_id, "climate")

    @property
    def native_current_temperature(self):
        return number(self.state_data.get("temp_probe"))

    @property
    def native_target_temperature(self):
        return number(self.state_data.get("temp"))

    # Support pre-2026.11 Core without defining deprecated members on newer Core.
    if not hasattr(ClimateEntity, "native_current_temperature"):
        current_temperature = native_current_temperature
        target_temperature = native_target_temperature

    @property
    def min_temp(self):
        return max(7, number(self.state_data.get("um_min_temp")) or 7)

    @property
    def max_temp(self):
        return min(30, number(self.state_data.get("um_max_temp")) or 30)

    @property
    def hvac_mode(self):
        if self.state_data.get("power") is False:
            return HVACMode.OFF
        if self.state_data.get("power") is not True:
            return None
        return {"manual": HVACMode.HEAT, "auto": HVACMode.AUTO}.get(self.state_data.get("mode"))

    @property
    def extra_state_attributes(self):
        # Raw status is useful but is not advertised as a verified HVAC action.
        return {key: self.state_data.get(key) for key in ("status", "status_warming", "windows_open_status")}

    async def async_set_temperature(self, **kwargs):
        target = number(kwargs.get(ATTR_TEMPERATURE))
        if target is None or not self.min_temp <= target <= self.max_temp:
            raise HomeAssistantError("Target is outside the radiator's configured limits")
        # Preserve existing power state, as in the tested standalone script.
        await self.coordinator.async_control(self.device_id, {"temp": target, "mode": "manual"})

    async def async_set_hvac_mode(self, hvac_mode):
        changes = {
            HVACMode.OFF: {"power": False},
            HVACMode.HEAT: {"power": True, "mode": "manual"},
            HVACMode.AUTO: {"power": True, "mode": "auto"},
        }.get(hvac_mode)
        if changes is None:
            raise HomeAssistantError("Unsupported HVAC mode")
        await self.coordinator.async_control(self.device_id, changes)

    async def async_turn_on(self):
        await self.coordinator.async_control(self.device_id, {"power": True})

    async def async_turn_off(self):
        await self.coordinator.async_control(self.device_id, {"power": False})
