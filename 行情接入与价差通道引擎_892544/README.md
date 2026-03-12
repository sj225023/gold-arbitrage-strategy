# 行情接入与价差通道引擎

黄金价差套利策略的核心行情模块。

## 功能概述

- 接入 PAXGUSDT.P 永续合约行情（Gate.io）
- 接入 XAUUSD50 黄金行情（TradFi 数据源）
- 计算两腿价差（Spread）
- 计算ATR指标和上中下轨通道
- 提供可复用的数据接口供策略层调用

## 目录结构

```
行情接入与价差通道引擎_892544/
├── config.yaml      # 配置文件
├── quote_engine.py  # 核心引擎代码
└── README.md        # 本说明文档
```

## 快速开始

### 依赖安装

```bash
pip install pyyaml websockets
```

### 运行演示（Mock模式）

```bash
cd /root/openclaw/workspace/tasks/黄金价差套利策略开发_750b87/行情接入与价差通道引擎_892544
python3 quote_engine.py
```

输出示例：
```
[23:54:00] PAXG=3052.34 XAU=3001.12 spread=1.01707 | mid=1.01652 upper=1.01845 lower=1.01459 ATR=0.00128 | 状态: in_channel
```

## 配置说明

编辑 `config.yaml` 修改参数：

| 参数 | 说明 | 默认值 |
|------|------|--------|
| atr_period | ATR计算周期 | 14 |
| atr_multiplier | 通道倍数 | 1.5 |
| ma_period | 中线MA周期 | 20 |
| ma_type | MA类型(sma/ema) | ema |
| spread_type | 价差计算方式 | ratio |

### 价差计算方式

- `ratio`: spread = PAXG / XAUUSD（推荐）
- `basis`: spread = PAXG - XAUUSD  
- `log_ratio`: spread = log(PAXG) - log(XAUUSD)

## 数据接口

```python
from quote_engine import SpreadEngine, EngineConfig, SpreadDataAPI

# 加载配置
config = EngineConfig.from_yaml("config.yaml")

# 创建引擎
engine = SpreadEngine(config)
api = SpreadDataAPI(engine)

# 获取最新数据
latest = api.latest()
# {'spread': 1.017, 'mid': 1.016, 'upper': 1.018, 'lower': 1.014, ...}

# 获取历史数据
history = api.history(100)

# 获取通道状态
status = api.channel_status()
# 'above_upper' | 'below_lower' | 'near_mid' | 'in_channel'
```

## 生产环境接入

当前代码使用 Mock 模拟行情。生产环境需：

1. **Gate.io WebSocket**: 已实现 `GateioQuoteSource` 类，需安装 `websockets`
   - 标的: `PAXGUSDT.P`（永续合约）
   - 参考文档: https://www.gate.io/docs/developers/apiv4/ws/

2. **XAUUSD50 数据源**: 已实现 `TradFiQuoteSource` 类
   - 标的: `XAUUSD50`
   - 可替换为 MT5 或其他数据供应商 API

修改 `SpreadEngine.run_mock()` 改为调用真实行情源。

## 输出字段说明

| 字段 | 说明 |
|------|------|
| timestamp | Unix时间戳 |
| spread | 当前价差值 |
| mid | 中线（MA） |
| upper | 上轨 |
| lower | 下轨 |
| atr | ATR值 |
| paxg_price | PAXG最新价 |
| xauusd_price | XAU最新价 |

## 注意事项

- 本模块仅供策略开发参考，不构成投资建议
- 生产部署前请充分测试行情接入稳定性
- ATR通道参数需根据实际品种波动率调整
