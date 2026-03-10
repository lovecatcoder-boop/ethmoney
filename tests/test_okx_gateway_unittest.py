from __future__ import annotations

from decimal import Decimal
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from ethmoney_okx_bot.okx_gateway import PythonOKXGateway  # noqa: E402


class _FakeApi:
    def __init__(self) -> None:
        self.last_method: str | None = None
        self.last_path: str | None = None
        self.last_params: dict[str, object] | None = None

    def _request_with_params(self, method: str, path: str, params: dict[str, object]) -> dict[str, object]:
        self.last_method = method
        self.last_path = path
        self.last_params = params
        return {"code": "0", "data": [{"ordId": "1"}]}


class _FakeAccountConfigApi:
    def __init__(self, pos_mode: str | None) -> None:
        self.pos_mode = pos_mode

    def get_account_config(self) -> dict[str, object]:
        if self.pos_mode is None:
            return {"code": "0", "data": []}
        return {"code": "0", "data": [{"posMode": self.pos_mode}]}


class TestPythonOKXGateway(unittest.TestCase):
    def test_place_market_order_omits_pos_side_in_net_mode(self) -> None:
        trade = _FakeApi()
        gateway = PythonOKXGateway(market=object(), public=object(), trade=trade, account=object())

        gateway.place_market_order(
            inst_id="ETH-USDT-SWAP",
            td_mode="cross",
            side="buy",
            sz=Decimal("0.24"),
            reduce_only=False,
            pos_side="net",
            cl_ord_id="emabc123",
        )

        self.assertEqual(trade.last_path, "/api/v5/trade/order")
        assert trade.last_params is not None
        self.assertNotIn("posSide", trade.last_params)
        self.assertNotIn("reduceOnly", trade.last_params)

    def test_place_market_order_keeps_pos_side_in_long_short_mode(self) -> None:
        trade = _FakeApi()
        gateway = PythonOKXGateway(market=object(), public=object(), trade=trade, account=object())

        gateway.place_market_order(
            inst_id="ETH-USDT-SWAP",
            td_mode="cross",
            side="sell",
            sz=Decimal("1"),
            reduce_only=True,
            pos_side="long",
            cl_ord_id="emabc123",
        )

        assert trade.last_params is not None
        self.assertEqual(trade.last_params.get("posSide"), "long")
        self.assertEqual(trade.last_params.get("reduceOnly"), "true")

    def test_set_leverage_omits_pos_side_in_net_mode(self) -> None:
        account = _FakeApi()
        gateway = PythonOKXGateway(market=object(), public=object(), trade=object(), account=account)

        gateway.set_leverage(inst_id="ETH-USDT-SWAP", lever=5, mgn_mode="cross", pos_side="net")

        self.assertEqual(account.last_path, "/api/v5/account/set-leverage")
        assert account.last_params is not None
        self.assertNotIn("posSide", account.last_params)

    def test_set_leverage_keeps_pos_side_in_long_short_mode(self) -> None:
        account = _FakeApi()
        gateway = PythonOKXGateway(market=object(), public=object(), trade=object(), account=account)

        gateway.set_leverage(inst_id="ETH-USDT-SWAP", lever=5, mgn_mode="cross", pos_side="short")

        assert account.last_params is not None
        self.assertEqual(account.last_params.get("posSide"), "short")

    def test_get_account_pos_mode(self) -> None:
        account = _FakeAccountConfigApi("net_mode")
        gateway = PythonOKXGateway(market=object(), public=object(), trade=object(), account=account)
        self.assertEqual(gateway.get_account_pos_mode(), "net_mode")

    def test_get_account_pos_mode_none_when_empty(self) -> None:
        account = _FakeAccountConfigApi(None)
        gateway = PythonOKXGateway(market=object(), public=object(), trade=object(), account=account)
        self.assertIsNone(gateway.get_account_pos_mode())


if __name__ == "__main__":
    unittest.main()

