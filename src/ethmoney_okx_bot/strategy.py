from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, getcontext
from typing import Sequence

getcontext().prec = 28


@dataclass(frozen=True, slots=True)
class SmaSnapshot:
    sma_fast_prev: Decimal
    sma_slow_prev: Decimal
    sma_fast_curr: Decimal
    sma_slow_curr: Decimal


@dataclass(frozen=True, slots=True)
class Signal:
    action: str  # "BUY" | "SELL"
    sma_fast_prev: Decimal
    sma_slow_prev: Decimal
    sma_fast_curr: Decimal
    sma_slow_curr: Decimal


def sma(values: Sequence[Decimal], period: int) -> Decimal:
    if len(values) < period:
        raise ValueError("数据长度不足以计算均线")
    total = sum(values[-period:], Decimal("0"))
    return total / Decimal(period)


def compute_sma_snapshot(
    closes: Sequence[Decimal],
    fast: int,
    slow: int,
) -> SmaSnapshot | None:
    """
    计算“上一根已收盘K线 vs 当前已收盘K线”的 SMA 快慢线值。

    Args:
        closes: 已收盘K线的收盘价（按时间升序）
        fast: 快线周期（例如 5）
        slow: 慢线周期（例如 20）

    Returns:
        SmaSnapshot 或 None（K线不足）
    """
    if fast >= slow:
        raise ValueError("快线周期必须小于慢线周期")
    need = slow + 1
    if len(closes) < need:
        return None

    prev = closes[:-1]
    curr = closes

    return SmaSnapshot(
        sma_fast_prev=sma(prev, fast),
        sma_slow_prev=sma(prev, slow),
        sma_fast_curr=sma(curr, fast),
        sma_slow_curr=sma(curr, slow),
    )


def detect_sma_cross(
    closes: Sequence[Decimal],
    fast: int,
    slow: int,
) -> Signal | None:
    """
    使用“上一根已收盘K线 vs 当前已收盘K线”的 SMA 交叉判定信号。

    Args:
        closes: 已收盘K线的收盘价（按时间升序）
        fast: 快线周期（例如 5）
        slow: 慢线周期（例如 20）

    Returns:
        Signal 或 None
    """
    snap = compute_sma_snapshot(closes, fast=fast, slow=slow)
    if snap is None:
        return None

    if snap.sma_fast_prev <= snap.sma_slow_prev and snap.sma_fast_curr > snap.sma_slow_curr:
        return Signal(
            action="BUY",
            sma_fast_prev=snap.sma_fast_prev,
            sma_slow_prev=snap.sma_slow_prev,
            sma_fast_curr=snap.sma_fast_curr,
            sma_slow_curr=snap.sma_slow_curr,
        )
    if snap.sma_fast_prev >= snap.sma_slow_prev and snap.sma_fast_curr < snap.sma_slow_curr:
        return Signal(
            action="SELL",
            sma_fast_prev=snap.sma_fast_prev,
            sma_slow_prev=snap.sma_slow_prev,
            sma_fast_curr=snap.sma_fast_curr,
            sma_slow_curr=snap.sma_slow_curr,
        )
    return None
