from cuesub.splitter import split_by_punctuation


def test_split_by_punctuation_basic() -> None:
    text = "你好，世界。再见！"
    assert split_by_punctuation(text) == ["你好，", "世界。", "再见！"]


def test_split_keeps_paired_brackets_and_quotes() -> None:
    text = '他说（别拆，里面有标点。），然后"继续，别拆。"最后。'
    assert split_by_punctuation(text) == [
        "他说（别拆，里面有标点。），",
        '然后"继续，别拆。"最后。',
    ]


def test_split_trims_whitespace() -> None:
    text = "  第一段，  第二段。  "
    assert split_by_punctuation(text) == ["第一段，", "第二段。"]
