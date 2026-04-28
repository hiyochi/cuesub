import httpx
import pytest

from cuesub.ai_splitter import SplitSummary, ai_semantic_split


class DummyResponse:
    def __init__(
        self, payload: dict, should_raise: bool = False, text: str | None = None
    ):
        self._payload = payload
        self._should_raise = should_raise
        self.text = text if text is not None else str(payload)
        self.status_code = 200

    def raise_for_status(self) -> None:
        if self._should_raise:
            raise httpx.HTTPError("status error")

    def json(self) -> dict:
        return self._payload


class DummyClient:
    def __init__(self, responses):
        self.responses = responses
        self.calls = 0

    def post(self, *_args, **_kwargs):
        response = self.responses[self.calls]
        self.calls += 1
        if isinstance(response, Exception):
            raise response
        return response


def test_ai_split_returns_original_when_missing_config() -> None:
    stats = SplitSummary()
    out = ai_semantic_split("hello world", 80, "", "", "", 1.0, stats=stats)
    assert out == ["hello world"]
    assert stats.split_call_total == 0
    assert stats.split_success_total == 0
    assert stats.split_fallback_total == 0
    assert stats.retry_total == 0
    assert stats.fallback_text_total == 0


def test_ai_split_success_with_json_array() -> None:
    client = DummyClient(
        [DummyResponse({"choices": [{"message": {"content": '["第一句", "第二句"]'}}]})]
    )
    stats = SplitSummary()

    out = ai_semantic_split(
        "第一句第二句",
        5,
        "https://api.example",
        "k",
        "m",
        1.0,
        client=client,
        stats=stats,
    )

    assert out == ["第一句", "第二句"]
    assert client.calls == 1
    assert stats.split_call_total == 1
    assert stats.split_success_total == 1
    assert stats.split_fallback_total == 0
    assert stats.retry_total == 0
    assert stats.fallback_text_total == 0


def test_ai_split_retries_then_fallback(capsys, monkeypatch) -> None:
    client = DummyClient(
        [httpx.HTTPError("a"), httpx.HTTPError("b"), httpx.HTTPError("c")]
    )
    sleep_calls: list[float] = []
    stats = SplitSummary()

    def fake_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    monkeypatch.setattr("cuesub.ai_splitter.time.sleep", fake_sleep)

    out = ai_semantic_split(
        "句子",
        5,
        "https://api.example",
        "k",
        "m",
        1.0,
        client=client,
        verbose=True,
        stats=stats,
    )

    captured = capsys.readouterr()
    assert out == ["句子"]
    assert len(sleep_calls) == 60
    assert max(sleep_calls) <= 0.05
    assert sum(sleep_calls) == pytest.approx(3.0)
    assert "[AI_SPLIT_RETRY] attempt=1" in captured.err
    assert "[AI_SPLIT_RETRY] attempt=2" in captured.err
    assert "[AI_SPLIT_RETRY] attempt=3" in captured.err
    assert "[AI_SPLIT_FALLBACK] text_len=" in captured.err
    assert "sentence=" not in captured.err
    assert stats.split_call_total == 1
    assert stats.split_success_total == 0
    assert stats.split_fallback_total == 1
    assert stats.retry_total == 2
    assert stats.fallback_text_total == 1


def test_ai_split_uses_short_step_backoff(monkeypatch) -> None:
    client = DummyClient(
        [httpx.HTTPError("a"), httpx.HTTPError("b"), httpx.HTTPError("c")]
    )
    sleep_calls: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    monkeypatch.setattr("cuesub.ai_splitter.time.sleep", fake_sleep)

    out = ai_semantic_split(
        "句子", 5, "https://api.example", "k", "m", 1.0, client=client
    )

    assert out == ["句子"]
    assert len(sleep_calls) > 2
    assert all(seconds <= 0.05 for seconds in sleep_calls)
    assert sum(sleep_calls) == pytest.approx(3.0)


def test_ai_split_interrupts_during_backoff(monkeypatch) -> None:
    client = DummyClient([httpx.HTTPError("a")])

    def raise_interrupt(_seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("cuesub.ai_splitter.time.sleep", raise_interrupt)

    with pytest.raises(KeyboardInterrupt):
        ai_semantic_split(
            "句子", 5, "https://api.example", "k", "m", 1.0, client=client
        )

    assert client.calls == 1


def test_ai_split_retries_when_model_returns_only_blank_parts() -> None:
    client = DummyClient(
        [
            DummyResponse({"choices": [{"message": {"content": '["", "   "]'}}]}),
            DummyResponse({"choices": [{"message": {"content": '["", "   "]'}}]}),
            DummyResponse({"choices": [{"message": {"content": '["", "   "]'}}]}),
        ]
    )

    out = ai_semantic_split(
        "句子", 5, "https://api.example", "k", "m", 1.0, client=client
    )
    assert out == ["句子"]
    assert client.calls == 3


def test_ai_split_verbose_logs_redacted_and_truncated(capsys) -> None:
    long_body = "z" * 300
    client = DummyClient(
        [
            DummyResponse(
                {"choices": [{"message": {"content": '["ok"]'}}]},
                text=long_body,
            )
        ]
    )

    out = ai_semantic_split(
        "句子",
        5,
        "https://api.example",
        "secret-key",
        "m",
        1.0,
        client=client,
        verbose=True,
    )

    logs = capsys.readouterr().err
    assert out == ["ok"]
    assert "[AI_SPLIT_REQUEST]" in logs
    assert "[AI_SPLIT_RESPONSE]" in logs
    assert "status=200" in logs
    assert "elapsed_ms=" in logs
    assert "Bearer ***" in logs
    assert "secret-key" not in logs
    assert "text_len=" in logs
    assert "response_len=" in logs


def test_ai_split_no_verbose_has_no_diagnostic_logs(capsys) -> None:
    client = DummyClient(
        [DummyResponse({"choices": [{"message": {"content": '["a"]'}}]})]
    )

    out = ai_semantic_split(
        "句子",
        5,
        "https://api.example",
        "k",
        "m",
        1.0,
        client=client,
        verbose=False,
    )

    logs = capsys.readouterr().err
    assert out == ["a"]
    assert "AI_SPLIT" not in logs


def test_ai_split_verbose_request_does_not_leak_text_content(capsys) -> None:
    client = DummyClient(
        [DummyResponse({"choices": [{"message": {"content": '["ok"]'}}]})]
    )

    ai_semantic_split(
        "敏感内容",
        5,
        "https://api.example",
        "k",
        "m",
        1.0,
        client=client,
        verbose=True,
    )

    logs = capsys.readouterr().err
    assert "敏感内容" not in logs
    assert "Text:" not in logs
    assert "text_len=" in logs
