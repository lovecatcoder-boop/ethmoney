# Changelog

All notable changes to this project will be documented in this file.

The format is based on Keep a Changelog, and this project adheres to Semantic Versioning.

## [Unreleased]

### Removed
- 移除 Web 监控面板相关功能（`--web` / `--all` 及 Flask Web 服务）。
- 移除 SQLite 数据库落库相关功能（信号/交易事件持久化），并移除 `OKX_DB_PATH` 配置项。
- 移除手动交易相关功能与配置（CLI 参数与 `OKX_MANUAL_TRADE_*` 环境变量）。
- 移除模拟盘/实盘切换配置（固定使用实盘），并移除 `OKX_SIMULATED_TRADING`。
- 移除 `OKX_SDK` 可配置项（固定使用 `python-okx`）。

### Changed
- 日志输出进一步中文化（字段名、状态值、日志级别），提升可读性。

## [0.1.0] - 2026-03-10
### Added
- OKX `ETH-USDT-SWAP` 均线交叉交易机器人（SMA5/20，默认 `1H` K线），支持 dry-run/模拟盘、安全开关与状态落盘。
