from dataclasses import dataclass
import re

from cuesub.srt import format_timestamp


@dataclass(frozen=True)
class SrtEntry:
    index: int
    start: float
    end: float
    text: str


_TIME_RE = re.compile(r"(?P<h>\d{2}):(?P<m>\d{2}):(?P<s>\d{2}),(?P<ms>\d{3})")


def _parse_timestamp(value: str) -> float:
    match = _TIME_RE.fullmatch(value.strip())
    if not match:
        raise ValueError(f"invalid timestamp: {value}")
    hours = int(match.group("h"))
    minutes = int(match.group("m"))
    seconds = int(match.group("s"))
    milliseconds = int(match.group("ms"))
    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"invalid timestamp: {value}")
    return hours * 3600 + minutes * 60 + seconds + milliseconds / 1000


def parse_srt(raw: str) -> list[SrtEntry]:
    blocks = [
        block.strip()
        for block in raw.replace("\r\n", "\n").split("\n\n")
        if block.strip()
    ]
    entries: list[SrtEntry] = []

    for block in blocks:
        lines = block.split("\n")
        if len(lines) < 3:
            raise ValueError("invalid srt block")

        try:
            index = int(lines[0].strip())
        except ValueError as exc:
            raise ValueError("invalid srt index") from exc

        timeline = lines[1].split("-->")
        if len(timeline) != 2:
            raise ValueError("invalid srt timeline")

        start = _parse_timestamp(timeline[0])
        end = _parse_timestamp(timeline[1])
        if end < start:
            raise ValueError("invalid srt timeline")

        text = "\n".join(lines[2:]).strip()
        entries.append(SrtEntry(index=index, start=start, end=end, text=text))

    return entries


def render_srt_entries(entries: list[SrtEntry]) -> str:
    blocks: list[str] = []
    for entry in entries:
        blocks.append(
            f"{entry.index}\n{format_timestamp(entry.start)} --> {format_timestamp(entry.end)}\n{entry.text}"
        )
    return "\n\n".join(blocks) + "\n"
