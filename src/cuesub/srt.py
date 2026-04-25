from cuesub.models import Cue


def format_timestamp(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    hh = ms // 3_600_000
    ms = ms % 3_600_000
    mm = ms // 60_000
    ms = ms % 60_000
    ss = ms // 1000
    ms = ms % 1000
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def render_srt(cues: list[Cue]) -> str:
    blocks: list[str] = []
    for cue in cues:
        text = cue.text.strip()
        if not text:
            continue
        idx = len(blocks) + 1
        blocks.append(
            f"{idx}\n{format_timestamp(cue.start)} --> {format_timestamp(cue.end)}\n{text}"
        )
    return "\n\n".join(blocks) + "\n"
