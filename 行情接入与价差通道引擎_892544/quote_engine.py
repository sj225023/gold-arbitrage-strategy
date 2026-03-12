#!/usr/bin/env python3
"""
行情接入与价差通道引擎
黄金价差套利策略 - 核心行情模块

支持:
- PAXGUSDT.P (Gate.io 永续合约) 行情接入
- XAUUSD50 (TradFi) 行情接入
- 价差(Spread) 计算
- ATR 指标计算
- 上中下轨通道构建
- WebSocket 实时数据推送接口
"""

import asyncio
import json
import logging
import math
import time
from collections import deque
from dataclasses import dataclass, field, asdict
from typing import Optional, Callable, List, Dict, Any

import yaml

# ========= 日志配置 =========
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("quote_engine")


# ========= 数据结构 =========

@dataclass
class Bar:
    """K线数据结构"""
    timestamp: float   # Unix 时间戳（秒）
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


@dataclass
class SpreadBar:
    """价差K线数据结构"""
    timestamp: float
    spread: float         # 当前价差值
    mid: float            # 中线（MA）
    upper: float          # 上轨
    lower: float          # 下轨
    atr: float            # ATR 值
    paxg_price: float     # PAXGUSDT.P 价格
    xauusd_price: float   # XAUUSD50 价格


@dataclass
class EngineConfig:
    """引擎配置"""
    # 行情源 —— Gate.io PAXGUSDT.P 与 TradFi XAUUSD50
    paxg_exchange: str = "gateio"
    paxg_symbol: str = "PAXGUSDT.P"
    xauusd_source: str = "tradfi"   # tradfi | mock
    xauusd_symbol: str = "XAUUSD50"
    timeframe: str = "1m"           # 1m | 5m | 15m

    # 指标参数
    atr_period: int = 14
    atr_multiplier: float = 1.5
    ma_period: int = 20
    ma_type: str = "ema"            # sma | ema
    spread_type: str = "ratio"      # ratio | basis | log_ratio

    # 输出
    cache_max_bars: int = 1000
    ws_port: int = 8765

    @classmethod
    def from_yaml(cls, path: str) -> "EngineConfig":
        """从 YAML 文件加载配置"""
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        cfg = cls()
        q = raw.get("quotes", {})
        if "paxg" in q:
            cfg.paxg_exchange = q["paxg"].get("exchange", cfg.paxg_exchange)
            cfg.paxg_symbol = q["paxg"].get("symbol", cfg.paxg_symbol)
            cfg.timeframe = q["paxg"].get("timeframe", cfg.timeframe)
        if "xauusd" in q:
            cfg.xauusd_source = q["xauusd"].get("source", cfg.xauusd_source)
            cfg.xauusd_symbol = q["xauusd"].get("symbol", cfg.xauusd_symbol)
        ch = raw.get("channel", {})
        cfg.atr_period = ch.get("atr_period", cfg.atr_period)
        cfg.atr_multiplier = ch.get("atr_multiplier", cfg.atr_multiplier)
        cfg.ma_period = ch.get("ma_period", cfg.ma_period)
        cfg.ma_type = ch.get("ma_type", cfg.ma_type)
        cfg.spread_type = ch.get("spread_type", cfg.spread_type)
        out = raw.get("output", {})
        cfg.cache_max_bars = out.get("cache", {}).get("max_bars", cfg.cache_max_bars)
        cfg.ws_port = out.get("websocket", {}).get("port", cfg.ws_port)
        return cfg


# ========= 指标计算 =========

class IndicatorEngine:
    """ATR + 移动平均 + 通道指标计算引擎"""

    def __init__(self, atr_period: int = 14, ma_period: int = 20,
                 ma_type: str = "ema", atr_multiplier: float = 1.5):
        self.atr_period = atr_period
        self.ma_period = ma_period
        self.ma_type = ma_type
        self.atr_multiplier = atr_multiplier

        self._spread_history: deque = deque(maxlen=max(atr_period, ma_period) * 3)
        self._prev_close: Optional[float] = None
        self._ema_value: Optional[float] = None

    def update(self, spread_high: float, spread_low: float,
               spread_close: float) -> Dict[str, float]:
        """
        更新一根K线，返回 atr / mid / upper / lower
        spread_high / spread_low / spread_close: 当根价差的高/低/收
        """
        self._spread_history.append({
            "high": spread_high,
            "low": spread_low,
            "close": spread_close
        })

        atr = self._calc_atr()
        mid = self._calc_ma(spread_close)
        upper = mid + self.atr_multiplier * atr if mid and atr else None
        lower = mid - self.atr_multiplier * atr if mid and atr else None

        self._prev_close = spread_close

        return {
            "atr": atr or 0.0,
            "mid": mid or spread_close,
            "upper": upper or spread_close,
            "lower": lower or spread_close,
        }

    def _calc_atr(self) -> Optional[float]:
        hist = list(self._spread_history)
        if len(hist) < 2:
            return None
        trs = []
        for i in range(1, len(hist)):
            h = hist[i]["high"]
            l = hist[i]["low"]
            prev_c = hist[i - 1]["close"]
            tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
            trs.append(tr)
        period_trs = trs[-self.atr_period:]
        if not period_trs:
            return None
        return sum(period_trs) / len(period_trs)

    def _calc_ma(self, close: float) -> Optional[float]:
        hist = list(self._spread_history)
        closes = [b["close"] for b in hist]
        if len(closes) < self.ma_period:
            return None
        period_closes = closes[-self.ma_period:]
        if self.ma_type == "sma":
            return sum(period_closes) / len(period_closes)
        # EMA
        k = 2.0 / (self.ma_period + 1)
        ema = period_closes[0]
        for c in period_closes[1:]:
            ema = c * k + ema * (1 - k)
        return ema


# ========= 价差计算 =========

def calc_spread(paxg: float, xauusd: float, spread_type: str = "ratio") -> float:
    """
    计算两腿价差
    - ratio: PAXGUSDT.P / XAUUSD50 (理论上应接近 1.0)
    - basis: PAXGUSDT.P - XAUUSD50
    - log_ratio: log(PAXGUSDT.P) - log(XAUUSD50)
    """
    if xauusd == 0:
        return 0.0
    if spread_type == "ratio":
        return paxg / xauusd
    elif spread_type == "basis":
        return paxg - xauusd
    elif spread_type == "log_ratio":
        if paxg <= 0 or xauusd <= 0:
            return 0.0
        return math.log(paxg) - math.log(xauusd)
    return paxg / xauusd


# ========= 模拟行情源 (Mock) =========

class MockQuoteSource:
    """
    模拟行情数据源，用于本地测试与演示。
    生产环境请替换为 GateioQuoteSource（PAXGUSDT.P）和 TradFiQuoteSource（XAUUSD50）。
    """

    def __init__(self, base_price: float = 3000.0, noise: float = 0.005):
        self.base_price = base_price
        self.noise = noise
        self._price = base_price

    def next_tick(self) -> float:
        """生成下一个模拟价格"""
        import random
        change = self._price * self.noise * (random.random() * 2 - 1)
        self._price = max(1.0, self._price + change)
        return self._price


# ========= Gate.io 行情接入（PAXGUSDT.P 永续合约）=========

class GateioQuoteSource:
    """
    通过 Gate.io WebSocket API v4 接入 PAXGUSDT.P 永续合约实时行情。

    文档参考: https://www.gate.io/docs/developers/futures/ws/en/
    依赖: pip install websockets

    接入步骤:
      1. 连接 wss://fx-ws.gateio.ws/v4/ws/usdt
      2. 订阅 futures.candlesticks 频道，标的为 PAXGUSDT.P
      3. 每根收盘K线触发回调
    """

    WS_URL = "wss://fx-ws.gateio.ws/v4/ws/usdt"

    def __init__(self, symbol: str = "PAXGUSDT.P", interval: str = "1m"):
        self.symbol = symbol          # Gate.io 永续合约标的：PAXGUSDT.P
        self.interval = interval
        self._latest_bar: Optional[Bar] = None
        self._on_bar_callback: Optional[Callable[[Bar], None]] = None
        self._running = False

    def on_bar(self, callback: Callable[[Bar], None]):
        """注册K线回调"""
        self._on_bar_callback = callback

    async def start(self):
        """启动 WebSocket 订阅"""
        try:
            import websockets
        except ImportError:
            logger.warning("未安装 websockets，请执行: pip install websockets")
            return

        self._running = True
        logger.info(f"连接 Gate.io WebSocket: {self.WS_URL} symbol={self.symbol}")

        # 订阅消息
        subscribe_msg = {
            "time": int(time.time()),
            "channel": "futures.candlesticks",
            "event": "subscribe",
            "payload": [self.interval, self.symbol]
        }

        while self._running:
            try:
                async with websockets.connect(self.WS_URL) as ws:
                    await ws.send(json.dumps(subscribe_msg))
                    logger.info(f"已订阅 Gate.io futures.candlesticks {self.symbol}@{self.interval}")
                    async for msg in ws:
                        data = json.loads(msg)
                        # 只处理 candlesticks 推送事件
                        if data.get("channel") != "futures.candlesticks":
                            continue
                        if data.get("event") != "update":
                            continue
                        result = data.get("result", {})
                        # Gate.io 格式：result.t(时间戳), o/h/l/c/v, n(标的)
                        if not result:
                            continue
                        bar = Bar(
                            timestamp=float(result.get("t", time.time())),
                            open=float(result.get("o", 0)),
                            high=float(result.get("h", 0)),
                            low=float(result.get("l", 0)),
                            close=float(result.get("c", 0)),
                            volume=float(result.get("v", 0)),
                        )
                        self._latest_bar = bar
                        if self._on_bar_callback:
                            self._on_bar_callback(bar)
            except Exception as e:
                logger.error(f"Gate.io WebSocket 断线: {e}，5秒后重连...")
                await asyncio.sleep(5)

    def stop(self):
        self._running = False

    @property
    def latest_bar(self) -> Optional[Bar]:
        return self._latest_bar


# ========= TradFi 行情接入（XAUUSD50）=========

class TradFiQuoteSource:
    """
    TradFi XAUUSD50 行情接入占位实现。

    XAUUSD50 是 TradFi 渠道的黄金现货标的（合约规格 50 盎司/手）。
    实际生产环境接入方式取决于数据供应商，常见选项：
      - Bloomberg / Reuters: 使用对应 SDK
      - Refinitiv Eikon: eikon Python SDK
      - 自建行情网关: 通过内部 REST/WebSocket 接入

    当前实现：通过回调接口接收外部推送的行情 Tick，
    或通过 push_tick() 方法手动注入（供测试/集成使用）。
    """

    def __init__(self, symbol: str = "XAUUSD50"):
        self.symbol = symbol
        self._latest_bar: Optional[Bar] = None
        self._on_bar_callback: Optional[Callable[[Bar], None]] = None

    def on_bar(self, callback: Callable[[Bar], None]):
        """注册K线回调"""
        self._on_bar_callback = callback

    def push_tick(self, price: float, timestamp: Optional[float] = None):
        """
        从外部推送一个 Tick（供数据供应商 SDK 回调或测试注入使用）。
        """
        ts = timestamp or time.time()
        bar = Bar(
            timestamp=ts,
            open=price,
            high=price,
            low=price,
            close=price,
            volume=0.0,
        )
        self._latest_bar = bar
        if self._on_bar_callback:
            self._on_bar_callback(bar)

    @property
    def latest_bar(self) -> Optional[Bar]:
        return self._latest_bar


# ========= 主引擎 =========

class SpreadEngine:
    """
    价差通道引擎主类。
    整合 Gate.io PAXGUSDT.P 与 TradFi XAUUSD50 行情，
    计算价差、ATR 指标，提供可复用的数据接口。
    """

    def __init__(self, config: EngineConfig):
        self.config = config
        self.indicator = IndicatorEngine(
            atr_period=config.atr_period,
            ma_period=config.ma_period,
            ma_type=config.ma_type,
            atr_multiplier=config.atr_multiplier,
        )
        self._bar_cache: deque = deque(maxlen=config.cache_max_bars)
        self._subscribers: List[Callable[[SpreadBar], None]] = []
        self._last_paxg: Optional[float] = None
        self._last_xauusd: Optional[float] = None

        # Mock 行情源（source=mock 时使用，生产环境使用 GateioQuoteSource + TradFiQuoteSource）
        self._paxg_mock = MockQuoteSource(base_price=3050.0, noise=0.003)
        self._xauusd_mock = MockQuoteSource(base_price=3000.0, noise=0.002)

    def subscribe(self, callback: Callable[[SpreadBar], None]):
        """订阅价差K线更新"""
        self._subscribers.append(callback)

    def on_tick(self, paxg_price: float, xauusd_price: float,
                timestamp: Optional[float] = None) -> SpreadBar:
        """
        接收新行情 Tick，计算价差和指标，推送给订阅者。

        参数:
            paxg_price:   Gate.io PAXGUSDT.P 最新价
            xauusd_price: TradFi XAUUSD50 最新价
            timestamp:    Unix 时间戳（秒），不传则取当前时间

        返回: 最新 SpreadBar
        """
        ts = timestamp or time.time()
        self._last_paxg = paxg_price
        self._last_xauusd = xauusd_price

        spread = calc_spread(paxg_price, xauusd_price, self.config.spread_type)

        # 简化：用 spread 的上下波动模拟高低值（生产环境用实际高低）
        noise = spread * 0.001
        indicators = self.indicator.update(
            spread_high=spread + noise,
            spread_low=spread - noise,
            spread_close=spread,
        )

        bar = SpreadBar(
            timestamp=ts,
            spread=spread,
            mid=indicators["mid"],
            upper=indicators["upper"],
            lower=indicators["lower"],
            atr=indicators["atr"],
            paxg_price=paxg_price,
            xauusd_price=xauusd_price,
        )
        self._bar_cache.append(bar)

        for cb in self._subscribers:
            try:
                cb(bar)
            except Exception as e:
                logger.error(f"订阅者回调异常: {e}")

        return bar

    def get_latest(self) -> Optional[SpreadBar]:
        """获取最新 SpreadBar"""
        return self._bar_cache[-1] if self._bar_cache else None

    def get_history(self, n: int = 100) -> List[SpreadBar]:
        """获取最近 n 根 SpreadBar"""
        bars = list(self._bar_cache)
        return bars[-n:]

    async def run_mock(self, interval_sec: float = 1.0):
        """
        以模拟行情运行引擎（演示/测试用）。
        模拟 Gate.io PAXGUSDT.P 与 TradFi XAUUSD50 行情，
        每隔 interval_sec 秒推送一次模拟 Tick。
        """
        logger.info("启动模拟行情引擎 (Mock 模式)")
        logger.info("  主腿: PAXGUSDT.P (Gate.io 永续合约) — Mock")
        logger.info("  副腿: XAUUSD50 (TradFi) — Mock")
        while True:
            paxg = self._paxg_mock.next_tick()
            xauusd = self._xauusd_mock.next_tick()
            bar = self.on_tick(paxg, xauusd)
            logger.debug(
                f"PAXGUSDT.P={paxg:.2f} XAUUSD50={xauusd:.2f} "
                f"spread={bar.spread:.5f} mid={bar.mid:.5f} "
                f"upper={bar.upper:.5f} lower={bar.lower:.5f} atr={bar.atr:.6f}"
            )
            await asyncio.sleep(interval_sec)


# ========= 数据接口（供外部调用）=========

class SpreadDataAPI:
    """
    对外暴露的数据接口，供策略层、WebUI 调用。

    用法示例:
        config = EngineConfig.from_yaml("config.yaml")
        engine = SpreadEngine(config)
        api = SpreadDataAPI(engine)

        # 获取最新数据
        latest = api.latest()
        # {'spread': 1.017, 'mid': 1.016, 'upper': 1.018, ...}

        # 获取历史数据
        history = api.history(100)

        # 获取通道位置状态
        status = api.channel_status()
        # 'above_upper' | 'below_lower' | 'near_mid' | 'in_channel'
    """

    def __init__(self, engine: SpreadEngine):
        self._engine = engine

    def latest(self) -> Optional[Dict[str, Any]]:
        """获取最新价差数据（dict 格式）"""
        bar = self._engine.get_latest()
        return asdict(bar) if bar else None

    def history(self, n: int = 100) -> List[Dict[str, Any]]:
        """获取历史价差数据（list of dict）"""
        return [asdict(b) for b in self._engine.get_history(n)]

    def channel_status(self) -> Optional[str]:
        """
        返回当前价差相对于通道的位置：
        'above_upper' | 'below_lower' | 'near_mid' | 'in_channel'
        """
        bar = self._engine.get_latest()
        if not bar:
            return None
        if bar.spread >= bar.upper:
            return "above_upper"
        elif bar.spread <= bar.lower:
            return "below_lower"
        elif abs(bar.spread - bar.mid) < bar.atr * 0.1:
            return "near_mid"
        return "in_channel"


# ========= 入口 =========

async def main():
    """
    演示：以模拟行情运行引擎并打印输出。
    默认使用 Mock 模式（source=mock），模拟 Gate.io PAXGUSDT.P 与 TradFi XAUUSD50。
    生产部署请在 config.yaml 中将 xauusd.source 改为 'tradfi' 并接入真实行情推送。
    """
    import os
    config_path = os.path.join(os.path.dirname(__file__), "config.yaml")
    if os.path.exists(config_path):
        config = EngineConfig.from_yaml(config_path)
        logger.info(f"已加载配置: {config_path}")
    else:
        config = EngineConfig()
        logger.warning("未找到 config.yaml，使用默认配置")

    engine = SpreadEngine(config)
    api = SpreadDataAPI(engine)

    def on_bar(bar: SpreadBar):
        status = api.channel_status()
        print(
            f"[{time.strftime('%H:%M:%S', time.localtime(bar.timestamp))}] "
            f"PAXGUSDT.P={bar.paxg_price:.2f} XAUUSD50={bar.xauusd_price:.2f} "
            f"spread={bar.spread:.5f} | "
            f"mid={bar.mid:.5f} upper={bar.upper:.5f} lower={bar.lower:.5f} "
            f"ATR={bar.atr:.6f} | 状态: {status}"
        )

    engine.subscribe(on_bar)
    await engine.run_mock(interval_sec=0.5)


if __name__ == "__main__":
    asyncio.run(main())
