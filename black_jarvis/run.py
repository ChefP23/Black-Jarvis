"""
╔══════════════════════════════════════════════════════════════════╗
║           BLACK JARVIS — MASTER RUN SCRIPT                      ║
║   Run backtest, log results, send Slack summary — one command   ║
╚══════════════════════════════════════════════════════════════════╝

QUICK START:
  1. pip install -r requirements.txt
  2. Copy .env.example to .env and fill in keys
  3. python run.py

COMMANDS:
  python run.py backtest           → Run full backtest
  python run.py backtest --days 30 → Last 30 days only
  python run.py stats              → Show live stats from Supabase
  python run.py signal             → Generate today's signal
"""

import sys
import argparse
from datetime import datetime, timedelta

def run_backtest(days: int = 90, save_db: bool = True, slack: bool = True):
    from backtests.backtest_engine import BacktestRunner, StrategyConfig
    from trade_log.logger import TradeLogger
    from alerts.slack_alerts import SlackAlerter

    config = StrategyConfig()
    runner = BacktestRunner(config)

    end = datetime.today().strftime('%Y-%m-%d')
    start = (datetime.today() - timedelta(days=days)).strftime('%Y-%m-%d')

    result = runner.run(symbol="MES", start=start, end=end)

    if save_db:
        try:
            logger = TradeLogger()
            logger.log_all_trades(result.trades)
            logger.log_backtest(result)
        except Exception as e:
            print(f"⚠️  DB logging skipped: {e}")

    if slack:
        try:
            alerter = SlackAlerter()
            alerter.send_backtest_complete(result)
        except Exception as e:
            print(f"⚠️  Slack alert skipped: {e}")

    return result

def show_stats():
    from trade_log.logger import TradeLogger
    logger = TradeLogger()
    stats = logger.get_performance_summary()
    recent = logger.get_recent_trades(5)

    print("\n📊 LIVE PERFORMANCE — Black Jarvis")
    print("=" * 40)
    for k, v in stats.items():
        print(f"  {k}: {v}")
    print("\n🕐 Recent Trades:")
    for t in recent:
        pnl = t.get('net_pnl', 0)
        emoji = "✅" if pnl > 0 else "❌"
        print(f"  {emoji} {t.get('direction')} | ${pnl:+.2f} | {t.get('exit_reason')} | {t.get('entry_time', '')[:16]}")

def generate_signal():
    import yfinance as yf
    import pandas as pd
    from strategies.eat_strategy import StrategyConfig, Indicators, PreMarketAnalysis, EATSignalGenerator
    from datetime import datetime

    config = StrategyConfig()
    today = datetime.today().strftime('%Y-%m-%d')

    df = yf.download("MES=F", period="5d", interval="5m", auto_adjust=True, progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df.index = pd.to_datetime(df.index)
    if df.index.tz is None:
        df.index = df.index.tz_localize('UTC').tz_convert('America/New_York')
    else:
        df.index = df.index.tz_convert('America/New_York')

    df = Indicators.add_all(df, config)
    bias = PreMarketAnalysis.determine_bias(df, today, config)

    print(f"\n🎯 TODAY'S BIAS — {today}")
    print(f"  Direction: {bias['bias']}")
    print(f"  Gap: {bias['gap_pct']:+.2f}%")
    print(f"  Score: {bias['score']}")
    print(f"  PM High: {bias['pm_high']}")
    print(f"  PM Low:  {bias['pm_low']}")
    print(f"\n  Watch for {bias['bias']} setups 9:30–11:00am EST")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Black Jarvis Trading System")
    parser.add_argument("command", choices=["backtest", "stats", "signal"],
                        nargs="?", default="backtest")
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--no-db", action="store_true")
    parser.add_argument("--no-slack", action="store_true")
    args = parser.parse_args()

    if args.command == "backtest":
        run_backtest(days=args.days, save_db=not args.no_db, slack=not args.no_slack)
    elif args.command == "stats":
        show_stats()
    elif args.command == "signal":
        generate_signal()
