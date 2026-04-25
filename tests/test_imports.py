from importlib import import_module


def test_required_libs_importable() -> None:
    assert import_module("httpx")
    assert import_module("dotenv")
    assert import_module("rapidfuzz")
