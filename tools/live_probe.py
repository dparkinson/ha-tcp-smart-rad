"""Optional read-only cloud probe. Prompts locally; never saves credentials."""

import argparse
import asyncio
import getpass
import sys
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_components.tcp_smart_rad.api import ApiError, TcpApi  # noqa: E402


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stream-seconds", type=int, default=0)
    args = parser.parse_args()
    if not 0 <= args.stream_seconds <= 60:
        sys.exit("Choose a stream duration between 0 and 60 seconds.")
    email = input("TCP Smart Rad email: ").strip()
    password = getpass.getpass("TCP Smart Rad password (hidden): ")
    if not email or not password:
        sys.exit("Email and password are required.")
    async with aiohttp.ClientSession() as session:
        api = TcpApi(session, email, password)
        devices = await api.devices()
        print(f"Authenticated successfully; discovered {len(devices)} radiator(s).")
        from datetime import datetime

        for device_id in devices:
            history = await api.history(device_id, datetime.now().astimezone())
            print("Device state schema valid:", isinstance(devices[device_id].get("data"), dict))
            print("Completed hourly record available:", bool(history.get("hour")))
            print("Today aggregate available:", bool(history.get("today")))
            if args.stream_seconds:
                count = 0
                initial = False
                try:
                    async with asyncio.timeout(args.stream_seconds):
                        async for event, payload in api.stream_device(device_id):
                            count += 1
                            if event == "put" and payload.get("path") == "/":
                                initial = isinstance(payload.get("data"), dict)
                except TimeoutError:
                    pass
                print("Firebase SSE initial device snapshot received:", initial)
                print("Stream data events observed:", count)
                if not initial:
                    sys.exit("Stream initial snapshot was not verified.")
        print("Read-only probe complete; no controls were invoked.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except ApiError as exc:
        sys.exit(str(exc))
