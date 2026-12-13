"""Start the Ranger service (the container's main process)."""

from __future__ import annotations

import logging
import os
import secrets
import tempfile
from pathlib import Path

import uvicorn

from .app import create_app
from .store import SettingsStore

INTERNAL_TOKEN_ENV = "RANGER_INTERNAL_TOKEN_FILE"


def _load_internal_token() -> str | None:
    """Read the internal token from RANGER_INTERNAL_TOKEN_FILE once at start.

    Unset env var: nothing changes (returns None). When set and the file is missing or empty,
    write secrets.token_hex(32) to it atomically with mode 0600, then return that token.
    """
    path = os.environ.get(INTERNAL_TOKEN_ENV)
    if not path:
        return None
    token_file = Path(path)
    try:
        token = token_file.read_text().strip()
    except FileNotFoundError:
        token = ""
    if not token:
        token = secrets.token_hex(32)
        _write_token_atomically(token_file, token)
    return token


def _write_token_atomically(path: Path, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".internal-token-")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(token)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    store = SettingsStore(Path(os.environ.get("SERVICE_DATA_DIR", ".data")))
    internal_token = _load_internal_token()
    app = create_app(store, internal_token=internal_token)
    host = os.environ.get("SERVICE_HOST", "127.0.0.1")
    port = int(os.environ.get("SERVICE_PORT", "29406"))
    uvicorn.run(app, host=host, port=port, access_log=False)


if __name__ == "__main__":
    main()
