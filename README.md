# ethmoney OKX 均线交叉机器人（ETH-USDT-SWAP）

功能：
- 获取 OKX `ETH-USDT-SWAP` `1H` K线（默认）
- 计算 `SMA(5)` / `SMA(20)`（仅使用**已收盘**K线的收盘价）
- 所有价格统一保留小数点后两位（四舍五入）
- `SMA(5)` 上穿/下穿 `SMA(20)`：按 `OKX_DIRECTION` 执行（做多/做空/双向反手）

说明：
- 本版本**不包含 Web 面板**
- 本版本**不包含 SQLite 数据库落库**（信号/下单结果只写日志）

## 安全默认

默认 **不下单**：
- `OKX_ENABLE_TRADING=0` 时只打印信号与“将要下单”的信息
- 本版本固定使用实盘；请务必先确认策略与下单参数无误后再开启 `OKX_ENABLE_TRADING=1`

## 快速开始（Windows / PowerShell）

1) 配置环境变量（复制并修改）
- 复制 `.env.example` 为 `.env` 并填入你的 OKX API 信息
- 如果你的网络访问 OKX 会超时，可在 `.env` 配置 `OKX_PROXY`（HTTP 代理）并按需调大 `OKX_HTTP_TIMEOUT`。

2) 运行（默认每 10s 轮询一次；每次都会打印最近一根已收盘K线与 SMA 计算结果；只有发现新的已收盘K线时才会触发交易信号与下单）
```powershell
python -m ethmoney_okx_bot
```

信号出现时会额外打印“交易触发详情”（计划动作、收盘价、当前持仓、预估开仓张数、杠杆、是否真实下单）。

3) 只运行一次（用于联调）
```powershell
python -m ethmoney_okx_bot --once
```

## 常用参数

- `--once`：仅执行一次检查后退出
- `--enable-trading`：允许下单（等价于 `OKX_ENABLE_TRADING=1`）
- `--order-usdt 100`：固定下单 USDT 金额
- `--direction long|short|both`：交易方向（也可用 `OKX_DIRECTION`）
- `--leverage 5`：杠杆倍数（也可用 `OKX_LEVERAGE`）
- `--poll-seconds 10`：轮询间隔

## 重要说明

- 本项目不会修改你的 OKX 账户“持仓模式”（net/hedge）。默认用 `OKX_POS_SIDE=net` 下单。
- 启动时会自动读取账户 `posMode` 并校验 `OKX_POS_SIDE` 是否匹配；若不匹配会直接报错并给出配置建议，避免下单阶段才失败。
- 防重复交易机制：
  - 同一根已收盘K线仅处理一次（本地状态去重）
  - 同一信号生成确定性 `clOrdId`（交易所幂等）
  - 默认启用单实例锁（同一 `state.json` 只允许一个进程运行）
- 永续合约风险很高，请自行做好风控（杠杆、止损、最大亏损等）。本项目仅按你的策略执行。
