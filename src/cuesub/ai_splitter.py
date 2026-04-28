import json
import sys
import time
from dataclasses import dataclass, field
from threading import Lock
from typing import Protocol, cast

import httpx

RETRY_DELAYS = [1.0, 2.0]
BACKOFF_SLEEP_SLICE = 0.05
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1


class ResponseLike(Protocol):
    status_code: int
    text: str

    def raise_for_status(self) -> None: ...

    def json(self) -> dict[str, object]: ...


class HttpClientLike(Protocol):
    def post(self, *_args: object, **_kwargs: object) -> ResponseLike: ...


@dataclass
class SplitSummary:
    split_call_total: int = 0
    split_success_total: int = 0
    split_fallback_total: int = 0
    retry_total: int = 0
    fallback_text_total: int = 0
    _lock: Lock = field(default_factory=Lock, repr=False)

    def add_split_call(self) -> None:
        with self._lock:
            self.split_call_total += 1

    def add_split_success(self) -> None:
        with self._lock:
            self.split_success_total += 1

    def add_retry(self) -> None:
        with self._lock:
            self.retry_total += 1

    def add_split_fallback(self) -> None:
        with self._lock:
            self.split_fallback_total += 1
            self.fallback_text_total += 1


def _interruptible_sleep(delay_seconds: float) -> None:
    remaining = delay_seconds
    while remaining > 0:
        sleep_seconds = min(BACKOFF_SLEEP_SLICE, remaining)
        time.sleep(sleep_seconds)
        remaining -= sleep_seconds


def _try_get_content(response: ResponseLike) -> str | None:
    try:
        obj = response.json()
        if not isinstance(obj, dict):
            return None
        choices = obj.get("choices")
        if not isinstance(choices, list) or not choices:
            return None
        first = cast(dict[str, object], choices[0]) if isinstance(choices[0], dict) else None
        if first is None:
            return None
        msg = cast(dict[str, object], first.get("message")) if isinstance(first.get("message"), dict) else None
        if msg is None:
            return None
        content = msg.get("content")
        return str(content) if isinstance(content, str) else None
    except Exception:
        return None


def _redact_authorization(value: str) -> str:
    if not value:
        return value
    parts = value.split(" ", 1)
    if len(parts) == 2:
        return f"{parts[0]} ***"
    return "***"


def _vlog(verbose: bool, message: str) -> None:
    if verbose:
        print(message, file=sys.stderr)


def ai_semantic_split(
    text: str,
    max_len: int,
    base_url: str,
    api_key: str,
    model: str,
    timeout: float,
    client: HttpClientLike | None = None,
    verbose: bool = False,
    stats: SplitSummary | None = None,
) -> list[str]:
    if not base_url or not api_key or not model:
        return [text]

    if stats is not None:
        stats.add_split_call()

    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": (
                    "Split this subtitle sentence into semantic chunks. "
                    f"Each chunk <= {max_len} chars when possible. "
                    "Keep original language and punctuation. "
                    "Return JSON array only.\n"
                    f"Text: {text}"
                ),
            }
        ],
    }

    created_client: httpx.Client | None = None
    if client is None:
        created_client = httpx.Client(timeout=timeout)
        http_client: HttpClientLike = cast(HttpClientLike, created_client)
    else:
        http_client = client
    url = base_url.rstrip("/") + "/chat/completions"

    try:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                auth_header = f"Bearer {api_key}"
                redacted_auth = _redact_authorization(auth_header)
                _vlog(
                    verbose,
                    (
                        f"[AI_SPLIT_REQUEST] url={url} timeout={timeout} "
                        f"authorization={redacted_auth} model={model} "
                        f"max_len={max_len} text={text}"
                    ),
                )
                start = time.perf_counter()
                response = http_client.post(
                    url,
                    headers={"Authorization": auth_header},
                    json=payload,
                )
                elapsed_ms = int((time.perf_counter() - start) * 1000)
                log_body = _try_get_content(response) or response.text
                _vlog(
                    verbose,
                    (
                        f"[AI_SPLIT_RESPONSE] status={response.status_code} "
                        f"elapsed_ms={elapsed_ms} "
                        f"body={log_body}"
                    ),
                )
                response.raise_for_status()
                content_obj = response.json()
                choices = content_obj.get("choices") if isinstance(content_obj, dict) else None
                if not isinstance(choices, list) or not choices:
                    raise ValueError("invalid response")
                first_choice_obj = choices[0]
                if not isinstance(first_choice_obj, dict):
                    raise ValueError("invalid response")
                first_choice = cast(dict[str, object], first_choice_obj)
                message_obj = first_choice.get("message")
                if not isinstance(message_obj, dict):
                    raise ValueError("invalid response")
                message = cast(dict[str, object], message_obj)
                content = message.get("content")
                if not isinstance(content, str):
                    raise ValueError("invalid response")
                stripped = content.strip()
                if stripped.startswith("```"):
                    stripped = stripped.split("\n", 1)[-1]
                    stripped = stripped.rsplit("```", 1)[0].strip()
                parts = json.loads(stripped)
                if not isinstance(parts, list) or not parts:
                    raise ValueError("empty split")
                normalized = [str(x).strip() for x in parts if str(x).strip()]
                if not normalized:
                    raise ValueError("empty split")
                if stats is not None:
                    stats.add_split_success()
                return normalized
            except KeyboardInterrupt:
                raise
            except (
                httpx.HTTPError,
                json.JSONDecodeError,
                KeyError,
                IndexError,
                TypeError,
                ValueError,
            ) as error:
                _vlog(
                    verbose,
                    f"[AI_SPLIT_RETRY] attempt={attempt} reason={type(error).__name__} text_len={len(text)}",
                )
                if attempt < MAX_ATTEMPTS:
                    if stats is not None:
                        stats.add_retry()
                    _interruptible_sleep(RETRY_DELAYS[attempt - 1])
    finally:
        if created_client is not None:
            created_client.close()

    if stats is not None:
        stats.add_split_fallback()
    _vlog(verbose, f"[AI_SPLIT_FALLBACK] text_len={len(text)}")
    return [text]
