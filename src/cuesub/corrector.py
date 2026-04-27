import json
import time

import httpx

from cuesub.srt_parser import SrtEntry


RETRY_DELAYS = [0.5, 1.0]
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1
BACKOFF_SLEEP_SLICE = 0.05


def parse_hotwords(raw: str) -> list[str]:
    parts = [part.strip() for part in raw.split(",")]
    seen: set[str] = set()
    result: list[str] = []
    for part in parts:
        if not part:
            continue
        if part in seen:
            continue
        seen.add(part)
        result.append(part)
    return result


def group_entries_by_gap(entries: list[SrtEntry], gap: float) -> list[list[SrtEntry]]:
    if not entries:
        return []

    groups: list[list[SrtEntry]] = [[entries[0]]]
    for entry in entries[1:]:
        prev = groups[-1][-1]
        delta = entry.start - prev.end
        if delta > gap:
            groups.append([entry])
        else:
            groups[-1].append(entry)

    return groups


def _interruptible_sleep(delay_seconds: float) -> None:
    remaining = delay_seconds
    while remaining > 0:
        sleep_seconds = min(BACKOFF_SLEEP_SLICE, remaining)
        time.sleep(sleep_seconds)
        remaining -= sleep_seconds


def _validate_items(items: object, expected_len: int) -> dict[int, str]:
    if not isinstance(items, list) or len(items) != expected_len:
        raise ValueError("invalid items length")

    normalized: dict[int, str] = {}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("invalid item")
        idx = int(item["idx_in_group"])
        text = str(item["text"]).strip()
        if not text:
            raise ValueError("empty text")
        if idx < 0 or idx >= expected_len or idx in normalized:
            raise ValueError("invalid idx")
        normalized[idx] = text

    if len(normalized) != expected_len:
        raise ValueError("missing idx")

    return normalized


def _correct_group_once(
    group: list[SrtEntry],
    hotwords: list[str],
    base_url: str,
    api_key: str,
    model: str,
    http_client: httpx.Client,
) -> tuple[bool, list[SrtEntry]]:
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "hotwords": hotwords,
                        "items": [
                            {"idx_in_group": idx, "text": entry.text}
                            for idx, entry in enumerate(group)
                        ],
                        "rules": {
                            "same_length": True,
                            "preserve_order": True,
                            "no_empty": True,
                        },
                    },
                    ensure_ascii=False,
                ),
            }
        ],
    }

    response = http_client.post(
        base_url.rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json=payload,
    )
    response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    data = json.loads(content)
    mapped = _validate_items(data["items"], len(group))

    corrected = [
        SrtEntry(index=entry.index, start=entry.start, end=entry.end, text=mapped[idx])
        for idx, entry in enumerate(group)
    ]
    return True, corrected


def correct_group_with_ai(
    group: list[SrtEntry],
    hotwords: list[str],
    base_url: str,
    api_key: str,
    model: str,
    timeout: float,
    client: httpx.Client | None = None,
) -> list[SrtEntry]:
    if not base_url or not api_key or not model:
        return group

    owns_client = client is None
    http_client = client or httpx.Client(timeout=timeout)
    try:
        try:
            _, corrected = _correct_group_once(
                group=group,
                hotwords=hotwords,
                base_url=base_url,
                api_key=api_key,
                model=model,
                http_client=http_client,
            )
            return corrected
        except KeyboardInterrupt:
            raise
        except Exception:
            return group
    finally:
        if owns_client:
            http_client.close()


def correct_entries(
    entries: list[SrtEntry],
    hotwords: list[str],
    gap: float,
    base_url: str,
    api_key: str,
    model: str,
    timeout: float,
    client: httpx.Client | None = None,
) -> list[SrtEntry]:
    groups = group_entries_by_gap(entries, gap)
    if not groups:
        return []

    if not base_url or not api_key or not model:
        return entries

    owns_client = client is None
    http_client = client or httpx.Client(timeout=timeout)
    try:
        corrected: list[SrtEntry] = []
        for group in groups:
            current = group
            for attempt in range(1, MAX_ATTEMPTS + 1):
                try:
                    _, current = _correct_group_once(
                        group=group,
                        hotwords=hotwords,
                        base_url=base_url,
                        api_key=api_key,
                        model=model,
                        http_client=http_client,
                    )
                    break
                except KeyboardInterrupt:
                    raise
                except Exception:
                    if attempt < MAX_ATTEMPTS:
                        _interruptible_sleep(RETRY_DELAYS[attempt - 1])
            corrected.extend(current)
        return corrected
    finally:
        if owns_client:
            http_client.close()

