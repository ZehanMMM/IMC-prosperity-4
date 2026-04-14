from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from btv2.constants import DEFAULT_OUTPUT_DIR
from btv2.models import BacktestResult


def print_day_summary(result: BacktestResult) -> None:
    final_rows = result.final_activities()
    if not final_rows:
        print(f"Round {result.round_num} day {result.day_num}: no activities")
        return

    total_profit = 0.0
    for row in final_rows:
        print(f"{row.product}: {row.profit_loss:,.0f}")
        total_profit += row.profit_loss
    print(f"Total profit: {total_profit:,.0f}")


def print_overall_summary(results: list[BacktestResult]) -> None:
    print("Profit summary:")
    grand_total = 0.0
    for result in results:
        total = sum(row.profit_loss for row in result.final_activities())
        print(f"Round {result.round_num} day {result.day_num}: {total:,.0f}")
        grand_total += total
    print(f"Total profit: {grand_total:,.0f}")


def merge_results(
    left: BacktestResult,
    right: BacktestResult,
    merge_pnl: bool,
    merge_timestamps: bool,
) -> BacktestResult:
    sandbox_logs = left.sandbox_logs[:]
    activity_logs = left.activity_logs[:]
    trades = left.trades[:]
    raw_market_trades = left.raw_market_trades[:]
    residual_market_trades = left.residual_market_trades[:]

    timestamp_offset = 0
    if merge_timestamps and left.activity_logs:
        timestamp_offset = left.activity_logs[-1].timestamp + 100

    sandbox_logs.extend([x.with_offset(timestamp_offset) for x in right.sandbox_logs])
    trades.extend([x.with_offset(timestamp_offset) for x in right.trades])
    raw_market_trades.extend([x.with_offset(timestamp_offset) for x in right.raw_market_trades])
    residual_market_trades.extend([x.with_offset(timestamp_offset) for x in right.residual_market_trades])

    if merge_pnl and left.activity_logs:
        offsets: dict[str, float] = defaultdict(float)
        last_ts = left.activity_logs[-1].timestamp
        for row in reversed(left.activity_logs):
            if row.timestamp != last_ts:
                break
            offsets[row.product] = row.profit_loss
        activity_logs.extend(
            [row.with_offset(timestamp_offset, offsets[row.product]) for row in right.activity_logs]
        )
    else:
        activity_logs.extend([row.with_offset(timestamp_offset, 0.0) for row in right.activity_logs])

    return BacktestResult(
        round_num=left.round_num,
        day_num=left.day_num,
        sandbox_logs=sandbox_logs,
        activity_logs=activity_logs,
        trades=trades,
        raw_market_trades=raw_market_trades,
        residual_market_trades=residual_market_trades,
    )


def _derive_paths(out_file: Path | None, output_format: str) -> tuple[Path | None, Path | None]:
    if out_file is None:
        base = DEFAULT_OUTPUT_DIR / "latest"
    else:
        base = out_file.with_suffix("") if output_format == "both" else out_file

    text_file: Path | None = None
    json_file: Path | None = None
    if output_format in ("official_text", "both"):
        text_file = base if output_format == "official_text" and out_file else base.with_suffix(".log")
    if output_format in ("json", "both"):
        json_file = base if output_format == "json" and out_file else base.with_suffix(".json")
    return text_file, json_file


def write_outputs(
    out_file: Path | None,
    output_format: str,
    merged_result: BacktestResult,
) -> tuple[Path | None, Path | None]:
    text_file, json_file = _derive_paths(out_file, output_format)

    if text_file is not None:
        text_file.parent.mkdir(parents=True, exist_ok=True)
        with text_file.open("w", encoding="utf-8") as handle:
            handle.write("Sandbox logs:\n")
            for row in merged_result.sandbox_logs:
                handle.write(str(row))
            handle.write("\n\n\nActivities log:\n")
            handle.write(merged_result.activity_logs[0].header() if merged_result.activity_logs else "")
            handle.write("\n")
            handle.write("\n".join(str(row) for row in merged_result.activity_logs))
            handle.write("\n\n\n\n\nTrade History:\n[\n")
            handle.write(",\n".join(str(row) for row in merged_result.trades))
            handle.write("]")

    if json_file is not None:
        json_file.parent.mkdir(parents=True, exist_ok=True)
        with json_file.open("w", encoding="utf-8") as handle:
            json.dump(merged_result.to_json_dict(), handle, indent=2)

    return text_file, json_file
