"""One-shot: recreate the Space as docker/cpu-basic (ZeroGPU is gradio-only),
re-set secrets from .env, and push the app."""
import sys
import time

from huggingface_hub import HfApi
from pathlib import Path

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
        sys.exit("HF_WRITE_TOKEN required")
    api = HfApi(token=token)

    print("Deleting the old Space …")
    api.delete_repo(REPO, repo_type="space")
    time.sleep(3)

    print("Creating the Space (docker, cpu-basic) …")
    api.create_repo(REPO, repo_type="space", private=True, space_sdk="docker",
                    space_hardware="cpu-basic")
    time.sleep(3)

    secrets = {
        "OPENROUTER_API_KEY": env_val("OPENROUTER_API_KEY"),
        "SECRET_KEY": env_val("SECRET_KEY"),
        "COOKIE_SECURE": "1",
        "TURSO_DATABASE_URL": env_val("TURSO_DATABASE_URL"),
        "TURSO_AUTH_TOKEN": env_val("TURSO_AUTH_TOKEN"),
        "HF_TOKEN": env_val("HF_TOKEN"),
        "HF_DATA_REPO": env_val("HF_DATA_REPO"),
    }
    for name, value in secrets.items():
        if value:
            api.add_space_secret(REPO, name, value)
            print(f"  secret set: {name}")

    print("Uploading app …")
    api.upload_folder(
        folder_path=".",
        repo_id=REPO,
        repo_type="space",
        commit_message="Deploy: React SPA + FastAPI backend (BYOK, streaming, 3D)",
        allow_patterns=[".dockerignore", "Dockerfile", "README.md", "pyproject.toml",
                        "uv.lock", "backend/**", "src/**", "knowledge/**",
                        "frontend/dist/**"],
    )
    print("Deployed — the Space is building: https://huggingface.co/spaces/" + REPO)


if __name__ == "__main__":
    main()
