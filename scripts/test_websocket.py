#!/usr/bin/env python3
"""Connect to the live telemetry WebSocket and print server events."""

import argparse
import asyncio
import json
import sys

from websockets import connect
from websockets.exceptions import ConnectionClosed


async def listen(url: str) -> None:

    print(f"Connecting to {url}")

    try:

        async with connect(url) as websocket:

            print("Connected. Waiting for telemetry events...")

            async for message in websocket:

                try:

                    payload = json.loads(message)

                except json.JSONDecodeError:

                    print(message)

                    continue

                print(
                    json.dumps(
                        payload,
                        indent=2,
                        sort_keys=True
                    )
                )

    except ConnectionClosed as error:

        print(
            f"WebSocket closed: {error.code} {error.reason}",
            file=sys.stderr
        )


def main() -> None:

    parser = argparse.ArgumentParser(
        description=(
            "Print SmartEGrid telemetry.updated WebSocket events"
        )
    )

    parser.add_argument(
        "--url",
        default="ws://localhost:8000/ws/live",
        help="WebSocket URL (default: ws://localhost:8000/ws/live)"
    )

    args = parser.parse_args()

    try:

        asyncio.run(listen(args.url))

    except KeyboardInterrupt:

        print("WebSocket client stopped")


if __name__ == "__main__":

    main()
