from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from btv2.datamodel import Symbol
from btv2.datamodel import Trade
from btv2.file_reader import FileReader


@dataclass
class PriceRow:
    day: int
    timestamp: int
    product: Symbol
    bid_prices: list[int]
    bid_volumes: list[int]
    ask_prices: list[int]
    ask_volumes: list[int]
    mid_price: float
    profit_loss: float


@dataclass
class ObservationRow:
    timestamp: int
    bid_price: float
    ask_price: float
    transport_fees: float
    export_tariff: float
    import_tariff: float
    sugar_price: float
    sunlight_index: float


@dataclass
class BacktestData:
    round_num: int
    day_num: int
    prices: dict[int, dict[Symbol, PriceRow]]
    trades: dict[int, dict[Symbol, list[Trade]]]
    observations: dict[int, ObservationRow]
    products: list[Symbol]
    profit_loss: dict[Symbol, float]


def _parse_book_values(columns: list[str], indices: list[int]) -> list[int]:
    result: list[int] = []
    for idx in indices:
        value = columns[idx]
        if value == "":
            break
        result.append(int(value))
    return result


def _parse_observation_line(line: str) -> ObservationRow:
    delimiter = ";" if line.count(";") >= 7 else ","
    columns = line.split(delimiter)
    return ObservationRow(
        timestamp=int(columns[0]),
        bid_price=float(columns[1]),
        ask_price=float(columns[2]),
        transport_fees=float(columns[3]),
        export_tariff=float(columns[4]),
        import_tariff=float(columns[5]),
        sugar_price=float(columns[6]),
        sunlight_index=float(columns[7]),
    )


def create_backtest_data(
    round_num: int,
    day_num: int,
    prices: list[PriceRow],
    trades: list[Trade],
    observations: list[ObservationRow],
) -> BacktestData:
    prices_by_timestamp: dict[int, dict[Symbol, PriceRow]] = defaultdict(dict)
    for row in prices:
        prices_by_timestamp[row.timestamp][row.product] = row

    trades_by_timestamp: dict[int, dict[Symbol, list[Trade]]] = defaultdict(lambda: defaultdict(list))
    for trade in trades:
        trades_by_timestamp[trade.timestamp][trade.symbol].append(trade)

    products = sorted(set(row.product for row in prices))
    observations_by_timestamp = {row.timestamp: row for row in observations}

    return BacktestData(
        round_num=round_num,
        day_num=day_num,
        prices=prices_by_timestamp,
        trades=trades_by_timestamp,
        observations=observations_by_timestamp,
        products=products,
        profit_loss={product: 0.0 for product in products},
    )


def read_day_data(file_reader: FileReader, round_num: int, day_num: int) -> BacktestData:
    prices_raw = file_reader.read_text([f"round{round_num}", f"prices_round_{round_num}_day_{day_num}.csv"])
    if prices_raw is None:
        raise ValueError(f"Prices data is not available for round {round_num} day {day_num}")

    trades_raw = file_reader.read_text([f"round{round_num}", f"trades_round_{round_num}_day_{day_num}.csv"])
    observations_raw = file_reader.read_text([f"round{round_num}", f"observations_round_{round_num}_day_{day_num}.csv"])

    prices: list[PriceRow] = []
    for line in prices_raw.splitlines()[1:]:
        columns = line.split(";")
        prices.append(
            PriceRow(
                day=int(columns[0]),
                timestamp=int(columns[1]),
                product=columns[2],
                bid_prices=_parse_book_values(columns, [3, 5, 7]),
                bid_volumes=_parse_book_values(columns, [4, 6, 8]),
                ask_prices=_parse_book_values(columns, [9, 11, 13]),
                ask_volumes=_parse_book_values(columns, [10, 12, 14]),
                mid_price=float(columns[15]),
                profit_loss=float(columns[16]),
            )
        )

    trades: list[Trade] = []
    if trades_raw is not None:
        for line in trades_raw.splitlines()[1:]:
            columns = line.split(";")
            trades.append(
                Trade(
                    symbol=columns[3],
                    price=int(float(columns[5])),
                    quantity=int(columns[6]),
                    buyer=columns[1],
                    seller=columns[2],
                    timestamp=int(columns[0]),
                )
            )

    observations: list[ObservationRow] = []
    if observations_raw is not None:
        for line in observations_raw.splitlines()[1:]:
            observations.append(_parse_observation_line(line))

    return create_backtest_data(round_num, day_num, prices, trades, observations)


def list_available_days(file_reader: FileReader, round_num: int) -> list[int]:
    return file_reader.list_days(round_num)
