"""One-shot schema migration for the accounts phase (MIGRATION.md, phase 0).

Creates the ``users`` table, adds nullable ``user_id`` columns to the pre-existing
tables and attributes the pre-account rows to the admin account (from APP_USERNAME).
Idempotent: safe to run on every boot; takes a file backup before altering anything.
"""
import secrets
import shutil
import sqlite3
from pathlib import Path

from kerbal_copilot.config import settings

USERS_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "username TEXT UNIQUE NOT NULL, email TEXT UNIQUE, password_hash TEXT NOT NULL, "
    "is_admin INTEGER NOT NULL DEFAULT 0, "
    "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
)
USER_TABLES = ("builds", "facts", "messages", "usage")


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def migrate(path: Path) -> str:
    """Apply the accounts schema to the user database at ``path``. Idempotent."""
    path = Path(path)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    changes: list[str] = []

    existing = _tables(conn)
    needs_columns = any("user_id" not in _columns(conn, t)
                        for t in USER_TABLES if t in existing)
    if "builds" in existing and needs_columns:
        backup = path.with_name(f"{path.stem}.backup-{path.stat().st_mtime_ns}.db")
        conn.close()
        shutil.copy2(path, backup)
        changes.append(f"backed up to {backup.name}")
        conn = sqlite3.connect(path)

    conn.execute(USERS_SCHEMA)
    if "users" not in existing:
        changes.append("created users table")
    for table in USER_TABLES:
        if table in existing and "user_id" not in _columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN user_id INTEGER "
                         "REFERENCES users(id)")
            changes.append(f"added user_id to {table}")

    # The admin account (by username, so its id doesn't matter). Without an
    # APP_USERNAME there is no login and no owner to attribute legacy rows to.
    admin_id: int | None = None
    if settings.app_username:
        row = conn.execute("SELECT id FROM users WHERE username = ?",
                           (settings.app_username,)).fetchone()
        if row:
            admin_id = row[0]
            conn.execute("UPDATE users SET is_admin = 1 WHERE id = ?", (admin_id,))
        else:
            if settings.app_password:
                from pwdlib import PasswordHash

                password_hash = PasswordHash.recommended().hash(settings.app_password)
            else:  # a hash of a secret nobody knows: nobody can log in until one is set
                from pwdlib import PasswordHash

                password_hash = PasswordHash.recommended().hash(secrets.token_urlsafe(24))
            cur = conn.execute("INSERT INTO users (username, password_hash, is_admin) "
                               "VALUES (?, ?, 1)", (settings.app_username, password_hash))
            admin_id = cur.lastrowid
            changes.append(f"created account '{settings.app_username}' as admin")

    # Legacy rows (created before accounts) belong to the admin. Backfill unowned
    # rows, and re-point rows an earlier assumption assigned to a since-deleted
    # user id 1 (a throwaway sign-up can briefly have taken it).
    for table in USER_TABLES:
        if table not in existing:
            continue
        orphaned = conn.execute(f"SELECT COUNT(*) FROM {table} "
                                "WHERE user_id IS NULL").fetchone()[0]
        if orphaned and admin_id is not None:
            conn.execute(f"UPDATE {table} SET user_id = ? WHERE user_id IS NULL",
                         (admin_id,))
            changes.append(f"backfilled {orphaned} {table} rows to the admin")
        if admin_id is not None and admin_id != 1 and \
                not conn.execute("SELECT 1 FROM users WHERE id = 1").fetchone():
            stale = conn.execute(f"SELECT COUNT(*) FROM {table} "
                                 "WHERE user_id = 1").fetchone()[0]
            if stale:
                conn.execute(f"UPDATE {table} SET user_id = ? WHERE user_id = 1",
                             (admin_id,))
                changes.append(f"re-pointed {stale} {table} rows from user 1 to the admin")
    conn.commit()
    conn.close()
    return "; ".join(changes) if changes else "already up to date"


def effective_path() -> Path:
    """The user database file the app will actually open (mirrors UserDB.__init__)."""
    remote = bool(settings.turso_database_url and settings.turso_auth_token)
    name = "user-replica.db" if remote else "user.db"
    return Path(settings.data_dir) / name


def main() -> None:
    path = effective_path()
    print(f"Migrating {path}: {migrate(path)}")


if __name__ == "__main__":
    main()
