import os
from pathlib import Path

import uvicorn

from board.app import create_app
from board.backend import make_backend
from board.model import RosterFile

DEFAULT_ROSTER = Path(__file__).resolve().parent.parent / "roster.example.csv"


def main() -> None:
    """Serve the board with settings from the environment."""
    env = os.environ.get
    name = env("BOARD_BACKEND", "stub")
    backend = make_backend(
        name,
        address=env("TEMPORAL_ADDRESS", "localhost:7233"),
        namespace=env("TEMPORAL_NAMESPACE", "default"),
        state_path=env("BOARD_STATE", "board-state.json"),
        task_queue=env("WORKFLOW_TASK_QUEUE"),
        radio_queue=env("RADIO_TASK_QUEUE"),
    )
    roster = RosterFile(env("BOARD_ROSTER", DEFAULT_ROSTER))
    uvicorn.run(
        create_app(backend, roster, name),
        host=env("BOARD_HOST", "0.0.0.0"),
        port=int(env("COORDINATOR_PORT") or env("BOARD_PORT") or "8080"),
    )


if __name__ == "__main__":
    main()
