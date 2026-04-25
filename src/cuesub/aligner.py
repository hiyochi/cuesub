import re

from rapidfuzz import fuzz

from cuesub.models import Cue, Word


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def align_sentences_to_words(
    sentences: list[str], words: list[Word], seg_start: float, seg_end: float
) -> list[Cue]:
    cues: list[Cue] = []
    norm_words = [_norm(w.word) for w in words]

    for sentence in [x.strip() for x in sentences if x.strip()]:
        target = _norm(sentence)

        found: tuple[int, int] | None = None
        for i in range(0, len(words)):
            joined = ""
            for j in range(i, len(words)):
                joined = (joined + " " + norm_words[j]).strip()
                if joined == target:
                    found = (i, j)
                    break
            if found:
                break

        if not found:
            best_score = 0.0
            best_pair: tuple[int, int] | None = None
            for i in range(0, len(words)):
                joined = ""
                for j in range(i, len(words)):
                    joined = (joined + " " + norm_words[j]).strip()
                    score = float(fuzz.ratio(target, joined))
                    if score > best_score:
                        best_score = score
                        best_pair = (i, j)
            if best_pair is not None and best_score >= 65:
                found = best_pair

        if found is not None:
            i, j = found
            cues.append(Cue(start=words[i].start, end=words[j].end, text=sentence))
        else:
            cues.append(Cue(start=seg_start, end=seg_end, text=sentence))

    return cues
