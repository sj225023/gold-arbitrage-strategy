# 策略信号与回测实现

黄金价差套利策略 - 信号逻辑与历史回测模块。

## 功能概述

- 基于 ATR 通道的价差套利信号：上穿上轨开空、下穿下轨开多、中线附近平仓
- 参数化配置：ATR 周期、ATR 倍数、均线周期均可调整
- 完整回测引擎：支持历史 CSV 数据或模拟数据
- 输出交易记录与权益曲线

## 目录结构

```
策略信号与回测实现_922141/
├── strategy.py       # 核心策略逻辑（信号生成、回测引擎）
├── backtest.py       # 回测入口脚本
├── trades.csv        # 回测交易记录
├── equity_curve.csv  # 回测权益曲线
└── README.md         # 本说明文档
```

## 快速开始

```bash
# 进入目录
cd /root/openclaw/workspace/tasks/黄金价差套利策略开发_750b87/策略信号与回测实现_922141

# 安装依赖
pip install numpy pandas

# 运行回测（无真实数据时自动生成模拟数据）
python3 backtest.py --start 2025-01-01 --end 2025-12-31

# 使用真实数据
# 将 paxg.csv 和 xauusd.csv 放入 ./data/ 目录
python3 backtest.py --start 2025-01-01 --end 2025-12-31 --data-dir ./data
```

## 信号规则

| 场景 | 条件 | 操作 |
|------|------|------|
| 开空 | spread 上穿上轨 | 做空 PAXGUSDT.P，做多 XAUUSD50（价差过大，预期均值回归）|
| 开多 | spread 下穿下轨 | 做多 PAXGUSDT.P，做空 XAUUSD50（价差过小，预期均值回归）|
| 平仓 | spread 回归中线附近 | 平掉所有仓位 |

## 策略参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| atr_period | ATR 计算周期 | 14 |
| atr_multiplier | 通道宽度倍数 | 1.5 |
| ma_period | 中线 MA 周期 | 20 |
| initial_capital | 初始资金 | 100,000 |
| commission_rate | 手续费率 | 0.04% |

## 核心接口

```python
from strategy import StrategyParams, compute_spread, compute_channel, generate_signals, run_backtest, compute_stats

params = StrategyParams(atr_period=14, atr_multiplier=1.5, ma_period=20)

# 计算价差
spread = compute_spread(paxg_close, xauusd_close)

# 计算通道
channel = compute_channel(spread, params)

# 生成信号
signals = generate_signals(spread, channel)

# 运行回测
trades, equity = run_backtest(spread, signals, params)

# 统计分析
stats = compute_stats(trades, equity, params)
```

## 输出说明

### trades.csv 字段
| 字段 | 说明 |
|------|------|
| entry_time | 开仓时间 |
| exit_time | 平仓时间 |
| direction | 方向（1=多/-1=空）|
| entry_price | 开仓价差 |
| exit_price | 平仓价差 |
| pnl | 盈亏（扣除手续费）|

### 核心统计
- total_trades：总交易次数
- win_rate：胜率
- total_return_pct：总收益率
- max_drawdown_pct：最大回撤
- sharpe_ratio：夏普比率

## ⚠️ 风险披露

- 本策略基于模拟数据回测，历史表现不代表未来收益
- 套利策略在实盘中受流动性、滑点、延迟等因素影响
- 任何参数组合均不保证盈利，投资有风险，入市需谨慎
