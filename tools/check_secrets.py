#!/usr/bin/env python3
"""Fail if the tree contains a token, a real config.txt, or a live upload path."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "demo", "out"}
TOKEN = re.compile(r"hf_[A-Za-z0-9]{8,}")
PRIVATE_KEY = re.compile(r"BEGIN (OPENSSH|RSA|EC) PRIVATE KEY")
BANNED_SNIPPETS = (
    "huggingface.co",
    "api-inference.huggingface",
    "Authorization: Bearer",
    "HF_TOKEN",
    "hf_token",
)


def main() -> int:
    problems: list[str] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name == "config.txt":
            problems.append(f"real config.txt must not be committed: {path}")
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".uf2", ".elf"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if TOKEN.search(text):
            problems.append(f"token-like string in {path}")
        if PRIVATE_KEY.search(text):
            problems.append(f"private key in {path}")
        if path.name == "check_secrets.py":
            continue
        for snippet in BANNED_SNIPPETS:
            if snippet in text:
                problems.append(f"{snippet!r} in {path}")
    stub = (ROOT / "firmware/bird_weather_recorder/upload_stub.cpp").read_text(encoding="utf-8")
    if "return false" not in stub:
        problems.append("upload_stub.cpp must keep upload_enabled() returning false")
    example = (ROOT / "firmware/config.example.txt").read_text(encoding="utf-8")
    for line in example.splitlines():
        if line.startswith("password=") and line.strip() != "password=":
            problems.append("config.example.txt must keep password empty")
    if problems:
        print("\n".join(problems))
        return 1
    print("no secrets, upload stays off")
    return 0


if __name__ == "__main__":
    sys.exit(main())
