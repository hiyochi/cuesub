import json
from types import SimpleNamespace

import pytest

from cuesub.cli import (
    cleanup_atomic_temp_files,
    main,
    resolve_correct_output_path,
    run_convert,
    run_correct,
)
from cuesub.srt_parser import SrtEntry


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


def test_run_convert_prints_summary_without_verbose(tmp_path, capsys) -> None:
    payload = {
        "segments": [
            {
                "start": 0.0,
                "end": 1.0,
                "text": "你好。",
                "words": [
                    {"word": "你好", "start": 0.0, "end": 0.7, "score": 0.9},
                    {"word": "。", "start": 0.7, "end": 0.8, "score": 0.9},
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
        verbose=False,
    )

    captured = capsys.readouterr()
    assert "[SUMMARY] command=convert" in captured.out
    assert "[SUMMARY] split_calls=" in captured.out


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


def test_resolve_correct_output_path_default(tmp_path) -> None:
    src = tmp_path / "demo.srt"
    src.write_text("", encoding="utf-8")
    out = resolve_correct_output_path(str(src), None)
    assert out.endswith("demo.corrected.srt")


def test_main_correct_requires_hotwords(tmp_path, monkeypatch) -> None:
    src = tmp_path / "demo.srt"
    src.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["cuesub", "correct", str(src)])
    with pytest.raises(SystemExit):
        main()


def test_run_correct_keeps_timeline_and_count(tmp_path, monkeypatch, capsys) -> None:
    src = tmp_path / "in.srt"
    out = tmp_path / "out.srt"
    src.write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nhelo\n\n"
        "2\n00:00:01,100 --> 00:00:02,000\nwrld\n",
        encoding="utf-8",
    )

    def fake_correct_entries(**kwargs):
        entries = kwargs["entries"]
        corrected = [
            SrtEntry(index=1, start=0.0, end=1.0, text="hello"),
            SrtEntry(index=2, start=1.1, end=2.0, text="world"),
        ]
        summary = SimpleNamespace(
            group_total=1,
            group_success=1,
            group_fallback=0,
            retry_total=0,
            fallback_entry_total=0,
        )
        return corrected[: len(entries)], summary

    monkeypatch.setattr("cuesub.cli.correct_entries", fake_correct_entries)
    run_correct(
        input_path=str(src),
        output_path=str(out),
        hotwords_raw="hello, world",
        gap=1.5,
        base_url="",
        api_key="",
        model="",
        timeout=3.0,
        overwrite=True,
    )

    value = out.read_text(encoding="utf-8")
    assert "00:00:00,000 --> 00:00:01,000" in value
    assert "00:00:01,100 --> 00:00:02,000" in value
    assert "hello" in value and "world" in value

    captured = capsys.readouterr()
    assert "[SUMMARY] command=correct" in captured.out
    assert "group_success=1" in captured.out


def test_run_correct_prints_summary_without_verbose(
    tmp_path, monkeypatch, capsys
) -> None:
    src = tmp_path / "in.srt"
    out = tmp_path / "out.srt"
    src.write_text("1\n00:00:00,000 --> 00:00:01,000\nhelo\n", encoding="utf-8")

    def fake_correct_entries(**kwargs):
        entries = kwargs["entries"]
        return entries

    monkeypatch.setattr("cuesub.cli.correct_entries", fake_correct_entries)
    run_correct(
        input_path=str(src),
        output_path=str(out),
        hotwords_raw="hello",
        gap=1.5,
        base_url="",
        api_key="",
        model="",
        timeout=3.0,
        overwrite=True,
        verbose=False,
    )

    captured = capsys.readouterr()
    assert "[SUMMARY] command=correct" in captured.out
    assert "[SUMMARY] groups=" in captured.out


def test_run_correct_rejects_existing_output_without_overwrite(tmp_path) -> None:
    src = tmp_path / "in.srt"
    out = tmp_path / "out.srt"
    src.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")
    out.write_text("existing", encoding="utf-8")

    with pytest.raises(ValueError):
        run_correct(
            input_path=str(src),
            output_path=str(out),
            hotwords_raw="hello",
            gap=1.5,
            base_url="",
            api_key="",
            model="",
            timeout=3.0,
            overwrite=False,
        )


def test_run_correct_rejects_length_mismatch(tmp_path, monkeypatch) -> None:
    src = tmp_path / "in.srt"
    out = tmp_path / "out.srt"
    src.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")

    def fake_wrong_entries(**_kwargs):
        return []

    monkeypatch.setattr("cuesub.cli.correct_entries", fake_wrong_entries)

    with pytest.raises(ValueError):
        run_correct(
            input_path=str(src),
            output_path=str(out),
            hotwords_raw="hello",
            gap=1.5,
            base_url="x",
            api_key="k",
            model="m",
            timeout=3.0,
            overwrite=True,
        )


def test_main_convert_global_verbose_passed(monkeypatch, tmp_path) -> None:
    input_path = tmp_path / "input.json"
    input_path.write_text('{"segments": []}', encoding="utf-8")
    captured: dict[str, object] = {}

    def fake_run_convert(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr("cuesub.cli.run_convert", fake_run_convert)
    monkeypatch.setattr("sys.argv", ["cuesub", "-V", "convert", str(input_path)])

    main()

    assert captured["verbose"] is True


def test_main_correct_subcommand_verbose_passed(monkeypatch, tmp_path) -> None:
    input_path = tmp_path / "demo.srt"
    input_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")
    captured: dict[str, object] = {}

    def fake_run_correct(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr("cuesub.cli.run_correct", fake_run_correct)
    monkeypatch.setattr(
        "sys.argv",
        ["cuesub", "correct", str(input_path), "--hotwords", "hi", "-V"],
    )

    main()

    assert captured["verbose"] is True


def test_run_convert_legacy_splitter_without_stats(
    monkeypatch, tmp_path, capsys
) -> None:
    payload = {
        "segments": [
            {
                "start": 0.0,
                "end": 2.0,
                "text": "abcdef",
                "words": [
                    {"word": "ab", "start": 0.0, "end": 0.6, "score": 0.9},
                    {"word": "cd", "start": 0.6, "end": 1.2, "score": 0.9},
                    {"word": "ef", "start": 1.2, "end": 1.8, "score": 0.9},
                ],
            }
        ]
    }
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "out.srt"
    input_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    captured: dict[str, object] = {}

    def fake_ai_semantic_split(
        text: str,
        max_len: int,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float,
        verbose: bool = False,
    ) -> list[str]:
        captured.update(
            {
                "text": text,
                "max_len": max_len,
                "base_url": base_url,
                "api_key": api_key,
                "model": model,
                "timeout": timeout,
                "verbose": verbose,
            }
        )
        return ["ab", "cd", "ef"]

    monkeypatch.setattr("cuesub.cli.ai_semantic_split", fake_ai_semantic_split)

    run_convert(
        input_path=str(input_path),
        output_path=str(output_path),
        max_len=2,
        base_url="",
        api_key="",
        model="",
        timeout=1.0,
        verbose=True,
    )

    out = capsys.readouterr().out
    assert captured["text"] == "abcdef"
    assert captured["verbose"] is True
    assert "[SUMMARY] command=convert" in out


def test_run_correct_legacy_list_summary_uses_group_defaults(
    tmp_path, monkeypatch, capsys
) -> None:
    src = tmp_path / "in.srt"
    out = tmp_path / "out.srt"
    src.write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nhi\n\n"
        "2\n00:00:01,100 --> 00:00:02,000\nthere\n\n"
        "3\n00:00:05,000 --> 00:00:06,000\ngap\n",
        encoding="utf-8",
    )

    def fake_correct_entries(**kwargs):
        return kwargs["entries"]

    monkeypatch.setattr("cuesub.cli.correct_entries", fake_correct_entries)

    run_correct(
        input_path=str(src),
        output_path=str(out),
        hotwords_raw="hi",
        gap=1.5,
        base_url="",
        api_key="",
        model="",
        timeout=3.0,
        overwrite=True,
    )

    stdout = capsys.readouterr().out
    assert "[SUMMARY] command=correct" in stdout
    assert "groups=2" in stdout
    assert "group_success=2" in stdout
    assert "group_fallback=0" in stdout
    assert "retries=0" in stdout
    assert "fallback_entries=0" in stdout
