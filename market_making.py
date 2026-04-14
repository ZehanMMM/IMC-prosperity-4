import json
import math
from typing import Any, Dict, List, Tuple

from datamodel import Listing, Observation, Order, OrderDepth, ProsperityEncoder, Symbol, Trade, TradingState


class Logger:
    def __init__(self) -> None:
        self.logs = ""
        self.max_log_length = 3750

    def print(self, *objects: Any, sep: str = " ", end: str = "\n") -> None:
        self.logs += sep.join(map(str, objects)) + end

    def flush(self, state: TradingState, orders: dict[Symbol, list[Order]], conversions: int, trader_data: str) -> None:
        base_length = len(
            self.to_json(
                [
                    self.compress_state(state, ""),
                    self.compress_orders(orders),
                    conversions,
                    "",
                    "",
                ]
            )
        )

        max_item_length = (self.max_log_length - base_length) // 3

        print(
            self.to_json(
                [
                    self.compress_state(state, self.truncate(state.traderData, max_item_length)),
                    self.compress_orders(orders),
                    conversions,
                    self.truncate(trader_data, max_item_length),
                    self.truncate(self.logs, max_item_length),
                ]
            )
        )

        self.logs = ""

    def compress_state(self, state: TradingState, trader_data: str) -> list[Any]:
        return [
            state.timestamp,
            trader_data,
            self.compress_listings(state.listings),
            self.compress_order_depths(state.order_depths),
            self.compress_trades(state.own_trades),
            self.compress_trades(state.market_trades),
            state.position,
            self.compress_observations(state.observations),
        ]

    def compress_listings(self, listings: dict[Symbol, Listing]) -> list[list[Any]]:
        compressed: list[list[Any]] = []
        for listing in listings.values():
            compressed.append([listing.symbol, listing.product, listing.denomination])
        return compressed

    def compress_order_depths(self, order_depths: dict[Symbol, OrderDepth]) -> dict[Symbol, list[Any]]:
        compressed: dict[Symbol, list[Any]] = {}
        for symbol, order_depth in order_depths.items():
            compressed[symbol] = [order_depth.buy_orders, order_depth.sell_orders]
        return compressed

    def compress_trades(self, trades: dict[Symbol, list[Trade]]) -> list[list[Any]]:
        compressed: list[list[Any]] = []
        for arr in trades.values():
            for trade in arr:
                compressed.append(
                    [
                        trade.symbol,
                        trade.price,
                        trade.quantity,
                        trade.buyer,
                        trade.seller,
                        trade.timestamp,
                    ]
                )
        return compressed

    def compress_observations(self, observations: Observation) -> list[Any]:
        conversion_observations: dict[str, list[float]] = {}
        for product, observation in observations.conversionObservations.items():
            conversion_observations[product] = [
                observation.bidPrice,
                observation.askPrice,
                observation.transportFees,
                observation.exportTariff,
                observation.importTariff,
                observation.sugarPrice,
                observation.sunlightIndex,
            ]
        return [observations.plainValueObservations, conversion_observations]

    def compress_orders(self, orders: dict[Symbol, list[Order]]) -> list[list[Any]]:
        compressed: list[list[Any]] = []
        for arr in orders.values():
            for order in arr:
                compressed.append([order.symbol, order.price, order.quantity])
        return compressed

    def to_json(self, value: Any) -> str:
        return json.dumps(value, cls=ProsperityEncoder, separators=(",", ":"))

    def truncate(self, value: str, max_length: int) -> str:
        lo, hi = 0, min(len(value), max_length)
        out = ""
        while lo <= hi:
            mid = (lo + hi) // 2
            candidate = value[:mid]
            if len(candidate) < len(value):
                candidate += "..."
            encoded_candidate = json.dumps(candidate)
            if len(encoded_candidate) <= max_length:
                out = candidate
                lo = mid + 1
            else:
                hi = mid - 1
        return out


logger = Logger()


class Trader:
    EMERALDS = "EMERALDS"
    TOMATOES = "TOMATOES"

    # EMERALDS strategy parameters
    EMERALDS_FAIR_VALUE = 10000
    EMERALDS_DELTA = 7
    EMERALDS_QUOTE_SIZE = 10
    EMERALDS_POSITION_LIMIT = 80

    # TOMATOES PMM V4 parameters
    TOMATOES_POSITION_LIMIT = 80
    TOMATOES_BASE_QUOTE_SIZE = 5
    TOMATOES_EMA_ALPHA = 0.16
    TOMATOES_INVENTORY_SKEW = 0.12
    TOMATOES_SIGNAL_SHIFT_SCALE = 0.40
    TOMATOES_SIGNAL_SHIFT_CAP = 1.6
    TOMATOES_MIN_HALF_SPREAD = 6
    TOMATOES_WEAK_SIGNAL_THRESHOLD = 0.55
    TOMATOES_STRONG_SIGNAL_THRESHOLD = 1.80
    TOMATOES_VOL_WINDOW = 6
    TOMATOES_VOL_WIDEN_THRESHOLD = 1.20
    TOMATOES_INSIDE_STEP = 1
    TOMATOES_ACTIVE_THRESHOLD = 4.20
    TOMATOES_ACTIVE_SIZE = 1

    def run(self, state: TradingState) -> tuple[dict[Symbol, list[Order]], int, str]:
        memory = self._load_memory(state.traderData)
        emeralds_memory = memory.setdefault("emeralds", {})
        tomatoes_memory = memory.setdefault("tomatoes", {})

        result: dict[Symbol, list[Order]] = {}
        for product, depth in state.order_depths.items():
            position = state.position.get(product, 0) if state.position else 0
            if product == self.EMERALDS:
                result[product] = self._make_emeralds_orders(product, position, emeralds_memory, state.timestamp)
            elif product == self.TOMATOES:
                result[product] = self._make_tomatoes_orders(product, depth, position, tomatoes_memory)
            else:
                result[product] = []

        conversions = 0
        trader_data = self._dump_memory(memory)
        logger.print(f"ts={state.timestamp} products={list(result.keys())}")
        logger.flush(state, result, conversions, trader_data)
        return result, conversions, trader_data

    def _make_emeralds_orders(
        self,
        product: str,
        position: int,
        memory: Dict,
        timestamp: int,
    ) -> List[Order]:
        buy_capacity = max(0, self.EMERALDS_POSITION_LIMIT - position)
        sell_capacity = max(0, self.EMERALDS_POSITION_LIMIT + position)

        buy_price = self.EMERALDS_FAIR_VALUE - self.EMERALDS_DELTA
        sell_price = self.EMERALDS_FAIR_VALUE + self.EMERALDS_DELTA

        orders: List[Order] = []
        if buy_capacity > 0:
            buy_qty = min(self.EMERALDS_QUOTE_SIZE, buy_capacity)
            orders.append(Order(product, buy_price, buy_qty))
        if sell_capacity > 0:
            sell_qty = min(self.EMERALDS_QUOTE_SIZE, sell_capacity)
            orders.append(Order(product, sell_price, -sell_qty))

        quote_log = memory.setdefault("quote_log", [])
        quote_log.append(
            {
                "ts": timestamp,
                "pos": position,
                "buy_price": buy_price,
                "sell_price": sell_price,
                "buy_qty": max(0, min(self.EMERALDS_QUOTE_SIZE, buy_capacity)),
                "sell_qty": max(0, min(self.EMERALDS_QUOTE_SIZE, sell_capacity)),
            }
        )
        memory["quote_log"] = quote_log[-50:]
        return orders

    def _make_tomatoes_orders(
        self,
        product: str,
        depth: OrderDepth,
        position: int,
        memory: Dict,
    ) -> List[Order]:
        bids = sorted(depth.buy_orders.items(), reverse=True)
        asks = sorted(depth.sell_orders.items())
        if not bids or not asks:
            return []

        best_bid, best_bid_vol = bids[0]
        best_ask, best_ask_vol = asks[0]
        ask_vol = abs(best_ask_vol)
        mid = 0.5 * (best_bid + best_ask)
        micro = self._microprice(best_bid, best_bid_vol, best_ask, ask_vol)
        imbalance = self._imbalance(best_bid_vol, ask_vol)

        ema = float(memory.get("ema_mid", mid))
        ema = (1.0 - self.TOMATOES_EMA_ALPHA) * ema + self.TOMATOES_EMA_ALPHA * mid
        memory["ema_mid"] = ema

        prev_mid = memory.get("prev_mid")
        last_mid_change = 0.0 if prev_mid is None else mid - float(prev_mid)
        recent_changes = memory.get("recent_mid_changes")
        if not isinstance(recent_changes, list):
            recent_changes = []
        recent_changes.append(last_mid_change)
        recent_changes = recent_changes[-self.TOMATOES_VOL_WINDOW :]
        volatility = self._std(recent_changes)
        memory["recent_mid_changes"] = recent_changes
        memory["prev_mid"] = mid

        predicted_change = 5.5 * imbalance + 0.8 * (micro - mid)
        memory["last_signal"] = predicted_change

        signal_shift = max(
            -self.TOMATOES_SIGNAL_SHIFT_CAP,
            min(self.TOMATOES_SIGNAL_SHIFT_CAP, predicted_change * self.TOMATOES_SIGNAL_SHIFT_SCALE),
        )
        fair = 0.7 * ema + 0.3 * micro
        fair_adj = fair + signal_shift - position * self.TOMATOES_INVENTORY_SKEW

        spread = best_ask - best_bid
        half_spread = max(self.TOMATOES_MIN_HALF_SPREAD, math.ceil(spread / 2))
        if abs(predicted_change) < self.TOMATOES_WEAK_SIGNAL_THRESHOLD:
            half_spread += 1
        if volatility >= self.TOMATOES_VOL_WIDEN_THRESHOLD:
            half_spread += 1

        buy_target = math.floor(fair_adj - half_spread)
        sell_target = math.ceil(fair_adj + half_spread)
        if spread >= 2 * self.TOMATOES_INSIDE_STEP + 1:
            min_buy = best_bid + self.TOMATOES_INSIDE_STEP
            max_sell = best_ask - self.TOMATOES_INSIDE_STEP
        else:
            min_buy = best_bid
            max_sell = best_ask
        buy_price = max(min_buy, min(max_sell, buy_target))
        sell_price = min(max_sell, max(min_buy, sell_target))

        buy_capacity = max(0, self.TOMATOES_POSITION_LIMIT - position)
        sell_capacity = max(0, self.TOMATOES_POSITION_LIMIT + position)
        buy_size, sell_size = self._quote_sizes_tomatoes(position, predicted_change, volatility, buy_capacity, sell_capacity)

        memory["last_reservation"] = fair_adj
        memory["last_half_spread"] = half_spread
        memory["last_volatility"] = volatility

        orders: List[Order] = []
        if buy_size > 0 and buy_price < best_ask:
            orders.append(Order(product, int(buy_price), buy_size))
        if sell_size > 0 and sell_price > best_bid:
            orders.append(Order(product, int(sell_price), -sell_size))

        if predicted_change >= self.TOMATOES_ACTIVE_THRESHOLD and volatility < 1.0 and position < 20:
            qty = min(self.TOMATOES_ACTIVE_SIZE, max(0, buy_capacity - buy_size))
            if qty > 0:
                orders.append(Order(product, int(best_ask), qty))
        elif predicted_change <= -self.TOMATOES_ACTIVE_THRESHOLD and volatility < 1.0 and position > -20:
            qty = min(self.TOMATOES_ACTIVE_SIZE, max(0, sell_capacity - sell_size))
            if qty > 0:
                orders.append(Order(product, int(best_bid), -qty))

        return orders

    def _quote_sizes_tomatoes(
        self,
        position: int,
        signal: float,
        volatility: float,
        buy_capacity: int,
        sell_capacity: int,
    ) -> Tuple[int, int]:
        buy_size = self.TOMATOES_BASE_QUOTE_SIZE
        sell_size = self.TOMATOES_BASE_QUOTE_SIZE

        if abs(signal) < self.TOMATOES_WEAK_SIGNAL_THRESHOLD:
            buy_size = max(2, buy_size - 1)
            sell_size = max(2, sell_size - 1)
        elif signal > 1.0:
            buy_size += 2
            sell_size = max(1, sell_size - 1)
            if signal > self.TOMATOES_STRONG_SIGNAL_THRESHOLD:
                buy_size += 1
        elif signal < -1.0:
            sell_size += 2
            buy_size = max(1, buy_size - 1)
            if signal < -self.TOMATOES_STRONG_SIGNAL_THRESHOLD:
                sell_size += 1

        if volatility >= self.TOMATOES_VOL_WIDEN_THRESHOLD:
            buy_size = max(2, buy_size - 1)
            sell_size = max(2, sell_size - 1)

        if position >= 45:
            buy_size = 0
            sell_size += 4
        elif position >= 30:
            buy_size = max(1, buy_size // 2)
            sell_size += 2
        elif position >= 15:
            buy_size = max(1, buy_size - 1)
            sell_size += 1
        elif position <= -45:
            sell_size = 0
            buy_size += 4
        elif position <= -30:
            sell_size = max(1, sell_size // 2)
            buy_size += 2
        elif position <= -15:
            sell_size = max(1, sell_size - 1)
            buy_size += 1

        return min(buy_size, buy_capacity), min(sell_size, sell_capacity)

    @staticmethod
    def _microprice(best_bid: int, bid_vol: int, best_ask: int, ask_vol: int) -> float:
        denom = bid_vol + ask_vol
        if denom <= 0:
            return 0.5 * (best_bid + best_ask)
        return (best_ask * bid_vol + best_bid * ask_vol) / denom

    @staticmethod
    def _imbalance(bid_vol: int, ask_vol: int) -> float:
        denom = bid_vol + ask_vol
        if denom <= 0:
            return 0.0
        return (bid_vol - ask_vol) / denom

    @staticmethod
    def _std(values: List[float]) -> float:
        if len(values) <= 1:
            return 0.0
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        return variance ** 0.5

    @staticmethod
    def _load_memory(raw: str) -> Dict:
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    @staticmethod
    def _dump_memory(mem: Dict) -> str:
        try:
            return json.dumps(mem, separators=(",", ":"))
        except Exception:
            return ""
