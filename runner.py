from __future__ import annotations

from contextlib import redirect_stdout
from dataclasses import dataclass
from io import StringIO
import sys

from tqdm import tqdm

from btv2.constants import DEFAULT_LIMIT
from btv2.constants import LIMITS
from btv2.data import BacktestData
from btv2.data import read_day_data
from btv2.datamodel import ConversionObservation
from btv2.datamodel import Listing
from btv2.datamodel import Observation
from btv2.datamodel import Order
from btv2.datamodel import OrderDepth
from btv2.datamodel import Trade
from btv2.datamodel import TradingState
from btv2.file_reader import FileReader
from btv2.models import ActivityLogRow
from btv2.models import BacktestResult
from btv2.models import MarketTrade
from btv2.models import MatchMode
from btv2.models import SandboxLogRow
from btv2.models import TradeRow


@dataclass
class ReplayRunOptions:
    match_mode: MatchMode
    continue_multi_order: bool
    clip_to_limit: bool
    strict_type_check: bool
    print_output: bool
    show_progress: bool


class _TeeWriter:
    def __init__(self, writer_a, writer_b):
        self.writer_a = writer_a
        self.writer_b = writer_b

    def write(self, text: str) -> int:
        self.writer_a.write(text)
        self.writer_b.write(text)
        return len(text)

    def flush(self) -> None:
        self.writer_a.flush()
        self.writer_b.flush()


def _prepare_state(state: TradingState, data: BacktestData) -> None:
    state.listings = {}
    state.order_depths = {}
    for product in data.products:
        row = data.prices[state.timestamp][product]
        depth = OrderDepth()
        for price, volume in zip(row.bid_prices, row.bid_volumes):
            depth.buy_orders[price] = volume
        for price, volume in zip(row.ask_prices, row.ask_volumes):
            depth.sell_orders[price] = -volume
        state.order_depths[product] = depth
        state.listings[product] = Listing(product, product, 1)

    obs = data.observations.get(state.timestamp)
    if obs is None:
        state.observations = Observation({}, {})
    else:
        conv = ConversionObservation(
            bidPrice=obs.bid_price,
            askPrice=obs.ask_price,
            transportFees=obs.transport_fees,
            exportTariff=obs.export_tariff,
            importTariff=obs.import_tariff,
            sugarPrice=obs.sugar_price,
            sunlightIndex=obs.sunlight_index,
        )
        state.observations = Observation({}, {"MAGNIFICENT_MACARONS": conv})


def _type_check_orders(orders: dict[str, list[Order]]) -> None:
    for product, product_orders in orders.items():
        if not isinstance(product, str):
            raise TypeError(f"Order key {product!r} is {type(product)}")
        for order in product_orders:
            if not isinstance(order.symbol, str):
                raise TypeError(f"Order symbol has invalid type: {type(order.symbol)}")
            if not isinstance(order.price, int):
                raise TypeError(f"Order price has invalid type: {type(order.price)}")
            if not isinstance(order.quantity, int):
                raise TypeError(f"Order quantity has invalid type: {type(order.quantity)}")


def _create_activity_logs(state: TradingState, data: BacktestData, result: BacktestResult) -> None:
    for product in data.products:
        row = data.prices[state.timestamp][product]
        pnl = data.profit_loss[product]
        position = state.position.get(product, 0)
        if position != 0:
            pnl += position * row.mid_price
        columns = [
            result.day_num,
            state.timestamp,
            product,
            row.bid_prices[0] if len(row.bid_prices) > 0 else "",
            row.bid_volumes[0] if len(row.bid_volumes) > 0 else "",
            row.bid_prices[1] if len(row.bid_prices) > 1 else "",
            row.bid_volumes[1] if len(row.bid_volumes) > 1 else "",
            row.bid_prices[2] if len(row.bid_prices) > 2 else "",
            row.bid_volumes[2] if len(row.bid_volumes) > 2 else "",
            row.ask_prices[0] if len(row.ask_prices) > 0 else "",
            row.ask_volumes[0] if len(row.ask_volumes) > 0 else "",
            row.ask_prices[1] if len(row.ask_prices) > 1 else "",
            row.ask_volumes[1] if len(row.ask_volumes) > 1 else "",
            row.ask_prices[2] if len(row.ask_prices) > 2 else "",
            row.ask_volumes[2] if len(row.ask_volumes) > 2 else "",
            row.mid_price,
            pnl,
        ]
        result.activity_logs.append(ActivityLogRow(columns))


def _apply_limits(
    state: TradingState,
    data: BacktestData,
    orders: dict[str, list[Order]],
    clip_to_limit: bool,
    sandbox_row: SandboxLogRow,
) -> None:
    messages: list[str] = []
    for product in data.products:
        product_orders = orders.get(product, [])
        position = state.position.get(product, 0)
        limit = LIMITS.get(product, DEFAULT_LIMIT)

        total_long = sum(order.quantity for order in product_orders if order.quantity > 0)
        total_short = sum(-order.quantity for order in product_orders if order.quantity < 0)
        exceeds = position + total_long > limit or position - total_short < -limit
        if not exceeds:
            continue

        if not clip_to_limit:
            if product in orders:
                orders.pop(product)
            messages.append(f"Dropped all orders for {product} after limit breach (limit={limit})")
            continue

        remaining_buy = max(limit - position, 0)
        remaining_sell = max(limit + position, 0)
        clipped_orders: list[Order] = []
        dropped_qty = 0

        for order in product_orders:
            if order.quantity > 0:
                new_qty = min(order.quantity, remaining_buy)
                dropped_qty += order.quantity - new_qty
                remaining_buy -= new_qty
                if new_qty > 0:
                    clipped_orders.append(Order(order.symbol, order.price, new_qty))
            elif order.quantity < 0:
                requested = -order.quantity
                new_abs_qty = min(requested, remaining_sell)
                dropped_qty += requested - new_abs_qty
                remaining_sell -= new_abs_qty
                if new_abs_qty > 0:
                    clipped_orders.append(Order(order.symbol, order.price, -new_abs_qty))

        if clipped_orders:
            orders[product] = clipped_orders
        elif product in orders:
            orders.pop(product)

        messages.append(
            f"Clipped {product} orders to limits (limit={limit}, dropped_qty={dropped_qty})"
        )

    if messages:
        sandbox_row.sandbox_log = (sandbox_row.sandbox_log + "\n" + "\n".join(messages)).strip()


def _can_match_buy(order_price: int, trade_price: int, mode: MatchMode) -> bool:
    if mode == MatchMode.NONE:
        return False
    if mode == MatchMode.WORSE:
        return trade_price < order_price
    return trade_price <= order_price


def _can_match_sell(order_price: int, trade_price: int, mode: MatchMode) -> bool:
    if mode == MatchMode.NONE:
        return False
    if mode == MatchMode.WORSE:
        return trade_price > order_price
    return trade_price >= order_price


def _match_buy_from_depth(state: TradingState, data: BacktestData, order: Order) -> list[Trade]:
    trades: list[Trade] = []
    depth = state.order_depths[order.symbol]
    for price in sorted([p for p in depth.sell_orders.keys() if p <= order.price]):
        volume = min(order.quantity, abs(depth.sell_orders[price]))
        if volume <= 0:
            continue

        trades.append(Trade(order.symbol, price, volume, "SUBMISSION", "", state.timestamp))
        state.position[order.symbol] = state.position.get(order.symbol, 0) + volume
        data.profit_loss[order.symbol] -= price * volume

        depth.sell_orders[price] += volume
        if depth.sell_orders[price] == 0:
            depth.sell_orders.pop(price)

        order.quantity -= volume
        if order.quantity == 0:
            break
    return trades


def _match_sell_from_depth(state: TradingState, data: BacktestData, order: Order) -> list[Trade]:
    trades: list[Trade] = []
    depth = state.order_depths[order.symbol]
    for price in sorted([p for p in depth.buy_orders.keys() if p >= order.price], reverse=True):
        volume = min(abs(order.quantity), depth.buy_orders[price])
        if volume <= 0:
            continue

        trades.append(Trade(order.symbol, price, volume, "", "SUBMISSION", state.timestamp))
        state.position[order.symbol] = state.position.get(order.symbol, 0) - volume
        data.profit_loss[order.symbol] += price * volume

        depth.buy_orders[price] -= volume
        if depth.buy_orders[price] == 0:
            depth.buy_orders.pop(price)

        order.quantity += volume
        if order.quantity == 0:
            break
    return trades


def _match_buy_from_market_trades(
    state: TradingState,
    data: BacktestData,
    order: Order,
    market_trades: list[MarketTrade],
    mode: MatchMode,
) -> list[Trade]:
    trades: list[Trade] = []
    for market_trade in market_trades:
        if market_trade.sell_remaining == 0:
            continue
        if not _can_match_buy(order.price, market_trade.trade.price, mode):
            continue

        volume = min(order.quantity, market_trade.sell_remaining)
        if volume <= 0:
            continue

        trades.append(
            Trade(
                order.symbol,
                order.price,
                volume,
                "SUBMISSION",
                market_trade.trade.seller,
                state.timestamp,
            )
        )
        state.position[order.symbol] = state.position.get(order.symbol, 0) + volume
        data.profit_loss[order.symbol] -= order.price * volume

        market_trade.sell_remaining -= volume
        order.quantity -= volume
        if order.quantity == 0:
            break
    return trades


def _match_sell_from_market_trades(
    state: TradingState,
    data: BacktestData,
    order: Order,
    market_trades: list[MarketTrade],
    mode: MatchMode,
) -> list[Trade]:
    trades: list[Trade] = []
    for market_trade in market_trades:
        if market_trade.buy_remaining == 0:
            continue
        if not _can_match_sell(order.price, market_trade.trade.price, mode):
            continue

        volume = min(abs(order.quantity), market_trade.buy_remaining)
        if volume <= 0:
            continue

        trades.append(
            Trade(
                order.symbol,
                order.price,
                volume,
                market_trade.trade.buyer,
                "SUBMISSION",
                state.timestamp,
            )
        )
        state.position[order.symbol] = state.position.get(order.symbol, 0) - volume
        data.profit_loss[order.symbol] += order.price * volume

        market_trade.buy_remaining -= volume
        order.quantity += volume
        if order.quantity == 0:
            break
    return trades


def _build_market_trades_for_timestamp(data: BacktestData, timestamp: int) -> dict[str, list[MarketTrade]]:
    return {
        product: [MarketTrade(trade=t, buy_remaining=t.quantity, sell_remaining=t.quantity) for t in trades]
        for product, trades in data.trades.get(timestamp, {}).items()
    }


def _match_orders(
    state: TradingState,
    data: BacktestData,
    orders: dict[str, list[Order]],
    result: BacktestResult,
    mode: MatchMode,
    continue_multi_order: bool,
) -> None:
    market_trade_pool = _build_market_trades_for_timestamp(data, state.timestamp)

    for product, trades in market_trade_pool.items():
        for entry in trades:
            result.raw_market_trades.append(TradeRow(entry.trade))

    state.own_trades = {}
    state.market_trades = {}

    for product in data.products:
        new_trades: list[Trade] = []
        product_orders = orders.get(product, [])
        product_market_trades = market_trade_pool.get(product, [])

        # Stage 1: match against order depth
        for order in product_orders:
            if order.quantity > 0:
                new_trades.extend(_match_buy_from_depth(state, data, order))
            elif order.quantity < 0:
                new_trades.extend(_match_sell_from_depth(state, data, order))

        # Stage 2: match against market trades according to mode
        if mode != MatchMode.NONE:
            buy_orders = sorted([order for order in product_orders if order.quantity > 0], key=lambda x: x.price, reverse=True)
            for order in buy_orders:
                matched = _match_buy_from_market_trades(state, data, order, product_market_trades, mode)
                new_trades.extend(matched)
                if matched and not continue_multi_order:
                    break

            sell_orders = sorted([order for order in product_orders if order.quantity < 0], key=lambda x: x.price)
            for order in sell_orders:
                matched = _match_sell_from_market_trades(state, data, order, product_market_trades, mode)
                new_trades.extend(matched)
                if matched and not continue_multi_order:
                    break

        state.own_trades[product] = new_trades
        result.trades.extend([TradeRow(t) for t in new_trades])

    for product, product_market_trades in market_trade_pool.items():
        residual_list: list[Trade] = []
        for market_trade in product_market_trades:
            residual_qty = min(market_trade.buy_remaining, market_trade.sell_remaining)
            if residual_qty <= 0:
                continue
            residual = Trade(
                symbol=market_trade.trade.symbol,
                price=market_trade.trade.price,
                quantity=residual_qty,
                buyer=market_trade.trade.buyer,
                seller=market_trade.trade.seller,
                timestamp=state.timestamp,
            )
            residual_list.append(residual)
            result.residual_market_trades.append(TradeRow(residual))
        state.market_trades[product] = residual_list
        result.trades.extend([TradeRow(t) for t in residual_list])


def run_backtest(
    trader,
    file_reader: FileReader,
    round_num: int,
    day_num: int,
    options: ReplayRunOptions,
) -> BacktestResult:
    data = read_day_data(file_reader, round_num, day_num)
    result = BacktestResult(
        round_num=round_num,
        day_num=day_num,
        sandbox_logs=[],
        activity_logs=[],
        trades=[],
        raw_market_trades=[],
        residual_market_trades=[],
    )

    state = TradingState(
        traderData="",
        timestamp=0,
        listings={},
        order_depths={},
        own_trades={},
        market_trades={},
        position={},
        observations=Observation({}, {}),
    )

    timestamps = sorted(data.prices.keys())
    iterator = tqdm(timestamps, ascii=True) if options.show_progress else timestamps
    for timestamp in iterator:
        state.timestamp = timestamp
        _prepare_state(state, data)

        stdout = StringIO()
        if options.print_output:
            with redirect_stdout(_TeeWriter(sys.stdout, stdout)):
                orders, conversions, trader_data = trader.run(state)
        else:
            with redirect_stdout(stdout):
                orders, conversions, trader_data = trader.run(state)
        _ = conversions
        state.traderData = trader_data if isinstance(trader_data, str) else ""

        sandbox_row = SandboxLogRow(
            timestamp=timestamp,
            sandbox_log="",
            lambda_log=stdout.getvalue().rstrip(),
        )
        result.sandbox_logs.append(sandbox_row)

        if options.strict_type_check:
            _type_check_orders(orders)

        _create_activity_logs(state, data, result)
        _apply_limits(state, data, orders, options.clip_to_limit, sandbox_row)
        _match_orders(
            state=state,
            data=data,
            orders=orders,
            result=result,
            mode=options.match_mode,
            continue_multi_order=options.continue_multi_order,
        )

    return result
