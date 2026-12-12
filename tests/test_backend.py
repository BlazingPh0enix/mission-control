"""Phase 0-1 of MIGRATION.md: schema migration, auth flow + API skeleton tests."""
import sqlite3

import pytest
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
    assert index.status_code == 200 and "Kerbal Copilot" in index.text
    deep = client.get("/signin")  # SPA history fallback serves the entry point
    assert deep.status_code == 200 and 'id="root"' in deep.text
    assert client.get("/assets/missing.js").status_code == 404  # assets still 404
    bare = client.get("/gradio", follow_redirects=False)
    assert bare.status_code == 307 and bare.headers["location"] == "/gradio/"
    gradio_page = client.get("/gradio/")
    assert gradio_page.status_code == 200
    assert "gradio_config" in gradio_page.text


@pytest.fixture
def api_client(tmp_path):
    """A TestClient around create_api() with a throwaway user database."""
    from backend import api as api_module
    from backend.api import create_api
    from kerbal_copilot.storage.user_db import UserDB

    api_module._AUTH_HITS.clear()  # the per-IP limiter is process-global
    app = create_api(UserDB(tmp_path / "user.db", remote=False))
    with TestClient(app) as client:
        yield client


def test_migrate_repoints_legacy_rows_from_a_deleted_user_1(tmp_path):
    """If a throwaway sign-up briefly took id 1, legacy data moves to the admin."""
    from backend.migrate import migrate

    path = _fresh_user_db(tmp_path)
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO users (id, username, password_hash) "
                 "VALUES (1, 'throwaway', 'x')")
    conn.execute("INSERT INTO messages (role, content) VALUES ('user', 'old note')")
    conn.execute("UPDATE messages SET user_id = 1")  # as if backfilled earlier
    conn.commit()
    conn.close()
    # the throwaway account is deleted before the migration runs
    conn = sqlite3.connect(path)
    conn.execute("DELETE FROM users WHERE username = 'throwaway'")
    conn.commit()
    conn.close()

    report = migrate(path)
    assert "re-pointed" in report
    with sqlite3.connect(path) as conn:
        admin_id = conn.execute(
            "SELECT id FROM users WHERE username = ?", (settings.app_username,)
        ).fetchone()[0]
        assert conn.execute("SELECT user_id FROM messages").fetchone()[0] == admin_id


def test_chats_crud_flow(api_client):
    """Create → list → rename → get with messages → delete (per-user isolation)."""
    api_client.post("/api/auth/signup", json={
        "username": "pilot", "password": "long-enough-password"})
    base = "/api/chats"
    chat = api_client.post(base, json={"title": "Mun lander"}).json()
    assert chat["title"] == "Mun lander"
    assert api_client.post(base).json()["title"] == "New design"

    chats = api_client.get(base).json()
    assert [c["title"] for c in chats] == ["Mun lander", "New design"]

    renamed = api_client.patch(f"{base}/{chat['id']}", json={"title": "Mun hopper"}).json()
    assert renamed["title"] == "Mun hopper"

    # a foreign chat id looks exactly like a missing one (no existence leak)
    assert api_client.get(f"{base}/9999").status_code == 404
    assert api_client.patch(f"{base}/9999", json={"title": "x"}).status_code == 404

    detail = api_client.get(f"{base}/{chat['id']}").json()
    assert detail["messages"] == []


def test_chat_isolation_between_users(api_client):
    api_client.post("/api/auth/signup", json={
        "username": "owner", "password": "long-enough-password"})
    api_client.post("/api/chats", json={"title": "mine"})
    other_client = TestClient(api_client.app)  # fresh session, same backend
    other_client.post("/api/auth/signup", json={
        "username": "other", "password": "long-enough-password"})
    mine = api_client.get("/api/chats").json()
    theirs = other_client.get("/api/chats").json()
    assert [c["title"] for c in mine] == ["mine"]
    assert theirs == []
    # other user cannot read, rename or delete my chat
    assert other_client.get(f"/api/chats/{mine[0]['id']}").status_code == 404
    assert other_client.patch(f"/api/chats/{mine[0]['id']}",
                              json={"title": "hax"}).status_code == 404
    assert other_client.delete(f"/api/chats/{mine[0]['id']}").status_code == 404


def test_builds_facts_scoped_per_user(api_client):
    """Builds and profile facts are invisible to other accounts (§7.4)."""
    api_client.post("/api/auth/signup", json={
        "username": "owner", "password": "long-enough-password"})
    # save a build through the API
    build = {"name": "Secret rocket", "mission": "mun flyby",
             "stages": [{"label": "S1", "parts": [{"name": "testTank"}]}]}
    response = api_client.post("/api/builds", json={"build": build})
    assert response.status_code == 201, response.json()
    api_client.put("/api/profile", json={"game_mode": "career"})

    other = TestClient(api_client.app)
    other.post("/api/auth/signup", json={
        "username": "intruder", "password": "long-enough-password"})
    builds = other.get("/api/builds").json()
    assert builds == []
    assert other.get("/api/builds/1").status_code == 404  # looks missing, not forbidden
    assert other.post("/api/builds/1/outcome", json={
        "status": "retired", "outcome": "hax"}).status_code == 404
    assert "game_mode" not in other.get("/api/profile").json()  # facts are scoped


def test_profile_roundtrip(api_client):
    api_client.post("/api/auth/signup", json={
        "username": "pilot", "password": "long-enough-password"})
    saved = api_client.put("/api/profile", json={
        "game_mode": "science", "unlocked_tech": "basicRocketry,generalRocketry",
        "preferences": "small stages"}).json()
    assert saved["game_mode"] == "science"
    assert saved["unlocked_tech"] == "basicRocketry,generalRocketry"


def test_byok_flow(api_client, monkeypatch):
    """New users must add their own OpenRouter key before chatting (BYOK)."""
    import backend.routers.keys as keys_module

    def fake_key_info(api_key=None):
        assert api_key.startswith("sk-or-v1-")
        return {"usage": 0.5, "limit": None, "is_free_tier": True}

    monkeypatch.setattr(keys_module, "key_info", fake_key_info)

    user = api_client.post("/api/auth/signup", json={
        "username": "byokuser", "password": "long-enough-password"}).json()
    assert user["has_openrouter_key"] is False

    chat = api_client.post("/api/chats", json={}).json()
    stream = api_client.post(f"/api/chats/{chat['id']}/stream",
                             json={"message": "hi"})
    assert stream.status_code == 402  # BYOK enforced before any model call

    # saving an invalid key is rejected (OpenRouter check runs first); a short key
    # never even reaches that check
    def reject(api_key=None):
        raise RuntimeError("bad key")

    monkeypatch.setattr(keys_module, "key_info", reject)
    assert api_client.put("/api/keys/openrouter", json={
        "api_key": "sk-or-v1-bad-but-long-enough-to-pass-validation"}).status_code == 400
    assert api_client.put("/api/keys/openrouter", json={
        "api_key": "sk-or-v1-short"}).status_code == 422

    # saving a valid key stores it encrypted and flips the account flag
    monkeypatch.setattr(keys_module, "key_info", fake_key_info)
    saved = api_client.put("/api/keys/openrouter", json={
        "api_key": "sk-or-v1-abcdef1234567890"}).json()
    assert saved["has_key"] is True and "info" in saved
    assert api_client.get("/api/auth/me").json()["has_openrouter_key"] is True

    status = api_client.get("/api/keys/openrouter").json()
    assert status["has_key"] is True
    assert status["masked"] == "sk-or-v1…7890"  # masked, and never the raw key
    assert "openrouter_key_enc" not in status  # never leak the raw or encrypted key

    assert api_client.delete("/api/keys/openrouter").json() == {"has_key": False}
    assert api_client.get("/api/auth/me").json()["has_openrouter_key"] is False


def test_signup_credits_tier_controls_model_list(api_client, monkeypatch):
    """The sign-up balance choice decides which models the picker may show."""
    import backend.routers.browse as browse

    seen: list[str] = []

    def fake_options(limit=30, api_key=None, mode="free"):
        seen.append(mode)
        return [("Automatic", "auto")]

    monkeypatch.setattr(browse, "model_options", fake_options)

    user = api_client.post("/api/auth/signup", json={
        "username": "freeflyer", "password": "long-enough-password",
        "has_credits": False}).json()
    assert user["has_credits"] is False
    api_client.get("/api/models")
    assert seen[-1] == "free"

    # a credited account only sees the curated cheap list
    other = api_client.post("/api/auth/signup", json={
        "username": "credited", "password": "long-enough-password",
        "has_credits": True}).json()
    assert other["has_credits"] is True
    api_client.get("/api/models")
    assert seen[-1] == "credits"

    # the tier is switchable later from the settings page
    switched = api_client.put("/api/auth/credits", json={"has_credits": False}).json()
    assert switched["has_credits"] is False
    assert api_client.get("/api/auth/me").json()["has_credits"] is False
    api_client.get("/api/models")
    assert seen[-1] == "free"

    # the admin account is credited by definition (it runs on the server key)
    admin = api_client.post("/api/auth/signup", json={
        "username": "adminprobe", "password": "long-enough-password"}).json()
    api_client.app.state.user_db._q("UPDATE users SET is_admin = 1 WHERE id = ?",
                                    (admin["id"],), write=True)
    api_client.get("/api/models")
    assert seen[-1] == "all"  # the admin gets the complete catalogue


def test_spa_is_served_without_the_gradio_demo(tmp_path, monkeypatch):
    """KC_NO_GRADIO=1 must still serve the SPA (production ran with it and 404'd)."""
    from pathlib import Path

    from fastapi.testclient import TestClient

    from backend.api import ROOT

    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        pytest.skip("frontend/dist is not built in this environment")
    monkeypatch.setenv("KC_NO_GRADIO", "1")
    from backend.api import create_api
    from kerbal_copilot.storage.user_db import UserDB

    app = create_api(UserDB(tmp_path / "user.db", remote=False))
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert Path(ROOT / "frontend" / "dist" / "index.html").exists()


def test_signup_login_logout_me_flow(api_client):
    me = "/api/auth/me"
    user = api_client.post("/api/auth/signup", json={
        "username": "testpilot", "email": "pilot@example.com",
        "password": "correct horse battery"}).json()
    assert user["username"] == "testpilot" and user["is_admin"] is False
    assert api_client.get(me).json()["username"] == "testpilot"

    assert api_client.post("/api/auth/logout").json() == {"ok": True}
    assert api_client.get(me).status_code == 401  # cookie is no longer valid

    assert api_client.post("/api/auth/login", json={
        "username": "testpilot", "password": "wrong"}).status_code == 401
    assert api_client.get(me).status_code == 401  # failed login changed nothing

    logged = api_client.post("/api/auth/login", json={
        "username": "testpilot", "password": "correct horse battery"}).json()
    assert logged["id"] == user["id"]
    assert api_client.get(me).json()["username"] == "testpilot"


def test_signup_rejects_duplicates_bad_names_and_weak_passwords(api_client):
    good = {"username": "pilot", "password": "long-enough-password"}
    assert api_client.post("/api/auth/signup", json=good).status_code == 201
    assert api_client.post("/api/auth/signup", json=good).status_code == 409
    assert api_client.post("/api/auth/signup", json={
        "username": "pilot", "password": "x" * 20}).status_code == 409  # same name
    assert api_client.post("/api/auth/signup", json={
        "username": "pilot", "password": "short"}).status_code == 422
    assert api_client.post("/api/auth/signup", json={
        "username": "has space", "password": "x" * 20}).status_code == 422
    assert api_client.post("/api/auth/signup", json={
        "username": "okname", "email": "not-an-email", "password": "x" * 20}
    ).status_code == 422
    # login failures do not reveal whether the account exists
    assert api_client.post("/api/auth/login", json={
        "username": "ghost", "password": "whatever"}).status_code == 401


def test_unknown_session_user_is_logged_out(api_client):
    """A session whose uid no longer exists in users is rejected, not leaked."""
    api_client.post("/api/auth/signup", json={
        "username": "pilot", "password": "long-enough-password"})
    conn = sqlite3.connect(api_client.app.state.user_db.path)
    conn.execute("DELETE FROM users WHERE username = 'pilot'")
    conn.commit()
    conn.close()
    assert api_client.get("/api/auth/me").status_code == 401
