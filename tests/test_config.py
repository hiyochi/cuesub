import os

from cuesub.config import load_config


def test_load_config_cli_overrides_env(monkeypatch) -> None:
    monkeypatch.setenv("CUESUB_MAX_LEN", "40")
    monkeypatch.setenv("CUESUB_BASE_URL", "https://env.example")

    cfg = load_config({"max_len": 120, "base_url": "https://cli.example"})

    assert cfg.max_len == 120
    assert cfg.base_url == "https://cli.example"


def test_load_config_reads_env_when_cli_missing(monkeypatch) -> None:
    monkeypatch.setenv("CUESUB_MAX_LEN", "90")
    monkeypatch.setenv("CUESUB_TIMEOUT", "22.5")
    monkeypatch.setenv("CUESUB_BASE_URL", "https://api.example")
    monkeypatch.setenv("CUESUB_API_KEY", "k")
    monkeypatch.setenv("CUESUB_MODEL", "m")

    cfg = load_config(
        {
            "max_len": None,
            "timeout": None,
            "base_url": None,
            "api_key": None,
            "model": None,
        }
    )

    assert cfg.max_len == 90
    assert cfg.timeout == 22.5
    assert cfg.base_url == "https://api.example"
    assert cfg.api_key == "k"
    assert cfg.model == "m"


def test_load_config_falls_back_to_defaults(monkeypatch, tmp_path) -> None:
    keys = [
        "CUESUB_MAX_LEN",
        "CUESUB_TIMEOUT",
        "CUESUB_BASE_URL",
        "CUESUB_API_KEY",
        "CUESUB_MODEL",
    ]
    for key in keys:
        monkeypatch.setenv(key, "")

    monkeypatch.chdir(tmp_path)

    cfg = load_config(
        {
            "max_len": None,
            "timeout": None,
            "base_url": None,
            "api_key": None,
            "model": None,
        }
    )

    assert cfg.max_len == 80
    assert cfg.timeout == 15.0
    assert cfg.base_url == ""
    assert cfg.api_key == ""
    assert cfg.model == ""
