import json
import time

import httpx


RETRY_DELAYS = [0.5, 1.0]
BACKOFF_SLEEP_SLICE = 0.05
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1


def _interruptible_sleep(delay_seconds: float) -> None:
    remaining = delay_seconds
    while remaining > 0:
        sleep_seconds = min(BACKOFF_SLEEP_SLICE, remaining)
        time.sleep(sleep_seconds)
        remaining -= sleep_seconds


def ai_semantic_split(
    text: str,
    max_len: int,
    base_url: str,
    api_key: str,
    model: str,
    timeout: float,
    client: httpx.Client | None = None,
) -> list[str]:
    if not base_url or not api_key or not model:
        return [text]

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
                response = http_client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json=payload,
                )
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
                parts = json.loads(content)
                if not isinstance(parts, list) or not parts:
                    raise ValueError("empty split")
                normalized = [str(x).strip() for x in parts if str(x).strip()]
                if not normalized:
                    raise ValueError("empty split")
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
                print(
                    f"[AI_SPLIT_RETRY] attempt={attempt} reason={type(error).__name__} sentence={text}"
                )
                if attempt < MAX_ATTEMPTS:
                    _interruptible_sleep(RETRY_DELAYS[attempt - 1])
    finally:
        if owns_client:
            http_client.close()

    print(f"[AI_SPLIT_FALLBACK] sentence={text}")
    return [text]
