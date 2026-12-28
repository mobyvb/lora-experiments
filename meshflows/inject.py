"""Types a message in as if a node sent it: inject.py '!h3' 'OK'."""

import asyncio
import os
import random
import sys

from temporalio.client import Client

from meshflows.router import route_inbound


async def main() -> None:
    if len(sys.argv) != 3:
        sys.exit("usage: python -m meshflows.inject <node> <text>")
    client = await Client.connect(os.environ.get("TEMPORAL_ADDRESS", "localhost:7233"))
    print(await route_inbound(client, sys.argv[1], sys.argv[2], random.randrange(1 << 32)))


if __name__ == "__main__":
    asyncio.run(main())
