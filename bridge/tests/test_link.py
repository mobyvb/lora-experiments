import asyncio
from types import SimpleNamespace

from meshbridge import __main__ as entry


class Thread:
    def __init__(self, alive):
        self.alive = alive

    def is_alive(self):
        return self.alive


def test_link_alive_follows_device_node_and_reader_thread(tmp_path):
    node = tmp_path / "t3"
    node.touch()
    iface = SimpleNamespace(_rxThread=Thread(True))
    assert entry.link_alive(iface, str(node))
    iface._rxThread.alive = False
    assert not entry.link_alive(iface, str(node))
    iface._rxThread.alive = True
    node.unlink()
    assert not entry.link_alive(iface, str(node))


def test_link_alive_without_port_or_reader_thread():
    assert entry.link_alive(SimpleNamespace(), None)


async def test_watch_link_sets_lost_when_the_reader_dies(monkeypatch):
    monkeypatch.setattr(entry, "WATCHDOG_SECONDS", 0.01)
    iface = SimpleNamespace(_rxThread=Thread(True))
    lost = asyncio.Event()
    task = asyncio.create_task(entry.watch_link(iface, None, lost))
    await asyncio.sleep(0.03)
    assert not lost.is_set()
    iface._rxThread.alive = False
    await asyncio.wait_for(lost.wait(), 1)
    await task
