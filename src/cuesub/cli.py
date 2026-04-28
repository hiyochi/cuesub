import argparse
import inspect
from collections.abc import Callable
from pathlib import Path

from atomicwrites import atomic_write

from cuesub.ai_splitter import SplitSummary, ai_semantic_split
from cuesub.aligner import align_sentences_to_words
from cuesub.config import load_config
from cuesub.corrector import correct_entries, group_entries_by_gap, parse_hotwords
from cuesub.models import Cue
from cuesub.parser import load_segments
from cuesub.splitter import split_by_punctuation
from cuesub.srt import render_srt
from cuesub.srt_parser import SrtEntry, parse_srt, render_srt_entries


def cleanup_atomic_temp_files(output_path: str) -> None:
    target = Path(output_path)
    temp_candidates = [
        target.with_suffix(target.suffix + ".tmp"),
        *target.parent.glob(f"{target.name}.*.tmp"),
    ]
    for candidate in temp_candidates:
        if candidate.exists() and candidate.is_file():
            candidate.unlink()


def _accepts_keyword_argument(func: Callable[..., object], keyword: str) -> bool:
    signature = inspect.signature(func)
    if keyword in signature.parameters:
        return True
    return any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    )


def _print_convert_summary(summary: SplitSummary) -> None:
    print("[SUMMARY] command=convert")
    print(
        "[SUMMARY] "
        f"split_calls={summary.split_call_total} "
        f"split_success={summary.split_success_total} "
        f"split_fallback={summary.split_fallback_total} "
        f"retries={summary.retry_total} "
        f"fallback_texts={summary.fallback_text_total}"
    )


def _build_legacy_correct_summary(
    entries: list[SrtEntry], gap: float
) -> dict[str, int]:
    group_total = len(group_entries_by_gap(entries, gap))
    return {
        "group_total": group_total,
        "group_success": group_total,
        "group_fallback": 0,
        "retry_total": 0,
        "fallback_entry_total": 0,
    }


def _normalize_correct_summary(
    summary: object, entries: list[SrtEntry], gap: float
) -> dict[str, int]:
    default_summary = _build_legacy_correct_summary(entries, gap)

    return {
        "group_total": int(
            getattr(summary, "group_total", default_summary["group_total"])
        ),
        "group_success": int(
            getattr(summary, "group_success", default_summary["group_success"])
        ),
        "group_fallback": int(
            getattr(summary, "group_fallback", default_summary["group_fallback"])
        ),
        "retry_total": int(
            getattr(summary, "retry_total", default_summary["retry_total"])
        ),
        "fallback_entry_total": int(
            getattr(
                summary,
                "fallback_entry_total",
                default_summary["fallback_entry_total"],
            )
        ),
    }


def _print_correct_summary(summary: dict[str, int]) -> None:
    print("[SUMMARY] command=correct")
    print(
        "[SUMMARY] "
        f"groups={summary['group_total']} "
        f"group_success={summary['group_success']} "
        f"group_fallback={summary['group_fallback']} "
        f"retries={summary['retry_total']} "
        f"fallback_entries={summary['fallback_entry_total']}"
    )


def run_convert(
    input_path: str,
    output_path: str,
    max_len: int,
    base_url: str,
    api_key: str,
    model: str,
    timeout: float,
    verbose: bool = False,
) -> None:
    segments = load_segments(input_path)
    cues: list[Cue] = []
    split_summary = SplitSummary()
    splitter_supports_stats = _accepts_keyword_argument(ai_semantic_split, "stats")

    for segment in segments:
        base_parts = split_by_punctuation(segment.text.strip())
        final_parts: list[str] = []
        for part in base_parts:
            if len(part) > max_len:
                if splitter_supports_stats:
                    final_parts.extend(
                        ai_semantic_split(
                            part,
                            max_len,
                            base_url,
                            api_key,
                            model,
                            timeout,
                            verbose=verbose,
                            stats=split_summary,
                        )
                    )
                else:
                    final_parts.extend(
                        ai_semantic_split(
                            part,
                            max_len,
                            base_url,
                            api_key,
                            model,
                            timeout,
                            verbose=verbose,
                        )
                    )
            else:
                final_parts.append(part)

        cues.extend(
            align_sentences_to_words(
                final_parts, segment.words, segment.start, segment.end
            )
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

    _print_convert_summary(split_summary)


def run_correct(
    input_path: str,
    output_path: str,
    hotwords_raw: str,
    gap: float,
    base_url: str,
    api_key: str,
    model: str,
    timeout: float,
    overwrite: bool,
    verbose: bool = False,
) -> None:
    if gap <= 0:
        raise ValueError("gap must be > 0")

    hotwords = parse_hotwords(hotwords_raw)
    if not hotwords:
        raise ValueError("hotwords is required")

    output_file = Path(output_path)
    if output_file.exists() and not overwrite:
        raise ValueError("output file already exists, use --overwrite")

    raw = Path(input_path).read_text(encoding="utf-8")
    entries = parse_srt(raw)
    corrected_result = correct_entries(
        entries=entries,
        hotwords=hotwords,
        gap=gap,
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout=timeout,
        verbose=verbose,
    )

    if isinstance(corrected_result, tuple):
        corrected_entries, summary = corrected_result
    else:
        corrected_entries = corrected_result
        summary = _build_legacy_correct_summary(entries, gap)

    if len(corrected_entries) != len(entries):
        raise ValueError("corrected entries length mismatch")

    output = render_srt_entries(corrected_entries)
    with atomic_write(
        output_file,
        mode="w",
        encoding="utf-8",
        overwrite=True,
        prefix=f"{output_file.name}.",
        suffix=".tmp",
    ) as f:
        f.write(output)

    _print_correct_summary(_normalize_correct_summary(summary, entries, gap))


def resolve_output_path(input_path: str, output_path: str | None) -> str:
    if output_path:
        return output_path
    input_file = Path(input_path)
    return str(input_file.with_suffix(".srt"))


def resolve_correct_output_path(input_path: str, output_path: str | None) -> str:
    if output_path:
        return output_path
    input_file = Path(input_path)
    return str(input_file.with_name(f"{input_file.stem}.corrected.srt"))


def main() -> None:
    parser = argparse.ArgumentParser(prog="cuesub")
    parser.add_argument("-V", "--verbose", action="store_true", dest="global_verbose")
    sub = parser.add_subparsers(dest="cmd", required=True)

    convert = sub.add_parser("convert")
    convert.add_argument("input")
    convert.add_argument("-V", "--verbose", action="store_true", dest="command_verbose")
    convert.add_argument("-o", "--output", default=None)
    convert.add_argument("--max-len", type=int, default=80)
    convert.add_argument("--base-url", default=None)
    convert.add_argument("--api-key", default=None)
    convert.add_argument("--model", default=None)
    convert.add_argument("--timeout", type=float, default=None)

    correct = sub.add_parser("correct")
    correct.add_argument("input")
    correct.add_argument("--hotwords", required=True)
    correct.add_argument("-V", "--verbose", action="store_true", dest="command_verbose")
    correct.add_argument("-o", "--output", default=None)
    correct.add_argument("--gap", type=float, default=1.5)
    correct.add_argument("--overwrite", action="store_true")
    correct.add_argument("--base-url", default=None)
    correct.add_argument("--api-key", default=None)
    correct.add_argument("--model", default=None)
    correct.add_argument("--timeout", type=float, default=None)

    args = parser.parse_args()
    verbose = bool(
        getattr(args, "global_verbose", False)
        or getattr(args, "command_verbose", False)
    )

    if args.cmd == "convert":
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
                verbose=verbose,
            )
        except KeyboardInterrupt:
            cleanup_atomic_temp_files(output_path)
            raise SystemExit(130) from None
        return

    cfg = load_config(
        {
            "base_url": args.base_url,
            "api_key": args.api_key,
            "model": args.model,
            "timeout": args.timeout,
        }
    )
    output_path = resolve_correct_output_path(args.input, args.output)

    try:
        run_correct(
            input_path=args.input,
            output_path=output_path,
            hotwords_raw=args.hotwords,
            gap=args.gap,
            base_url=cfg.base_url,
            api_key=cfg.api_key,
            model=cfg.model,
            timeout=cfg.timeout,
            overwrite=bool(args.overwrite),
            verbose=verbose,
        )
    except KeyboardInterrupt:
        cleanup_atomic_temp_files(output_path)
        raise SystemExit(130) from None
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
