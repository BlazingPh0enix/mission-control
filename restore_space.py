"""Restore the gradio ZeroGPU Space (its previous working deployment)."""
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
    api = HfApi(token=token)

    print("Recreating the Space (gradio, ZeroGPU) …")
    api.create_repo(REPO, repo_type="space", private=True, space_sdk="gradio",
                    space_hardware="zero-a10g")
    time.sleep(3)
    secrets = {
        "OPENROUTER_API_KEY": env_val("OPENROUTER_API_KEY"),
        "HF_TOKEN": env_val("HF_TOKEN"),
        "HF_DATA_REPO": env_val("HF_DATA_REPO"),
        "APP_USERNAME": env_val("APP_USERNAME"),
        "APP_PASSWORD": env_val("APP_PASSWORD"),
    }
    for name, value in secrets.items():
        if value:
            api.add_space_secret(REPO, name, value)
            print(f"  secret set: {name}")

    # a Space README with the gradio front-matter the old app needs
    readme = """---
title: Kerbal Copilot
emoji: 🚀
colorFrom: indigo
colorTo: gray
sdk: gradio
sdk_version: 6.31.0
python_version: "3.12"
app_file: app.py
pinned: false
short_description: AI rocket-build assistant for modded KSP 1.12
---
"""
    api.upload_file(path_or_fileobj=readme.encode(), path_in_repo="README.md",
                    repo_id=REPO, repo_type="space",
                    commit_message="Space config (gradio SDK)")
    api.upload_folder(
        folder_path=".",
        repo_id=REPO,
        repo_type="space",
        commit_message="Restore legacy gradio app",
        allow_patterns=["app.py", "src/**", "knowledge/**", "requirements.txt",
                        "frontend/dist/**"],
    )
    print("Space restored (legacy gradio app): https://huggingface.co/spaces/" + REPO)


if __name__ == "__main__":
    main()
