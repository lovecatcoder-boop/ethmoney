# 项目上下文

本仓库用于实现一个 OKX 永续合约量化交易最小可运行程序（Python）。

目标功能：
- 标的：`ETH-USDT-SWAP`
- K线：`1H` K线
- 指标：`SMA(5)` 与 `SMA(20)`（使用已收盘K线）
- 信号：SMA 快线上穿慢线 → `BUY`；下穿 → `SELL`
- 执行：由 `OKX_DIRECTION` 决定（`long` / `short` / `both` 双向反手）

安全默认：
- 默认 `OKX_ENABLE_TRADING=0`（dry-run，不下单）

交易环境：
- 固定使用实盘（不提供模拟盘配置开关）

OKX 接入：
- 固定使用 `python-okx` SDK

范围说明：
- 本项目不包含 Web 面板功能
- 本项目不包含 SQLite 数据库落库功能
- 本项目不包含手动交易模式
