import hashlib
import hmac
import os
from datetime import UTC, datetime
from pathlib import Path

from salesops_agent.sessions import connect

_PBKDF2_ROUNDS = 120_000


def hash_password(password: str, salt: bytes | None = None) -> str:
    """`salt$hash` (hex) using PBKDF2-HMAC-SHA256."""
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ROUNDS)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, hash_hex = stored.split("$", 1)
        salt = bytes.fromhex(salt_hex)
    except (ValueError, AttributeError):
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ROUNDS)
    return hmac.compare_digest(candidate.hex(), hash_hex)


def add_user(db_path: Path, user_id: str, password: str) -> None:
    with connect(db_path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO users (user_id, password_hash, created_at) VALUES (?, ?, ?)",
            (user_id, hash_password(password), datetime.now(UTC).isoformat()),
        )


def authenticate(db_path: Path, user_id: str, password: str) -> bool:
    with connect(db_path) as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return row is not None and verify_password(password, row["password_hash"])
