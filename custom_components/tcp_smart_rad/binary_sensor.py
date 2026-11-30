"""Device-reported availability and fault flags."""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory

from .entity import TcpEntity, setup_entities

FLAGS = (
    ("error_heating", "Heating fault", BinarySensorDeviceClass.PROBLEM),
    ("error_temperature_probe", "Temperature probe fault", BinarySensorDeviceClass.PROBLEM),
    ("error_low_wifi", "Weak Wi-Fi", BinarySensorDeviceClass.PROBLEM),
    ("is_alive", "Reported online", BinarySensorDeviceClass.CONNECTIVITY),
    ("windows_open_status", "Open-window status", None),
)


async def async_setup_entry(hass, entry, async_add_entities):
    setup_entities(entry, async_add_entities, lambda c, d: [TcpFlag(c, d, item) for item in FLAGS])


class TcpFlag(TcpEntity, BinarySensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, device_id, description):
        self.field, name, device_class = description
        super().__init__(coordinator, device_id, self.field)
        self._attr_name = name
        self._attr_device_class = device_class

    @property
    def is_on(self):
        value = self.state_data.get(self.field)
        return value if isinstance(value, bool) else None
