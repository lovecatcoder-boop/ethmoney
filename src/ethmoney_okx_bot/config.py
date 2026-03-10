from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import os


def _getenv(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value


def _getenv_bool(name: str, default: bool) -> bool:
    raw = _getenv(name)
    if raw is None:
        return default
    raw = raw.strip().lower()
    return raw in {"1", "true", "yes", "y", "on"}


def _getenv_int(name: str, default: int) -> int:
    raw = _getenv(name)
    if raw is None:
        return default
    return int(raw)


def _getenv_float(name: str, default: float) -> float:
    raw = _getenv(name)
    if raw is None:
        return default
    return float(raw)


def _normalize_direction(raw: str) -> str:
    direction = raw.strip().lower()
    if direction in {"long", "short", "both"}:
        return direction
    raise ValueError(f"OKX_DIRECTION={direction!r} 无效，仅支持 long、short 或 both")


@dataclass(frozen=True, slots=True)
class Config:
    api_key: str
    api_secret: str
    api_passphrase: str

    base_url: str
    proxy: str
    http_timeout_seconds: float
    enable_trading: bool

    inst_id: str
    bar: str
    sma_fast: int
    sma_slow: int

    direction: str
    order_usdt: str
    td_mode: str
    leverage: int
    pos_side: str

    poll_seconds: int
    state_path: str

    @property
    def order_usdt_decimal(self) -> Decimal:
        return Decimal(self.order_usdt)


def load_config() -> Config:
    api_key = _getenv("OKX_API_KEY", "") or ""
    api_secret = _getenv("OKX_API_SECRET", "") or ""
    api_passphrase = _getenv("OKX_API_PASSPHRASE", "") or ""

    return Config(
        api_key=api_key,
        api_secret=api_secret,
        api_passphrase=api_passphrase,
        base_url=_getenv("OKX_BASE_URL", "https://www.okx.com") or "https://www.okx.com",
        proxy=(_getenv("OKX_PROXY", "") or "").strip(),
        http_timeout_seconds=_getenv_float("OKX_HTTP_TIMEOUT", 15.0),
        enable_trading=_getenv_bool("OKX_ENABLE_TRADING", False),
        inst_id=_getenv("OKX_INST_ID", "ETH-USDT-SWAP") or "ETH-USDT-SWAP",
        bar=_getenv("OKX_BAR", "1H") or "1H",
        sma_fast=_getenv_int("OKX_SMA_FAST", 5),
        sma_slow=_getenv_int("OKX_SMA_SLOW", 20),
        direction=_normalize_direction(_getenv("OKX_DIRECTION", "long") or "long"),
        order_usdt=_getenv("OKX_ORDER_USDT", "50") or "50",
        td_mode=(_getenv("OKX_TD_MODE", "cross") or "cross").strip(),
        leverage=_getenv_int("OKX_LEVERAGE", 1),
        pos_side=(_getenv("OKX_POS_SIDE", "net") or "net").strip(),
        poll_seconds=_getenv_int("OKX_POLL_SECONDS", 10),
        state_path=_getenv("OKX_STATE_PATH", "./state.json") or "./state.json",
    )
