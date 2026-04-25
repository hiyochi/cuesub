import json

from cuesub.models import Cue
from cuesub.parser import load_segments
from cuesub.srt import format_timestamp, render_srt


def test_load_segments_reads_only_segments(tmp_path) -> None:
    payload = {
        "segments": [
            {
                "start": 1.0,
                "end": 2.0,
                "text": "  你好，世界  ",
                "words": [
                    {"word": "你好", "start": 1.0, "end": 1.2, "score": 0.9},
                    {"word": "世界", "start": 1.2, "end": 2.0, "score": 0.9},
                ],
            }
        ],
        "word_segments": [{"text": "ignore me"}],
    }
    p = tmp_path / "sample.json"
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    segments = load_segments(str(p))

    assert len(segments) == 1
    assert segments[0].text == "  你好，世界  "
    assert len(segments[0].words) == 2


def test_format_timestamp_rounding() -> None:
    assert format_timestamp(1.234) == "00:00:01,234"
    assert format_timestamp(3661.009) == "01:01:01,009"


def test_render_srt_trims_text_and_skips_blank() -> None:
    cues = [
        Cue(start=0.0, end=1.0, text="  hello  "),
        Cue(start=1.0, end=2.0, text="   "),
        Cue(start=2.0, end=3.0, text=" world"),
    ]

    out = render_srt(cues)

    assert out == (
        "1\n00:00:00,000 --> 00:00:01,000\nhello\n\n"
        "2\n00:00:02,000 --> 00:00:03,000\nworld\n"
    )
