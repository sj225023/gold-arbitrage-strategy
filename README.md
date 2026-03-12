# 黄金价差套利策略 (Gold Spread Arbitrage Strategy)

[![GitHub](https://img.shields.io/badge/GitHub-sj225023%2Fgold--arbitrage--strategy-blue)](https://github.com/sj225023/gold-arbitrage-strategy)

基于 PAXGUSDT.P（Gate.io 永续合约）与 XAUUSD50（TradFi 黄金合约）的价差套利策略实现。

---

## 📖 项目概述

本策略利用两个黄金相关品种之间的价差进行统计套利：

- **PAXGUSDT.P**：Gate.io 上的 PAXG 永续合约，锚定实物黄金
- **XAUUSD50**：TradFi 黄金合约，每手 50 盎司

当两者价差偏离正常区间时，开仓套利；当价差回归均值时，平仓获利。

### 核心逻辑

```
价差 = PAXG 价格 / XAUUSD 价格（比率价差）

开空条件：价差上穿上轨 → 价差过大，预期回归，做空价差
开多条件：价差下穿下轨 → 价差过小，预期回归，做多价差
平仓条件：价差回归中线附近 → 均值回归完成，获利平仓
```

---

## 📁 项目结构

```
gold-arbitrage-strategy/
├── README.md                    # 项目主文档（本文件）
├── 行情接入与价差通道引擎_892544/
│   ├── quote_engine.py          # 行情引擎核心代码
│   ├── config.yaml              # 行情配置
│   └── README.md                # 模块说明
├── 策略信号与回测实现_922141/
│   ├── strategy.py              # 策略逻辑与信号生成
│   ├── backtest.py              # 回测入口
│   ├── trades.csv               # 回测交易记录
│   ├── equity_curve.csv         # 回测权益曲线
│   └── README.md                # 模块说明
├── 双边执行与风控配置_57d5b4/
│   ├── executor.py              # 双边执行引擎
│   ├── config.yaml              # 风控配置
│   └── README.md                # 模块说明
└── WebUI_展示与交付文档_e0fef7/
    ├── dashboard.html           # 监控面板
    └── README.md                # 模块说明
```

---

## 🚀 快速开始

### 1. 环境准备

```bash
# 克隆仓库
git clone https://github.com/sj225023/gold-arbitrage-strategy.git
cd gold-arbitrage-strategy

# 安装依赖
pip install numpy pandas pyyaml websockets
```

### 2. 运行行情引擎（Mock 模式）

```bash
cd 行情接入与价差通道引擎_892544
python3 quote_engine.py
```

输出示例：
```
[23:54:00] PAXG=3052.34 XAU=3001.12 spread=1.01707 | mid=1.01652 upper=1.01845 lower=1.01459 ATR=0.00128 | 状态: in_channel
```

### 3. 运行回测

```bash
cd 策略信号与回测实现_922141
python3 backtest.py --start 2025-01-01 --end 2025-12-31
```

输出：
- `trades.csv`：交易记录
- `equity_curve.csv`：权益曲线

### 4. 启动监控面板

```bash
cd WebUI_展示与交付文档_e0fef7
python3 -m http.server 8080
# 浏览器打开 http://localhost:8080/dashboard.html
```

---

## 📊 策略参数

### ATR 通道参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `atr_period` | ATR 计算周期 | 14 |
| `atr_multiplier` | 通道宽度倍数 | 1.5 |
| `ma_period` | 中线 MA 周期 | 20 |
| `ma_type` | MA 类型 | ema |

### 风控参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `max_position_usd` | 单边最大名义仓位 | $10,000 |
| `stop_loss_pct` | 价差止损幅度 | 0.5% |
| `max_hold_minutes` | 持仓超时自动平仓 | 60 分钟 |
| `daily_loss_limit_usd` | 每日亏损上限 | $500 |
| `commission_rate` | 手续费率（单边） | 0.04% |

---

## 🔧 信号规则

| 信号 | 触发条件 | 操作 |
|------|----------|------|
| 开空 | spread 上穿上轨 | 做空 PAXGUSDT.P / 做多 XAUUSD50 |
| 开多 | spread 下穿下轨 | 做多 PAXGUSDT.P / 做空 XAUUSD50 |
| 平仓 | spread 回归中线附近 | 平掉所有仓位 |
| 止损 | spread 触及止损线 | 强制平仓 |
| 超时 | 持仓超过阈值 | 强制平仓 |

---

## 🛡️ 风控机制

### 三重保护

1. **止损保护**：价差触及止损线自动平仓
2. **超时保护**：持仓超过最大时间自动平仓
3. **日亏损上限**：当日亏损达到上限停止交易

### 等名义双边下单

```python
# 两腿 USD 名义价值相等，价差敞口中性
paxg_qty = notional_usd / paxg_price
xauusd_lot = notional_usd / (xauusd_price × 50)
```

---

## 📈 模块详解

### 1. 行情接入与价差通道引擎

负责：
- 接入 PAXGUSDT.P 实时行情（Gate.io WebSocket）
- 接入 XAUUSD50 行情（TradFi/MT5）
- 计算价差和 ATR 通道
- 输出：spread、mid、upper、lower、atr

### 2. 策略信号与回测实现

负责：
- 基于 ATR 通道生成交易信号
- 历史数据回测
- 输出交易记录和权益曲线

### 3. 双边执行与风控配置

负责：
- 等名义双边下单
- 失败重试与降级
- 风控保护执行

### 4. WebUI 监控面板

负责：
- 实时监控价差和通道
- 显示交易状态和盈亏
- 可视化展示

---

## ⚠️ 风险披露

1. **研究原型**：本策略为研究原型，使用模拟数据回测，历史表现不代表未来收益
2. **套利风险**：实盘受流动性、滑点、延迟、对手方风险等因素影响
3. **杠杆风险**：PAXGUSDT.P 为永续合约，存在保证金追保风险
4. **数据风险**：行情源中断可能导致信号失效
5. **系统风险**：程序故障可能导致无法及时平仓

**投资有风险，入市需谨慎。本策略不构成任何投资建议。**

---

## 📋 下一步计划

1. 替换 Mock 数据为真实行情源
2. 在测试网/模拟盘验证双边执行逻辑
3. 根据实际波动率调整 ATR 参数
4. 完善日志与告警机制
5. 充分测试后再考虑切实盘

---

## 📞 联系与支持

如有问题，请在项目仓库提 Issue。

---

## 📄 许可证

MIT License

---

**最后更新**：2026-03-12
