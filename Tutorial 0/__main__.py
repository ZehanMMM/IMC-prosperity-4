from __future__ import annotations

import argparse
import importlib
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from btv2 import __version__
from btv2.constants import DEFAULT_OUTPUT_DIR
from btv2.data import list_available_days
from btv2.file_reader import FileReader
from btv2.file_reader import FileSystemReader
from btv2.file_reader import PackageResourcesReader
from btv2.models import BacktestResult
from btv2.models import MatchMode
from btv2.open import open_visualizer
from btv2.output import merge_results
from btv2.output import print_day_summary
from btv2.output import print_overall_summary
from btv2.output import write_outputs
from btv2.runner import ReplayRunOptions
from btv2.runner import run_backtest


NEG_DAY_PATTERN = re.compile(r"^(\d+)--(\d+)$")
POS_DAY_PATTERN = re.compile(r"^(\d+)-(\d+)$")
ROUND_PATTERN = re.compile(r"^\d+$")


def parse_bool(raw: str) -> bool:
    value = raw.strip().lower()
    if value in ("1", "true", "t", "yes", "y", "on"):
        return True
    if value in ("0", "false", "f", "no", "n", "off"):
        return False
    raise argparse.ArgumentTypeError(f"Invalid bool value: {raw}")


def parse_algorithm(algorithm_path: Path) -> Any:
    sys.path.append(str(algorithm_path.parent))
    module = importlib.import_module(algorithm_path.stem)
    if not hasattr(module, "Trader"):
        raise ValueError(f"{algorithm_path} does not expose a Trader class")
    return module


def parse_data_reader(data_root: Path | None) -> FileReader:
    if data_root is None:
        return PackageResourcesReader()
    return FileSystemReader(data_root)


def parse_days(day_args: list[str], file_reader: FileReader) -> list[tuple[int, int]]:
    if not day_args:
        day_args = ["0"]

    pairs: list[tuple[int, int]] = []
    for raw in day_args:
        neg = NEG_DAY_PATTERN.match(raw)
        if neg:
            round_num = int(neg.group(1))
            day_num = -int(neg.group(2))
            if day_num in list_available_days(file_reader, round_num):
                pairs.append((round_num, day_num))
            else:
                print(f"Warning: no data found for round {round_num} day {day_num}")
            continue

        pos = POS_DAY_PATTERN.match(raw)
        if pos:
            round_num = int(pos.group(1))
            day_num = int(pos.group(2))
            if day_num in list_available_days(file_reader, round_num):
                pairs.append((round_num, day_num))
            else:
                print(f"Warning: no data found for round {round_num} day {day_num}")
            continue

        if ROUND_PATTERN.match(raw):
            round_num = int(raw)
            days = list_available_days(file_reader, round_num)
            if not days:
                print(f"Warning: no data found for round {round_num}")
                continue
            for day_num in days:
                pairs.append((round_num, day_num))
            continue

        print(f"Warning: invalid day expression '{raw}', skipping")

    if not pairs:
        raise ValueError("Did not find data for any requested round/day")
    return pairs


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="btv2",
        description="Replay backtester for IMC Prosperity 4 tutorial round with local dashboard visualizer",
    )
    parser.add_argument("algorithm", type=Path, help="Path to python strategy file")
    parser.add_argument("days", nargs="*", help="Round/day specs: 1, 1-0, 1--1")

    parser.add_argument("--data-root", type=Path, default=None, help="Optional data root directory")
    parser.add_argument("--match-mode", type=str, choices=[x.value for x in MatchMode], default="worse")
    parser.add_argument("--continue-multi-order", type=parse_bool, default=True)
    parser.add_argument("--clip-to-limit", type=parse_bool, default=True)
    parser.add_argument("--strict-type-check", type=parse_bool, default=True)
    parser.add_argument("--print-output", type=parse_bool, default=True)
    parser.add_argument("--show-progress", type=parse_bool, default=True)
    parser.add_argument("--write-output", type=parse_bool, default=True)
    parser.add_argument("--out-file", type=Path, default=None)
    parser.add_argument("--output-format", choices=["official_text", "json", "both"], default="both")
    parser.add_argument("--merge-pnl", type=parse_bool, default=True)
    parser.add_argument("--merge-timestamps", type=parse_bool, default=True)
    parser.add_argument("--vis", type=parse_bool, default=True)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def default_out_file() -> Path:
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    return DEFAULT_OUTPUT_DIR / timestamp


def main() -> None:
    parser = build_parser()
    if hasattr(parser, "parse_intermixed_args"):
        args = parser.parse_intermixed_args()
    else:
        args = parser.parse_args()

    if not args.algorithm.is_file():
        raise SystemExit(f"Algorithm file does not exist: {args.algorithm}")

    if not args.write_output and args.vis:
        print("Info: vis=true ignored because write-output=false")
        args.vis = False

    trader_module = parse_algorithm(args.algorithm.resolve())
    file_reader = parse_data_reader(args.data_root.resolve() if args.data_root else None)
    parsed_days = parse_days(args.days, file_reader)

    options = ReplayRunOptions(
        match_mode=MatchMode(args.match_mode),
        continue_multi_order=bool(args.continue_multi_order),
        clip_to_limit=bool(args.clip_to_limit),
        strict_type_check=bool(args.strict_type_check),
        print_output=bool(args.print_output),
        show_progress=bool(args.show_progress),
    )

    results: list[BacktestResult] = []
    for round_num, day_num in parsed_days:
        print(f"Backtesting {args.algorithm} on round {round_num} day {day_num}")
        importlib.reload(trader_module)
        result = run_backtest(
            trader=trader_module.Trader(),
            file_reader=file_reader,
            round_num=round_num,
            day_num=day_num,
            options=options,
        )
        print_day_summary(result)
        if len(parsed_days) > 1:
            print()
        results.append(result)

    if len(results) > 1:
        print_overall_summary(results)

    merged = results[0]
    for next_result in results[1:]:
        merged = merge_results(
            left=merged,
            right=next_result,
            merge_pnl=bool(args.merge_pnl),
            merge_timestamps=bool(args.merge_timestamps),
        )

    text_out: Path | None = None
    json_out: Path | None = None
    if args.write_output:
        out_file = args.out_file.resolve() if args.out_file else default_out_file()
        text_out, json_out = write_outputs(
            out_file=out_file,
            output_format=args.output_format,
            merged_result=merged,
        )
        if text_out is not None:
            print(f"Saved official log to {text_out}")
        if json_out is not None:
            print(f"Saved json output to {json_out}")

    if args.vis:
        if args.output_format == "json":
            if json_out is not None:
                open_visualizer(json_out, "json")
        else:
            if text_out is not None:
                open_visualizer(text_out, "official_text")


if __name__ == "__main__":
    main()
