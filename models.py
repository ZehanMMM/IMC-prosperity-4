from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Any

from btv2.constants import CURRENCY
from btv2.datamodel import Trade


class MatchMode(str, Enum):
    NONE = "none"
    WORSE = "worse"
    ALL = "all"


@dataclass
class SandboxLogRow:
    timestamp: int
    sandbox_log: str
    lambda_log: str

    def with_offset(self, timestamp_offset: int) -> "SandboxLogRow":
        return SandboxLogRow(
            self.timestamp + timestamp_offset,
            self.sandbox_log,
            self.lambda_log.replace(f"[[{self.timestamp},", f"[[{self.timestamp + timestamp_offset},"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "sandboxLog": self.sandbox_log,
            "lambdaLog": self.lambda_log,
            "timestamp": self.timestamp,
        }

    def __str__(self) -> str:
        return json.dumps(self.to_dict(), indent=2) + "\n"


@dataclass
class ActivityLogRow:
    columns: list[Any]

    @property
    def timestamp(self) -> int:
        return int(self.columns[1])

    @property
    def product(self) -> str:
        return str(self.columns[2])

    @property
    def profit_loss(self) -> float:
        return float(self.columns[-1])

    def with_offset(self, timestamp_offset: int, profit_loss_offset: float) -> "ActivityLogRow":
        new_columns = self.columns[:]
        new_columns[1] = int(new_columns[1]) + timestamp_offset
        new_columns[-1] = float(new_columns[-1]) + profit_loss_offset
        return ActivityLogRow(new_columns)

    def __str__(self) -> str:
        return ";".join(map(str, self.columns))

    @staticmethod
    def header() -> str:
        return (
            "day;timestamp;product;bid_price_1;bid_volume_1;bid_price_2;bid_volume_2;bid_price_3;bid_volume_3;"
            "ask_price_1;ask_volume_1;ask_price_2;ask_volume_2;ask_price_3;ask_volume_3;mid_price;profit_and_loss"
        )


@dataclass
class TradeRow:
    trade: Trade

    @property
    def timestamp(self) -> int:
        return int(self.trade.timestamp)

    def with_offset(self, timestamp_offset: int) -> "TradeRow":
        return TradeRow(
            Trade(
                symbol=self.trade.symbol,
                price=self.trade.price,
                quantity=self.trade.quantity,
                buyer=self.trade.buyer,
                seller=self.trade.seller,
                timestamp=self.trade.timestamp + timestamp_offset,
            )
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.trade.timestamp,
            "buyer": self.trade.buyer,
            "seller": self.trade.seller,
            "symbol": self.trade.symbol,
            "currency": CURRENCY,
            "price": float(self.trade.price),
            "quantity": self.trade.quantity,
        }

    def __str__(self) -> str:
        return "  " + json.dumps(self.to_dict(), indent=2).strip()


@dataclass
class MarketTrade:
    trade: Trade
    buy_remaining: int
    sell_remaining: int


@dataclass
class BacktestResult:
    round_num: int
    day_num: int
    sandbox_logs: list[SandboxLogRow]
    activity_logs: list[ActivityLogRow]
    trades: list[TradeRow]
    raw_market_trades: list[TradeRow]
    residual_market_trades: list[TradeRow]

    def final_activities(self) -> list[ActivityLogRow]:
        if not self.activity_logs:
            return []
        last_ts = self.activity_logs[-1].timestamp
        return [row for row in self.activity_logs if row.timestamp == last_ts]

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "submissionId": str(uuid.uuid4()),
            "activitiesLog": ActivityLogRow.header() + "\n" + "\n".join(str(x) for x in self.activity_logs),
            "logs": [row.to_dict() for row in self.sandbox_logs],
            "tradeHistory": [row.to_dict() for row in self.trades],
            "rawMarketTrades": [row.to_dict() for row in self.raw_market_trades],
            "residualMarketTrades": [row.to_dict() for row in self.residual_market_trades],
        }
