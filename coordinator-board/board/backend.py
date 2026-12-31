from typing import Protocol

from board.model import Household, Snapshot


class ActionError(Exception):
    """An action was refused; the message is shown to the coordinator."""


class Backend(Protocol):
    """Where the board gets its data and sends its actions."""

    async def snapshot(self, roster: list[Household]) -> Snapshot:
        """Return the current state of the roll-call, boxes and help requests."""
        ...

    async def start_roll_call(self, drill: bool) -> str:
        """Start a roll-call and return a message for the coordinator."""
        ...

    async def mark_visited(self, node: str) -> str:
        """Record a visit and return a message for the coordinator."""
        ...

    async def cancel_roll_call(self) -> str:
        """Stop the running roll-call or drill and return a message for the coordinator."""
        ...

    async def cancel_request(self, code: str) -> str:
        """Stop one help request and return a message for the coordinator."""
        ...

    async def reset(self) -> str:
        """Clear the board back to a blank state (prototype only)."""
        ...


def make_backend(
    name: str,
    *,
    address: str = "localhost:7233",
    namespace: str = "default",
    state_path: str = "board-state.json",
    task_queue: str | None = None,
    radio_queue: str | None = None,
) -> Backend:
    """Build the backend called `name`."""
    if name == "stub":
        from board.stub import StubBackend

        return StubBackend()
    if name == "temporal":
        from board.temporal_backend import TemporalBackend

        return TemporalBackend(address, namespace, state_path, task_queue, radio_queue)
    raise ValueError(f"Unknown backend: {name!r} (use 'stub' or 'temporal')")
