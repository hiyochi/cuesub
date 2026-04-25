from cuesub.ai_splitter import ai_semantic_split


class DummyResponse:
    def __init__(self, payload: dict, should_raise: bool = False):
        self._payload = payload
        self._should_raise = should_raise

    def raise_for_status(self) -> None:
        if self._should_raise:
            raise RuntimeError("status error")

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


def test_ai_split_retries_then_fallback(capsys) -> None:
    client = DummyClient([RuntimeError("a"), RuntimeError("b"), RuntimeError("c")])

    out = ai_semantic_split(
        "句子", 5, "https://api.example", "k", "m", 1.0, client=client
    )

    captured = capsys.readouterr()
    assert out == ["句子"]
    assert "[AI_SPLIT_RETRY] attempt=1" in captured.out
    assert "[AI_SPLIT_RETRY] attempt=2" in captured.out
    assert "[AI_SPLIT_RETRY] attempt=3" in captured.out
    assert "[AI_SPLIT_FALLBACK] sentence=句子" in captured.out
