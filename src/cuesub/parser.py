import json

from cuesub.models import Segment, Word


def load_segments(path: str) -> list[Segment]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    segments = data.get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError("segments is required")

    output: list[Segment] = []
    for seg in segments:
        words = [
            Word(
                word=str(w["word"]),
                start=float(w["start"]),
                end=float(w["end"]),
                score=float(w["score"]),
            )
            for w in seg["words"]
        ]
        output.append(
            Segment(
                start=float(seg["start"]),
                end=float(seg["end"]),
                text=str(seg["text"]),
                words=words,
            )
        )
    return output
