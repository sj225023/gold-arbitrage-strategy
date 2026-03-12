# 黄金价差套利策略 - 完整交付文档

## 项目概述

本策略基于 PAXGUSDT.P（Gate.io 永续合约）与 XAUUSD50（TradFi 黄金合约）的价差套利机会，通过 ATR 通道识别开平仓信号，实现双边执行与风控保护。

---

## 模块目录

| 子任务 | 目录 | 核心文件 |
|--------|------|----------|
| 行情接入与价差通道引擎 | `行情接入与价差通道引擎_892544/` | `quote_engine.py`, `config.yaml` |
| 策略信号与回测实现 | `策略信号与回测实现_922141/` | `strategy.py`, `backtest.py` |
| 双边执行与风控配置 | `双边执行与风控配置_57d5b4/` | `executor.py`, `config.yaml` |
| WebUI 监控面板 | `WebUI_展示与交付文档_e0fef7/` | `dashboard.html` |

---

## 快速启动

### 1. 启动行情引擎

```bash
cd 黄金价差套利策略开发_750b87/行情接入与价差通道引擎_892544
pip install pyyaml websockets
python3 quote_engine.py  # Mock 模式，无需真实连接
```

### 2. 运行回测

```bash
cd 黄金价差套利策略开发_750b87/策略信号与回测实现_922141
pip install numpy pandas
python3 backtest.py --start 2025-01-01 --end 2025-12-31
# 输出：trades.csv, equity_curve.csv
```

### 3. 启动监控面板

```bash
cd 黄金价差套利策略开发_750b87/WebUI_展示与交付文档_e0fef7
python3 -m http.server 8080
# 浏览器打开 http://localhost:8080/dashboard.html
```

---

## 配置说明

### 行情源配置

```yaml
quotes:
  paxg:
    exchange: gateio
    symbol: PAXGUSDT.P
    type: perpetual
    timeframe: 1m
  xauusd:
    source: tradfi
    symbol: XAUUSD50
    timeframe: 1m
```

### 风控参数

```yaml
risk:
  max_position_usd: 10000
  stop_loss_pct: 0.005
  max_hold_minutes: 60
  daily_loss_limit_usd: 500
  commission_rate: 0.0004
```

---

## 信号规则

| 信号 | 触发条件 | 操作 |
|------|----------|------|
| 开空 | spread 上穿上轨 | 做空 PAXGUSDT.P / 做多 XAUUSD50 |
| 开多 | spread 下穿下轨 | 做多 PAXGUSDT.P / 做空 XAUUSD50 |
| 平仓 | spread 回归中线附近 | 平掉所有仓位 |
| 止损 | spread 触及止损线 | 强制平仓 |
| 超时 | 持仓超过阈值 | 强制平仓 |

---

## 风险披露

1. **本策略为研究原型**：使用模拟数据回测，历史表现不代表未来收益。
2. **套利风险**：实盘受流动性、滑点、延迟、对手方风险等因素影响。
3. **杠杆风险**：PAXGUSDT.P 为永续合约，存在保证金追保风险。
4. **数据风险**：行情源中断可能导致信号失效。
5. **系统风险**：程序故障可能导致无法及时平仓。

**投资有风险，入市需谨慎。本策略不构成任何投资建议。**

---

## 下一步

1. 替换 Mock 数据为真实行情源（Gate.io WebSocket + TradFi API）
2. 在测试网/模拟盘验证双边执行逻辑
3. 根据实际波动率调整 ATR 参数
4. 完善日志与告警机制
5. 充分测试后再考虑切实盘

---

## 联系与支持

如有问题，请在项目仓库提 Issue 或联系策略开发团队。
