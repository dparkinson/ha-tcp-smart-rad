"""Firebase SSE framing and immutable put/patch application."""

import json
from copy import deepcopy

from .api import ApiError


async def events(content):
    """Parse newline-delimited SSE frames, including fragmented transport chunks."""
    event = "message"
    lines = []
    size = 0
    while raw := await content.readline():
        try:
            line = raw.decode("utf-8").rstrip("\r\n")
        except UnicodeDecodeError:
            raise ApiError("Invalid stream encoding") from None
        if not line:
            if lines:
                try:
                    payload = json.loads("\n".join(lines))
                except ValueError:
                    raise ApiError("Invalid stream data") from None
                yield event, payload
            event, lines, size = "message", [], 0
        elif line.startswith("event:"):
            event = line[6:].lstrip(" ")
        elif line.startswith("data:"):
            lines.append(line[5:].lstrip(" "))
            size += len(raw)
            if size > 1_048_576:
                raise ApiError("Stream frame too large")
    # An incomplete frame at EOF is discarded; reconnection supplies a full snapshot.


def _put(node, parts, value):
    if not parts:
        return deepcopy(value)
    key, *rest = parts
    if isinstance(node, list) and key.isdigit() and int(key) < len(node):
        node[int(key)] = _put(node[int(key)], rest, value)
        return node
    if isinstance(node, list):
        node = {str(index): item for index, item in enumerate(node) if item is not None}
    if not isinstance(node, dict):
        node = {}
    updated = _put(node.get(key), rest, value)
    if updated is None or updated == {}:
        node.pop(key, None)
    else:
        node[key] = updated
    return node or None


def apply_event(record, event, payload):
    """Apply relative Firebase paths; patch child objects replace, not deep merge."""
    if not isinstance(payload, dict) or not isinstance(payload.get("path"), str) or "data" not in payload:
        raise ApiError("Unexpected stream event format")
    path = payload["path"]
    if not path.startswith("/"):
        raise ApiError("Unexpected stream event path")
    parts = [part for part in path.split("/") if part]
    result = deepcopy(record)
    if event == "put":
        return _put(result, parts, payload["data"])
    if event == "patch" and isinstance(payload["data"], dict):
        for key, value in payload["data"].items():
            result = _put(result, parts + [part for part in key.split("/") if part], value)
        return result
    raise ApiError("Unsupported stream event")
