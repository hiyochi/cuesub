import json
import sys
import time
from dataclasses import dataclass

import httpx

from cuesub.srt_parser import SrtEntry


RETRY_DELAYS = [1.0, 2.0]
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1
BACKOFF_SLEEP_SLICE = 0.05
RESPONSE_PREVIEW_LIMIT = 200


@dataclass(frozen=True)
class CorrectionSummary:
    group_total: int
    group_success: int
    group_fallback: int
    retry_total: int
    fallback_entry_total: int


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
    timeout: float,
    verbose: bool,
) -> tuple[bool, list[SrtEntry]]:
    payload_data = {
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
    }
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": json.dumps(payload_data, ensure_ascii=False),
            }
        ],
    }

    url = base_url.rstrip("/") + "/chat/completions"
    auth_header = f"Bearer {api_key}"
    _vlog(
        verbose,
        (
            f"[CORRECT_REQUEST] url={url} timeout={timeout} "
            f"authorization={_redact_authorization(auth_header)} model={model} "
            f"group_size={len(group)} hotwords_count={len(hotwords)} "
            f"text_total_len={sum(len(entry.text) for entry in group)}"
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
        f"[CORRECT_RESPONSE] status={response.status_code} elapsed_ms={elapsed_ms} response_len={len(response.text)}",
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
    verbose: bool = False,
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
                timeout=timeout,
                verbose=verbose,
            )
            return corrected
        except KeyboardInterrupt:
            raise
        except (
            httpx.HTTPError,
            json.JSONDecodeError,
            KeyError,
            IndexError,
            TypeError,
            ValueError,
        ):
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
    verbose: bool = False,
) -> tuple[list[SrtEntry], CorrectionSummary]:
    groups = group_entries_by_gap(entries, gap)
    if not groups:
        return (
            [],
            CorrectionSummary(
                group_total=0,
                group_success=0,
                group_fallback=0,
                retry_total=0,
                fallback_entry_total=0,
            ),
        )

    if not base_url or not api_key or not model:
        return (
            entries,
            CorrectionSummary(
                group_total=len(groups),
                group_success=0,
                group_fallback=len(groups),
                retry_total=0,
                fallback_entry_total=len(entries),
            ),
        )

    owns_client = client is None
    http_client = client or httpx.Client(timeout=timeout)
    try:
        corrected: list[SrtEntry] = []
        group_success = 0
        group_fallback = 0
        retry_total = 0
        fallback_entry_total = 0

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
                        timeout=timeout,
                        verbose=verbose,
                    )
                    group_success += 1
                    break
                except (
                    httpx.HTTPError,
                    RuntimeError,
                    json.JSONDecodeError,
                    KeyError,
                    IndexError,
                    TypeError,
                    ValueError,
                ) as error:
                    _vlog(
                        verbose,
                        f"[CORRECT_RETRY] attempt={attempt} reason={type(error).__name__}",
                    )
                    if attempt < MAX_ATTEMPTS:
                        retry_total += 1
                        _interruptible_sleep(RETRY_DELAYS[attempt - 1])
            if current is group:
                _vlog(verbose, "[CORRECT_FALLBACK] group_fallback=true")
                group_fallback += 1
                fallback_entry_total += len(group)
            corrected.extend(current)

        return (
            corrected,
            CorrectionSummary(
                group_total=len(groups),
                group_success=group_success,
                group_fallback=group_fallback,
                retry_total=retry_total,
                fallback_entry_total=fallback_entry_total,
            ),
        )
    finally:
        if owns_client:
            http_client.close()

