import json
import time

import httpx


def ai_semantic_split(
    text: str,
    max_len: int,
    base_url: str,
    api_key: str,
    model: str,
    timeout: float,
    client: object | None = None,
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

    http_client = client or httpx.Client(timeout=timeout)
    url = base_url.rstrip("/") + "/chat/completions"

    delays = [0.5, 1.0, 2.0]
    for idx, delay in enumerate(delays, start=1):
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
            return [str(x).strip() for x in parts if str(x).strip()]
        except Exception as error:
            print(
                f"[AI_SPLIT_RETRY] attempt={idx} reason={type(error).__name__} sentence={text}"
            )
            if idx < 3:
                time.sleep(delay)
    print(f"[AI_SPLIT_FALLBACK] sentence={text}")
    return [text]
