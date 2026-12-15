"""Settings and secrets in SQLite in the data folder. Blocking calls: run off the event loop.

The admin password is scrypt-hashed and API tokens are SHA-256-hashed (both are only compared).
The remote Firecrawl token is encrypted with a key file beside the database.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

_SCRYPT = {"n": 2**14, "r": 8, "p": 1}
FIRECRAWL_MODES = ("builtin", "remote", "off")
SEARCH_MODES = ("builtin", "remote", "off")


@dataclass(frozen=True)
class RangerSettings:
    firecrawl_mode: str = "builtin"
    firecrawl_url: str = ""
    firecrawl_token: str = ""
    scrapy_enabled: bool = True
    stealth_enabled: bool = True
    stealth_concurrency: int = 1
    allow_private: bool = False
    search_mode: str = "builtin"
    search_url: str = ""


def _hash_password(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT).hex()


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class SettingsStore:
    def __init__(self, data_dir: Path) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        self._path = data_dir / "ranger.db"
        self._cipher = Fernet(self._load_key(data_dir / "secret.key"))
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS tokens (id TEXT PRIMARY KEY, name TEXT, "
                       "created INTEGER NOT NULL, token_hash TEXT NOT NULL)")
            columns = [row[1] for row in db.execute("PRAGMA table_info(tokens)").fetchall()]
            if "expires" not in columns:
                db.execute("ALTER TABLE tokens ADD COLUMN expires INTEGER")

    @staticmethod
    def _load_key(path: Path) -> bytes:
        try:
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return path.read_bytes()
        key = Fernet.generate_key()
        with os.fdopen(handle, "wb") as file:
            file.write(key)
        return key

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=10)

    def _get(self, name: str) -> str:
        with closing(self._connect()) as db:
            row = db.execute("SELECT value FROM settings WHERE name = ?", (name,)).fetchone()
        return row[0] if row else ""

    def _put(self, values: dict[str, str]) -> None:
        with closing(self._connect()) as db, db:
            db.executemany(
                "INSERT INTO settings (name, value) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET value = excluded.value",
                list(values.items()),
            )

    # --- ranger settings -------------------------------------------------------

    def ranger_settings(self) -> RangerSettings:
        sealed = self._get("firecrawl_token")
        try:
            token = self._cipher.decrypt(sealed.encode()).decode() if sealed else ""
        except InvalidToken:
            token = ""  # the key file was replaced: enter the remote token again
        mode = self._get("firecrawl_mode")
        search_mode = self._get("search_mode")
        try:
            concurrency = int(self._get("stealth_concurrency") or 1)
        except ValueError:
            concurrency = 1
        # scrapy/stealth default on: an unset value reads as enabled; only "0" turns them off.
        return RangerSettings(
            firecrawl_mode=mode if mode in FIRECRAWL_MODES else "builtin",
            firecrawl_url=self._get("firecrawl_url"),
            firecrawl_token=token,
            scrapy_enabled=self._get("scrapy_enabled") != "0",
            stealth_enabled=self._get("stealth_enabled") != "0",
            stealth_concurrency=max(1, min(4, concurrency)),
            allow_private=self._get("allow_private") == "1",
            search_mode=search_mode if search_mode in SEARCH_MODES else "builtin",
            search_url=self._get("search_url"),
        )

    def save_settings(self, *, firecrawl_mode=None, firecrawl_url=None, firecrawl_token=None,
                      scrapy_enabled=None, stealth_enabled=None, stealth_concurrency=None,
                      allow_private=None, search_mode=None, search_url=None) -> None:
        """Update only the settings that are provided. `firecrawl_token` None keeps, "" clears."""
        values: dict[str, str] = {}
        if firecrawl_mode is not None:
            if firecrawl_mode not in FIRECRAWL_MODES:
                raise ValueError(f"firecrawl_mode must be one of {', '.join(FIRECRAWL_MODES)}")
            values["firecrawl_mode"] = firecrawl_mode
        if firecrawl_url is not None:
            values["firecrawl_url"] = firecrawl_url
        if firecrawl_token is not None:
            values["firecrawl_token"] = self._cipher.encrypt(firecrawl_token.encode()).decode() if firecrawl_token else ""
        if scrapy_enabled is not None:
            values["scrapy_enabled"] = "1" if scrapy_enabled else "0"
        if stealth_enabled is not None:
            values["stealth_enabled"] = "1" if stealth_enabled else "0"
        if stealth_concurrency is not None:
            if not isinstance(stealth_concurrency, int) or not 1 <= stealth_concurrency <= 4:
                raise ValueError("stealth_concurrency must be a whole number from 1 to 4.")
            values["stealth_concurrency"] = str(stealth_concurrency)
        if allow_private is not None:
            values["allow_private"] = "1" if allow_private else "0"
        if search_mode is not None:
            if search_mode not in SEARCH_MODES:
                raise ValueError(f"search_mode must be one of {', '.join(SEARCH_MODES)}")
            values["search_mode"] = search_mode
        if search_url is not None:
            values["search_url"] = search_url
        self._put(values)

    # --- API tokens -----------------------------------------------------------

    def create_token(self, name: str, expires_days: int | None = None) -> tuple[str, str]:
        """Return (id, plaintext) for a new named token. Only its SHA-256 hash is kept."""
        token_id = secrets.token_hex(8)
        token = secrets.token_hex(32)
        expires = int(time.time() + expires_days * 86400) if expires_days else None
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO tokens (id, name, created, token_hash, expires) VALUES (?, ?, ?, ?, ?)",
                       (token_id, name, int(time.time()), _sha256(token), expires))
        return token_id, token

    def list_tokens(self) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT id, name, created, expires FROM tokens ORDER BY created").fetchall()
        return [{"id": row[0], "name": row[1], "created": row[2], "expires": row[3]} for row in rows]

    def revoke_token(self, token_id: str) -> bool:
        with closing(self._connect()) as db, db:
            result = db.execute("DELETE FROM tokens WHERE id = ?", (token_id,))
        return result.rowcount > 0

    def check_token(self, token: str) -> bool:
        """True when `token` matches a live token's hash and is not past its expiry."""
        if not token:
            return False
        digest = _sha256(token)
        now = int(time.time())
        with closing(self._connect()) as db:
            rows = db.execute("SELECT token_hash, expires FROM tokens").fetchall()
        for row_hash, row_expires in rows:
            if hmac.compare_digest(row_hash, digest):
                return row_expires is None or row_expires > now
        return False

    # --- admin password and first-run setup ------------------------------------

    def has_password(self) -> bool:
        return bool(self._get("password"))

    def setup_code(self) -> str:
        """The one-time code for choosing the first password, made when needed."""
        with closing(self._connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO settings (name, value) VALUES ('setup_code', ?)", (secrets.token_hex(8),))
        return self._get("setup_code")

    def check_setup_code(self, code: str) -> bool:
        saved = self._get("setup_code")
        return bool(saved) and hmac.compare_digest(saved.encode(), code.encode())

    def set_password(self, password: str) -> None:
        salt = secrets.token_bytes(16)
        self._put({"password": f"{salt.hex()}:{_hash_password(password, salt)}"})
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM settings WHERE name = 'setup_code'")

    def check_password(self, password: str) -> bool:
        salt, _, digest = self._get("password").partition(":")
        if not digest:
            return False
        return hmac.compare_digest(digest, _hash_password(password, bytes.fromhex(salt)))

    def reset_password(self) -> str:
        """Forget the password and return a new setup code."""
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM settings WHERE name IN ('password', 'setup_code')")
        return self.setup_code()
