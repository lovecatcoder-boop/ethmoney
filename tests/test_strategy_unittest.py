from __future__ import annotations

import unittest
from decimal import Decimal
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from ethmoney_okx_bot.strategy import compute_sma_snapshot, detect_sma_cross, sma


class TestSMA(unittest.TestCase):
    def test_sma_basic(self) -> None:
        values = [Decimal("1"), Decimal("2"), Decimal("3"), Decimal("4"), Decimal("5")]
        self.assertEqual(sma(values, 5), Decimal("3"))


class TestCross(unittest.TestCase):
    def test_detect_buy(self) -> None:
        closes = [Decimal(str(x)) for x in range(1, 26)]
        signal = detect_sma_cross(closes, fast=5, slow=20)
        self.assertIsNone(signal)

        closes2 = [Decimal("100")] * 20 + [Decimal("200")]
        signal2 = detect_sma_cross(closes2, fast=5, slow=20)
        self.assertIsNotNone(signal2)
        assert signal2 is not None
        self.assertEqual(signal2.action, "BUY")

    def test_detect_sell(self) -> None:
        closes = [Decimal("100")] * 20 + [Decimal("0")]
        signal = detect_sma_cross(closes, fast=5, slow=20)
        self.assertIsNotNone(signal)
        assert signal is not None
        self.assertEqual(signal.action, "SELL")

    def test_snapshot(self) -> None:
        closes = [Decimal("1")] * 21
        snap = compute_sma_snapshot(closes, fast=5, slow=20)
        self.assertIsNotNone(snap)
        assert snap is not None
        self.assertEqual(snap.sma_fast_curr, Decimal("1"))
        self.assertEqual(snap.sma_slow_curr, Decimal("1"))


if __name__ == "__main__":
    unittest.main()

