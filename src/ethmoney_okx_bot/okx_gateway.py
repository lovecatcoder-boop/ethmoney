from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .config import Config
from .errors import OKXError


@dataclass(frozen=True, slots=True)
class GatewayInstrument:
    ct_val: Decimal
    lot_sz: Decimal
    min_sz: Decimal | None


class OKXGateway:
    def get_swap_instrument(self, inst_id: str) -> GatewayInstrument:  # pragma: no cover
        raise NotImplementedError

    def get_ticker(self, inst_id: str) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def get_ticker_last(self, inst_id: str) -> Decimal:  # pragma: no cover
        raise NotImplementedError

    def get_candles(self, inst_id: str, bar: str, limit: int) -> list[list[str]]:  # pragma: no cover
        raise NotImplementedError

    def get_positions(self, inst_id: str) -> list[dict[str, Any]]:  # pragma: no cover
        raise NotImplementedError

    def get_account_pos_mode(self) -> str | None:  # pragma: no cover
        raise NotImplementedError

    def set_leverage(self, inst_id: str, lever: int, mgn_mode: str, pos_side: str) -> None:  # pragma: no cover
        raise NotImplementedError

    def place_market_order(
        self,
        *,
        inst_id: str,
        td_mode: str,
        side: str,
        sz: Decimal,
        reduce_only: bool,
        pos_side: str,
        cl_ord_id: str,
    ) -> Any:  # pragma: no cover
        raise NotImplementedError


def build_gateway(config: Config) -> OKXGateway:
    return PythonOKXGateway.from_config(config)


class PythonOKXGateway(OKXGateway):
    def __init__(self, *, market: Any, public: Any, trade: Any, account: Any) -> None:
        self._market = market
        self._public = public
        self._trade = trade
        self._account = account

    @classmethod
    def from_config(cls, config: Config) -> "PythonOKXGateway":
        try:
            from okx import Account, MarketData, PublicData, Trade  # type: ignore
        except Exception as e:  # noqa: BLE001
            raise OKXError("未安装 python-okx：请先执行 pip install python-okx") from e
        try:
            import httpx
        except Exception as e:  # noqa: BLE001
            raise OKXError("缺少 httpx 依赖（python-okx 需要它）") from e

        flag = "0"
        proxy = config.proxy if config.proxy else None
        timeout = httpx.Timeout(config.http_timeout_seconds)

        market = MarketData.MarketAPI(
            api_key=config.api_key,
            api_secret_key=config.api_secret,
            passphrase=config.api_passphrase,
            flag=flag,
            domain=config.base_url,
            proxy=proxy,
        )
        public = PublicData.PublicAPI(
            api_key=config.api_key,
            api_secret_key=config.api_secret,
            passphrase=config.api_passphrase,
            flag=flag,
            domain=config.base_url,
            proxy=proxy,
        )
        trade = Trade.TradeAPI(
            api_key=config.api_key,
            api_secret_key=config.api_secret,
            passphrase=config.api_passphrase,
            flag=flag,
            domain=config.base_url,
            proxy=proxy,
        )
        account = Account.AccountAPI(
            api_key=config.api_key,
            api_secret_key=config.api_secret,
            passphrase=config.api_passphrase,
            flag=flag,
            domain=config.base_url,
            proxy=proxy,
        )
        for api in (market, public, trade, account):
            try:
                api.timeout = timeout
            except Exception:
                pass
        return cls(market=market, public=public, trade=trade, account=account)

    @staticmethod
    def _unwrap(resp: Any) -> Any:
        if isinstance(resp, dict) and str(resp.get("code")) == "0":
            return resp.get("data")
        raise OKXError(f"OKX 请求失败：{resp}")

    def _call(self, fn: Any) -> Any:
        try:
            return self._unwrap(fn())
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if "ConnectTimeout" in msg or "timed out" in msg or "Timeout" in msg:
                raise OKXError("连接 OKX 超时：请检查网络/防火墙/代理（可配置 OKX_PROXY、OKX_HTTP_TIMEOUT）") from e
            raise

    def get_swap_instrument(self, inst_id: str) -> GatewayInstrument:
        data = self._call(lambda: self._public.get_instruments(instType="SWAP", instId=inst_id))
        if not data:
            raise OKXError(f"找不到合约信息：{inst_id}")
        item = data[0]
        ct_val = Decimal(item["ctVal"])
        lot_sz = Decimal(item.get("lotSz", "1"))
        min_sz_raw = item.get("minSz")
        min_sz = Decimal(min_sz_raw) if min_sz_raw not in (None, "") else None
        return GatewayInstrument(ct_val=ct_val, lot_sz=lot_sz, min_sz=min_sz)

    def get_ticker(self, inst_id: str) -> dict[str, Any]:
        data = self._call(lambda: self._market.get_ticker(instId=inst_id))
        return data[0]

    def get_ticker_last(self, inst_id: str) -> Decimal:
        return Decimal(self.get_ticker(inst_id)["last"])

    def get_candles(self, inst_id: str, bar: str, limit: int) -> list[list[str]]:
        return self._call(lambda: self._market.get_candlesticks(instId=inst_id, bar=bar, limit=str(limit)))

    def get_positions(self, inst_id: str) -> list[dict[str, Any]]:
        return self._call(lambda: self._account.get_positions(instId=inst_id))

    def get_account_pos_mode(self) -> str | None:
        data = self._call(lambda: self._account.get_account_config())
        if not data:
            return None
        return (data[0].get("posMode") or "").strip() or None

    def set_leverage(self, inst_id: str, lever: int, mgn_mode: str, pos_side: str) -> None:
        body: dict[str, Any] = {"instId": inst_id, "lever": str(lever), "mgnMode": mgn_mode}
        if pos_side in {"long", "short"}:
            body["posSide"] = pos_side
        self._call(lambda: self._account._request_with_params("POST", "/api/v5/account/set-leverage", body))

    def place_market_order(
        self,
        *,
        inst_id: str,
        td_mode: str,
        side: str,
        sz: Decimal,
        reduce_only: bool,
        pos_side: str,
        cl_ord_id: str,
    ) -> Any:
        params: dict[str, Any] = {
            "instId": inst_id,
            "tdMode": td_mode,
            "side": side,
            "ordType": "market",
            "sz": str(sz.normalize()),
            "clOrdId": cl_ord_id,
        }
        if reduce_only:
            params["reduceOnly"] = "true"
        if pos_side in {"long", "short"}:
            params["posSide"] = pos_side
        return self._call(lambda: self._trade._request_with_params("POST", "/api/v5/trade/order", params))
