from importlib import import_module
from pathlib import Path


def test_required_libs_importable() -> None:
    assert import_module("httpx")
    assert import_module("dotenv")
    assert import_module("rapidfuzz")


def test_readme_mentions_correct_command() -> None:
    text = Path("README.md").read_text(encoding="utf-8")
    assert "cuesub correct" in text
    assert "--hotwords" in text
    assert "--gap" in text
