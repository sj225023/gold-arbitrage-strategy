#!/usr/bin/env python3
"""
黄金价差套利策略 - 策略信号与回测核心模块

ATR 通道信号引擎（均值回归逻辑）：
  - 上穿上轨 → 开空（空 PAXG / 多 XAUUSD）：价差偏高，等待回归
  - 下穿下轨 → 开多（多 PAXG / 空 XAUUSD）：价差偏低，等待回归
  - 回归中线附近 → 平仓

⚠️ 风险声明：本策略仅为技术研究工具，历史回测结果不代表未来收益，
投资存在风险，任何参数组合均不保证盈利。
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


# =====================
# 参数配置
# =====================

@dataclass
class StrategyParams:
    """策略参数（可调节）"""
    atr_period: int = 14           # ATR 计算周期
    atr_multiplier: float = 1.5    # ATR 上下轨倍数
    ma_period: int = 20            # 中线均线周期
    ma_type: str = "ema"           # 均线类型：sma / ema
    close_threshold: float = 0.3   # 平仓距中线阈值（单位：ATR 倍数）
    spread_type: str = "ratio"     # 价差计算：ratio / basis / log_ratio
    contract_multiplier: float = 1.0  # 副腿合约乘数（basis 模式）
    initial_capital: float = 100_000.0  # 初始资金 (USDT)
    position_size: float = 1.0     # 每次开仓头寸（单位：标准份）
    commission_rate: float = 0.0004  # 单边手续费率
    slippage_pct: float = 0.0001   # 滑点（价差的百分比）


# =====================
# 价差计算
# =====================

def compute_spread(
    paxg: pd.Series,
    xauusd: pd.Series,
    spread_type: str = "ratio",
    contract_multiplier: float = 1.0,
) -> pd.Series:
    """计算两腿价差

    Args:
        paxg: PAXG/USDT 价格序列
        xauusd: XAUUSD 价格序列
        spread_type: ratio | basis | log_ratio
        contract_multiplier: 副腿合约乘数（basis 模式）

    Returns:
        price spread series
    """
    if spread_type == "ratio":
        return paxg / xauusd
    elif spread_type == "basis":
        return paxg - xauusd * contract_multiplier
    elif spread_type == "log_ratio":
        return np.log(paxg) - np.log(xauusd)
    else:
        raise ValueError(f"未知 spread_type: {spread_type}")


# =====================
# 指标计算
# =====================

def compute_atr(spread: pd.Series, period: int) -> pd.Series:
    """基于价差序列计算 ATR（真实波动幅度）

    简化版：对价差序列取滚动标准差近似 ATR。
    适用于合成价差品种（无 high/low 序列）。
    """
    diff = spread.diff().abs()
    return diff.rolling(window=period, min_periods=period).mean()


def compute_channel(
    spread: pd.Series,
    params: StrategyParams,
) -> Tuple[pd.Series, pd.Series, pd.Series]:
    """计算 ATR 通道

    Returns:
        (mid, upper, lower) 三条线
    """
    if params.ma_type == "ema":
        mid = spread.ewm(span=params.ma_period, adjust=False).mean()
    else:
        mid = spread.rolling(window=params.ma_period, min_periods=params.ma_period).mean()

    atr = compute_atr(spread, params.atr_period)
    upper = mid + atr * params.atr_multiplier
    lower = mid - atr * params.atr_multiplier
    return mid, upper, lower


# =====================
# 信号生成
# =====================

def generate_signals(
    spread: pd.Series,
    mid: pd.Series,
    upper: pd.Series,
    lower: pd.Series,
    params: StrategyParams,
) -> pd.Series:
    """生成交易信号

    信号值（均值回归方向）：
        -1 = 开空（价差上穿上轨，偏高做空等待回归）
        +1 = 开多（价差下穿下轨，偏低做多等待回归）
         0 = 平仓（价差回到中线附近）
        NaN = 无操作

    Returns:
        signal series，index 与 spread 对齐
    """
    atr = compute_atr(spread, params.atr_period)
    signals = pd.Series(np.nan, index=spread.index)

    prev_spread = spread.shift(1)
    prev_upper = upper.shift(1)
    prev_lower = lower.shift(1)

    # 上穿上轨：前一根在轨道内或下方，当前根超过上轨
    cross_up = (prev_spread <= prev_upper) & (spread > upper)
    # 下穿下轨
    cross_down = (prev_spread >= prev_lower) & (spread < lower)
    # 回归中线附近（距中线 <= close_threshold * ATR）
    near_mid = (spread - mid).abs() <= params.close_threshold * atr

    signals[cross_up] = -1.0   # 上穿上轨 → 开空（价差过大，预期均值回归）
    signals[cross_down] = 1.0  # 下穿下轨 → 开多（价差过小，预期均值回归）
    signals[near_mid] = 0.0

    return signals


# =====================
# 回测引擎
# =====================

@dataclass
class Trade:
    """单笔交易记录"""
    entry_time: pd.Timestamp
    exit_time: Optional[pd.Timestamp]
    direction: int          # +1 多 / -1 空
    entry_price: float      # 价差入场价
    exit_price: Optional[float]
    pnl: float = 0.0
    commission: float = 0.0
    slippage: float = 0.0


def run_backtest(
    spread: pd.Series,
    params: StrategyParams,
) -> Tuple[List[Trade], pd.Series]:
    """执行回测

    Args:
        spread: 价差时间序列（带 DatetimeIndex）
        params: 策略参数

    Returns:
        (trades, equity_curve)
    """
    mid, upper, lower = compute_channel(spread, params)
    signals = generate_signals(spread, mid, upper, lower, params)

    trades: List[Trade] = []
    equity = params.initial_capital
    equity_series = pd.Series(np.nan, index=spread.index)
    equity_series.iloc[0] = equity

    position: Optional[Trade] = None  # 当前持仓

    for i, (ts, sig) in enumerate(signals.items()):
        current_price = spread.iloc[i]
        if np.isnan(sig) or np.isnan(current_price):
            equity_series.iloc[i] = equity
            continue

        # --- 平仓逻辑 ---
        if position is not None and sig == 0.0:
            exit_price = current_price * (1 + params.slippage_pct * (-position.direction))
            raw_pnl = (exit_price - position.entry_price) * position.direction * params.position_size
            commission = abs(exit_price) * params.commission_rate * params.position_size
            slippage_cost = abs(exit_price - current_price) * params.position_size

            position.exit_time = ts
            position.exit_price = exit_price
            position.pnl = raw_pnl - commission - slippage_cost
            position.commission = commission
            position.slippage = slippage_cost

            equity += position.pnl
            trades.append(position)
            position = None

        # --- 开仓逻辑 ---
        if position is None and sig in (1.0, -1.0):
            direction = int(sig)
            entry_price = current_price * (1 + params.slippage_pct * direction)
            position = Trade(
                entry_time=ts,
                exit_time=None,
                direction=direction,
                entry_price=entry_price,
                exit_price=None,
            )

        equity_series.iloc[i] = equity

    # 未平仓强制以最后价格平仓（回测末尾处理）
    if position is not None:
        last_price = spread.iloc[-1]
        if not np.isnan(last_price):
            raw_pnl = (last_price - position.entry_price) * position.direction * params.position_size
            commission = abs(last_price) * params.commission_rate * params.position_size
            position.exit_time = spread.index[-1]
            position.exit_price = last_price
            position.pnl = raw_pnl - commission
            position.commission = commission
            trades.append(position)
            equity += position.pnl

    equity_series = equity_series.ffill()
    return trades, equity_series


# =====================
# 绩效统计
# =====================

def compute_stats(trades: List[Trade], equity_curve: pd.Series, params: StrategyParams) -> dict:
    """计算核心绩效指标"""
    if not trades:
        return {"error": "无交易记录"}

    pnls = [t.pnl for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]

    total_return = (equity_curve.iloc[-1] - params.initial_capital) / params.initial_capital
    win_rate = len(wins) / len(pnls) if pnls else 0
    avg_win = np.mean(wins) if wins else 0
    avg_loss = np.mean(losses) if losses else 0
    profit_factor = abs(sum(wins) / sum(losses)) if sum(losses) != 0 else float("inf")

    # 最大回撤
    peak = equity_curve.cummax()
    drawdown = (equity_curve - peak) / peak
    max_drawdown = drawdown.min()

    # Sharpe（简化：假设无风险利率=0，以逐笔 PnL 计算）
    if len(pnls) > 1 and np.std(pnls) > 0:
        sharpe = (np.mean(pnls) / np.std(pnls)) * np.sqrt(252)
    else:
        sharpe = 0.0

    return {
        "total_trades": len(trades),
        "win_trades": len(wins),
        "loss_trades": len(losses),
        "win_rate": round(win_rate, 4),
        "total_pnl": round(sum(pnls), 4),
        "total_return_pct": round(total_return * 100, 4),
        "avg_win": round(avg_win, 4),
        "avg_loss": round(avg_loss, 4),
        "profit_factor": round(profit_factor, 4),
        "max_drawdown_pct": round(max_drawdown * 100, 4),
        "sharpe_ratio": round(sharpe, 4),
        "final_equity": round(equity_curve.iloc[-1], 2),
    }
