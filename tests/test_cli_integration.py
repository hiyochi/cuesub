import json

import pytest

from cuesub.cli import cleanup_atomic_temp_files, main, resolve_output_path, run_convert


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




def test_cleanup_atomic_temp_files_removes_leftover(tmp_path) -> None:
    output_path = tmp_path / "video.srt"
    temp_path = output_path.with_suffix(".srt.tmp")
    temp_path.write_text("partial", encoding="utf-8")

    cleanup_atomic_temp_files(str(output_path))

    assert not temp_path.exists()


def test_main_exits_on_keyboard_interrupt(tmp_path, monkeypatch) -> None:
    input_path = tmp_path / "input.json"
    input_path.write_text('{"segments": []}', encoding="utf-8")

    def raise_interrupt(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr("cuesub.cli.run_convert", raise_interrupt)
    monkeypatch.setattr(
        "sys.argv",
        [
            "cuesub",
            "convert",
            str(input_path),
        ],
    )

    with pytest.raises(SystemExit) as ex:
        main()

    assert ex.value.code == 130
