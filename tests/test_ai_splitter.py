import httpx
import pytest

from cuesub.ai_splitter import ai_semantic_split


class DummyResponse:
    def __init__(self, payload: dict, should_raise: bool = False):
        self._payload = payload
        self._should_raise = should_raise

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
    out = ai_semantic_split("hello world", 80, "", "", "", 1.0)
    assert out == ["hello world"]


def test_ai_split_success_with_json_array() -> None:
    client = DummyClient(
        [
            DummyResponse(
                {
                    "choices": [
                        {"message": {"content": '["第一句", "第二句"]'}}
                    ]
                }
            )
        ]
    )

    out = ai_semantic_split(
        "第一句第二句", 5, "https://api.example", "k", "m", 1.0, client=client
    )

    assert out == ["第一句", "第二句"]
    assert client.calls == 1


def test_ai_split_retries_then_fallback(capsys, monkeypatch) -> None:
    client = DummyClient([httpx.HTTPError("a"), httpx.HTTPError("b"), httpx.HTTPError("c")])
    sleep_calls: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    monkeypatch.setattr("cuesub.ai_splitter.time.sleep", fake_sleep)

    out = ai_semantic_split(
        "句子", 5, "https://api.example", "k", "m", 1.0, client=client
    )

    captured = capsys.readouterr()
    assert out == ["句子"]
    assert len(sleep_calls) == 31
    assert max(sleep_calls) <= 0.05
    assert sum(sleep_calls) == pytest.approx(1.5)
    assert "[AI_SPLIT_RETRY] attempt=1" in captured.out
    assert "[AI_SPLIT_RETRY] attempt=2" in captured.out
    assert "[AI_SPLIT_RETRY] attempt=3" in captured.out
    assert "[AI_SPLIT_FALLBACK] sentence=句子" in captured.out


def test_ai_split_uses_short_step_backoff(monkeypatch) -> None:
    client = DummyClient([httpx.HTTPError("a"), httpx.HTTPError("b"), httpx.HTTPError("c")])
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
    assert sum(sleep_calls) == pytest.approx(1.5)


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


def test_ai_split_closes_owned_client(monkeypatch) -> None:
    closed = {"value": False}

    class OwnedClient:
        def __init__(self, timeout: float):
            self.timeout = timeout

        def post(self, *_args, **_kwargs):
            raise httpx.HTTPError("network")

        def close(self) -> None:
            closed["value"] = True

    monkeypatch.setattr("cuesub.ai_splitter.httpx.Client", OwnedClient)
    monkeypatch.setattr("cuesub.ai_splitter.time.sleep", lambda _seconds: None)

    out = ai_semantic_split("句子", 5, "https://api.example", "k", "m", 1.0)

    assert out == ["句子"]
    assert closed["value"] is True
