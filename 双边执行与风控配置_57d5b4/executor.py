#!/usr/bin/env python3
"""
黄金价差套利策略 - 双边执行与风控模块

功能：
- 根据 PAXG 和 XAU 价格计算等名义下单数量
- 双边同时下单（PAXGUSDT.P 永续合约 + XAUUSD50）
- 开平仓流程、失败重试、降级策略
- 关键风控参数（最大仓位、止损、每日亏损上限）
"""

import time
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


class Direction(Enum):
    LONG = 1    # 做多 PAXG / 做空 XAU
    SHORT = -1  # 做空 PAXG / 做多 XAU


class OrderStatus(Enum):
    PENDING = "pending"
    FILLED = "filled"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class RiskConfig:
    """风控参数配置"""
    # 仓位控制
    max_position_usd: float = 10_000.0    # 单边最大名义仓位（USD）
    max_open_trades: int = 1              # 同时持仓最大笔数

    # 止损
    stop_loss_pct: float = 0.005          # 价差止损幅度（0.5%）
    max_hold_minutes: int = 60            # 最大持仓时间（分钟），超时强制平仓

    # 每日亏损上限
    daily_loss_limit_usd: float = 500.0   # 触发后停止开新仓

    # 下单参数
    commission_rate: float = 0.0004       # 手续费率（双边 0.04%）
    slippage_pct: float = 0.0002          # 预估滑点（0.02%）
    retry_max: int = 3                    # 下单失败最大重试次数
    retry_delay_sec: float = 1.0          # 重试间隔（秒）


@dataclass
class LegOrder:
    """单腿订单"""
    symbol: str
    side: str        # "buy" | "sell"
    qty: float
    price: float
    status: OrderStatus = OrderStatus.PENDING
    order_id: Optional[str] = None
    filled_price: Optional[float] = None
    error: Optional[str] = None


@dataclass
class TradePosition:
    """持仓记录"""
    direction: Direction
    entry_spread: float
    paxg_leg: LegOrder
    xau_leg: LegOrder
    entry_time: float = field(default_factory=time.time)
    notional_usd: float = 0.0
    stop_loss_spread: float = 0.0


def calc_notional_qty(
    notional_usd: float,
    paxg_price: float,
    xauusd_price: float,
) -> tuple[float, float]:
    """
    计算等名义下单数量。

    等名义原则：两腿 USD 名义价值相等，使价差敞口中性。

    PAXG 合约单位：1 PAXGUSDT.P = 1 troy oz PAX Gold
    XAUUSD50 合约单位：1 lot = 50 troy oz 黄金（合约乘数 = 50）

    Returns:
        (paxg_qty, xauusd_lots) — PAXG 手数（oz）和 XAUUSD50 手数
    """
    if paxg_price <= 0 or xauusd_price <= 0:
        raise ValueError("价格必须为正数")

    XAUUSD50_MULTIPLIER = 50  # XAUUSD50 合约乘数

    paxg_qty = notional_usd / paxg_price
    xauusd_lots = notional_usd / (xauusd_price * XAUUSD50_MULTIPLIER)

    # 取整到合理精度
    paxg_qty = round(paxg_qty, 4)     # PAXG 精度 0.0001 oz
    xauusd_lots = round(xauusd_lots, 2)  # XAUUSD50 精度 0.01 lot

    return paxg_qty, xauusd_lots


class DualLegExecutor:
    """
    双边执行器。

    负责将策略信号转换为实际双腿订单，含重试、降级和风控保护。
    生产环境需注入真实的交易所 client（gateio_client / tradfi_client）。
    """

    def __init__(self, risk: RiskConfig, dry_run: bool = True):
        self.risk = risk
        self.dry_run = dry_run          # True = 模拟模式，不发真实订单
        self.position: Optional[TradePosition] = None
        self.daily_pnl: float = 0.0
        self.daily_loss_triggered: bool = False

    # ------------------------------------------------------------------
    # 公共接口
    # ------------------------------------------------------------------

    def open_position(
        self,
        direction: Direction,
        spread: float,
        paxg_price: float,
        xauusd_price: float,
    ) -> Optional[TradePosition]:
        """
        开仓：双边同时下单。

        Args:
            direction: LONG（做多 PAXG）或 SHORT（做空 PAXG）
            spread: 当前价差值
            paxg_price: PAXGUSDT.P 当前价
            xauusd_price: XAUUSD50 当前价

        Returns:
            TradePosition（成功）或 None（失败/风控拦截）
        """
        if not self._pre_trade_check():
            return None

        notional = self.risk.max_position_usd
        paxg_qty, xau_lots = calc_notional_qty(notional, paxg_price, xauusd_price)

        # 确定两腿方向
        if direction == Direction.LONG:
            paxg_side, xau_side = "buy", "sell"
        else:
            paxg_side, xau_side = "sell", "buy"

        paxg_leg = LegOrder("PAXGUSDT.P", paxg_side, paxg_qty, paxg_price)
        xau_leg  = LegOrder("XAUUSD50",   xau_side,  xau_lots, xauusd_price)

        # 双腿下单（带重试）
        ok_paxg = self._place_with_retry(paxg_leg, venue="gateio")
        if not ok_paxg:
            logger.error("PAXG 腿下单失败，放弃本次开仓")
            return None

        ok_xau = self._place_with_retry(xau_leg, venue="tradfi")
        if not ok_xau:
            logger.error("XAU 腿下单失败，尝试撤销 PAXG 腿")
            self._cancel_leg(paxg_leg, venue="gateio")
            return None

        # 计算止损价差
        sl_offset = spread * self.risk.stop_loss_pct
        stop_loss = spread - sl_offset if direction == Direction.LONG else spread + sl_offset

        pos = TradePosition(
            direction=direction,
            entry_spread=spread,
            paxg_leg=paxg_leg,
            xau_leg=xau_leg,
            notional_usd=notional,
            stop_loss_spread=stop_loss,
        )
        self.position = pos
        logger.info(f"开仓成功 {direction.name} spread={spread:.6f} qty=PAXG{paxg_qty}/XAU{xau_lots}lot stop={stop_loss:.6f}")
        return pos

    def close_position(
        self,
        spread: float,
        reason: str = "signal",
    ) -> Optional[float]:
        """
        平仓：双边反手。

        Returns:
            pnl（USD，扣除手续费）或 None（无持仓）
        """
        if self.position is None:
            logger.warning("close_position 调用但无持仓")
            return None

        pos = self.position
        paxg_close_side = "sell" if pos.paxg_leg.side == "buy" else "buy"
        xau_close_side  = "sell" if pos.xau_leg.side  == "buy" else "buy"

        paxg_close = LegOrder("PAXGUSDT.P", paxg_close_side, pos.paxg_leg.qty, spread)
        xau_close  = LegOrder("XAUUSD50",   xau_close_side,  pos.xau_leg.qty,  spread)

        self._place_with_retry(paxg_close, venue="gateio")
        self._place_with_retry(xau_close,  venue="tradfi")

        pnl = self._calc_pnl(pos, spread)
        self.daily_pnl += pnl
        self.position = None

        # 更新每日亏损触发器
        if self.daily_pnl < -self.risk.daily_loss_limit_usd:
            self.daily_loss_triggered = True
            logger.warning(f"每日亏损上限触发 daily_pnl={self.daily_pnl:.2f}，停止开新仓")

        logger.info(f"平仓完成 reason={reason} spread={spread:.6f} pnl={pnl:.4f} USD")
        return pnl

    def check_stop_loss(self, spread: float) -> bool:
        """
        检查是否触发止损或持仓超时。
        触发则自动平仓。
        """
        if self.position is None:
            return False

        pos = self.position
        hold_min = (time.time() - pos.entry_time) / 60

        if pos.direction == Direction.LONG and spread < pos.stop_loss_spread:
            logger.warning(f"止损触发 spread={spread:.6f} < stop={pos.stop_loss_spread:.6f}")
            self.close_position(spread, reason="stop_loss")
            return True

        if pos.direction == Direction.SHORT and spread > pos.stop_loss_spread:
            logger.warning(f"止损触发 spread={spread:.6f} > stop={pos.stop_loss_spread:.6f}")
            self.close_position(spread, reason="stop_loss")
            return True

        if hold_min > self.risk.max_hold_minutes:
            logger.warning(f"持仓超时 {hold_min:.1f}min > {self.risk.max_hold_minutes}min，强制平仓")
            self.close_position(spread, reason="timeout")
            return True

        return False

    def reset_daily(self):
        """每日重置（在每天开盘前调用）"""
        self.daily_pnl = 0.0
        self.daily_loss_triggered = False

    # ------------------------------------------------------------------
    # 内部方法
    # ------------------------------------------------------------------

    def _pre_trade_check(self) -> bool:
        """开仓前风控检查"""
        if self.position is not None:
            logger.info("已有持仓，跳过开仓")
            return False
        if self.daily_loss_triggered:
            logger.warning("每日亏损上限已触发，拒绝开仓")
            return False
        return True

    def _place_with_retry(self, leg: LegOrder, venue: str) -> bool:
        """带重试的下单逻辑"""
        for attempt in range(1, self.risk.retry_max + 1):
            try:
                if self.dry_run:
                    leg.status = OrderStatus.FILLED
                    leg.filled_price = leg.price * (1 + self.risk.slippage_pct)
                    leg.order_id = f"mock_{venue}_{int(time.time()*1000)}"
                else:
                    # 生产环境：调用真实交易所 API
                    self._send_order(leg, venue)

                logger.debug(f"[{venue}] {leg.symbol} {leg.side} {leg.qty} filled @ {leg.filled_price}")
                return True

            except Exception as e:
                leg.error = str(e)
                logger.warning(f"[{venue}] 下单失败 attempt={attempt}/{self.risk.retry_max}: {e}")
                if attempt < self.risk.retry_max:
                    time.sleep(self.risk.retry_delay_sec)

        leg.status = OrderStatus.FAILED
        return False

    def _cancel_leg(self, leg: LegOrder, venue: str):
        """撤单（降级策略：单腿失败后撤另一腿）"""
        if self.dry_run:
            leg.status = OrderStatus.CANCELLED
            logger.info(f"[{venue}] 模拟撤单 {leg.symbol} {leg.order_id}")
        else:
            # 生产环境：调用交易所撤单 API
            pass

    def _send_order(self, leg: LegOrder, venue: str):
        """
        生产环境下单桩。请替换为真实 API 调用。

        Gate.io (PAXGUSDT.P):
            from gate_api import FuturesApi, FuturesOrder
            api = FuturesApi(client)
            order = FuturesOrder(contract=leg.symbol, size=leg.qty, price=str(leg.price), tif='ioc')
            result = api.create_futures_order('usdt', order)

        TradFi / MT5 (XAUUSD50):
            import MetaTrader5 as mt5
            mt5.order_send({...})
        """
        raise NotImplementedError("生产环境需注入真实交易所 client")

    def _calc_pnl(self, pos: TradePosition, exit_spread: float) -> float:
        """计算单笔 PnL（USD，已扣手续费）"""
        spread_diff = exit_spread - pos.entry_spread
        if pos.direction == Direction.SHORT:
            spread_diff = -spread_diff
        gross = spread_diff * pos.notional_usd
        commission = pos.notional_usd * self.risk.commission_rate * 2  # 开平各一次
        return gross - commission


# ------------------------------------------------------------------
# 演示入口
# ------------------------------------------------------------------
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    risk = RiskConfig(
        max_position_usd=10_000,
        stop_loss_pct=0.005,
        max_hold_minutes=60,
        daily_loss_limit_usd=500,
    )
    executor = DualLegExecutor(risk=risk, dry_run=True)

    # 模拟价格
    paxg_price = 3050.0
    xau_price  = 3000.0

    # 计算等名义数量
    paxg_qty, xau_lots = calc_notional_qty(10_000, paxg_price, xau_price)
    print(f"等名义计算: notional=$10,000")
    print(f"  PAXG qty = {paxg_qty} oz")
    print(f"  XAUUSD50 = {xau_lots} lot")
    print(f"  PAXG 名义 = ${paxg_qty * paxg_price:,.2f}")
    print(f"  XAU  名义 = ${xau_lots * 50 * xau_price:,.2f}")

    # 模拟开仓
    spread_open = paxg_price / xau_price
    pos = executor.open_position(Direction.SHORT, spread_open, paxg_price, xau_price)
    if pos:
        print(f"\n开仓: {pos.direction.name} spread={pos.entry_spread:.6f} stop={pos.stop_loss_spread:.6f}")

    # 模拟平仓
    spread_close = 1.0165
    pnl = executor.close_position(spread_close, reason="mid_line")
    print(f"平仓 pnl={pnl:.4f} USD")
