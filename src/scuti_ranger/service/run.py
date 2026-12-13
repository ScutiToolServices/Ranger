"""Start the Ranger service (the container's main process)."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import uvicorn

from .app import create_app
from .store import SettingsStore


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    store = SettingsStore(Path(os.environ.get("SERVICE_DATA_DIR", ".data")))
    app = create_app(store)
    host = os.environ.get("SERVICE_HOST", "127.0.0.1")
    port = int(os.environ.get("SERVICE_PORT", "29406"))
    uvicorn.run(app, host=host, port=port, access_log=False)


if __name__ == "__main__":
    main()
