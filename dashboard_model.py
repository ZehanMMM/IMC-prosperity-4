from __future__ import annotations

import csv
import json
from collections import Counter
from collections import defaultdict
from io import StringIO
from pathlib import Path
from typing import Any

from btv2.constants import DEFAULT_LIMIT
from btv2.constants import LIMITS


JSON_FIELDS = {
    "activitiesLog",
    "logs",
    "tradeHistory",
    "rawMarketTrades",
    "residualMarketTrades",
}


def list_visualizer_files(directory: Path) -> list[dict[str, Any]]:
    stems: dict[str, set[str]] = defaultdict(set)
    for path in sorted(directory.iterdir()):
        if path.suffix in {".json", ".log"} and path.is_file():
            stems[path.stem].add(path.suffix)

    entries: list[dict[str, Any]] = []
    for stem in sorted(stems):
        suffixes = stems[stem]
        preferred = f"{stem}.json" if ".json" in suffixes else f"{stem}.log"
        entries.append(
            {
                "stem": stem,
                "preferred": preferred,
                "hasJson": ".json" in suffixes,
                "hasLog": ".log" in suffixes,
            }
        )
    return entries


def build_dashboard_model(target_file: Path) -> dict[str, Any]:
    resolved = _resolve_artifacts(target_file)
    if resolved["json_file"] is not None:
        primary = _read_json_artifact(resolved["json_file"])
    elif resolved["log_file"] is not None:
        primary = _read_log_artifact(resolved["log_file"])
    else:
        raise FileNotFoundError(f"No visualizer input found for {target_file}")

    log_artifact = (
        _read_log_artifact(resolved["log_file"])
        if resolved["log_file"] is not None and resolved["json_file"] != resolved["log_file"]
        else None
    )

    model = _build_run_model(
        primary=primary,
        target_file=target_file,
        json_file=resolved["json_file"],
        log_file=resolved["log_file"],
    )

    model["catalog"] = {
        "directory": str(target_file.parent),
        "files": list_visualizer_files(target_file.parent),
        "selected": resolved["selected_name"],
    }
    if log_artifact is not None:
        model["artifactSources"]["logOnlySections"] = {
            "hasSandboxLogs": bool(log_artifact["sandbox_logs"]),
            "hasActivitiesLog": bool(log_artifact["activities"]),
            "hasTradeHistory": bool(log_artifact["trade_history"]),
        }
    return model


def _resolve_artifacts(target_file: Path) -> dict[str, Any]:
    selected = target_file
    if not selected.exists():
        raise FileNotFoundError(f"Visualizer target does not exist: {target_file}")

    stem = selected.stem
    directory = selected.parent
    json_file = directory / f"{stem}.json"
    log_file = directory / f"{stem}.log"

    return {
        "selected_name": selected.name,
        "json_file": json_file if json_file.exists() else None,
        "log_file": log_file if log_file.exists() else None,
    }


def _read_json_artifact(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    missing = JSON_FIELDS.difference(raw)
    if missing:
        raise ValueError(f"Unsupported json artifact, missing fields: {sorted(missing)}")
    return {
        "type": "json",
        "path": str(path),
        "activities": _parse_activities(raw["activitiesLog"]),
        "sandbox_logs": [_normalize_sandbox_log(x) for x in raw["logs"]],
        "trade_history": [_normalize_trade(x, "tradeHistory") for x in raw["tradeHistory"]],
        "raw_market_trades": [_normalize_trade(x, "rawMarketTrades") for x in raw.get("rawMarketTrades", [])],
        "residual_market_trades": [
            _normalize_trade(x, "residualMarketTrades") for x in raw.get("residualMarketTrades", [])
        ],
    }


def _read_log_artifact(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    sandbox_marker = "Sandbox logs:\n"
    activity_marker = "\n\n\nActivities log:\n"
    trade_marker = "\n\n\n\n\nTrade History:\n"

    if sandbox_marker not in text or activity_marker not in text or trade_marker not in text:
        raise ValueError(f"Unsupported log artifact layout: {path}")

    sandbox_section = text.split(sandbox_marker, 1)[1].split(activity_marker, 1)[0]
    activity_section = text.split(activity_marker, 1)[1].split(trade_marker, 1)[0]
    trade_section = text.split(trade_marker, 1)[1]

    return {
        "type": "log",
        "path": str(path),
        "activities": _parse_activities(activity_section),
        "sandbox_logs": _parse_sandbox_logs(sandbox_section),
        "trade_history": [_normalize_trade(x, "tradeHistory") for x in json.loads(trade_section.strip())],
        "raw_market_trades": [],
        "residual_market_trades": [],
    }


def _parse_sandbox_logs(section: str) -> list[dict[str, Any]]:
    decoder = json.JSONDecoder()
    payload = section.strip()
    index = 0
    rows: list[dict[str, Any]] = []
    while index < len(payload):
        while index < len(payload) and payload[index].isspace():
            index += 1
        if index >= len(payload):
            break
        obj, index = decoder.raw_decode(payload, index)
        rows.append(_normalize_sandbox_log(obj))
    return rows


def _normalize_sandbox_log(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "timestamp": int(row.get("timestamp", 0)),
        "sandboxLog": str(row.get("sandboxLog", "")),
        "lambdaLog": str(row.get("lambdaLog", "")),
    }


def _parse_activities(raw: str) -> list[dict[str, Any]]:
    lines = [line for line in raw.splitlines() if line.strip()]
    if not lines:
        return []

    reader = csv.DictReader(StringIO("\n".join(lines)), delimiter=";")
    rows: list[dict[str, Any]] = []
    for row in reader:
        bid_prices = [_parse_optional_int(row.get(f"bid_price_{idx}", "")) for idx in range(1, 4)]
        bid_volumes = [_parse_optional_int(row.get(f"bid_volume_{idx}", "")) for idx in range(1, 4)]
        ask_prices = [_parse_optional_int(row.get(f"ask_price_{idx}", "")) for idx in range(1, 4)]
        ask_volumes = [_parse_optional_int(row.get(f"ask_volume_{idx}", "")) for idx in range(1, 4)]
        rows.append(
            {
                "day": int(row["day"]),
                "timestamp": int(row["timestamp"]),
                "product": row["product"],
                "bid_prices": [x for x in bid_prices if x is not None],
                "bid_volumes": [x for x in bid_volumes if x is not None],
                "ask_prices": [x for x in ask_prices if x is not None],
                "ask_volumes": [x for x in ask_volumes if x is not None],
                "mid_price": _parse_optional_float(row.get("mid_price", "")),
                "profit_and_loss": _parse_optional_float(row.get("profit_and_loss", "")),
            }
        )
    return rows


def _normalize_trade(raw: dict[str, Any], source: str) -> dict[str, Any]:
    return {
        "timestamp": int(raw.get("timestamp", 0)),
        "buyer": str(raw.get("buyer", "")),
        "seller": str(raw.get("seller", "")),
        "symbol": str(raw.get("symbol", "")),
        "price": float(raw.get("price", 0.0)),
        "quantity": int(raw.get("quantity", 0)),
        "source": source,
    }


def _parse_optional_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _parse_optional_float(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def _build_run_model(
    primary: dict[str, Any],
    target_file: Path,
    json_file: Path | None,
    log_file: Path | None,
) -> dict[str, Any]:
    activities = primary["activities"]
    sandbox_logs = primary["sandbox_logs"]
    trade_history = primary["trade_history"]
    raw_market_trades = primary["raw_market_trades"]
    residual_market_trades = primary["residual_market_trades"]

    products = sorted({row["product"] for row in activities})
    timestamps = sorted({row["timestamp"] for row in activities})
    activity_lookup = {(row["product"], row["timestamp"]): row for row in activities}

    parsed_logs = [_parse_logger_row(row) for row in sandbox_logs]
    log_lookup = {row["timestamp"]: row for row in parsed_logs}

    product_orders: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for row in parsed_logs:
        parsed = row.get("parsedLambda")
        if parsed is None:
            continue

        for order in parsed["submittedOrders"]:
            product_orders[order["symbol"]].append(order)

    product_books: dict[str, list[dict[str, Any]]] = defaultdict(list)
    product_pnl: dict[str, list[dict[str, Any]]] = defaultdict(list)
    derived_series: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))

    for row in activities:
        product = row["product"]
        timestamp = row["timestamp"]
        metrics = _derive_book_metrics(row)
        product_books[product].append(
            {
                "ts": timestamp,
                "day": row["day"],
                "bidPrices": row["bid_prices"],
                "bidVolumes": row["bid_volumes"],
                "askPrices": row["ask_prices"],
                "askVolumes": row["ask_volumes"],
                "midPrice": row["mid_price"],
                "wallMid": metrics["wallMid"],
            }
        )
        product_pnl[product].append({"ts": timestamp, "value": row["profit_and_loss"] or 0.0})

        for key, value in metrics.items():
            if value is not None:
                derived_series[product][key].append({"ts": timestamp, "value": value})

    own_fills = [trade for trade in trade_history if "SUBMISSION" in (trade["buyer"], trade["seller"])]
    fallback_market_trades = [trade for trade in trade_history if "SUBMISSION" not in (trade["buyer"], trade["seller"])]
    effective_market_trades = raw_market_trades if raw_market_trades else fallback_market_trades
    product_positions = _build_canonical_positions(product_books, own_fills)

    trade_quantiles = _build_trade_quantiles(effective_market_trades)
    future_wall_mid_lookup = _build_future_wall_mid_lookup(product_books, horizon=5)

    raw_market_events_by_product: dict[str, list[dict[str, Any]]] = defaultdict(list)
    residual_events_by_product: dict[str, list[dict[str, Any]]] = defaultdict(list)
    own_fill_events_by_product: dict[str, list[dict[str, Any]]] = defaultdict(list)

    reconstructions = _reconstruct_order_flow(
        products=products,
        timestamps=timestamps,
        product_orders=product_orders,
        activity_lookup=activity_lookup,
        raw_market_trades=raw_market_trades,
        direct_own_fills=own_fills,
        parsed_logs=log_lookup,
    )

    for trade in effective_market_trades:
        book = activity_lookup.get((trade["symbol"], trade["timestamp"]))
        event = _trade_to_anonymous_trade_event(
            trade=trade,
            book_row=book,
            quantiles=trade_quantiles.get(trade["symbol"], {"big": float("inf")}),
            future_wall_mid=future_wall_mid_lookup.get((trade["symbol"], trade["timestamp"])),
        )
        raw_market_events_by_product[trade["symbol"]].append(event)

    for trade in residual_market_trades:
        book = activity_lookup.get((trade["symbol"], trade["timestamp"]))
        event = _trade_to_anonymous_trade_event(
            trade=trade,
            book_row=book,
            quantiles=trade_quantiles.get(trade["symbol"], {"big": float("inf")}),
            future_wall_mid=future_wall_mid_lookup.get((trade["symbol"], trade["timestamp"])),
            layer="residual",
        )
        residual_events_by_product[trade["symbol"]].append(event)

    own_fill_events_by_product = _build_submission_fill_events(
        own_fills=own_fills,
        activity_lookup=activity_lookup,
        reconstructions=reconstructions,
    )

    logs_by_ts: dict[str, Any] = {}
    for row in parsed_logs:
        parsed = row.get("parsedLambda")
        logs_by_ts[str(row["timestamp"])] = {
            "timestamp": row["timestamp"],
            "sandboxLog": row["sandboxLog"],
            "textLog": row["textLog"],
            "submittedOrders": parsed["submittedOrders"] if parsed else [],
            "positions": parsed["positions"] if parsed else {},
            "traderDataRaw": parsed["traderDataRaw"] if parsed else "",
            "traderDataParsed": parsed["traderDataParsed"] if parsed else None,
        }

    per_product: dict[str, Any] = {}
    for product in products:
        position_series = product_positions.get(product, [])
        position_lookup = {point["ts"]: point["value"] for point in position_series}
        pnl_lookup = {point["ts"]: point["value"] for point in product_pnl.get(product, [])}
        per_product[product] = {
            "book": product_books.get(product, []),
            "pnl": product_pnl.get(product, []),
            "position": position_series,
            "submittedOrders": sorted(product_orders.get(product, []), key=lambda x: (x["ts"], x["price"])),
            "ownFills": own_fill_events_by_product.get(product, []),
            "marketEvents": raw_market_events_by_product.get(product, []),
            "residualEvents": residual_events_by_product.get(product, []),
            "derived": {key: values for key, values in derived_series.get(product, {}).items()},
            "reconstructions": {
                str(ts): reconstructions[(product, ts)]
                for ts in timestamps
                if (product, ts) in reconstructions
            },
        }

    return {
        "meta": {
            "title": f"btv2 dashboard - {target_file.name}",
            "defaultProduct": products[0] if products else "",
            "products": products,
            "timestamps": timestamps,
        },
        "artifactSources": {
            "selectedFile": target_file.name,
            "jsonFile": json_file.name if json_file is not None else None,
            "logFile": log_file.name if log_file is not None else None,
            "hasJson": json_file is not None,
            "hasLog": log_file is not None,
            "hasRawMarketTrades": bool(raw_market_trades),
            "hasResidualMarketTrades": bool(residual_market_trades),
            "hasStructuredLogger": any(row.get("parsedLambda") is not None for row in parsed_logs),
        },
        "assumptions": {
            "matchMode": "worse",
            "continueMultiOrder": True,
            "clipToLimit": True,
        },
        "perProduct": per_product,
        "logsByTimestamp": logs_by_ts,
    }


def _parse_logger_row(row: dict[str, Any]) -> dict[str, Any]:
    parsed_lambda = _parse_lambda_log(row["lambdaLog"])
    return {
        "timestamp": row["timestamp"],
        "sandboxLog": row["sandboxLog"],
        "parsedLambda": parsed_lambda,
        "textLog": parsed_lambda["textLog"] if parsed_lambda else "",
    }


def _parse_lambda_log(raw: str) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None

    if not isinstance(payload, list) or len(payload) < 5 or not isinstance(payload[0], list):
        return None

    state = payload[0]
    submitted_orders = payload[1] if isinstance(payload[1], list) else []
    parsed_state = _parse_compressed_state(state)
    trader_data_raw = str(payload[3]) if len(payload) > 3 else ""

    return {
        "submittedOrders": [
            {
                "ts": parsed_state["timestamp"],
                "symbol": str(order[0]),
                "price": int(order[1]),
                "quantity": int(order[2]),
                "side": "buy" if int(order[2]) > 0 else "sell",
            }
            for order in submitted_orders
            if isinstance(order, list) and len(order) >= 3
        ],
        "positions": parsed_state["positions"],
        "traderDataRaw": trader_data_raw,
        "traderDataParsed": _parse_trader_data_if_small(trader_data_raw),
        "textLog": str(payload[4]) if len(payload) > 4 else "",
    }


def _parse_compressed_state(state: list[Any]) -> dict[str, Any]:
    timestamp = int(state[0]) if len(state) > 0 else 0
    trader_data_raw = str(state[1]) if len(state) > 1 else ""
    positions = {str(key): int(value) for key, value in (state[6] or {}).items()} if len(state) > 6 else {}
    return {
        "timestamp": timestamp,
        "traderDataRaw": trader_data_raw,
        "positions": positions,
    }


def _maybe_parse_json_string(raw: str) -> Any:
    if not isinstance(raw, str):
        return None
    raw = raw.strip()
    if not raw or raw in {"...", "None"}:
        return None
    if raw[0] not in "[{":
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def _parse_trader_data_if_small(raw: str) -> Any:
    if not raw or len(raw) > 1600 or raw.endswith("..."):
        return None
    return _maybe_parse_json_string(raw)


def _build_canonical_positions(
    product_books: dict[str, list[dict[str, Any]]],
    own_fills: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    deltas_by_product_ts: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for trade in own_fills:
        signed_quantity = 0
        if trade["buyer"] == "SUBMISSION":
            signed_quantity = int(trade["quantity"])
        elif trade["seller"] == "SUBMISSION":
            signed_quantity = -int(trade["quantity"])
        if signed_quantity:
            deltas_by_product_ts[trade["symbol"]][trade["timestamp"]] += signed_quantity

    output: dict[str, list[dict[str, Any]]] = {}
    for product, rows in product_books.items():
        running = 0
        current_day: int | None = None
        product_series: list[dict[str, Any]] = []
        for row in rows:
            if current_day != row["day"]:
                current_day = int(row["day"])
                running = 0
            product_series.append({"ts": row["ts"], "value": running, "source": "backtester"})
            running += deltas_by_product_ts[product].get(row["ts"], 0)
        output[product] = product_series
    return output


def _derive_book_metrics(row: dict[str, Any]) -> dict[str, float | None]:
    bid_prices = row["bid_prices"]
    bid_volumes = row["bid_volumes"]
    ask_prices = row["ask_prices"]
    ask_volumes = row["ask_volumes"]

    metrics: dict[str, float | None] = {
        "mid": row["mid_price"],
        "wallMid": None,
    }

    wall_bid = None
    wall_ask = None
    if bid_prices and bid_volumes:
        max_idx = max(range(len(bid_volumes)), key=lambda idx: abs(bid_volumes[idx]))
        wall_bid = float(bid_prices[max_idx])
    if ask_prices and ask_volumes:
        max_idx = max(range(len(ask_volumes)), key=lambda idx: abs(ask_volumes[idx]))
        wall_ask = float(ask_prices[max_idx])
    if wall_bid is not None and wall_ask is not None:
        metrics["wallMid"] = (wall_bid + wall_ask) / 2.0
    return metrics


def _build_trade_quantiles(trades: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    quantities: dict[str, list[int]] = defaultdict(list)
    for trade in trades:
        quantities[trade["symbol"]].append(abs(trade["quantity"]))
    output: dict[str, dict[str, float]] = {}
    for product, values in quantities.items():
        values = sorted(values)
        output[product] = {
            "big": float(values[max(int(0.7 * (len(values) - 1)), 0)]) if values else float("inf"),
        }
    return output


def _build_future_wall_mid_lookup(
    product_books: dict[str, list[dict[str, Any]]],
    horizon: int,
) -> dict[tuple[str, int], float | None]:
    lookup: dict[tuple[str, int], float | None] = {}
    for product, series in product_books.items():
        for idx, point in enumerate(series):
            target_idx = min(idx + horizon, len(series) - 1)
            lookup[(product, point["ts"])] = series[target_idx]["wallMid"]
    return lookup


def _trade_to_participant_events(
    trade: dict[str, Any],
    book_row: dict[str, Any] | None,
    quantiles: dict[str, float],
    future_wall_mid: float | None,
    layer: str = "raw",
) -> list[dict[str, Any]]:
    direction = _infer_aggressor_direction(trade, book_row)
    price = float(trade["price"])
    quantity = int(trade["quantity"])
    events: list[dict[str, Any]] = []

    if direction == "buy":
        events.append(
            _make_participant_event(
                trade=trade,
                participant=trade["buyer"] or "ANON_BUYER",
                role="taker",
                side="buy",
                group=_classify_participant_group(
                    role="taker",
                    side="buy",
                    quantity=quantity,
                    price=price,
                    baseline=_derive_book_metrics(book_row)["wallMid"] if book_row else None,
                    future_baseline=future_wall_mid,
                    big_threshold=quantiles["big"],
                ),
                layer=layer,
            )
        )
        events.append(
            _make_participant_event(
                trade=trade,
                participant=trade["seller"] or "ANON_SELLER",
                role="maker",
                side="sell",
                group="M",
                layer=layer,
            )
        )
        return events

    if direction == "sell":
        events.append(
            _make_participant_event(
                trade=trade,
                participant=trade["buyer"] or "ANON_BUYER",
                role="maker",
                side="buy",
                group="M",
                layer=layer,
            )
        )
        events.append(
            _make_participant_event(
                trade=trade,
                participant=trade["seller"] or "ANON_SELLER",
                role="taker",
                side="sell",
                group=_classify_participant_group(
                    role="taker",
                    side="sell",
                    quantity=quantity,
                    price=price,
                    baseline=_derive_book_metrics(book_row)["wallMid"] if book_row else None,
                    future_baseline=future_wall_mid,
                    big_threshold=quantiles["big"],
                ),
                layer=layer,
            )
        )
        return events

    buyer_group = "B" if quantity >= quantiles["big"] else "S"
    seller_group = "B" if quantity >= quantiles["big"] else "S"
    events.append(
        _make_participant_event(
            trade=trade,
            participant=trade["buyer"] or "ANON_BUYER",
            role="unknown",
            side="buy",
            group=buyer_group,
            layer=layer,
        )
    )
    events.append(
        _make_participant_event(
            trade=trade,
            participant=trade["seller"] or "ANON_SELLER",
            role="unknown",
            side="sell",
            group=seller_group,
            layer=layer,
        )
    )
    return events


def _own_fill_to_event(trade: dict[str, Any], book_row: dict[str, Any] | None) -> dict[str, Any]:
    side = "buy" if trade["buyer"] == "SUBMISSION" else "sell"
    return {
        "ts": trade["timestamp"],
        "price": float(trade["price"]),
        "quantity": int(trade["quantity"]),
        "participant": "SUBMISSION",
        "counterparty": trade["seller"] if side == "buy" else trade["buyer"],
        "role": "own",
        "side": side,
        "group": "F",
        "layer": "own",
        "symbol": trade["symbol"],
        "source": trade["source"],
        "mid": book_row["mid_price"] if book_row else None,
    }


def _build_submission_fill_events(
    own_fills: list[dict[str, Any]],
    activity_lookup: dict[tuple[str, int], dict[str, Any]],
    reconstructions: dict[tuple[str, int], dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    output: dict[str, list[dict[str, Any]]] = defaultdict(list)
    grouped_fills: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for trade in own_fills:
        grouped_fills[(trade["symbol"], trade["timestamp"])].append(trade)

    for key, fills in grouped_fills.items():
        product, timestamp = key
        book_row = activity_lookup.get(key)
        reconstruction = reconstructions.get(key, {})
        execution_events = [
            {
                "side": event["side"],
                "price": float(event["price"]),
                "remaining": int(event["quantity"]),
                "source": event["source"],
            }
            for event in reconstruction.get("executionEvents", [])
        ]

        for trade in fills:
            event = _own_fill_to_event(trade, book_row)
            source = _match_fill_source(event, execution_events)
            event["fillSource"] = source
            event["fillType"] = "take" if source == "book" else "make"
            output[product].append(event)
    return output


def _match_fill_source(fill_event: dict[str, Any], execution_events: list[dict[str, Any]]) -> str:
    side = fill_event["side"]
    price = float(fill_event["price"])
    quantity = int(fill_event["quantity"])

    exact = [
        event
        for event in execution_events
        if event["remaining"] >= quantity and event["side"] == side and event["price"] == price
    ]
    if exact:
        chosen = exact[0]
        chosen["remaining"] -= quantity
        return str(chosen["source"])

    same_side = [event for event in execution_events if event["remaining"] >= quantity and event["side"] == side]
    if same_side:
        sources = {event["source"] for event in same_side}
        if len(sources) == 1:
            chosen = same_side[0]
            chosen["remaining"] -= quantity
            return str(chosen["source"])

    available = [event for event in execution_events if event["remaining"] > 0]
    if available:
        sources = {event["source"] for event in available}
        if len(sources) == 1:
            chosen = available[0]
            chosen["remaining"] = max(0, chosen["remaining"] - quantity)
            return str(chosen["source"])

    return "unknown"


def _trade_to_anonymous_trade_event(
    trade: dict[str, Any],
    book_row: dict[str, Any] | None,
    quantiles: dict[str, float],
    future_wall_mid: float | None,
    layer: str = "raw",
) -> dict[str, Any]:
    direction = _infer_aggressor_direction(trade, book_row)
    price = float(trade["price"])
    quantity = int(trade["quantity"])
    informed = False
    if direction in {"buy", "sell"}:
        informed = (
            _classify_participant_group(
                role="taker",
                side=direction,
                quantity=quantity,
                price=price,
                baseline=_derive_book_metrics(book_row)["wallMid"] if book_row else None,
                future_baseline=future_wall_mid,
                big_threshold=quantiles["big"],
            )
            == "I"
        )
    return {
        "ts": trade["timestamp"],
        "price": price,
        "quantity": quantity,
        "symbol": trade["symbol"],
        "source": trade["source"],
        "layer": layer,
        "aggressor": direction,
        "informed": informed,
    }


def _make_participant_event(
    trade: dict[str, Any],
    participant: str,
    role: str,
    side: str,
    group: str,
    layer: str,
) -> dict[str, Any]:
    return {
        "ts": trade["timestamp"],
        "price": float(trade["price"]),
        "quantity": int(trade["quantity"]),
        "participant": participant,
        "counterparty": trade["seller"] if side == "buy" else trade["buyer"],
        "role": role,
        "side": side,
        "group": group,
        "layer": layer,
        "symbol": trade["symbol"],
        "source": trade["source"],
    }


def _infer_aggressor_direction(trade: dict[str, Any], book_row: dict[str, Any] | None) -> str:
    if book_row is None:
        return "unknown"
    bid_prices = book_row["bid_prices"]
    ask_prices = book_row["ask_prices"]
    price = float(trade["price"])
    if ask_prices and price >= ask_prices[0]:
        return "buy"
    if bid_prices and price <= bid_prices[0]:
        return "sell"
    mid = book_row["mid_price"]
    if mid is not None:
        if price > mid:
            return "buy"
        if price < mid:
            return "sell"
    return "unknown"


def _classify_participant_group(
    role: str,
    side: str,
    quantity: int,
    price: float,
    baseline: float | None,
    future_baseline: float | None,
    big_threshold: float,
) -> str:
    if role == "maker":
        return "M"
    if baseline is not None and future_baseline is not None:
        direction = 1.0 if side == "buy" else -1.0
        if (future_baseline - baseline) * direction > 0:
            return "I"
    return "B" if quantity >= big_threshold else "S"


def _summarize_participants(
    participant_events_by_product: dict[str, list[dict[str, Any]]]
) -> dict[str, list[dict[str, Any]]]:
    output: dict[str, list[dict[str, Any]]] = {}
    for product, events in participant_events_by_product.items():
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for event in events:
            grouped[event["participant"]].append(event)

        rows = []
        for participant, items in grouped.items():
            groups = Counter(item["group"] for item in items)
            rows.append(
                {
                    "participant": participant,
                    "primaryGroup": groups.most_common(1)[0][0],
                    "count": len(items),
                    "avgQuantity": sum(abs(item["quantity"]) for item in items) / len(items),
                }
            )
        output[product] = sorted(
            rows,
            key=lambda row: (
                0 if row["participant"] == "SUBMISSION" else 1,
                -row["count"],
                row["participant"],
            ),
        )
    return output


def _reconstruct_order_flow(
    products: list[str],
    timestamps: list[int],
    product_orders: dict[str, list[dict[str, Any]]],
    activity_lookup: dict[tuple[str, int], dict[str, Any]],
    raw_market_trades: list[dict[str, Any]],
    direct_own_fills: list[dict[str, Any]],
    parsed_logs: dict[int, dict[str, Any]],
) -> dict[tuple[str, int], dict[str, Any]]:
    output: dict[tuple[str, int], dict[str, Any]] = {}
    market_by_key: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for trade in raw_market_trades:
        market_by_key[(trade["symbol"], trade["timestamp"])].append(trade)

    own_fills_by_key: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for trade in direct_own_fills:
        own_fills_by_key[(trade["symbol"], trade["timestamp"])].append(trade)

    orders_by_key: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for product, rows in product_orders.items():
        for row in rows:
            orders_by_key[(product, row["ts"])].append(row)

    for product in products:
        running_position = 0
        for ts in timestamps:
            log_row = parsed_logs.get(ts)
            if log_row and log_row.get("parsedLambda") and product in log_row["parsedLambda"]["positions"]:
                running_position = int(log_row["parsedLambda"]["positions"][product])

            orders = orders_by_key.get((product, ts), [])
            if not orders:
                continue

            activity = activity_lookup.get((product, ts))
            if activity is None:
                continue

            reconstruction = _simulate_product_timestamp(
                product=product,
                timestamp=ts,
                activity=activity,
                orders=orders,
                raw_market_trades=market_by_key.get((product, ts), []),
                pre_position=running_position,
                direct_own_fills=own_fills_by_key.get((product, ts), []),
            )
            output[(product, ts)] = reconstruction

    return output


def _simulate_product_timestamp(
    product: str,
    timestamp: int,
    activity: dict[str, Any],
    orders: list[dict[str, Any]],
    raw_market_trades: list[dict[str, Any]],
    pre_position: int,
    direct_own_fills: list[dict[str, Any]],
) -> dict[str, Any]:
    order_states = [
        {
            "id": f"{product}:{timestamp}:{idx}",
            "ts": timestamp,
            "symbol": product,
            "price": int(order["price"]),
            "quantity": int(order["quantity"]),
            "submittedQuantity": int(order["quantity"]),
            "remaining": abs(int(order["quantity"])),
            "side": "buy" if int(order["quantity"]) > 0 else "sell",
            "intent": _classify_order_intent(order, activity),
            "clippedQuantity": 0,
            "status": "submitted",
        }
        for idx, order in enumerate(orders)
    ]

    limit_actions = _apply_limit_reconstruction(product, order_states, pre_position)
    book_buy = {int(price): int(volume) for price, volume in zip(activity["bid_prices"], activity["bid_volumes"])}
    book_sell = {int(price): -int(volume) for price, volume in zip(activity["ask_prices"], activity["ask_volumes"])}
    market_pool = [
        {
            "price": int(trade["price"]),
            "quantity": int(trade["quantity"]),
            "buyer": trade["buyer"],
            "seller": trade["seller"],
            "buyRemaining": int(trade["quantity"]),
            "sellRemaining": int(trade["quantity"]),
        }
        for trade in raw_market_trades
    ]

    events: list[dict[str, Any]] = []

    for order in order_states:
        if order["remaining"] <= 0:
            continue
        if order["side"] == "buy":
            for price in sorted([level for level in book_sell if level <= order["price"]]):
                volume = min(order["remaining"], abs(book_sell[price]))
                if volume <= 0:
                    continue
                events.append(
                    {
                        "orderId": order["id"],
                        "source": "book",
                        "side": "buy",
                        "price": price,
                        "quantity": volume,
                        "counterparty": "",
                    }
                )
                book_sell[price] += volume
                if book_sell[price] == 0:
                    book_sell.pop(price)
                order["remaining"] -= volume
                if order["remaining"] == 0:
                    break
        else:
            for price in sorted([level for level in book_buy if level >= order["price"]], reverse=True):
                volume = min(order["remaining"], book_buy[price])
                if volume <= 0:
                    continue
                events.append(
                    {
                        "orderId": order["id"],
                        "source": "book",
                        "side": "sell",
                        "price": price,
                        "quantity": volume,
                        "counterparty": "",
                    }
                )
                book_buy[price] -= volume
                if book_buy[price] == 0:
                    book_buy.pop(price)
                order["remaining"] -= volume
                if order["remaining"] == 0:
                    break

    for order in sorted([item for item in order_states if item["side"] == "buy" and item["remaining"] > 0], key=lambda x: x["price"], reverse=True):
        for market_trade in market_pool:
            if market_trade["sellRemaining"] <= 0:
                continue
            if not market_trade["price"] < order["price"]:
                continue
            volume = min(order["remaining"], market_trade["sellRemaining"])
            if volume <= 0:
                continue
            events.append(
                {
                    "orderId": order["id"],
                    "source": "market",
                    "side": "buy",
                    "price": order["price"],
                    "quantity": volume,
                    "counterparty": market_trade["seller"],
                    "referencePrice": market_trade["price"],
                }
            )
            order["remaining"] -= volume
            market_trade["sellRemaining"] -= volume
            if order["remaining"] == 0:
                break

    for order in sorted([item for item in order_states if item["side"] == "sell" and item["remaining"] > 0], key=lambda x: x["price"]):
        for market_trade in market_pool:
            if market_trade["buyRemaining"] <= 0:
                continue
            if not market_trade["price"] > order["price"]:
                continue
            volume = min(order["remaining"], market_trade["buyRemaining"])
            if volume <= 0:
                continue
            events.append(
                {
                    "orderId": order["id"],
                    "source": "market",
                    "side": "sell",
                    "price": order["price"],
                    "quantity": volume,
                    "counterparty": market_trade["buyer"],
                    "referencePrice": market_trade["price"],
                }
            )
            order["remaining"] -= volume
            market_trade["buyRemaining"] -= volume
            if order["remaining"] == 0:
                break

    direct_fill_qty = sum(fill["quantity"] for fill in direct_own_fills)
    reconstructed_fill_qty = sum(event["quantity"] for event in events)
    order_lookup = {order["id"]: order for order in order_states}
    for event in events:
        order_lookup[event["orderId"]]["status"] = "partial_fill"
        order_lookup[event["orderId"]]["remaining"] = max(
            0,
            order_lookup[event["orderId"]]["remaining"],
        )
    for order in order_states:
        if order["remaining"] == 0 and order["status"] != "dropped":
            order["status"] = "filled"
        elif order["status"] == "submitted":
            order["status"] = "rested"

    return {
        "prePosition": pre_position,
        "limitActions": limit_actions,
        "orders": order_states,
        "executionEvents": events,
        "directFillQuantity": direct_fill_qty,
        "reconstructedFillQuantity": reconstructed_fill_qty,
        "validation": "match" if direct_fill_qty == reconstructed_fill_qty else "mismatch",
    }


def _apply_limit_reconstruction(
    product: str,
    order_states: list[dict[str, Any]],
    pre_position: int,
) -> list[dict[str, Any]]:
    total_long = sum(order["remaining"] for order in order_states if order["side"] == "buy")
    total_short = sum(order["remaining"] for order in order_states if order["side"] == "sell")
    limit = LIMITS.get(product, DEFAULT_LIMIT)
    exceeds = pre_position + total_long > limit or pre_position - total_short < -limit
    if not exceeds:
        return []

    actions: list[dict[str, Any]] = []
    remaining_buy = max(limit - pre_position, 0)
    remaining_sell = max(limit + pre_position, 0)

    for order in order_states:
        requested = order["remaining"]
        if order["side"] == "buy":
            allowed = min(requested, remaining_buy)
            remaining_buy -= allowed
        else:
            allowed = min(requested, remaining_sell)
            remaining_sell -= allowed
        dropped = requested - allowed
        if dropped > 0:
            order["remaining"] = allowed
            order["clippedQuantity"] = dropped
            order["status"] = "clipped"
            if allowed == 0:
                order["status"] = "dropped"
            actions.append(
                {
                    "orderId": order["id"],
                    "type": "clip",
                    "droppedQuantity": dropped,
                }
            )
    return actions


def _classify_order_intent(order: dict[str, Any], activity: dict[str, Any]) -> str:
    price = int(order["price"])
    quantity = int(order["quantity"])
    if quantity > 0:
        best_bid = activity["bid_prices"][0] if activity["bid_prices"] else None
        best_ask = activity["ask_prices"][0] if activity["ask_prices"] else None
        if best_ask is not None and price >= best_ask:
            return "cross"
        if best_bid is not None and price > best_bid:
            return "improve"
        if best_bid is not None and price == best_bid:
            return "join"
        return "rest"
    best_bid = activity["bid_prices"][0] if activity["bid_prices"] else None
    best_ask = activity["ask_prices"][0] if activity["ask_prices"] else None
    if best_bid is not None and price <= best_bid:
        return "cross"
    if best_ask is not None and price < best_ask:
        return "improve"
    if best_ask is not None and price == best_ask:
        return "join"
    return "rest"
