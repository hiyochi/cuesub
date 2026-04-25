from cuesub.aligner import align_sentences_to_words
from cuesub.models import Word


def test_align_exact_match() -> None:
    words = [
        Word(word="你好", start=0.0, end=0.5, score=0.9),
        Word(word="世界", start=0.5, end=1.0, score=0.9),
    ]
    cues = align_sentences_to_words(["你好 世界"], words, 0.0, 1.0)

    assert len(cues) == 1
    assert cues[0].start == 0.0
    assert cues[0].end == 1.0


def test_align_fuzzy_match_when_exact_fails() -> None:
    words = [
        Word(word="hell0", start=0.0, end=0.5, score=0.9),
        Word(word="world", start=0.5, end=1.0, score=0.9),
    ]
    cues = align_sentences_to_words(["hello world"], words, 0.0, 1.0)

    assert len(cues) == 1
    assert cues[0].start == 0.0
    assert cues[0].end == 1.0




def test_align_allows_time_overlap_between_adjacent_cues() -> None:
    words = [
        Word(word="你好", start=0.0, end=0.8, score=0.9),
        Word(word="世界", start=0.8, end=1.6, score=0.9),
    ]

    cues = align_sentences_to_words(["你好 世界", "世界"], words, 0.0, 2.0)

    assert len(cues) == 2
    assert cues[0].start == 0.0
    assert cues[0].end == 1.6
    assert cues[1].start == 0.8
    assert cues[1].end == 1.6


def test_align_falls_back_to_segment_range() -> None:
    words = [Word(word="abc", start=1.0, end=2.0, score=0.9)]
    cues = align_sentences_to_words(["完全不匹配"], words, 3.0, 4.0)

    assert len(cues) == 1
    assert cues[0].start == 3.0
    assert cues[0].end == 4.0
