"""Push the full app (FastAPI + SPA + mounted gradio) to the HF Space.

The Space runs the free gradio SDK on ZeroGPU hardware (Docker needs PRO);
app.py serves uvicorn on port 7860 with the whole stack. Requires
HF_WRITE_TOKEN in .env. Also sets the secrets the app needs (Turso, session
signing) — the ones from the legacy deployment are already configured.
"""
import sys
from pathlib import Path

from huggingface_hub import HfApi

REPO = "TheMaskedOne/kerbal-copilot"

env_lines = Path(".env").read_text(encoding="utf-8").splitlines()


def env_val(key: str) -> str | None:
    for line in env_lines:
        if line.startswith(f"{key}="):
            value = line.split("=", 1)[1].strip()
            return value or None
    return None


def main() -> None:
    token = env_val("HF_WRITE_TOKEN")
    if not token:
        sys.exit("HF_WRITE_TOKEN required in .env")
    api = HfApi(token=token)

    secrets = {
        "SECRET_KEY": env_val("SECRET_KEY"),
        "TURSO_DATABASE_URL": env_val("TURSO_DATABASE_URL"),
        "TURSO_AUTH_TOKEN": env_val("TURSO_AUTH_TOKEN"),
    }
    for name, value in secrets.items():
        if value:
            api.add_space_secret(REPO, name, value)
            print(f"  secret set: {name}")
    # PUBLIC_ORIGIN must stay in sync with the Netlify site (frontend/public/../netlify.toml)
    api.add_space_variable(REPO, "COOKIE_SECURE", "1")
    api.add_space_variable(REPO, "PUBLIC_ORIGIN", "https://kerbal-copilot.netlify.app")
    print("  variables set: COOKIE_SECURE=1, PUBLIC_ORIGIN")

    if api.space_info(REPO).private:
        api.update_repo_settings(REPO, private=False, repo_type="space")
        print("  Space made public (its parts.db source dataset stays private)")

    print("Uploading app to the Space …")
    api.upload_folder(
        folder_path=".",
        repo_id=REPO,
        repo_type="space",
        commit_message="Serve the full app: FastAPI + SPA + mounted gradio on uvicorn",
        allow_patterns=["app.py", "README.md", "requirements.txt", "pyproject.toml",
                        "uv.lock", "backend/**", "src/**", "knowledge/**",
                        "frontend/dist/**"],
        delete_patterns=["backend/**", "src/**", "knowledge/**", "frontend/dist/**",
                         "Dockerfile", ".deploy-marker", "**/__pycache__/**"],
    )
    print(f"Done — the Space is rebuilding: https://huggingface.co/spaces/{REPO}")


if __name__ == "__main__":
    main()
