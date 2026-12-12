"""One-shot schema migration for the accounts phase (MIGRATION.md, phase 0).

Creates the ``users`` table, adds nullable ``user_id`` columns to the pre-existing
tables and attributes the pre-account rows to the admin account (from APP_USERNAME).
Idempotent: safe to run on every boot.

With TURSO_* configured the migration runs against the cloud database — that is the
authoritative store; local embedded-replica files are just caches that get overwritten
on every sync, so writing the migration there would be silently lost.
"""
import secrets
import shutil
import sqlite3
from pathlib import Path

from kerbal_copilot.config import settings

USERS_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "username TEXT UNIQUE NOT NULL, email TEXT UNIQUE, password_hash TEXT NOT NULL, "
    "is_admin INTEGER NOT NULL DEFAULT 0, openrouter_key_enc TEXT, "
    "has_credits INTEGER NOT NULL DEFAULT 0, credit_wallet REAL, custom_model TEXT, "
    "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
)
CHATS_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS chats (id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "user_id INTEGER NOT NULL REFERENCES users(id), "
    "title TEXT NOT NULL DEFAULT 'New design', "
    "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT)"
)
CHAT_MESSAGES_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS chat_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE, "
    "role TEXT NOT NULL CHECK (role IN ('user','assistant')), "
    "content TEXT, build_json TEXT, report_json TEXT)"
)
META_SCHEMA = "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)"
USER_TABLES = ("builds", "facts", "messages", "usage")


def _turso_enabled() -> bool:
    return bool(settings.turso_database_url and settings.turso_auth_token)


def _connect_local(path: Path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _connect() -> tuple[sqlite3.Connection, bool]:
    """(connection, is_local_file). Remote connections go straight to Turso."""
    if _turso_enabled():
        import libsql

        return libsql.connect(settings.turso_database_url,
                              auth_token=settings.turso_auth_token), False
    return _connect_local(effective_path()), True


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(
        f"PRAGMA table_info({table})").fetchall()}


def _run_migrations(conn, is_local: bool, path: Path | None = None) -> str:
    changes: list[str] = []

    existing = _tables(conn)
    needs_columns = any("user_id" not in _columns(conn, t)
                        for t in USER_TABLES if t in existing)
    if is_local and path and "builds" in existing and needs_columns:
        backup = path.with_name(f"{path.stem}.backup-{path.stat().st_mtime_ns}.db")
        conn.close()
        shutil.copy2(path, backup)
        changes.append(f"backed up to {backup.name}")
        conn = _connect_local(path)

    conn.execute(USERS_SCHEMA)
    if "users" not in existing:
        changes.append("created users table")
    else:
        if "openrouter_key_enc" not in _columns(conn, "users"):
            conn.execute("ALTER TABLE users ADD COLUMN openrouter_key_enc TEXT")
            changes.append("added openrouter_key_enc to users")
        if "has_credits" not in _columns(conn, "users"):
            conn.execute("ALTER TABLE users ADD COLUMN has_credits "
                         "INTEGER NOT NULL DEFAULT 0")
            changes.append("added has_credits to users")
        if "credit_wallet" not in _columns(conn, "users"):
            conn.execute("ALTER TABLE users ADD COLUMN credit_wallet REAL")
            changes.append("added credit_wallet to users")
        if "custom_model" not in _columns(conn, "users"):
            conn.execute("ALTER TABLE users ADD COLUMN custom_model TEXT")
            changes.append("added custom_model to users")
    for statement in (CHATS_SCHEMA, CHAT_MESSAGES_SCHEMA, META_SCHEMA):
        conn.execute(statement)
    if "chats" not in existing:
        changes.append("created chats tables")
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

    # Legacy flat chat history moves into one chat, marked in `meta` so the
    # backfill never runs twice.
    if "messages" in existing:
        marker = conn.execute("SELECT value FROM meta "
                              "WHERE key = 'flat_history_migrated'").fetchone()
        if not marker and conn.execute("SELECT COUNT(*) FROM chat_messages"
                                       ).fetchone()[0] == 0:
            legacy = conn.execute("SELECT COUNT(*) FROM messages WHERE content IS NOT NULL "
                                  "AND content != ''").fetchone()[0]
            if legacy and admin_id is not None:
                cur = conn.execute("INSERT INTO chats (user_id, title) VALUES (?, ?)",
                                   (admin_id, "Imported history"))
                chat_id = cur.lastrowid
                conn.execute("INSERT INTO chat_messages (chat_id, role, content) "
                             "SELECT ?, role, content FROM messages WHERE content IS NOT NULL "
                             "AND content != '' ORDER BY id", (chat_id,))
                changes.append(f"imported {legacy} legacy messages into chat {chat_id}")
        conn.execute("INSERT OR REPLACE INTO meta VALUES ('flat_history_migrated', '1')")

    conn.commit()
    return "; ".join(changes) if changes else "already up to date"


def migrate(path: Path) -> str:
    """Apply the accounts schema to a local user database file. Idempotent."""
    conn = _connect_local(Path(path))
    report = _run_migrations(conn, is_local=True, path=Path(path))
    conn.close()
    return report


def effective_path() -> Path:
    """The user database file the app will actually open (mirrors UserDB.__init__)."""
    name = "user-replica.db" if _turso_enabled() else "user.db"
    return Path(settings.data_dir) / name


def main() -> None:
    if _turso_enabled():
        conn, _ = _connect()
        report = _run_migrations(conn, is_local=False)
        print(f"Migrated remote database: {report}")
        return
    print(f"Migrating {effective_path()}: {migrate(effective_path())}")


if __name__ == "__main__":
    main()
