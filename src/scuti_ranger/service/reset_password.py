"""Forgotten admin password: `uv run python -m scuti_ranger.service.reset_password`."""

from __future__ import annotations

import os
from pathlib import Path

from .store import SettingsStore

DATA_DIR = Path(os.environ.get("SERVICE_DATA_DIR", ".data"))


def main() -> None:
    code = SettingsStore(DATA_DIR).reset_password()
    print(f"Password cleared. Open the admin page and enter the setup code {code}")


if __name__ == "__main__":
    main()
