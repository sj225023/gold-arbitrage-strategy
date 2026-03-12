# 黄金价差套利策略 - WebUI 监控面板

## 功能概述

实时展示 PAXGUSDT.P / XAUUSD50 价差套利策略的运行状态：

- **参数配置区**：ATR 周期/倍数、MA 周期、仓位、止损、每日亏损上限
- **价差通道图**：Spread + 中线 + 上轨/下轨，60 根 K 线滚动
- **行情面板**：PAXGUSDT.P、XAUUSD50 实时价格、价差统计
- **持仓状态**：方向、开仓价差、止损、持仓时间、浮动盈亏
- **交易信号**：开仓/平仓/止损事件流
- **风控状态**：今日 PnL、通道状态、ATR、交易次数、运行模式

## 快速启动

```bash
# 进入目录
cd /root/openclaw/workspace/tasks/黄金价差套利策略开发_750b87/WebUI_展示与交付文档_e0fef7

# 启动本地服务器（方式一：Python）
python3 -m http.server 8080
# 浏览器打开 http://localhost:8080/dashboard.html

# 启动本地服务器（方式二：Node）
npx serve .
```

**注意**：当前面板使用 **模拟数据**（随机生成），无需连接真实行情源。

## 目录结构

```
WebUI_展示与交付文档_e0fef7/
├── dashboard.html    # 监控面板（单文件，已内嵌 CSS/JS）
└── README.md         # 本文档
```

## 参数说明

| 参数 | 说明 | 默认值 |
|------|------|--------|
| ATR 周期 | ATR 计算周期 | 14 |
| ATR 倍数 | 通道宽度倍数 | 1.5 |
| MA 周期 | 中线 EMA 周期 | 20 |
| 最大仓位 | 单边最大名义仓位（USD） | $10,000 |
| 止损幅度 | 价差止损百分比 | 0.5% |
| 每日亏损上限 | 触发后停止开新仓 | $500 |

点击「应用参数」按钮后生效。

## 信号规则

| 场景 | 条件 | 动作 |
|------|------|------|
| 开空 | spread > 上轨 | 做空 PAXG / 做多 XAU |
| 开多 | spread < 下轨 | 做多 PAXG / 做空 XAU |
| 平仓 | spread 回归中线附近 | 平掉所有仓位 |
| 止损 | spread 触及止损线 | 强制平仓 |
| 超时 | 持仓超过 60 分钟 | 强制平仓 |

## 生产环境接入

当前面板为模拟演示。生产环境需：

1. **替换行情数据源**
   - Gate.io WebSocket：订阅 `PAXGUSDT.P` 永续合约
   - TradFi API：获取 `XAUUSD50` 实时报价

2. **替换数据推送**
   - 后端 WebSocket 服务推送实时数据
   - 前端监听 `ws://host:port/ws` 替换模拟 tick

3. **关闭 dry_run 模式**
   - 在风控状态区显示「实盘运行」
   - 对接真实交易记录

示例（WebSocket 接入）：

```javascript
const ws = new WebSocket('ws://localhost:8765/ws');
ws.onmessage = (e) => {
  const data = JSON.parse(e.data);
  paxg = data.paxg_price;
  xau  = data.xauusd_price;
  spread = paxg / xau;
  // 更新 chart / state...
};
```

## ⚠️ 风险提示

- 本面板仅供策略开发参考，使用模拟数据
- 历史表现不代表未来收益
- 投资有风险，入市需谨慎
- 生产部署前请充分测试
