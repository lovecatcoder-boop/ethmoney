from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
import pathlib
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from ethmoney_okx_bot.config import Config
from ethmoney_okx_bot.state import BotState
from ethmoney_okx_bot.strategy import Signal
from ethmoney_okx_bot.trader import (
    Instrument,
    _build_cl_ord_id,
    _describe_trade_plan,
    _extract_closed_candles,
    _extract_order_receipt_fields,
    _single_instance_lock,
    _tick,
    _validate_account_pos_mode_or_raise,
)


def _make_config(
    *,
    enable_trading: bool = True,
) -> Config:
    return Config(
        api_key="",
        api_secret="",
        api_passphrase="",
        base_url="https://www.okx.com",
        proxy="",
        http_timeout_seconds=15.0,
        enable_trading=enable_trading,
        inst_id="ETH-USDT-SWAP",
        bar="1H",
        sma_fast=5,
        sma_slow=20,
        direction="both",
        order_usdt="50",
        td_mode="cross",
        leverage=1,
        pos_side="net",
        poll_seconds=10,
        state_path="./state.json",
    )


def _make_candles_desc(count: int) -> list[list[str]]:
    rows: list[list[str]] = []
    for i in range(count, 0, -1):
        rows.append([str(i), "1", "1", "1", str(i), "0", "0", "0", "1"])
    return rows


class FakeGateway:
    def __init__(self, candles: list[list[str]]) -> None:
        self._candles = candles
        self.ticker_called = False

    def get_ticker(self, inst_id: str) -> dict[str, str]:
        self.ticker_called = True
        raise AssertionError("不应在仅收盘价模式下读取实时 ticker")

    def get_candles(self, inst_id: str, bar: str, limit: int) -> list[list[str]]:
        return self._candles

    def get_positions(self, inst_id: str) -> list[dict[str, str]]:
        return []


class FakeGatewayInstrument:
    def __init__(self) -> None:
        self.ct_val = Decimal("0.01")
        self.lot_sz = Decimal("1")
        self.min_sz = Decimal("1")


class FakePosModeGateway:
    def __init__(self, pos_mode: str | None) -> None:
        self.pos_mode = pos_mode

    def get_account_pos_mode(self) -> str | None:
        return self.pos_mode


class TestTrader(unittest.TestCase):
    def test_describe_trade_plan(self) -> None:
        self.assertEqual(_describe_trade_plan("long", "BUY"), "开多")
        self.assertEqual(_describe_trade_plan("long", "SELL"), "平多")
        self.assertEqual(_describe_trade_plan("short", "BUY"), "平空")
        self.assertEqual(_describe_trade_plan("short", "SELL"), "开空")
        self.assertEqual(_describe_trade_plan("both", "BUY"), "平空后开多")
        self.assertEqual(_describe_trade_plan("both", "SELL"), "平多后开空")

    def test_tick_uses_last_closed_price_for_execution(self) -> None:
        gateway = FakeGateway(_make_candles_desc(21))
        cfg = _make_config(enable_trading=True)
        state = BotState()
        instrument = Instrument(
            inst_id=cfg.inst_id,
            ct_val=Decimal("0.01"),
            lot_sz=Decimal("1"),
            min_sz=Decimal("1"),
        )
        signal = Signal(
            action="BUY",
            sma_fast_prev=Decimal("1"),
            sma_slow_prev=Decimal("2"),
            sma_fast_curr=Decimal("3"),
            sma_slow_curr=Decimal("2"),
        )

        with (
            patch("ethmoney_okx_bot.trader.detect_sma_cross", return_value=signal),
            patch("ethmoney_okx_bot.trader._execute_signal") as mocked_execute,
        ):
            _tick(gateway, instrument, cfg, state)

        self.assertFalse(gateway.ticker_called)
        self.assertEqual(mocked_execute.call_count, 1)
        self.assertEqual(mocked_execute.call_args.kwargs["close_price"], Decimal("21.00"))
        self.assertEqual(mocked_execute.call_args.kwargs["signal_ts"], "21")
        self.assertEqual(state.last_seen_candle_ts, "21")

    def test_tick_skips_when_closed_candles_not_enough(self) -> None:
        gateway = FakeGateway(_make_candles_desc(20))
        cfg = _make_config(enable_trading=True)
        state = BotState()
        instrument = Instrument(
            inst_id=cfg.inst_id,
            ct_val=Decimal("0.01"),
            lot_sz=Decimal("1"),
            min_sz=Decimal("1"),
        )

        with patch("ethmoney_okx_bot.trader._execute_signal") as mocked_execute:
            _tick(gateway, instrument, cfg, state)

        self.assertEqual(mocked_execute.call_count, 0)
        self.assertIsNone(state.last_seen_candle_ts)
        self.assertFalse(gateway.ticker_called)

    def test_extract_closed_candles_skips_malformed_rows(self) -> None:
        raw = [
            ["bad"],
            ["20", "1", "1", "1", "20", "0", "0", "0", "1"],
            ["19", "1", "1", "1", "19", "0", "0", "0", "1"],
        ]
        closed = _extract_closed_candles(raw)
        self.assertEqual([item["ts"] for item in closed], ["19", "20"])
        self.assertEqual([item["close"] for item in closed], [Decimal("19.00"), Decimal("20.00")])

    def test_build_cl_ord_id_is_deterministic(self) -> None:
        oid1 = _build_cl_ord_id(
            trade_ref="ETH-USDT-SWAP|1700000000000|BUY",
            order_tag="open_long",
            side="buy",
            reduce_only=False,
            pos_side="net",
        )
        oid2 = _build_cl_ord_id(
            trade_ref="ETH-USDT-SWAP|1700000000000|BUY",
            order_tag="open_long",
            side="buy",
            reduce_only=False,
            pos_side="net",
        )
        oid3 = _build_cl_ord_id(
            trade_ref="ETH-USDT-SWAP|1700000000000|BUY",
            order_tag="close_short",
            side="buy",
            reduce_only=True,
            pos_side="net",
        )
        self.assertEqual(oid1, oid2)
        self.assertNotEqual(oid1, oid3)
        self.assertTrue(oid1.startswith("em"))
        self.assertTrue(oid1.isalnum())
        self.assertLessEqual(len(oid1), 32)

    def test_single_instance_lock_blocks_second_instance(self) -> None:
        lock_path = pathlib.Path(".test_single_instance.lock")
        if lock_path.exists():
            lock_path.unlink()
        try:
            with _single_instance_lock(str(lock_path)):
                with self.assertRaises(RuntimeError):
                    with _single_instance_lock(str(lock_path)):
                        pass
            self.assertFalse(lock_path.exists())
        finally:
            if lock_path.exists():
                lock_path.unlink()

    def test_extract_order_receipt_fields_from_dict_data(self) -> None:
        resp = {"code": "0", "data": [{"ordId": "123", "sCode": "0", "sMsg": ""}]}
        self.assertEqual(_extract_order_receipt_fields(resp), ("123", "0", ""))

    def test_extract_order_receipt_fields_from_list(self) -> None:
        resp = [{"orderId": "abc", "code": "0", "msg": "ok"}]
        self.assertEqual(_extract_order_receipt_fields(resp), ("abc", "0", "ok"))

    def test_validate_account_pos_mode_net_mode_mismatch(self) -> None:
        cfg = replace(_make_config(), direction="long", pos_side="long")
        with self.assertRaises(ValueError):
            _validate_account_pos_mode_or_raise(FakePosModeGateway("net_mode"), cfg)


if __name__ == "__main__":
    unittest.main()
