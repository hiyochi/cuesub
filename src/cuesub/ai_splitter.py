import json
import sys
import time
from dataclasses import dataclass, field
from threading import Lock

import httpx

RETRY_DELAYS = [1.0, 2.0]
BACKOFF_SLEEP_SLICE = 0.05
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1
RESPONSE_PREVIEW_LIMIT = 200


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


def _truncate_text(value: str, limit: int = RESPONSE_PREVIEW_LIMIT) -> str:
    if len(value) <= limit:
        return value
    return f"{value[:limit]}..."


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
    client: httpx.Client | None = None,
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

    owns_client = client is None
    http_client = client or httpx.Client(timeout=timeout)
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
                        f"max_len={max_len} text_len={len(text)}"
                    ),
                )
                start = time.perf_counter()
                response = http_client.post(
                    url,
                    headers={"Authorization": auth_header},
                    json=payload,
                )
                elapsed_ms = int((time.perf_counter() - start) * 1000)
                _vlog(
                    verbose,
                    (
                        f"[AI_SPLIT_RESPONSE] status={response.status_code} "
                        f"elapsed_ms={elapsed_ms} response_len={len(response.text)}"
                    ),
                )
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
                parts = json.loads(content)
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
        if owns_client:
            http_client.close()

    if stats is not None:
        stats.add_split_fallback()
    _vlog(verbose, f"[AI_SPLIT_FALLBACK] text_len={len(text)}")
    return [text]
