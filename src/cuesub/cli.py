import argparse

from cuesub.ai_splitter import ai_semantic_split
from cuesub.aligner import align_sentences_to_words
from cuesub.config import load_config
from cuesub.models import Cue
from cuesub.parser import load_segments
from cuesub.splitter import split_by_punctuation
from cuesub.srt import render_srt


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
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(output)


def main() -> None:
    parser = argparse.ArgumentParser(prog="cuesub")
    sub = parser.add_subparsers(dest="cmd", required=True)
    convert = sub.add_parser("convert")
    convert.add_argument("input")
    convert.add_argument("-o", "--output", required=True)
    convert.add_argument("--max-len", type=int, default=None)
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

    run_convert(
        input_path=args.input,
        output_path=args.output,
        max_len=cfg.max_len,
        base_url=cfg.base_url,
        api_key=cfg.api_key,
        model=cfg.model,
        timeout=cfg.timeout,
    )
