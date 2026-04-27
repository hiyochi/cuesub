from cuesub.srt_parser import SrtEntry, parse_srt, render_srt_entries


SRT_TEXT = """1
00:00:00,100 --> 00:00:01,200
hello

2
00:00:02,000 --> 00:00:03,000
world
"""


def test_parse_srt_reads_entries() -> None:
    entries = parse_srt(SRT_TEXT)
    assert len(entries) == 2
    assert entries[0].index == 1
    assert entries[0].start == 0.1
    assert entries[0].end == 1.2
    assert entries[0].text == "hello"


def test_render_srt_entries_preserves_index_and_time() -> None:
    entries = parse_srt(SRT_TEXT)
    updated = [
        SrtEntry(
            index=entries[0].index,
            start=entries[0].start,
            end=entries[0].end,
            text="HELLO",
        ),
        entries[1],
    ]
    out = render_srt_entries(updated)
    assert "1\n00:00:00,100 --> 00:00:01,200\nHELLO" in out
    assert "2\n00:00:02,000 --> 00:00:03,000\nworld" in out


def test_parse_srt_rejects_invalid_timestamp_range() -> None:
    invalid = """1
00:99:00,000 --> 00:00:01,000
hello
"""
    try:
        parse_srt(invalid)
        assert False, "expected ValueError"
    except ValueError:
        assert True


def test_render_srt_entries_preserves_text_whitespace() -> None:
    entries = [
        SrtEntry(index=1, start=0.0, end=1.0, text="  keep-space  "),
    ]
    out = render_srt_entries(entries)
    assert "\n  keep-space  \n" in out

