"""Measured temperatures and explicitly labelled interval statistics."""

from datetime import datetime, timezone

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfPower, UnitOfTemperature, UnitOfTime

from .api import number
from .entity import TcpEntity, setup_entities

# key, name, section, field, unit, device class, state class, diagnostic
SENSORS = (
    (
        "temperature",
        "Temperature",
        "data",
        "temp_probe",
        UnitOfTemperature.CELSIUS,
        SensorDeviceClass.TEMPERATURE,
        SensorStateClass.MEASUREMENT,
        False,
    ),
    (
        "target",
        "Target temperature",
        "data",
        "temp",
        UnitOfTemperature.CELSIUS,
        SensorDeviceClass.TEMPERATURE,
        SensorStateClass.MEASUREMENT,
        True,
    ),
    ("rated_power", "Rated power", "data", "nominal_power", UnitOfPower.WATT, SensorDeviceClass.POWER, None, True),
    ("warming_raw", "Warming status code", "data", "status_warming", None, None, None, True),
    (
        "calculated_temperature",
        "Internal temperature",
        "data",
        "temp_calc",
        UnitOfTemperature.CELSIUS,
        SensorDeviceClass.TEMPERATURE,
        None,
        True,
    ),
    (
        "last_sync",
        "Last device sync",
        "data",
        "last_sync_datetime_device",
        None,
        SensorDeviceClass.TIMESTAMP,
        None,
        True,
    ),
    (
        "hour_energy",
        "Last completed hour energy",
        "hour",
        "kw_h",
        UnitOfEnergy.KILO_WATT_HOUR,
        SensorDeviceClass.ENERGY,
        None,
        False,
    ),
    (
        "hour_power",
        "Last completed hour effective power",
        "hour",
        "effective_power",
        UnitOfPower.WATT,
        SensorDeviceClass.POWER,
        None,
        False,
    ),
    (
        "hour_runtime",
        "Last completed hour heating runtime",
        "hour",
        "total_working_time",
        UnitOfTime.SECONDS,
        SensorDeviceClass.DURATION,
        None,
        False,
    ),
    (
        "today_energy",
        "Today reported energy",
        "today",
        "kw_h",
        UnitOfEnergy.KILO_WATT_HOUR,
        SensorDeviceClass.ENERGY,
        None,
        False,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    setup_entities(entry, async_add_entities, lambda c, d: [TcpSensor(c, d, desc) for desc in SENSORS])


class TcpSensor(TcpEntity, SensorEntity):
    def __init__(self, coordinator, device_id, description):
        key, name, self.section, self.field, unit, device_class, state_class, diagnostic = description
        super().__init__(coordinator, device_id, key)
        self._attr_name = name
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = state_class
        if diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
            self._attr_entity_registry_enabled_default = False

    @property
    def native_value(self):
        if self.section == "data":
            value = number(self.state_data.get(self.field))
        else:
            section = self.record.get("history", {}).get(self.section) or {}
            value = number(section.get(self.field))
        if self.field == "last_sync_datetime_device" and value is not None:
            try:
                return datetime.fromtimestamp(value / 1000, timezone.utc)
            except (ValueError, OverflowError, OSError):
                return None
        return value

    @property
    def extra_state_attributes(self):
        if self.section == "data":
            return None
        history = self.record.get("history", {})
        attrs = {"backend_timezone": "Assumed Home Assistant timezone; unverified"}
        if self.section == "hour":
            attrs["period_start"] = history.get("hour_start")
            if self.field == "effective_power":
                attrs["interpretation"] = "Backend interval value; appears runtime-derived, not live measured watts"
        else:
            attrs["date"] = history.get("date")
        return attrs
