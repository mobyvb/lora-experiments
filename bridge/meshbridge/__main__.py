"""Radio bridge process: python -m meshbridge. Config from the mesh.env variables."""

import asyncio
import logging
import os
import sys

from temporalio.worker import Worker

from meshflows import config
from meshflows import models as m
from meshbridge.bridge import RadioBridge

log = logging.getLogger("bridge")

WATCHDOG_SECONDS = 5


def link_alive(iface, port: str | None) -> bool:
    """False once the device node is gone or the library's reader thread has died."""
    if port and not os.path.exists(port):
        return False
    rx = getattr(iface, "_rxThread", None)
    return rx is None or rx.is_alive()


async def watch_link(iface, port: str | None, lost: asyncio.Event) -> None:
    """The library does not always publish connection.lost on an unplug."""
    while link_alive(iface, port):
        await asyncio.sleep(WATCHDOG_SECONDS)
    lost.set()


async def run(iface, bridge: RadioBridge, lost: asyncio.Event) -> None:
    bridge.loop = asyncio.get_running_loop()
    worker = Worker(
        bridge.client,
        task_queue=config.radio_queue(),
        activities=[bridge.send_text],
        max_concurrent_activities=1,
    )
    task = asyncio.create_task(worker.run())
    lost_wait = asyncio.create_task(lost.wait())
    await asyncio.wait({task, lost_wait}, return_when=asyncio.FIRST_COMPLETED)
    if lost.is_set():
        log.error("serial connection lost; exiting so systemd restarts the bridge")
        await worker.shutdown()
        sys.exit(1)
    task.result()


async def main() -> None:
    import meshtastic.serial_interface
    from pubsub import pub

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    port = os.environ.get("RADIO_PORT")
    iface = meshtastic.serial_interface.SerialInterface(devPath=port)
    client = await config.connect()
    bridge = RadioBridge(
        iface,
        client,
        tuning=m.Tuning(radio_queue=config.radio_queue()),
        mesh_queue=config.workflow_queue(),
        ack_timeout=float(os.environ.get("ACK_TIMEOUT", "25")),
        accept_implicit_ack=os.environ.get("ACCEPT_IMPLICIT_ACK") == "1",
    )
    lost = asyncio.Event()
    loop = asyncio.get_running_loop()
    watchdog = asyncio.create_task(watch_link(iface, port, lost))
    pub.subscribe(bridge.on_receive, "meshtastic.receive")
    pub.subscribe(lambda interface=None: loop.call_soon_threadsafe(lost.set), "meshtastic.connection.lost")
    log.info("bridge up on %s, send_text on %s", port or "auto-detected port", config.radio_queue())
    try:
        await run(iface, bridge, lost)
    finally:
        watchdog.cancel()
        iface.close()


if __name__ == "__main__":
    asyncio.run(main())
