from dataclasses import dataclass
import os

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    max_len: int = 80
    timeout: float = 15.0
    base_url: str = ""
    api_key: str = ""
    model: str = ""


def _pick(
    cli: dict, key: str, env_key: str, default: str | int | float
) -> str | int | float:
    value = cli.get(key)
    if value is not None:
        return value
    env_value = os.getenv(env_key)
    if env_value is not None and env_value != "":
        return env_value
    return default


def load_config(cli_args: dict) -> Config:
    load_dotenv()
    return Config(
        max_len=int(_pick(cli_args, "max_len", "CUESUB_MAX_LEN", 80)),
        timeout=float(_pick(cli_args, "timeout", "CUESUB_TIMEOUT", 15.0)),
        base_url=str(_pick(cli_args, "base_url", "CUESUB_BASE_URL", "")),
        api_key=str(_pick(cli_args, "api_key", "CUESUB_API_KEY", "")),
        model=str(_pick(cli_args, "model", "CUESUB_MODEL", "")),
    )
