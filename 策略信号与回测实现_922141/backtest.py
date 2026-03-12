#!/usr/bin/env python3
"""
黄金价差套利策略 - 回测脚本

运行示例：
    python backtest.py --start 2025-01-01 --end 2025-12-31

数据文件格式（CSV）：
    - paxg.csv：timestamp, open, high, low, close
    - xauusd.csv：timestamp, open, high, low, close

若无真实数据，脚本将生成模拟数据用于演示。
"""

import argparse
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta

from strategy import StrategyParams, compute_spread, compute_channel, generate_signals, run_backtest, compute_stats


def load_or_simulate_data(
    start_date: str,
    end_date: str,
    data_dir: str = "./data",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """加载数据或生成模拟数据"""
    paxg_path = Path(data_dir) / "paxg.csv"
    xauusd_path = Path(data_dir) / "xauusd.csv"

    if paxg_path.exists() and xauusd_path.exists():
        paxg = pd.read_csv(paxg_path, parse_dates=["timestamp"], index_col="timestamp")
        xauusd = pd.read_csv(xauusd_path, parse_dates=["timestamp"], index_col="timestamp")
        return paxg, xauusd

    # 模拟数据生成（演示用）
    print("⚠️ 未找到真实数据文件，生成模拟数据用于演示...")
    dates = pd.date_range(start=start_date, end=end_date, freq="1min")
    np.random.seed(42)

    # PAXG/USDT：围绕 2650 波动
    paxg_price = 2650 + np.cumsum(np.random.randn(len(dates)) * 0.5)
    paxg = pd.DataFrame({
        "open": paxg_price,
        "high": paxg_price + np.abs(np.random.randn(len(dates))) * 2,
        "low": paxg_price - np.abs(np.random.randn(len(dates))) * 2,
        "close": paxg_price + np.random.randn(len(dates)) * 0.3,
    }, index=dates)

    # XAUUSD：围绕 2655 波动（与 PAXG 高度相关但有价差）
    xauusd_price = 2655 + np.cumsum(np.random.randn(len(dates)) * 0.5) + (paxg_price - 2650) * 0.8
    xauusd = pd.DataFrame({
        "open": xauusd_price,
        "high": xauusd_price + np.abs(np.random.randn(len(dates))) * 2,
        "low": xauusd_price - np.abs(np.random.randn(len(dates))) * 2,
        "close": xauusd_price + np.random.randn(len(dates)) * 0.3,
    }, index=dates)

    return paxg, xauusd


def print_risk_disclaimer():
    """打印风险声明"""
    print("""
╔══════════════════════════════════════════════════════════════════╗
║                        ⚠️ 风险声明                                 ║
╠══════════════════════════════════════════════════════════════════╣
║  1. 本策略仅为技术研究工具，不构成任何投资建议。                    ║
║  2. 历史回测结果不代表未来收益，市场存在不确定性。                   ║
║  3. 杠杆交易可能放大亏损，请根据自身风险承受能力谨慎决策。           ║
║  4. 任何参数组合均不保证盈利，投资有风险，入市需谨慎。              ║
╚══════════════════════════════════════════════════════════════════╝
""")


def main():
    parser = argparse.ArgumentParser(description="黄金价差套利策略回测")
    parser.add_argument("--start", default="2025-01-01", help="回测开始日期")
    parser.add_argument("--end", default="2025-12-31", help="回测结束日期")
    parser.add_argument("--data-dir", default="./data", help="数据目录")
    parser.add_argument("--atr-period", type=int, default=14, help="ATR 周期")
    parser.add_argument("--atr-multiplier", type=float, default=1.5, help="ATR 倍数")
    parser.add_argument("--ma-period", type=int, default=20, help="均线周期")
    parser.add_argument("--capital", type=float, default=100_000, help="初始资金")
    args = parser.parse_args()

    print_risk_disclaimer()
    print(f"📅 回测区间: {args.start} ~ {args.end}")
    print(f"⚙️  参数: ATR周期={args.atr_period}, ATR倍数={args.atr_multiplier}, 均线周期={args.ma_period}")
    print()

    # 加载数据
    paxg, xauusd = load_or_simulate_data(args.start, args.end, args.data_dir)

    # 合并时间轴，取交集
    common_idx = paxg.index.intersection(xauusd.index)
    paxg = paxg.loc[common_idx]
    xauusd = xauusd.loc[common_idx]

    print(f"📊 数据点数: {len(common_idx)} 分钟线")

    # 策略参数
    params = StrategyParams(
        atr_period=args.atr_period,
        atr_multiplier=args.atr_multiplier,
        ma_period=args.ma_period,
        initial_capital=args.capital,
    )

    # 计算价差
    spread = compute_spread(paxg["close"], xauusd["close"], params.spread_type)

    # 运行回测
    print("🔄 正在运行回测...")
    trades, equity_curve = run_backtest(spread, params)

    # 输出统计
    stats = compute_stats(trades, equity_curve, params)

    print("\n" + "=" * 50)
    print("📈 回测结果")
    print("=" * 50)
    for k, v in stats.items():
        print(f"  {k}: {v}")

    # 保存交易记录
    if trades:
        trade_df = pd.DataFrame([
            {
                "entry_time": t.entry_time,
                "exit_time": t.exit_time,
                "direction": t.direction,
                "entry_price": t.entry_price,
                "exit_price": t.exit_price,
                "pnl": t.pnl,
                "commission": t.commission,
            }
            for t in trades
        ])
        trade_df.to_csv("trades.csv", index=False)
        print(f"\n📁 交易记录已保存: trades.csv ({len(trades)} 笔)")

    # 保存权益曲线
    equity_curve.to_csv("equity_curve.csv", header=["equity"])
    print(f"📁 权益曲线已保存: equity_curve.csv")

    print("\n✅ 回测完成。")


if __name__ == "__main__":
    main()
