from __future__ import annotations

import argparse
import os
import re
from dataclasses import replace

from .config import load_config
from .errors import OKXError
from .trader import run_bot_forever, run_bot_once


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ethmoney-okx-bot")
    parser.add_argument("--once", action="store_true", help="仅执行一次检查后退出")
    parser.add_argument(
        "--enable-trading",
        action="store_true",
        help="允许下单（危险：请确认 API / 模拟盘配置无误）",
    )
    parser.add_argument("--order-usdt", type=str, default=None, help="固定下单 USDT 金额")
    parser.add_argument("--direction", type=str, default=None, help="交易方向：long | short | both")
    parser.add_argument("--leverage", type=int, default=None, help="杠杆倍数（整数）")
    parser.add_argument("--poll-seconds", type=int, default=None, help="轮询间隔（秒）")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    dotenv_path = ".env"

    if os.path.exists(dotenv_path):
        _load_dotenv(dotenv_path)

    if args.direction is not None:
        os.environ["OKX_DIRECTION"] = args.direction.strip().lower()
    if args.leverage is not None:
        os.environ["OKX_LEVERAGE"] = str(args.leverage)

    config = load_config()
    if args.enable_trading:
        config = replace(config, enable_trading=True)
    if args.order_usdt is not None:
        config = replace(config, order_usdt=args.order_usdt)
    if args.poll_seconds is not None:
        config = replace(config, poll_seconds=args.poll_seconds)

    if args.once:
        try:
            run_bot_once(config)
            return 0
        except (OKXError, RuntimeError) as e:
            print(f"OKX 调用失败：{e}")
            return 2

    try:
        run_bot_forever(config)
        return 0
    except (OKXError, RuntimeError) as e:
        print(f"OKX 调用失败：{e}")
        return 2


def _load_dotenv(path: str) -> None:
    inline_comment = re.compile(r"\s+#")
    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if (value.startswith("'") and value.endswith("'")) or (value.startswith('"') and value.endswith('"')):
                value = value[1:-1]
            else:
                m = inline_comment.search(value)
                if m:
                    value = value[: m.start()].rstrip()
            if key and key not in os.environ:
                os.environ[key] = value
