import json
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
    POSITION_LIMIT = 50
    EMERALDS_FAIR = 10000.0

    def run(self, state: TradingState) -> tuple[dict[Symbol, list[Order]], int, str]:
        result: dict[Symbol, list[Order]] = {}

        for product, depth in state.order_depths.items():
            position = state.position.get(product, 0) if state.position else 0
            if product == self.EMERALDS:
                result[product] = self._make_emeralds_orders(product, depth, position, state.timestamp)
            elif product == self.TOMATOES:
                result[product] = self._make_tomatoes_orders(product, depth, position, state.timestamp)
            else:
                result[product] = []

        trader_data = ""
        conversions = 0
        logger.flush(state, result, conversions, trader_data)
        return result, conversions, trader_data

    def _make_emeralds_orders(
        self,
        product: str,
        depth: OrderDepth,
        position: int,
        timestamp: int,
    ) -> List[Order]:
        fair = self.EMERALDS_FAIR
        bids, asks = self._copy_book(depth)
        running_position = position
        orders: List[Order] = []

        self._aggress_strictly_better_than_fair(product, fair, bids, asks, orders, running_position_holder=[running_position])
        running_position = self._position_after_orders(position, orders)
        self._flatten_inventory_at_fair_or_better(product, fair, bids, asks, orders, running_position_holder=[running_position])
        running_position = self._position_after_orders(position, orders)
        self._post_passive_quotes(product, fair, bids, asks, orders, running_position)

        logger.print(
            f"{product} ts={timestamp} fair={fair:.1f} pos={position} "
            f"best_bid={bids[0][0] if bids else 'NA'} best_ask={asks[0][0] if asks else 'NA'}"
        )
        return orders

    def _make_tomatoes_orders(
        self,
        product: str,
        depth: OrderDepth,
        position: int,
        timestamp: int,
    ) -> List[Order]:
        fair = self._wall_mid(depth)
        if fair is None:
            logger.print(f"{product} ts={timestamp} fair=NA pos={position} no_book")
            return []

        bids, asks = self._copy_book(depth)
        running_position = position
        orders: List[Order] = []

        self._aggress_strictly_better_than_fair(product, fair, bids, asks, orders, running_position_holder=[running_position])
        running_position = self._position_after_orders(position, orders)
        self._flatten_inventory_at_fair_or_better(product, fair, bids, asks, orders, running_position_holder=[running_position])
        running_position = self._position_after_orders(position, orders)
        self._post_passive_quotes(product, fair, bids, asks, orders, running_position)

        logger.print(
            f"{product} ts={timestamp} fair={fair:.1f} pos={position} "
            f"best_bid={bids[0][0] if bids else 'NA'} best_ask={asks[0][0] if asks else 'NA'}"
        )
        return orders

    def _aggress_strictly_better_than_fair(
        self,
        product: str,
        fair: float,
        bids: List[List[int]],
        asks: List[List[int]],
        orders: List[Order],
        running_position_holder: List[int],
    ) -> None:
        while True:
            progressed = False

            while bids and bids[0][0] > fair:
                price, available = bids[0]
                sell_capacity = max(0, self.POSITION_LIMIT + running_position_holder[0])
                quantity = min(available, sell_capacity)
                if quantity <= 0:
                    break
                orders.append(Order(product, price, -quantity))
                running_position_holder[0] -= quantity
                bids[0][1] -= quantity
                progressed = True
                if bids[0][1] == 0:
                    bids.pop(0)

            while asks and asks[0][0] < fair:
                price, available = asks[0]
                buy_capacity = max(0, self.POSITION_LIMIT - running_position_holder[0])
                quantity = min(available, buy_capacity)
                if quantity <= 0:
                    break
                orders.append(Order(product, price, quantity))
                running_position_holder[0] += quantity
                asks[0][1] -= quantity
                progressed = True
                if asks[0][1] == 0:
                    asks.pop(0)

            if not progressed:
                break

    def _flatten_inventory_at_fair_or_better(
        self,
        product: str,
        fair: float,
        bids: List[List[int]],
        asks: List[List[int]],
        orders: List[Order],
        running_position_holder: List[int],
    ) -> None:
        while running_position_holder[0] > 0 and bids and bids[0][0] >= fair:
            price, available = bids[0]
            quantity = min(available, running_position_holder[0])
            if quantity <= 0:
                break
            orders.append(Order(product, price, -quantity))
            running_position_holder[0] -= quantity
            bids[0][1] -= quantity
            if bids[0][1] == 0:
                bids.pop(0)

        while running_position_holder[0] < 0 and asks and asks[0][0] <= fair:
            price, available = asks[0]
            quantity = min(available, -running_position_holder[0])
            if quantity <= 0:
                break
            orders.append(Order(product, price, quantity))
            running_position_holder[0] += quantity
            asks[0][1] -= quantity
            if asks[0][1] == 0:
                asks.pop(0)

    def _post_passive_quotes(
        self,
        product: str,
        fair: float,
        bids: List[List[int]],
        asks: List[List[int]],
        orders: List[Order],
        running_position: int,
    ) -> None:
        if bids:
            best_bid = bids[0][0]
            buy_price = best_bid + 1
            if buy_price < fair:
                buy_quantity = max(0, self.POSITION_LIMIT - running_position)
                if buy_quantity > 0:
                    orders.append(Order(product, buy_price, buy_quantity))

        if asks:
            best_ask = asks[0][0]
            sell_price = best_ask - 1
            if sell_price > fair:
                sell_quantity = max(0, self.POSITION_LIMIT + running_position)
                if sell_quantity > 0:
                    orders.append(Order(product, sell_price, -sell_quantity))

    @staticmethod
    def _copy_book(depth: OrderDepth) -> Tuple[List[List[int]], List[List[int]]]:
        bids = [[int(price), int(volume)] for price, volume in sorted(depth.buy_orders.items(), reverse=True)]
        asks = [[int(price), abs(int(volume))] for price, volume in sorted(depth.sell_orders.items())]
        return bids, asks

    @staticmethod
    def _position_after_orders(start_position: int, orders: List[Order]) -> int:
        return start_position + sum(int(order.quantity) for order in orders)

    @staticmethod
    def _wall_mid(depth: OrderDepth) -> float | None:
        bid_levels = list(depth.buy_orders.items())
        ask_levels = list(depth.sell_orders.items())
        if not bid_levels or not ask_levels:
            return None

        wall_bid = max(bid_levels, key=lambda item: abs(int(item[1])))[0]
        wall_ask = max(ask_levels, key=lambda item: abs(int(item[1])))[0]
        return 0.5 * (float(wall_bid) + float(wall_ask))
