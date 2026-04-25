import json

from cuesub.cli import run_convert


def test_run_convert_outputs_srt(tmp_path) -> None:
    payload = {
        "segments": [
            {
                "start": 0.0,
                "end": 3.0,
                "text": "你好，世界。",
                "words": [
                    {"word": "你好", "start": 0.0, "end": 1.0, "score": 0.9},
                    {"word": "，", "start": 1.0, "end": 1.2, "score": 0.9},
                    {"word": "世界", "start": 1.2, "end": 2.2, "score": 0.9},
                    {"word": "。", "start": 2.2, "end": 2.4, "score": 0.9},
                ],
            }
        ]
    }
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "out.srt"
    input_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    run_convert(
        input_path=str(input_path),
        output_path=str(output_path),
        max_len=80,
        base_url="",
        api_key="",
        model="",
        timeout=1.0,
    )

    out = output_path.read_text(encoding="utf-8")
    assert "00:00:00,000 --> 00:00:01,200" in out
    assert "00:00:01,200 --> 00:00:02,400" in out
    assert "你好，" in out
    assert "世界。" in out
