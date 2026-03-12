# 双边执行与风控配置

黄金价差套利策略 - 下单执行层与风控模块。

## 功能概述

- 等名义双边下单：根据 PAXG/XAUUSD50 价格自动计算两腿数量，保持 USD 名义相等
- 双边同步执行：PAXGUSDT.P（Gate.io）与 XAUUSD50（TradFi/MT5）同时下单
- 失败重试与降级：单腿失败最多重试 3 次，XAU 腿失败自动撤 PAXG 腿
- 风控保护：止损、持仓超时、每日亏损上限三重保护

## 目录结构

```
双边执行与风控配置_57d5b4/
├── executor.py     # 核心执行逻辑（等名义计算、双边下单、风控）
├── config.yaml     # 风控与运行配置模板
└── README.md       # 本文档
```

## 依赖

```bash
pip install pyyaml
# 生产环境额外依赖：
pip install gate-api       # Gate.io PAXGUSDT.P
pip install MetaTrader5    # XAUUSD50（仅 Windows/MT5）
```

## 密钥配置

通过环境变量注入，不要硬编码在代码或配置文件中：

```bash
export GATEIO_API_KEY="your_key"
export GATEIO_API_SECRET="your_secret"
export MT5_LOGIN="12345678"
export MT5_PASSWORD="your_password"
export MT5_SERVER="your_broker_server"
```

## 快速开始（模拟模式）

```bash
cd /root/openclaw/workspace/tasks/黄金价差套利策略开发_750b87/双边执行与风控配置_57d5b4
python3 executor.py
```

输出示例：
```
等名义计算: notional=$10,000
  PAXG qty = 3.2787 oz
  XAUUSD50 = 0.07 lot
  PAXG 名义 = $10,000.35
  XAU  名义 = $10,500.00
开仓: SHORT spread=1.016667 stop=1.021750
平仓 pnl=-0.0023 USD
```

## 核心接口

```python
from executor import DualLegExecutor, RiskConfig, Direction, calc_notional_qty

risk = RiskConfig(
    max_position_usd=10_000,
    stop_loss_pct=0.005,
    max_hold_minutes=60,
    daily_loss_limit_usd=500,
)
executor = DualLegExecutor(risk=risk, dry_run=True)

# 等名义数量计算
paxg_qty, xau_lots = calc_notional_qty(10_000, paxg_price, xauusd_price)

# 开仓
pos = executor.open_position(Direction.SHORT, spread, paxg_price, xauusd_price)

# 平仓
pnl = executor.close_position(spread, reason="mid_line")

# 每根 K 线检查止损/超时
executor.check_stop_loss(spread)

# 每日重置
executor.reset_daily()
```

## 风控参数说明

| 参数 | 说明 | 默认值 |
|------|------|--------|
| max_position_usd | 单边最大名义仓位 | $10,000 |
| max_open_trades | 同时持仓笔数 | 1 |
| stop_loss_pct | 价差止损幅度 | 0.5% |
| max_hold_minutes | 持仓超时自动平仓 | 60 分钟 |
| daily_loss_limit_usd | 每日亏损上限 | $500 |
| commission_rate | 手续费率（单边） | 0.04% |
| retry_max | 下单失败最大重试 | 3 次 |

## 等名义计算逻辑

```
XAUUSD50 合约乘数 = 50 oz/lot

paxg_qty   = notional_usd / paxg_price
xauusd_lot = notional_usd / (xauusd_price × 50)
```

两腿 USD 名义价值相等，价差敞口中性，避免单边方向性风险。

## 生产接入说明

1. 将 `config.yaml` 中 `dry_run` 改为 `false`
2. 设置好环境变量（API Key、MT5 账号）
3. 替换 `executor.py` 中 `_send_order` 方法，注入真实交易所 client
4. 建议先在测试网/模拟盘验证，确认双边成交正常后再切实盘

## ⚠️ 运行限制

- 本模块默认 `dry_run=true`，不发真实订单
- 生产部署前必须充分测试失败重试与降级流程
- MT5 仅支持 Windows，Linux 环境建议使用 Wine 或替换为其他 TradFi API
- 不构成投资建议，使用者自行承担交易风险
