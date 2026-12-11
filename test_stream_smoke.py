"""Smoke-test the streaming endpoint directly (no browser)."""
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, "src")

from backend.api import create_api  # noqa: E402

# use the real database so the admin account exists
from kerbal_copilot.config import settings  # noqa: E402

app = create_api()
client = TestClient(app)
r = client.post("/api/auth/login", json={
    "username": settings.app_username, "password": settings.app_password})
print("login:", r.status_code)
chat = client.post("/api/chats", json={}).json()
print("chat:", chat["id"])

turns = 0
with client.stream("POST", f"/api/chats/{chat['id']}/stream",
                   json={"message": "Reply with exactly: OK"}) as response:
    print("stream status:", response.status_code)
    for line in response.iter_lines():
        line = line.decode() if isinstance(line, bytes) else line
        if line.startswith("event:") or line.startswith("data:"):
            print(line[:120])
        if '"OK"' in line or "OK" in line and "data:" in line:
            turns += 1
        if line.strip() == "" and turns:
            break
print("done")
