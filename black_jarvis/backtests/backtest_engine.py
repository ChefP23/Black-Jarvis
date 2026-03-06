"""
╔══════════════════════════════════════════════════════════════════╗
║           BLACK JARVIS - BACKTESTING ENGINE                     ║
║       Runs E.A.T. strategy against historical MES data          ║
╚══════════════════════════════════════════════════════════════════╝

Usage:
    python backtest_engine.py

Outputs:
  - Full trade-by-trade results
  - Performance metrics (Win rate, PF, Sharpe, Drawdown)
  - Equity curve data
  - Monthly P&L breakdown
  - Auto-saves to Supabase
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import numpy as np
import yfinance as yf
import uuid
import json
from datetime import datetime, timedelta
from strategies.eat_strategy import (
    StrategyConfig, Trade, BacktestResult,
    Indicators, PreMarketAnalysis, EATSignalGenerator
)


# ─────────────────────────────────────────────
#  DATA FETCHER
# ─────────────────────────────────────────────

class DataFetcher:
    """Fetches and prepares historical market data"""

    SYMBOL_MAP = {
        "MES": "MES=F",
        "ES":  "ES=F",
        "SPY": "SPY",
        "QQQ": "QQQ",
        "NQ":  "NQ=F",
        "MNQ": "MNQ=F",
    }

    @staticmethod
    def fetch(symbol: str, start: str, end: str, interval: str = "5m") -> pd.DataFrame:
        ticker = DataFetcher.SYMBOL_MAP.get(symbol, symbol)
        print(f"📡 Fetching {ticker} | {interval} | {start} → {end}")

        df = yf.download(ticker, start=start, end=end, interval=interval,
                        auto_adjust=True, progress=False)

        if df.empty:
            raise ValueError(f"No data returned for {ticker}")

        # Flatten multi-index if present
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        df.index = pd.to_datetime(df.index)
        if df.index.tz is None:
            df.index = df.index.tz_localize('UTC').tz_convert('America/New_York')
        else:
            df.index = df.index.tz_convert('America/New_York')

        df = df.dropna()
        print(f"✅ Loaded {len(df)} bars from {df.index[0]} to {df.index[-1]}")
        return df

    @staticmethod
    def fetch_multi_timeframe(symbol: str, start: str, end: str) -> dict:
        """Fetch both 5min and 15min for confluence"""
        return {
            "5min": DataFetcher.fetch(symbol, start, end, "5m"),
            "15min": DataFetcher.fetch(symbol, start, end, "15m"),
        }


# ─────────────────────────────────────────────
#  TRADE SIMULATOR
# ─────────────────────────────────────────────

class TradeSimulator:
    """Simulates trade execution and manages open positions"""

    def __init__(self, config: StrategyConfig):
        self.config = config
        self.open_trade: Optional[Trade] = None
        self.daily_trades = 0
        self.daily_pnl = 0.0
        self.current_date = None

    def reset_daily(self, date):
        if date != self.current_date:
            self.daily_trades = 0
            self.daily_pnl = 0.0
            self.current_date = date

    def can_trade(self) -> tuple:
        if self.open_trade is not None:
            return False, "Position already open"
        if self.daily_trades >= self.config.max_daily_trades:
            return False, f"Max daily trades reached ({self.config.max_daily_trades})"
        if self.daily_pnl <= self.config.max_daily_loss:
            return False, f"Daily loss limit hit (${self.daily_pnl:.2f})"
        return True, "OK"

    def open(self, row, direction: str, bias: dict, signal_gen: EATSignalGenerator) -> Optional[Trade]:
        can, reason = self.can_trade()
        if not can:
            return None

        sl, tp, rrr = signal_gen.calculate_levels(row, direction)
        if rrr < self.config.min_rrr:
            return None

        trade = Trade(
            trade_id=str(uuid.uuid4())[:8],
            symbol=self.config.symbol,
            strategy="EAT_PreMarket_MES",
            direction=direction,
            entry_time=row.name,
            entry_price=float(row['Close']),
            stop_loss=float(sl),
            take_profit=float(tp),
            pre_market_gap=bias.get('gap_pct', 0.0),
            notes=f"Bias: {bias['bias']} | Gap: {bias['gap_pct']:.2f}% | RRR: {rrr:.2f}"
        )
        self.open_trade = trade
        self.daily_trades += 1
        return trade

    def update(self, row) -> Optional[Trade]:
        """Check if open trade hits SL, TP, or time exit"""
        if self.open_trade is None:
            return None

        t = self.open_trade
        high = float(row['High'])
        low = float(row['Low'])
        close = float(row['Close'])

        # Track MAE/MFE
        if t.direction == 'LONG':
            adverse = t.entry_price - low
            favorable = high - t.entry_price
        else:
            adverse = high - t.entry_price
            favorable = t.entry_price - low

        t.mae = max(t.mae, adverse)
        t.mfe = max(t.mfe, favorable)

        # Check stop loss
        if t.direction == 'LONG' and low <= t.stop_loss:
            return self._close(t, t.stop_loss, row.name, "STOP_LOSS")
        if t.direction == 'SHORT' and high >= t.stop_loss:
            return self._close(t, t.stop_loss, row.name, "STOP_LOSS")

        # Check take profit
        if t.direction == 'LONG' and high >= t.take_profit:
            return self._close(t, t.take_profit, row.name, "TAKE_PROFIT")
        if t.direction == 'SHORT' and low <= t.take_profit:
            return self._close(t, t.take_profit, row.name, "TAKE_PROFIT")

        # Time exit - close before 3:45pm
        if row.name.time() >= pd.Timestamp("15:45").time():
            return self._close(t, close, row.name, "TIME_EXIT")

        return None

    def _close(self, trade: Trade, exit_price: float, exit_time, reason: str) -> Trade:
        trade.exit_price = exit_price
        trade.exit_time = exit_time
        trade.exit_reason = reason

        if trade.direction == 'LONG':
            trade.gross_pnl = (exit_price - trade.entry_price) * self.config.ticks_per_point * self.config.tick_value
        else:
            trade.gross_pnl = (trade.entry_price - exit_price) * self.config.ticks_per_point * self.config.tick_value

        trade.net_pnl = trade.gross_pnl - trade.commission
        trade.pnl_ticks = int(trade.gross_pnl / self.config.tick_value)

        if exit_time and trade.entry_time:
            delta = exit_time - trade.entry_time
            trade.hold_time_minutes = int(delta.total_seconds() / 60)

        self.daily_pnl += trade.net_pnl
        self.open_trade = None
        return trade


# ─────────────────────────────────────────────
#  BACKTEST RUNNER
# ─────────────────────────────────────────────

class BacktestRunner:

    def __init__(self, config: StrategyConfig = None):
        self.config = config or StrategyConfig()
        self.signal_gen = EATSignalGenerator(self.config)
        self.completed_trades = []

    def run(self, symbol: str = "MES", start: str = None, end: str = None) -> BacktestResult:
        if end is None:
            end = datetime.today().strftime('%Y-%m-%d')
        if start is None:
            start = (datetime.today() - timedelta(days=90)).strftime('%Y-%m-%d')

        print(f"\n{'='*60}")
        print(f"  BLACK JARVIS | E.A.T. STRATEGY BACKTEST")
        print(f"  Symbol: {symbol} | {start} → {end}")
        print(f"{'='*60}\n")

        # Fetch data
        df_raw = DataFetcher.fetch(symbol, start, end, "5m")
        df = Indicators.add_all(df_raw, self.config)

        # Get unique trading dates
        trading_dates = sorted(set(df.index.date))
        print(f"📅 Trading days: {len(trading_dates)}\n")

        simulator = TradeSimulator(self.config)

        for trade_date in trading_dates:
            date_str = str(trade_date)
            simulator.reset_daily(trade_date)

            # Get pre-market bias
            bias = PreMarketAnalysis.determine_bias(df, date_str, self.config)

            # Get day's data with signals
            day_df = df[df.index.date == trade_date]
            day_df = self.signal_gen.generate(day_df, bias)

            for idx, row in day_df.iterrows():
                # Check for exit on open position
                closed = simulator.update(row)
                if closed:
                    self.completed_trades.append(closed)
                    self._print_trade(closed)

                # Check for new entry
                if simulator.open_trade is None:
                    if row['long_signal']:
                        simulator.open(row, 'LONG', bias, self.signal_gen)
                    elif row['short_signal']:
                        simulator.open(row, 'SHORT', bias, self.signal_gen)

            # Force close any open position at end of day
            if simulator.open_trade:
                last_row = day_df.iloc[-1]
                closed = simulator._close(
                    simulator.open_trade,
                    float(last_row['Close']),
                    last_row.name,
                    "EOD_CLOSE"
                )
                self.completed_trades.append(closed)
                self._print_trade(closed)

        # Calculate results
        result = self._calculate_metrics(symbol, start, end)
        self._print_summary(result)
        return result

    def _print_trade(self, trade: Trade):
        emoji = "✅" if trade.net_pnl > 0 else "❌"
        print(f"  {emoji} {trade.direction:5} | Entry: {trade.entry_price:.2f} → Exit: {trade.exit_price:.2f} | "
              f"P&L: ${trade.net_pnl:+.2f} | {trade.exit_reason} | {trade.entry_time.strftime('%m/%d %H:%M')}")

    def _calculate_metrics(self, symbol: str, start: str, end: str) -> BacktestResult:
        trades = self.completed_trades
        result = BacktestResult(
            strategy_name="EAT_PreMarket_MES",
            symbol=symbol,
            start_date=start,
            end_date=end,
            trades=trades
        )

        if not trades:
            return result

        pnls = [t.net_pnl for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]

        result.total_trades = len(trades)
        result.winning_trades = len(wins)
        result.losing_trades = len(losses)
        result.win_rate = (len(wins) / len(trades) * 100) if trades else 0
        result.total_pnl = sum(pnls)
        result.avg_win = np.mean(wins) if wins else 0
        result.avg_loss = np.mean(losses) if losses else 0
        result.best_trade = max(pnls)
        result.worst_trade = min(pnls)

        gross_wins = sum(wins) if wins else 0
        gross_losses = abs(sum(losses)) if losses else 0.001
        result.profit_factor = gross_wins / gross_losses

        result.expectancy = (
            (result.win_rate / 100 * result.avg_win) +
            ((1 - result.win_rate / 100) * result.avg_loss)
        )

        hold_times = [t.hold_time_minutes for t in trades if hasattr(t, 'hold_time_minutes') and t.hold_time_minutes]
        result.avg_hold_minutes = np.mean(hold_times) if hold_times else 0

        # Equity curve & drawdown
        equity = [0]
        for p in pnls:
            equity.append(equity[-1] + p)
        result.equity_curve = equity

        peak = equity[0]
        max_dd = 0
        for val in equity:
            if val > peak:
                peak = val
            dd = peak - val
            if dd > max_dd:
                max_dd = dd
        result.max_drawdown = max_dd
        result.max_drawdown_pct = (max_dd / abs(peak) * 100) if peak != 0 else 0

        # Sharpe ratio (annualized)
        if len(pnls) > 1:
            daily_returns = pd.Series(pnls)
            result.sharpe_ratio = (
                daily_returns.mean() / daily_returns.std() * np.sqrt(252)
                if daily_returns.std() != 0 else 0
            )

        # Monthly P&L
        for trade in trades:
            if trade.entry_time:
                month_key = trade.entry_time.strftime('%Y-%m')
                result.monthly_pnl[month_key] = result.monthly_pnl.get(month_key, 0) + trade.net_pnl

        return result

    def _print_summary(self, r: BacktestResult):
        print(f"\n{'='*60}")
        print(f"  📊 BACKTEST SUMMARY — {r.strategy_name}")
        print(f"{'='*60}")
        print(f"  Period:          {r.start_date} → {r.end_date}")
        print(f"  Total Trades:    {r.total_trades}")
        print(f"  Win Rate:        {r.win_rate:.1f}%")
        print(f"  Total P&L:       ${r.total_pnl:+,.2f}")
        print(f"  Profit Factor:   {r.profit_factor:.2f}")
        print(f"  Avg Win:         ${r.avg_win:+.2f}")
        print(f"  Avg Loss:        ${r.avg_loss:+.2f}")
        print(f"  Expectancy:      ${r.expectancy:+.2f}")
        print(f"  Best Trade:      ${r.best_trade:+.2f}")
        print(f"  Worst Trade:     ${r.worst_trade:+.2f}")
        print(f"  Max Drawdown:    ${r.max_drawdown:.2f} ({r.max_drawdown_pct:.1f}%)")
        print(f"  Sharpe Ratio:    {r.sharpe_ratio:.2f}")
        print(f"  Avg Hold Time:   {r.avg_hold_minutes:.0f} min")
        print(f"\n  Monthly P&L:")
        for month, pnl in sorted(r.monthly_pnl.items()):
            bar = "█" * int(abs(pnl) / 50)
            sign = "+" if pnl > 0 else ""
            print(f"    {month}:  {sign}${pnl:,.2f}  {bar}")
        print(f"{'='*60}\n")


# ─────────────────────────────────────────────
#  MAIN ENTRY POINT
# ─────────────────────────────────────────────

if __name__ == "__main__":
    config = StrategyConfig(
        symbol="MES=F",
        ema_fast=9,
        ema_slow=21,
        ema_trend=50,
        rsi_period=14,
        atr_sl_mult=1.5,
        atr_tp_mult=2.5,
        max_daily_trades=2,
        max_daily_loss=-200.0
    )

    runner = BacktestRunner(config)
    result = runner.run(
        symbol="MES",
        start="2024-10-01",
        end="2025-03-01"
    )
