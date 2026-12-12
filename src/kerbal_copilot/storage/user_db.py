"""User data: saved builds, profile facts, chat history, request usage, HTTP cache.

Uses a Turso embedded replica when TURSO_* is configured (survives Space restarts),
otherwise a plain local SQLite file.
"""
import datetime as dt
import json
import logging
import sqlite3
import threading
from pathlib import Path

from ..config import settings
from ..models import Build, BuildReport

SCHEMA = (
    # accounts (phase 0 of MIGRATION.md); rows before this get user_id = 1
    ("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, "
     "username TEXT UNIQUE NOT NULL, email TEXT UNIQUE, password_hash TEXT NOT NULL, "
     "is_admin INTEGER NOT NULL DEFAULT 0, openrouter_key_enc TEXT, "
     "has_credits INTEGER NOT NULL DEFAULT 0, credit_wallet REAL, custom_model TEXT, "
     "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"),
    ("CREATE TABLE IF NOT EXISTS builds (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, "
     "mission TEXT, build_json TEXT, report_json TEXT, status TEXT DEFAULT 'draft', "
     "outcome TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, "
     "user_id INTEGER REFERENCES users(id))"),
    ("CREATE TABLE IF NOT EXISTS facts (key TEXT PRIMARY KEY, value TEXT, updated_at TEXT, "
     "user_id INTEGER REFERENCES users(id))"),
    ("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT, "
     "content TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP, "
     "user_id INTEGER REFERENCES users(id))"),
    ("CREATE TABLE IF NOT EXISTS usage (day TEXT PRIMARY KEY, requests INTEGER, "
     "user_id INTEGER REFERENCES users(id))"),
    "CREATE TABLE IF NOT EXISTS http_cache (key TEXT PRIMARY KEY, body TEXT, expires_at TEXT)",
    # Multi-chat history (phase 2): chats own their messages; meta holds markers
    ("CREATE TABLE IF NOT EXISTS chats (id INTEGER PRIMARY KEY AUTOINCREMENT, "
     "user_id INTEGER NOT NULL REFERENCES users(id), "
     "title TEXT NOT NULL DEFAULT 'New design', "
     "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT)"),
    ("CREATE TABLE IF NOT EXISTS chat_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, "
     "chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE, "
     "role TEXT NOT NULL CHECK (role IN ('user','assistant')), "
     "content TEXT, build_json TEXT, report_json TEXT, "
     "created_at TEXT DEFAULT CURRENT_TIMESTAMP)"),
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)",
)
log = logging.getLogger(__name__)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class UserDB:
    def __init__(self, path: Path | None = None, remote: bool | None = None):
        self._lock = threading.Lock()
        if remote is None:
            remote = bool(settings.turso_database_url and settings.turso_auth_token)
        self.remote = remote
        if self.remote:
            try:
                import libsql  # the "turso" extra locally; requirements.txt on the Space
            except ImportError:
                log.warning("TURSO_* is set but libsql isn't installed; using a local file. "
                            "Install it with: uv sync --extra dev --extra turso")
                self.remote = False
        # The replica gets its own file: an embedded replica can't reuse a plain SQLite file
        default = "user-replica.db" if self.remote else "user.db"
        target = Path(path) if path else Path(settings.data_dir) / default
        self.path = target
        target.parent.mkdir(parents=True, exist_ok=True)
        if self.remote:
            self.conn = libsql.connect(str(target), sync_url=settings.turso_database_url,
                                       auth_token=settings.turso_auth_token)
            self.conn.sync()
        else:
            self.conn = sqlite3.connect(target, check_same_thread=False)
        with self._lock:
            for stmt in SCHEMA:
                self.conn.execute(stmt)
            # Databases created before a column existed need it added (idempotent)
            have = {row[1] for row in
                    self.conn.execute("PRAGMA table_info(users)").fetchall()}
            for column, ddl in (("openrouter_key_enc", "TEXT"),
                                ("has_credits", "INTEGER NOT NULL DEFAULT 0"),
                                ("credit_wallet", "REAL"),
                                ("custom_model", "TEXT")):
                if column not in have:
                    self.conn.execute(f"ALTER TABLE users ADD COLUMN {column} {ddl}")
            have_msgs = {row[1] for row in
                         self.conn.execute("PRAGMA table_info(chat_messages)").fetchall()}
            if "created_at" not in have_msgs:  # SQLite can't default to CURRENT_TIMESTAMP here
                self.conn.execute("ALTER TABLE chat_messages ADD COLUMN created_at TEXT")
                self.conn.execute(
                    "UPDATE chat_messages SET created_at = datetime('now') "
                    "WHERE created_at IS NULL")
            self.conn.commit()

    def _q(self, sql: str, args=(), write: bool = False) -> list:
        with self._lock:
            rows = self.conn.execute(sql, args).fetchall()
            if write:
                self.conn.commit()
                if self.remote:
                    try:
                        self.conn.sync()
                    except Exception as exc:  # the write already reached Turso; sync is a pull
                        log.warning("Turso sync failed: %s", exc)
            return rows

    # builds ------------------------------------------------------------------
    def save_build(self, build: Build, report: BuildReport | None = None, name=None,
                   user_id: int | None = None) -> int:
        rows = self._q(
            "INSERT INTO builds (name, mission, build_json, report_json, user_id) "
            "VALUES (?,?,?,?,?) RETURNING id",
            (name or build.name, build.mission, build.model_dump_json(),
             report.model_dump_json() if report else None, user_id),
            write=True,
        )
        return rows[0][0]

    def list_builds(self, limit: int = 20, user_id: int | None = None) -> list[dict]:
        sql = ("SELECT id, name, mission, status, outcome, report_json, created_at "
               "FROM builds")
        args: list = []
        if user_id is not None:  # scoped: only the caller's builds
            sql += " WHERE user_id = ?"
            args.append(user_id)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        out = []
        for build_id, name, mission, status, outcome, report_json, created in \
                self._q(sql, tuple(args)):
            total = json.loads(report_json)["total_dv_vac"] if report_json else None
            out.append({"id": build_id, "name": name, "mission": mission, "status": status,
                        "outcome": outcome, "total_dv": total, "created_at": created})
        return out

    def load_build(self, build_id: int, user_id: int | None = None) \
            -> tuple[Build, BuildReport | None]:
        sql = "SELECT build_json, report_json FROM builds WHERE id = ?"
        args: list = [build_id]
        if user_id is not None:  # ownership: another user's build looks missing
            sql += " AND user_id = ?"
            args.append(user_id)
        rows = self._q(sql, tuple(args))
        if not rows:
            raise KeyError(f"No saved build with id {build_id}")
        build = Build.model_validate_json(rows[0][0])
        report = BuildReport.model_validate_json(rows[0][1]) if rows[0][1] else None
        return build, report

    def set_outcome(self, build_id: int, status: str, outcome: str,
                    user_id: int | None = None) -> None:
        sql = "UPDATE builds SET status = ?, outcome = ? WHERE id = ?"
        args: list = [status, outcome, build_id]
        if user_id is not None:
            sql += " AND user_id = ?"
            args.append(user_id)
        cur = self.conn.execute(sql, args)
        self.conn.commit()
        if self.remote:
            try:
                self.conn.sync()
            except Exception as exc:  # the write already reached Turso; sync is a pull
                log.warning("Turso sync failed: %s", exc)
        if cur.rowcount == 0:
            raise KeyError(f"No saved build with id {build_id}")

    def recent_build_summaries(self, n: int = 5, user_id: int | None = None) -> list[str]:
        lines = []
        for b in self.list_builds(n, user_id=user_id):
            dv = f"{b['total_dv']:,.0f} m/s" if b["total_dv"] else "not evaluated"
            note = f" ({b['outcome']})" if b["outcome"] else ""
            lines.append(f"- #{b['id']} {b['name']} for {b['mission']}: {dv}, "
                         f"{b['status']}{note}")
        return lines

    # facts ---------------------------------------------------------------------
    def set_fact(self, key: str, value: str, user_id: int | None = None) -> None:
        self._q("INSERT OR REPLACE INTO facts (user_id, key, value, updated_at) "
                "VALUES (?,?,?,?)",
                (user_id, key, value, _now().isoformat()), write=True)

    def get_facts(self, user_id: int | None = None) -> dict[str, str]:
        if user_id is None:  # legacy rows (gradio era)
            rows = self._q("SELECT key, value FROM facts WHERE user_id IS NULL")
        else:
            rows = self._q("SELECT key, value FROM facts WHERE user_id = ?", (user_id,))
        return {k: v for k, v in rows}

    # chat history ------------------------------------------------------------------
    def add_message(self, role: str, content: str) -> None:
        self._q("INSERT INTO messages (role, content) VALUES (?, ?)", (role, content), write=True)

    # usage (OpenRouter counts days in UTC) --------------------------------------------
    def add_request(self) -> None:
        self._q("INSERT INTO usage (day, requests) VALUES (?, 1) "
                "ON CONFLICT(day) DO UPDATE SET requests = requests + 1",
                (_now().date().isoformat(),), write=True)

    def requests_today(self) -> int:
        rows = self._q("SELECT requests FROM usage WHERE day = ?", (_now().date().isoformat(),))
        return rows[0][0] if rows else 0

    # http cache ------------------------------------------------------------------------
    def cache_get(self, key: str) -> str | None:
        rows = self._q("SELECT body, expires_at FROM http_cache WHERE key = ?", (key,))
        if rows and rows[0][1] > _now().isoformat():
            return rows[0][0]
        return None

    def cache_set(self, key: str, body: str, ttl_hours: int = 24) -> None:
        expires = (_now() + dt.timedelta(hours=ttl_hours)).isoformat()
        self._q("INSERT OR REPLACE INTO http_cache VALUES (?,?,?)", (key, body, expires),
                write=True)

    # users (accounts) ----------------------------------------------------------------
    def create_user(self, username: str, email: str | None, password_hash: str,
                    is_admin: int = 0, has_credits: int = 0,
                    credit_wallet: float | None = None) -> int:
        with self._lock:
            try:
                rows = self.conn.execute(
                    "INSERT INTO users (username, email, password_hash, is_admin, "
                    "has_credits, credit_wallet) VALUES (?,?,?,?,?,?) RETURNING id",
                    (username, email, password_hash, is_admin, has_credits,
                     credit_wallet)).fetchall()
                self.conn.commit()
            except sqlite3.IntegrityError as exc:
                self.conn.rollback()
                raise ValueError(f"'{username}' is already taken") from exc
        return rows[0][0]

    @staticmethod
    def _user_row(row) -> dict:
        keys = ("id", "username", "email", "password_hash", "is_admin",
                "openrouter_key_enc", "has_credits", "credit_wallet", "custom_model")
        return dict(zip(keys, row, strict=True))

    _USER_COLS = ("id, username, email, password_hash, is_admin, "
                  "openrouter_key_enc, has_credits, credit_wallet, custom_model")

    def get_user_by_username(self, username: str) -> dict | None:
        rows = self._q(f"SELECT {self._USER_COLS} FROM users WHERE username = ?",
                       (username,))
        return self._user_row(rows[0]) if rows else None

    def get_user_by_id(self, user_id: int) -> dict | None:
        rows = self._q(f"SELECT {self._USER_COLS} FROM users WHERE id = ?", (user_id,))
        return self._user_row(rows[0]) if rows else None

    def set_credits(self, user_id: int, has_credits: bool,
                    wallet: float | None = None) -> None:
        if wallet is None:
            self._q("UPDATE users SET has_credits = ? WHERE id = ?",
                    (1 if has_credits else 0, user_id), write=True)
            return
        self._q("UPDATE users SET has_credits = ?, credit_wallet = ? WHERE id = ?",
                (1 if has_credits else 0, wallet, user_id), write=True)

    def set_custom_model(self, user_id: int, model: str | None) -> None:
        self._q("UPDATE users SET custom_model = ? WHERE id = ?",
                (model, user_id), write=True)

    def set_openrouter_key(self, user_id: int, key_enc: str) -> None:
        self._q("UPDATE users SET openrouter_key_enc = ? WHERE id = ?",
                (key_enc, user_id), write=True)

    def delete_openrouter_key(self, user_id: int) -> None:
        self._q("UPDATE users SET openrouter_key_enc = NULL WHERE id = ?",
                (user_id,), write=True)

    def decrypt_openrouter_key(self, key_enc: str) -> str:
        """Decrypt a stored key; raises ValueError if SECRET_KEY changed."""
        from backend.crypto import decrypt

        return decrypt(key_enc)

    # chats (multi-chat history, phase 2) ------------------------------------------------
    def create_chat(self, user_id: int, title: str = "New design") -> int:
        rows = self._q("INSERT INTO chats (user_id, title) VALUES (?, ?) RETURNING id",
                       (user_id, title), write=True)
        return rows[0][0]

    def list_chats(self, user_id: int, limit: int = 200) -> list[dict]:
        rows = self._q(
            "SELECT c.id, c.title, c.created_at, c.updated_at, "
            "(SELECT COUNT(*) FROM chat_messages m WHERE m.chat_id = c.id) "
            "FROM chats c WHERE c.user_id = ? "
            "ORDER BY COALESCE(c.updated_at, c.created_at) DESC LIMIT ?",
            (user_id, limit))
        keys = ("id", "title", "created_at", "updated_at", "message_count")
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def get_chat(self, user_id: int, chat_id: int) -> dict | None:
        rows = self._q("SELECT id, title, created_at, updated_at FROM chats "
                       "WHERE id = ? AND user_id = ?", (chat_id, user_id))
        if not rows:
            return None
        return {"id": rows[0][0], "title": rows[0][1], "created_at": rows[0][2],
                "updated_at": rows[0][3]}

    def rename_chat(self, user_id: int, chat_id: int, title: str) -> None:
        self._q("UPDATE chats SET title = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                (title, _now().isoformat(), chat_id, user_id), write=True)

    def delete_chat(self, user_id: int, chat_id: int) -> None:
        if not self.get_chat(user_id, chat_id):  # raises for other users' chats
            raise KeyError(f"No chat with id {chat_id}")
        self._q("DELETE FROM chat_messages WHERE chat_id = ?", (chat_id,), write=True)
        self._q("DELETE FROM chats WHERE id = ? AND user_id = ?", (chat_id, user_id),
                write=True)

    def chat_messages(self, user_id: int, chat_id: int) -> list[dict]:
        """Full message list for one chat (ownership checked via get_chat)."""
        if not self.get_chat(user_id, chat_id):
            raise KeyError(f"No chat with id {chat_id}")
        rows = self._q("SELECT role, content, build_json, report_json, created_at "
                       "FROM chat_messages WHERE chat_id = ? ORDER BY id", (chat_id,))
        out = []
        for role, content, build_json, report_json, created in rows:
            out.append({
                "role": role, "content": content or "",
                "build": json.loads(build_json) if build_json else None,
                "report": json.loads(report_json) if report_json else None,
                "created_at": created,
            })
        return out

    def add_chat_message(self, user_id: int, chat_id: int, role: str, content: str,
                         build: dict | None = None, report: dict | None = None) -> int:
        if not self.get_chat(user_id, chat_id):
            raise KeyError(f"No chat with id {chat_id}")
        rows = self._q(
            "INSERT INTO chat_messages (chat_id, role, content, build_json, report_json) "
            "VALUES (?,?,?,?,?) RETURNING id",
            (chat_id, role, content,
             json.dumps(build) if build else None,
             json.dumps(report) if report else None), write=True)
        self._q("UPDATE chats SET updated_at = ? WHERE id = ?",
                (_now().isoformat(), chat_id), write=True)
        return rows[0][0]

    def agent_history(self, user_id: int, chat_id: int, keep: int = 20) -> list[dict]:
        """The chat's recent turns as role/content dicts for the agent prompt."""
        rows = self._q("SELECT role, content FROM chat_messages WHERE chat_id = ? "
                       "AND content IS NOT NULL AND content != '' "
                       "ORDER BY id DESC LIMIT ?", (chat_id, keep))
        return [{"role": role, "content": content} for role, content in reversed(rows)]

    # backup ------------------------------------------------------------------------------
    def export_json(self) -> dict:
        rows = self._q("SELECT id, name, mission, build_json, report_json, status, outcome, "
                       "created_at FROM builds ORDER BY id")
        cols = ("id", "name", "mission", "build_json", "report_json", "status", "outcome",
                "created_at")
        return {"builds": [dict(zip(cols, r, strict=True)) for r in rows],
                "facts": self.get_facts()}
