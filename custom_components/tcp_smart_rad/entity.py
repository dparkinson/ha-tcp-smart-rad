"""Common device information and dynamic entity discovery."""

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class TcpEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, device_id, key):
        super().__init__(coordinator)
        self.device_id = device_id
        self._attr_unique_id = f"{coordinator.api.uid}_{device_id}_{key}"

    @property
    def record(self):
        return self.coordinator.data.get(self.device_id, {})

    @property
    def state_data(self):
        return self.record.get("data", {})

    @property
    def available(self):
        return super().available and self.device_id in self.coordinator.data

    @property
    def device_info(self):
        firmware = self.record.get("firmware", {})
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self.coordinator.api.uid}_{self.device_id}")},
            name=self.state_data.get("name", "TCP Smart radiator"),
            manufacturer="TCP Smart",
            model="Wi-Fi radiator",
            sw_version=firmware.get("firmware_version_device"),
        )


def setup_entities(entry, async_add_entities, factory):
    coordinator = entry.runtime_data
    known = set()

    @callback
    def discover():
        added = []
        for device_id in coordinator.data:
            if device_id not in known:
                added.extend(factory(coordinator, device_id))
                known.add(device_id)
        if added:
            async_add_entities(added)

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))
