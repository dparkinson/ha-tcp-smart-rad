"""Allowlisted diagnostics: no raw account/device objects or credentials."""

from .binary_sensor import FLAGS
from .sensor import SENSORS


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = entry.runtime_data
    result = []
    fields = {item[3] for item in SENSORS if item[2] == "data"} | {item[0] for item in FLAGS}
    for device_id, record in coordinator.data.items():
        state = record.get("data", {})
        result.append(
            {
                "telemetry": {key: state.get(key) for key in fields},
                "firmware": record.get("firmware", {}).get("firmware_version_device"),
                "history_available": bool(record.get("history", {}).get("hour")),
                "stream_events_received": getattr(coordinator, "_stream_versions", {}).get(device_id, 0),
                "stream_connected": device_id in getattr(coordinator, "_stream_connected", set()),
                "stream_task_running": (
                    device_id in getattr(coordinator, "_stream_tasks", {})
                    and not coordinator._stream_tasks[device_id].done()
                ),
            }
        )
    return {"last_update_success": coordinator.last_update_success, "devices": result}
