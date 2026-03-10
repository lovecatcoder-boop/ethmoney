from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP, getcontext
import hashlib
import logging
import os
import time
from typing import Any, Iterator

from .config import Config
from .okx_gateway import OKXGateway, build_gateway
from .state import BotState, load_state, save_state
from .strategy import compute_sma_snapshot, detect_sma_cross

getcontext().prec = 28

log = logging.getLogger("ethmoney_okx_bot")
PRICE_SCALE = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class Instrument:
    inst_id: str
    ct_val: Decimal
    lot_sz: Decimal
    min_sz: Decimal | None


def run_bot_forever(config: Config) -> None:
    _setup_logging()
    _validate_config(config)
    lock_path = _default_lock_path(config.state_path)
    with _single_instance_lock(lock_path):
        log.info(
            "启动：合约=%s 周期=%s 均线周期(快/慢)=(%s/%s) 方向=%s 保证金模式=%s 杠杆=%s 允许下单=%s",
            config.inst_id,
            config.bar,
            config.sma_fast,
            config.sma_slow,
            _describe_direction_mode(config.direction),
            _describe_td_mode(config.td_mode),
            config.leverage,
            _yes_no(config.enable_trading),
        )
        gateway = build_gateway(config)
        _validate_account_pos_mode_or_raise(gateway, config)
        instrument: Instrument | None = None
        state = load_state(config.state_path)

        while True:
            try:
                if instrument is None:
                    try:
                        instrument = _load_instrument(gateway, config.inst_id)
                    except Exception:  # noqa: BLE001
                        log.exception("加载合约参数失败（将继续重试；期间仅打印行情与计算结果，不交易）")
                        instrument = None
                _tick(gateway, instrument, config, state)
            except Exception:  # noqa: BLE001
                log.exception("循环异常（将继续重试）")
            finally:
                save_state(config.state_path, state)
                _sleep_poll_seconds(config.poll_seconds)


def run_bot_once(config: Config) -> None:
    _setup_logging()
    _validate_config(config)
    lock_path = _default_lock_path(config.state_path)
    with _single_instance_lock(lock_path):
        gateway = build_gateway(config)
        _validate_account_pos_mode_or_raise(gateway, config)
        instrument = _load_instrument(gateway, config.inst_id)
        state = load_state(config.state_path)
        _tick(gateway, instrument, config, state)
        save_state(config.state_path, state)


def _validate_config(config: Config) -> None:
    if config.direction not in {"long", "short", "both"}:
        raise ValueError("OKX_DIRECTION 仅支持 long、short 或 both")
    if config.direction == "both" and config.pos_side != "net":
        raise ValueError("OKX_DIRECTION=both 时只支持 OKX_POS_SIDE=net（避免与账户持仓模式冲突）")
    if config.pos_side in {"long", "short"} and config.pos_side != config.direction:
        raise ValueError("当 OKX_POS_SIDE 为 long/short 时，必须与 OKX_DIRECTION 保持一致")
    if config.leverage <= 0:
        raise ValueError("OKX_LEVERAGE 必须为正整数")


def _validate_account_pos_mode_or_raise(gateway: OKXGateway, config: Config) -> None:
    get_mode = getattr(gateway, "get_account_pos_mode", None)
    if not callable(get_mode):
        return
    try:
        pos_mode = get_mode()
    except Exception as e:  # noqa: BLE001
        log.warning("读取账户持仓模式失败，跳过模式校验：%s", e)
        return

    if pos_mode is None:
        log.warning("未读取到账户持仓模式（posMode），跳过模式校验")
        return

    log.info("账户持仓模式：账户=%s 配置持仓方向=%s", pos_mode, _describe_pos_side(config.pos_side))
    if pos_mode == "net_mode" and config.pos_side != "net":
        raise ValueError(
            f"账户持仓模式为 net_mode，但 OKX_POS_SIDE={config.pos_side!r}。请改为 OKX_POS_SIDE=net。"
        )
    if pos_mode == "long_short_mode" and config.pos_side == "net":
        raise ValueError(
            "账户持仓模式为 long_short_mode，但 OKX_POS_SIDE=net。"
            "请改为 OKX_POS_SIDE=long 或 short，并让 OKX_DIRECTION 与其一致。"
        )


def _setup_logging() -> None:
    logging.addLevelName(logging.DEBUG, "调试")
    logging.addLevelName(logging.INFO, "信息")
    logging.addLevelName(logging.WARNING, "警告")
    logging.addLevelName(logging.ERROR, "错误")
    logging.addLevelName(logging.CRITICAL, "严重")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def _load_instrument(gateway: OKXGateway, inst_id: str) -> Instrument:
    info = gateway.get_swap_instrument(inst_id)
    return Instrument(inst_id=inst_id, ct_val=info.ct_val, lot_sz=info.lot_sz, min_sz=info.min_sz)


def _tick(gateway: OKXGateway, instrument: Instrument | None, config: Config, state: BotState) -> None:
    candles = gateway.get_candles(config.inst_id, config.bar, limit=100)
    closed = _extract_closed_candles(candles)
    if len(closed) < (config.sma_slow + 1):
        log.info("已收盘K线不足：当前=%s 需要=%s（慢线周期+1）", len(closed), config.sma_slow + 1)
        return

    last_closed_ts = closed[-1]["ts"]
    last_closed_price = closed[-1]["close"]
    log.info(
        "收盘：合约=%s 周期=%s 收盘K线时间戳=%s 收盘价=%.2f",
        config.inst_id,
        config.bar,
        last_closed_ts,
        last_closed_price,
    )
    is_new_candle = state.last_seen_candle_ts != last_closed_ts
    if is_new_candle:
        state.last_seen_candle_ts = last_closed_ts

    closes = [c["close"] for c in closed]
    snap = compute_sma_snapshot(closes, fast=config.sma_fast, slow=config.sma_slow)
    if snap is None:
        log.info("均线计算失败（K线不足）：快线=%s 慢线=%s", config.sma_fast, config.sma_slow)
        return

    log.info(
        "计算：周期=%s 收盘时间戳=%s 新收盘K线=%s 均线%d(上一=%.2f 当前=%.2f) 均线%d(上一=%.2f 当前=%.2f) 快慢差(当前)=%.2f",
        config.bar,
        last_closed_ts,
        _yes_no(is_new_candle),
        config.sma_fast,
        snap.sma_fast_prev,
        snap.sma_fast_curr,
        config.sma_slow,
        snap.sma_slow_prev,
        snap.sma_slow_curr,
        (snap.sma_fast_curr - snap.sma_slow_curr),
    )

    signal = detect_sma_cross(closes, fast=config.sma_fast, slow=config.sma_slow)
    log.info("信号判定：%s", _describe_signal_for_log(signal.action) if signal is not None else "无")
    if signal is None:
        return

    if state.last_traded_candle_ts == last_closed_ts:
        log.info("交易跳过：该收盘K线信号已处理（时间戳=%s）", last_closed_ts)
        return

    _log_trade_trigger_detail(
        gateway=gateway,
        instrument=instrument,
        config=config,
        last_closed_ts=last_closed_ts,
        close_price=last_closed_price,
        signal_action=signal.action,
        sma_fast_prev=signal.sma_fast_prev,
        sma_fast_curr=signal.sma_fast_curr,
        sma_slow_prev=signal.sma_slow_prev,
        sma_slow_curr=signal.sma_slow_curr,
    )

    if instrument is None:
        log.warning("缺少合约参数（面值ctVal/步进lotSz），跳过交易（将继续重试加载；下次轮询再尝试）")
        return

    if not config.enable_trading:
        log.warning("未开启下单（OKX_ENABLE_TRADING=0），仅打印不下单；已标记该信号为已处理，避免重复触发")
        state.last_traded_candle_ts = last_closed_ts
        return

    _execute_signal(
        gateway,
        instrument,
        config,
        close_price=last_closed_price,
        signal_action=signal.action,
        signal_ts=last_closed_ts,
    )
    state.last_traded_candle_ts = last_closed_ts


def _execute_signal(
    gateway: OKXGateway,
    instrument: Instrument,
    config: Config,
    close_price: Decimal,
    signal_action: str,
    signal_ts: str,
) -> None:
    trade_ref = _build_trade_ref(config.inst_id, signal_ts, signal_action)
    if config.direction == "long":
        if signal_action == "BUY":
            _open_long(gateway, instrument, config, close_price, trade_ref=trade_ref)
        else:
            _close_long(gateway, instrument, config, trade_ref=trade_ref)
        return

    if config.direction == "both":
        if signal_action == "BUY":
            _flip_to_long(gateway, instrument, config, close_price, trade_ref=trade_ref)
        else:
            _flip_to_short(gateway, instrument, config, close_price, trade_ref=trade_ref)
        return

    if signal_action == "BUY":
        _close_short(gateway, instrument, config, trade_ref=trade_ref)
    else:
        _open_short(gateway, instrument, config, close_price, trade_ref=trade_ref)


def _open_long(
    gateway: OKXGateway,
    instrument: Instrument,
    config: Config,
    close_price: Decimal,
    *,
    trade_ref: str,
    allow_opposite: bool = False,
) -> None:
    pos = _get_position(gateway, config.inst_id)
    if pos > Decimal("0"):
        log.info("已有多仓，跳过开多：持仓=%s", pos)
        return
    if pos < Decimal("0") and not allow_opposite:
        log.warning("当前为净空仓，机器人不会自动反手，请先手动平仓：持仓=%s", pos)
        return

    sz = _calc_contracts_for_usdt(config.order_usdt_decimal, close_price, instrument)
    if sz <= Decimal("0"):
        log.warning("下单张数为0，跳过：下单金额(USDT)=%s 收盘价=%s", config.order_usdt, close_price)
        return

    log.info("准备开多：张数=%s 保证金模式=%s 杠杆=%s", sz, _describe_td_mode(config.td_mode), config.leverage)
    if not config.enable_trading:
        log.warning("未开启下单（OKX_ENABLE_TRADING=0），不下单")
        return

    _set_leverage_if_possible(gateway, config, mgn_mode=config.td_mode)
    _place_market_order(
        gateway,
        inst_id=config.inst_id,
        td_mode=config.td_mode,
        side="buy",
        sz=sz,
        reduce_only=False,
        pos_side=config.pos_side,
        trade_ref=trade_ref,
        order_tag="open_long",
    )


def _close_long(gateway: OKXGateway, instrument: Instrument, config: Config, *, trade_ref: str) -> None:
    pos = _get_position(gateway, config.inst_id)
    if pos <= Decimal("0"):
        if pos < Decimal("0"):
            log.info("当前为净空仓，跳过平多：持仓=%s", pos)
        else:
            log.info("无多仓，跳过平多：持仓=%s", pos)
        return

    sz = _floor_to_step(pos.copy_abs(), instrument.lot_sz)
    log.info("准备平多：张数=%s 只减仓=%s", sz, "是")
    if not config.enable_trading:
        log.warning("未开启下单（OKX_ENABLE_TRADING=0），不下单")
        return

    _place_market_order(
        gateway,
        inst_id=config.inst_id,
        td_mode=config.td_mode,
        side="sell",
        sz=sz,
        reduce_only=True,
        pos_side=config.pos_side,
        trade_ref=trade_ref,
        order_tag="close_long",
    )


def _open_short(
    gateway: OKXGateway,
    instrument: Instrument,
    config: Config,
    close_price: Decimal,
    *,
    trade_ref: str,
    allow_opposite: bool = False,
) -> None:
    pos = _get_position(gateway, config.inst_id)
    if pos < Decimal("0"):
        log.info("已有空仓，跳过开空：持仓=%s", pos)
        return
    if pos > Decimal("0") and not allow_opposite:
        log.warning("当前为净多仓，机器人不会自动反手，请先手动平仓：持仓=%s", pos)
        return

    sz = _calc_contracts_for_usdt(config.order_usdt_decimal, close_price, instrument)
    if sz <= Decimal("0"):
        log.warning("下单张数为0，跳过：下单金额(USDT)=%s 收盘价=%s", config.order_usdt, close_price)
        return

    log.info("准备开空：张数=%s 保证金模式=%s 杠杆=%s", sz, _describe_td_mode(config.td_mode), config.leverage)
    if not config.enable_trading:
        log.warning("未开启下单（OKX_ENABLE_TRADING=0），不下单")
        return

    _set_leverage_if_possible(gateway, config, mgn_mode=config.td_mode)
    _place_market_order(
        gateway,
        inst_id=config.inst_id,
        td_mode=config.td_mode,
        side="sell",
        sz=sz,
        reduce_only=False,
        pos_side=config.pos_side,
        trade_ref=trade_ref,
        order_tag="open_short",
    )


def _close_short(gateway: OKXGateway, instrument: Instrument, config: Config, *, trade_ref: str) -> None:
    pos = _get_position(gateway, config.inst_id)
    if pos >= Decimal("0"):
        if pos > Decimal("0"):
            log.info("当前为净多仓，跳过平空：持仓=%s", pos)
        else:
            log.info("无空仓，跳过平空：持仓=%s", pos)
        return

    sz = _floor_to_step(pos.copy_abs(), instrument.lot_sz)
    log.info("准备平空：张数=%s 只减仓=%s", sz, "是")
    if not config.enable_trading:
        log.warning("未开启下单（OKX_ENABLE_TRADING=0），不下单")
        return

    _place_market_order(
        gateway,
        inst_id=config.inst_id,
        td_mode=config.td_mode,
        side="buy",
        sz=sz,
        reduce_only=True,
        pos_side=config.pos_side,
        trade_ref=trade_ref,
        order_tag="close_short",
    )


def _flip_to_long(
    gateway: OKXGateway,
    instrument: Instrument,
    config: Config,
    close_price: Decimal,
    *,
    trade_ref: str,
) -> None:
    pos = _get_position(gateway, config.inst_id)
    if pos > Decimal("0"):
        log.info("已是多仓，跳过反手：持仓=%s", pos)
        return
    if pos < Decimal("0"):
        log.info("金叉反手：先平空再开多：持仓=%s", pos)
        _close_short(gateway, instrument, config, trade_ref=trade_ref)
    _open_long(gateway, instrument, config, close_price, trade_ref=trade_ref, allow_opposite=True)


def _flip_to_short(
    gateway: OKXGateway,
    instrument: Instrument,
    config: Config,
    close_price: Decimal,
    *,
    trade_ref: str,
) -> None:
    pos = _get_position(gateway, config.inst_id)
    if pos < Decimal("0"):
        log.info("已是空仓，跳过反手：持仓=%s", pos)
        return
    if pos > Decimal("0"):
        log.info("死叉反手：先平多再开空：持仓=%s", pos)
        _close_long(gateway, instrument, config, trade_ref=trade_ref)
    _open_short(gateway, instrument, config, close_price, trade_ref=trade_ref, allow_opposite=True)


def _set_leverage_if_possible(gateway: OKXGateway, config: Config, mgn_mode: str) -> None:
    try:
        gateway.set_leverage(config.inst_id, lever=config.leverage, mgn_mode=mgn_mode, pos_side=config.pos_side)
    except Exception:  # noqa: BLE001
        log.exception("设置杠杆失败（将继续尝试下单）")


def _place_market_order(
    gateway: OKXGateway,
    *,
    inst_id: str,
    td_mode: str,
    side: str,
    sz: Decimal,
    reduce_only: bool,
    pos_side: str,
    trade_ref: str,
    order_tag: str,
) -> None:
    cl_ord_id = _build_cl_ord_id(
        trade_ref=trade_ref,
        order_tag=order_tag,
        side=side,
        reduce_only=reduce_only,
        pos_side=pos_side,
    )
    data = gateway.place_market_order(
        inst_id=inst_id,
        td_mode=td_mode,
        side=side,
        sz=sz,
        reduce_only=reduce_only,
        pos_side=pos_side,
        cl_ord_id=cl_ord_id,
    )
    ord_id, s_code, s_msg = _extract_order_receipt_fields(data)
    log.info(
        "下单回执摘要：订单号=%s 状态码=%s 状态信息=%s",
        ord_id if ord_id is not None else "无",
        s_code if s_code is not None else "无",
        s_msg if s_msg is not None else "无",
    )
    log.info(
        "下单回执：合约=%s 买卖方向=%s 张数=%s 只减仓=%s 持仓方向=%s 客户订单号=%s 返回=%s",
        inst_id,
        _describe_side(side),
        sz,
        _yes_no(reduce_only),
        _describe_pos_side(pos_side),
        cl_ord_id,
        data,
    )


def _extract_order_receipt_fields(resp: Any) -> tuple[str | None, str | None, str | None]:
    def _pick(item: dict[str, Any], primary: str, secondary: str) -> Any:
        if primary in item:
            return item[primary]
        if secondary in item:
            return item[secondary]
        return None

    candidates: list[dict[str, Any]] = []
    if isinstance(resp, dict):
        candidates.append(resp)
        data = resp.get("data")
        if isinstance(data, dict):
            candidates.append(data)
        elif isinstance(data, list):
            candidates.extend([item for item in data if isinstance(item, dict)])
    elif isinstance(resp, list):
        candidates.extend([item for item in resp if isinstance(item, dict)])

    for item in candidates:
        ord_id = _pick(item, "ordId", "orderId")
        s_code = _pick(item, "sCode", "code")
        s_msg = _pick(item, "sMsg", "msg")
        if ord_id is not None:
            return (
                str(ord_id),
                str(s_code) if s_code is not None else None,
                str(s_msg) if s_msg is not None else None,
            )

    for item in candidates:
        ord_id = _pick(item, "ordId", "orderId")
        s_code = _pick(item, "sCode", "code")
        s_msg = _pick(item, "sMsg", "msg")
        if s_code is not None or s_msg is not None or ord_id is not None:
            return (
                str(ord_id) if ord_id is not None else None,
                str(s_code) if s_code is not None else None,
                str(s_msg) if s_msg is not None else None,
            )
    return (None, None, None)


def _build_trade_ref(inst_id: str, signal_ts: str, signal_action: str) -> str:
    return f"{inst_id}|{signal_ts}|{signal_action}"


def _build_cl_ord_id(*, trade_ref: str, order_tag: str, side: str, reduce_only: bool, pos_side: str) -> str:
    """生成确定性的订单ID，用于交易所幂等（同一信号重复提交由交易所去重）。

    Returns:
        仅包含字母数字、长度不超过 32 的 clOrdId。
    """
    base = f"{trade_ref}|{order_tag}|{side}|{1 if reduce_only else 0}|{pos_side}"
    digest = hashlib.sha256(base.encode("utf-8")).hexdigest()[:30]
    return f"em{digest}"


def _get_position(gateway: OKXGateway, inst_id: str) -> Decimal:
    try:
        rows = gateway.get_positions(inst_id)
    except Exception:
        log.exception("读取持仓失败，按 0 处理")
        return Decimal("0")
    if not rows:
        return Decimal("0")
    first = rows[0]
    raw = first.get("pos")
    if raw in (None, ""):
        return Decimal("0")
    try:
        return Decimal(str(raw))
    except Exception:
        return Decimal("0")


def _calc_contracts_for_usdt(order_usdt: Decimal, close_price: Decimal, instrument: Instrument) -> Decimal:
    if close_price <= Decimal("0") or instrument.ct_val <= Decimal("0"):
        return Decimal("0")
    notional_per_contract = close_price * instrument.ct_val
    raw = (order_usdt / notional_per_contract) if notional_per_contract > Decimal("0") else Decimal("0")
    sz = _floor_to_step(raw, instrument.lot_sz)
    if instrument.min_sz is not None and sz < instrument.min_sz:
        return Decimal("0")
    return sz


def _floor_to_step(value: Decimal, step: Decimal) -> Decimal:
    if step <= Decimal("0"):
        return Decimal("0")
    q = (value / step).to_integral_value(rounding=ROUND_DOWN)
    return (q * step).quantize(step, rounding=ROUND_DOWN)


def _extract_closed_candles(raw: list[list[str]]) -> list[dict[str, Any]]:
    parsed: list[dict[str, Any]] = []
    for row in raw:
        if len(row) < 5:
            continue
        ts = row[0]
        open_ = _round_price(Decimal(row[1]))
        high = _round_price(Decimal(row[2]))
        low = _round_price(Decimal(row[3]))
        close = _round_price(Decimal(row[4]))
        confirm = row[8] if len(row) >= 9 else None
        parsed.append({"ts": ts, "open": open_, "high": high, "low": low, "close": close, "confirm": confirm})
    parsed.reverse()
    if any(p["confirm"] is not None for p in parsed):
        return [p for p in parsed if p["confirm"] == "1"]
    if len(parsed) >= 2:
        return parsed[:-1]
    return []


def _log_trade_trigger_detail(
    *,
    gateway: OKXGateway,
    instrument: Instrument | None,
    config: Config,
    last_closed_ts: str,
    close_price: Decimal,
    signal_action: str,
    sma_fast_prev: Decimal,
    sma_fast_curr: Decimal,
    sma_slow_prev: Decimal,
    sma_slow_curr: Decimal,
) -> None:
    plan = _describe_trade_plan(config.direction, signal_action)
    pos = _get_position(gateway, config.inst_id)
    est_open_sz = (
        _calc_contracts_for_usdt(config.order_usdt_decimal, close_price, instrument) if instrument is not None else None
    )
    signal_desc = _describe_signal_for_log(signal_action)
    log.info(
        "交易触发详情：信号=%s 计划=%s 收盘K线时间戳=%s 收盘价=%.2f 当前持仓(张)=%s 预估开仓张数=%s 保证金模式=%s 杠杆=%s 持仓方向=%s 下单金额(USDT)=%s 允许下单=%s",
        signal_desc,
        plan,
        last_closed_ts,
        close_price,
        pos,
        est_open_sz if est_open_sz is not None else "未知",
        _describe_td_mode(config.td_mode),
        config.leverage,
        _describe_pos_side(config.pos_side),
        config.order_usdt,
        _yes_no(config.enable_trading),
    )
    log.info(
        "均线细节：信号=%s 收盘时间戳=%s 收盘价=%.2f 均线%d(上一=%.2f 当前=%.2f) 均线%d(上一=%.2f 当前=%.2f)",
        signal_desc,
        last_closed_ts,
        close_price,
        config.sma_fast,
        sma_fast_prev,
        sma_fast_curr,
        config.sma_slow,
        sma_slow_prev,
        sma_slow_curr,
    )


def _yes_no(value: bool) -> str:
    return "是" if bool(value) else "否"


def _describe_td_mode(td_mode: str) -> str:
    raw = (td_mode or "").strip().lower()
    if raw == "cross":
        return "全仓"
    if raw == "isolated":
        return "逐仓"
    return "未知"


def _describe_pos_side(pos_side: str) -> str:
    raw = (pos_side or "").strip().lower()
    if raw == "net":
        return "净持仓"
    if raw == "long":
        return "多头"
    if raw == "short":
        return "空头"
    return "未知"


def _describe_direction_mode(direction: str) -> str:
    raw = (direction or "").strip().lower()
    if raw == "long":
        return "只做多"
    if raw == "short":
        return "只做空"
    if raw == "both":
        return "双向反手"
    return "未知"


def _describe_signal_for_log(signal_action: str) -> str:
    raw = (signal_action or "").strip().upper()
    if raw == "BUY":
        return "上穿买入信号"
    if raw == "SELL":
        return "下穿卖出信号"
    return "未知"


def _describe_side(side: str) -> str:
    raw = (side or "").strip().lower()
    if raw == "buy":
        return "买入"
    if raw == "sell":
        return "卖出"
    return "未知"


def _describe_trade_plan(direction: str, signal_action: str) -> str:
    if direction == "long":
        return "开多" if signal_action == "BUY" else "平多"
    if direction == "short":
        return "平空" if signal_action == "BUY" else "开空"
    return "平空后开多" if signal_action == "BUY" else "平多后开空"


def _round_price(value: Decimal) -> Decimal:
    return value.quantize(PRICE_SCALE, rounding=ROUND_HALF_UP)


def _sleep_poll_seconds(seconds: int) -> None:
    time.sleep(max(1, int(seconds)))


def _default_lock_path(state_path: str) -> str:
    return f"{state_path}.lock"


@contextmanager
def _single_instance_lock(path: str) -> Iterator[None]:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    fd: int | None = None
    try:
        fd = os.open(path, flags)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        fd = None
        yield
    except FileExistsError as e:
        raise RuntimeError(f"已有实例正在运行（lock={path}）") from e
    finally:
        try:
            if fd is not None:
                os.close(fd)
        except Exception:
            pass
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass
