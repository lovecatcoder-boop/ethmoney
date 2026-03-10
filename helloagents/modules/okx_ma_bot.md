# OKX 均线交叉机器人（ETH-USDT-SWAP）

实现位置：
- `src/ethmoney_okx_bot/`

核心策略：
- 使用 `1H` 已收盘K线计算 `SMA(5)` 与 `SMA(20)`
- 上穿：BUY
- 下穿：SELL
- 执行由 `OKX_DIRECTION=long|short|both` 决定

运行方式：
- `python -m ethmoney_okx_bot`（常驻轮询）
- `python -m ethmoney_okx_bot --once`（执行一次）

轮询行为：
- 默认每 `OKX_POLL_SECONDS` 秒打印一次最近一根已收盘K线（close）与 SMA 计算结果
- 仅在发现新的已收盘K线时才会触发信号执行（避免重复下单）
- 信号与下单数量计算统一使用最近一根已收盘K线的 `close`，不使用实时 ticker
- 所有价格统一保留两位小数（四舍五入）后再参与策略与日志输出
- 防重复交易：同一收盘K线本地去重 + 确定性 `clOrdId` 幂等 + 单实例锁（同一 state 仅允许运行一个进程）

关键配置：
- `.env.example` / `.env`
- `OKX_PROXY` / `OKX_HTTP_TIMEOUT`：代理与超时配置（网络受限/超时场景）
- `OKX_ENABLE_TRADING`：是否允许下单
- `OKX_DIRECTION`：交易方向（`long` 做多 / `short` 做空 / `both` 双向反手）
- `OKX_ORDER_USDT`：固定 USDT 下单金额
- `OKX_TD_MODE` / `OKX_LEVERAGE`：保证金模式与杠杆

非目标范围：
- 不提供 Web 面板/HTTP API
- 不提供 SQLite 数据库存储（信号与交易仅通过日志输出）
- 不提供手动交易模式
