import argparse
from pathlib import Path

from atomicwrites import atomic_write

from cuesub.ai_splitter import ai_semantic_split
from cuesub.aligner import align_sentences_to_words
from cuesub.config import load_config
from cuesub.models import Cue
from cuesub.parser import load_segments
from cuesub.splitter import split_by_punctuation
from cuesub.srt import render_srt


def cleanup_atomic_temp_files(output_path: str) -> None:
    target = Path(output_path)
    temp_candidates = [
        target.with_suffix(target.suffix + ".tmp"),
        *target.parent.glob(f"{target.name}.*.tmp"),
    ]
    for candidate in temp_candidates:
        if candidate.exists() and candidate.is_file():
            candidate.unlink()


def run_convert(
    input_path: str,
    output_path: str,
    max_len: int,
    base_url: str,
    api_key: str,
    model: str,
    timeout: float,
) -> None:
    segments = load_segments(input_path)
    cues: list[Cue] = []

    for segment in segments:
        base_parts = split_by_punctuation(segment.text.strip())
        final_parts: list[str] = []
        for part in base_parts:
            if len(part) > max_len:
                final_parts.extend(
                    ai_semantic_split(part, max_len, base_url, api_key, model, timeout)
                )
            else:
                final_parts.append(part)

        cues.extend(
            align_sentences_to_words(final_parts, segment.words, segment.start, segment.end)
        )

    output = render_srt(cues)
    output_file = Path(output_path)
    with atomic_write(
        output_file,
        mode="w",
        encoding="utf-8",
        overwrite=True,
        prefix=f"{output_file.name}.",
        suffix=".tmp",
    ) as f:
        f.write(output)


def resolve_output_path(input_path: str, output_path: str | None) -> str:
    if output_path:
        return output_path
    input_file = Path(input_path)
    return str(input_file.with_suffix(".srt"))


def main() -> None:
    parser = argparse.ArgumentParser(prog="cuesub")
    sub = parser.add_subparsers(dest="cmd", required=True)
    convert = sub.add_parser("convert")
    convert.add_argument("input")
    convert.add_argument("-o", "--output", default=None)
    convert.add_argument("--max-len", type=int, default=80)
    convert.add_argument("--base-url", default=None)
    convert.add_argument("--api-key", default=None)
    convert.add_argument("--model", default=None)
    convert.add_argument("--timeout", type=float, default=None)

    args = parser.parse_args()
    cfg = load_config(
        {
            "max_len": args.max_len,
            "base_url": args.base_url,
            "api_key": args.api_key,
            "model": args.model,
            "timeout": args.timeout,
        }
    )
    output_path = resolve_output_path(args.input, args.output)

    try:
        run_convert(
            input_path=args.input,
            output_path=output_path,
            max_len=cfg.max_len,
            base_url=cfg.base_url,
            api_key=cfg.api_key,
            model=cfg.model,
            timeout=cfg.timeout,
        )
    except KeyboardInterrupt:
        cleanup_atomic_temp_files(output_path)
        raise SystemExit(130) from None
