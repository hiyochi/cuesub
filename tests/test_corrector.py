import json

import httpx
import pytest

from cuesub.corrector import (
    CorrectionSummary,
    correct_entries,
    correct_group_with_ai,
    group_entries_by_gap,
    parse_hotwords,
)
from cuesub.srt_parser import SrtEntry


class FakeResponse:
    def __init__(self, payload: dict, text: str | None = None) -> None:
        self._payload = payload
        self.text = text if text is not None else str(payload)
        self.status_code = 200

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class StaticClient:
    def __init__(self, payload: dict, text: str | None = None) -> None:
        self.payload = payload
        self.text = text

    def post(self, *_args, **_kwargs) -> FakeResponse:
        return FakeResponse(self.payload, text=self.text)


class FlakyClient:
    def __init__(self) -> None:
        self.calls = 0

    def post(self, *_args, **_kwargs):
        self.calls += 1
        if self.calls in (1, 2, 3):
            raise httpx.HTTPError("group1 failed")
        if self.calls == 4:
            raise httpx.HTTPError("group2 first failed")

        payload = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"items": [{"idx_in_group": 0, "text": "fixed"}]},
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        return FakeResponse(payload)


def test_parse_hotwords_trim_and_dedupe() -> None:
    value = "  foo,bar , foo ,, baz  "
    assert parse_hotwords(value) == ["foo", "bar", "baz"]


def test_group_entries_by_gap_uses_strict_greater_than() -> None:
    entries = [
        SrtEntry(index=1, start=0.0, end=1.0, text="a"),
        SrtEntry(index=2, start=2.5, end=3.0, text="b"),
        SrtEntry(index=3, start=4.6, end=5.0, text="c"),
    ]

    groups = group_entries_by_gap(entries, gap=1.5)
    assert [[e.index for e in group] for group in groups] == [[1, 2], [3]]


def test_correct_group_with_ai_updates_text_only() -> None:
    group = [
        SrtEntry(index=1, start=0.0, end=1.0, text="helo"),
        SrtEntry(index=2, start=1.0, end=2.0, text="wrld"),
    ]
    payload = {
        "choices": [
            {
                "message": {
                    "content": '{"items":[{"idx_in_group":0,"text":"hello"},{"idx_in_group":1,"text":"world"}]}'
                }
            }
        ]
    }

    out = correct_group_with_ai(
        group=group,
        hotwords=["world"],
        base_url="https://x",
        api_key="k",
        model="m",
        timeout=3.0,
        client=StaticClient(payload),
    )

    assert [x.text for x in out] == ["hello", "world"]
    assert [x.start for x in out] == [0.0, 1.0]
    assert [x.end for x in out] == [1.0, 2.0]


def test_correct_group_with_ai_fallback_on_invalid_length() -> None:
    group = [SrtEntry(index=1, start=0.0, end=1.0, text="helo")]
    payload = {
        "choices": [
            {
                "message": {
                    "content": '{"items":[{"idx_in_group":0,"text":"hello"},{"idx_in_group":1,"text":"oops"}]}'
                }
            }
        ]
    }

    out = correct_group_with_ai(
        group=group,
        hotwords=["hello"],
        base_url="https://x",
        api_key="k",
        model="m",
        timeout=3.0,
        client=StaticClient(payload),
    )

    assert out == group


def test_correct_entries_continue_after_group_failure() -> None:
    entries = [
        SrtEntry(index=1, start=0.0, end=1.0, text="bad1"),
        SrtEntry(index=2, start=4.0, end=5.0, text="bad2"),
    ]

    out, summary = correct_entries(
        entries=entries,
        hotwords=["fixed"],
        gap=1.5,
        base_url="https://x",
        api_key="k",
        model="m",
        timeout=2.0,
        client=FlakyClient(),
    )

    assert out[0].text == "bad1"
    assert out[1].text == "fixed"
    assert summary == CorrectionSummary(
        group_total=2,
        group_success=1,
        group_fallback=1,
        retry_total=3,
        fallback_entry_total=1,
    )


def test_correct_entries_returns_original_when_ai_not_configured() -> None:
    entries = [
        SrtEntry(index=1, start=0.0, end=1.0, text="bad1"),
    ]

    out, summary = correct_entries(
        entries=entries,
        hotwords=["fixed"],
        gap=1.5,
        base_url="",
        api_key="",
        model="",
        timeout=2.0,
        client=None,
    )

    assert out == entries
    assert summary == CorrectionSummary(
        group_total=1,
        group_success=0,
        group_fallback=1,
        retry_total=0,
        fallback_entry_total=1,
    )


def test_correct_group_with_ai_propagates_keyboard_interrupt() -> None:
    class InterruptClient:
        def post(self, *_args, **_kwargs):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        correct_group_with_ai(
            group=[SrtEntry(index=1, start=0.0, end=1.0, text="x")],
            hotwords=["x"],
            base_url="https://x",
            api_key="k",
            model="m",
            timeout=1.0,
            client=InterruptClient(),
        )


def test_correct_entries_verbose_logs_redacted_and_truncated(capsys) -> None:
    payload = {
        "choices": [
            {
                "message": {
                    "content": '{"items":[{"idx_in_group":0,"text":"ok"}]}'
                }
            }
        ]
    }
    entries = [SrtEntry(index=1, start=0.0, end=1.0, text="bad")]

    out, summary = correct_entries(
        entries=entries,
        hotwords=["ok"],
        gap=1.5,
        base_url="https://x",
        api_key="secret-key",
        model="m",
        timeout=1.0,
        client=StaticClient(payload, text="q" * 260),
        verbose=True,
    )

    logs = capsys.readouterr().err
    assert out[0].text == "ok"
    assert summary == CorrectionSummary(
        group_total=1,
        group_success=1,
        group_fallback=0,
        retry_total=0,
        fallback_entry_total=0,
    )
    assert "[CORRECT_REQUEST]" in logs
    assert "[CORRECT_RESPONSE]" in logs
    assert "status=200" in logs
    assert "elapsed_ms=" in logs
    assert "Bearer ***" in logs
    assert "secret-key" not in logs
    assert "group_size=1" in logs
    assert "hotwords_count=1" in logs
    assert "text_total_len=3" in logs
    assert "payload_preview=" not in logs
    assert "response_len=" in logs


def test_correct_entries_no_verbose_has_no_diagnostic_logs(capsys) -> None:
    payload = {
        "choices": [
            {
                "message": {
                    "content": '{"items":[{"idx_in_group":0,"text":"ok"}]}'
                }
            }
        ]
    }

    out, summary = correct_entries(
        entries=[SrtEntry(index=1, start=0.0, end=1.0, text="bad")],
        hotwords=["ok"],
        gap=1.5,
        base_url="https://x",
        api_key="k",
        model="m",
        timeout=1.0,
        client=StaticClient(payload),
        verbose=False,
    )

    logs = capsys.readouterr().err
    assert out[0].text == "ok"
    assert summary == CorrectionSummary(
        group_total=1,
        group_success=1,
        group_fallback=0,
        retry_total=0,
        fallback_entry_total=0,
    )
    assert "CORRECT_" not in logs


def test_correct_entries_verbose_logs_do_not_leak_text_content(capsys) -> None:
    payload = {
        "choices": [
            {
                "message": {
                    "content": '{"items":[{"idx_in_group":0,"text":"ok"}]}'
                }
            }
        ]
    }

    out, summary = correct_entries(
        entries=[SrtEntry(index=1, start=0.0, end=1.0, text="敏感内容")],
        hotwords=["ok"],
        gap=1.5,
        base_url="https://x",
        api_key="k",
        model="m",
        timeout=1.0,
        client=StaticClient(payload),
        verbose=True,
    )

    logs = capsys.readouterr().err
    assert out[0].text == "ok"
    assert summary == CorrectionSummary(
        group_total=1,
        group_success=1,
        group_fallback=0,
        retry_total=0,
        fallback_entry_total=0,
    )
    assert "敏感内容" not in logs
    assert "payload_preview=" not in logs
    assert "text_total_len=" in logs


def test_correct_entries_returns_empty_and_zero_summary_when_groups_empty() -> None:
    out, summary = correct_entries(
        entries=[],
        hotwords=["ok"],
        gap=1.5,
        base_url="https://x",
        api_key="k",
        model="m",
        timeout=1.0,
    )

    assert out == []
    assert summary == CorrectionSummary(
        group_total=0,
        group_success=0,
        group_fallback=0,
        retry_total=0,
        fallback_entry_total=0,
    )
