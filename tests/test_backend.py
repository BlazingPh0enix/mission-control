"""Phase 0 of MIGRATION.md: schema migration + API skeleton smoke tests."""
import sqlite3

from fastapi.testclient import TestClient

from kerbal_copilot.config import settings


def _fresh_user_db(tmp_path):
    from kerbal_copilot.storage.user_db import UserDB

    path = tmp_path / "user.db"
    UserDB(path, remote=False)
    return path


def test_migrate_fresh_schema(tmp_path):
    """A database created by the current SCHEMA gets its admin account, then is stable."""
    from backend.migrate import migrate

    path = _fresh_user_db(tmp_path)
    report = migrate(path)
    assert "created account" in report
    with sqlite3.connect(path) as conn:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "users" in tables
        for table in ("builds", "facts", "messages", "usage"):
            assert "user_id" in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def test_migrate_legacy_database_is_backfilled(tmp_path):
    """An old user.db gets user_id columns, a backfill to user 1, and a backup."""
    from backend.migrate import migrate

    path = tmp_path / "user.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE builds (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, mission TEXT,
                             build_json TEXT, report_json TEXT, status TEXT, outcome TEXT,
                             created_at TEXT);
        CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT,
                               content TEXT, created_at TEXT);
        INSERT INTO builds (name) VALUES ('Old hopper');
        INSERT INTO messages (role, content) VALUES ('user', 'hello');
    """)
    conn.commit()
    conn.close()

    report = migrate(path)
    assert "backed up" in report and "backfilled 1 builds rows" in report
    with sqlite3.connect(path) as conn:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "users" in tables
        admin = conn.execute("SELECT username, is_admin FROM users WHERE id = 1").fetchone()
        assert admin[0] == (settings.app_username or "local") and admin[1] == 1
        assert conn.execute("SELECT user_id FROM builds").fetchone()[0] == 1
        assert conn.execute("SELECT user_id FROM messages").fetchone()[0] == 1
    backups = list(path.parent.glob("*.backup-*.db"))
    assert len(backups) == 1
    # idempotent second run
    assert "already up to date" in migrate(path)


def test_migrate_is_idempotent(tmp_path):
    from backend.migrate import migrate

    path = _fresh_user_db(tmp_path)
    migrate(path)  # first run may create the admin account
    assert "already up to date" in migrate(path)
    assert "already up to date" in migrate(path)


def test_admin_hash_matches_password(tmp_path):
    """With APP_* configured, the backfilled admin can authenticate (phase 1 uses this)."""
    from pwdlib import PasswordHash

    from backend.migrate import migrate
    from kerbal_copilot.config import settings

# legacy test needs settings

    if not (settings.app_username and settings.app_password):
        return  # nothing to assert on this environment
    path = _fresh_user_db(tmp_path)
    migrate(path)
    with sqlite3.connect(path) as conn:
        (password_hash,) = conn.execute(
            "SELECT password_hash FROM users WHERE id = 1").fetchone()
    assert PasswordHash.recommended().verify(settings.app_password, password_hash)


def test_api_smoke():
    """Health, anonymous whoami, placeholder SPA and the mounted Gradio UI."""
    from backend.api import app

    client = TestClient(app)
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/whoami").json() == {"user": None}
    index = client.get("/")
    assert index.status_code == 200 and "under construction" in index.text.lower()
    bare = client.get("/gradio", follow_redirects=False)
    assert bare.status_code == 307 and bare.headers["location"] == "/gradio/"
    gradio_page = client.get("/gradio/")
    assert gradio_page.status_code == 200
    assert "gradio_config" in gradio_page.text
