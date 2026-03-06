"""
╔══════════════════════════════════════════════════════════════════╗
║           BLACK JARVIS - E.A.T. STRATEGY ENGINE                 ║
║       Early Advantage Trading | MES Futures | 5 & 15 min        ║
╚══════════════════════════════════════════════════════════════════╝

Strategy Logic:
  - Pre-market bias determination (4am - 9:30am)
  - Entry window: 9:30am - 11:00am EST
  - Uses EMA crossover + RSI + ATR for entries
  - Dynamic stop loss and take profit via ATR
  - Gap analysis for directional bias
"""

import pandas as pd
import numpy as np
from datetime import datetime, time
from dataclasses import dataclass, field
from typing import Optional
import warnings
warnings.filterwarnings('ignore')


# ─────────────────────────────────────────────
#  DATA CLASSES
# ─────────────────────────────────────────────

@dataclass
class StrategyConfig:
    symbol: str = "MES=F"
    timeframe: str = "5min"
    ema_fast: int = 9
    ema_slow: int = 21
    ema_trend: int = 50
    rsi_period: int = 14
    rsi_oversold: float = 35
    rsi_overbought: float = 65
    atr_period: int = 14
    atr_sl_mult: float = 1.5
    atr_tp_mult: float = 2.5
    min_rrr: float = 1.5
    entry_start: str = "09:30"
    entry_end: str = "11:00"
    max_daily_trades: int = 3
    max_daily_loss: float = -150.0
    tick_value: float = 1.25        # MES = $1.25 per tick
    ticks_per_point: int = 4        # 4 ticks per point


@dataclass
class Trade:
    trade_id: str
    symbol: str
    strategy: str
    direction: str                  # LONG or SHORT
    entry_time: datetime
    entry_price: float
    stop_loss: float
    take_profit: float
    quantity: int = 1
    exit_time: Optional[datetime] = None
    exit_price: Optional[float] = None
    exit_reason: Optional[str] = None
    gross_pnl: float = 0.0
    commission: float = 2.10        # Typical MES commission round-trip
    net_pnl: float = 0.0
    pnl_ticks: int = 0
    mae: float = 0.0                # Max adverse excursion
    mfe: float = 0.0                # Max favorable excursion
    pre_market_gap: float = 0.0
    notes: str = ""


@dataclass
class BacktestResult:
    strategy_name: str
    symbol: str
    start_date: str
    end_date: str
    trades: list = field(default_factory=list)
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0
    total_pnl: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    profit_factor: float = 0.0
    max_drawdown: float = 0.0
    max_drawdown_pct: float = 0.0
    sharpe_ratio: float = 0.0
    avg_hold_minutes: float = 0.0
    best_trade: float = 0.0
    worst_trade: float = 0.0
    expectancy: float = 0.0
    equity_curve: list = field(default_factory=list)
    monthly_pnl: dict = field(default_factory=dict)


# ─────────────────────────────────────────────
#  INDICATOR CALCULATIONS
# ─────────────────────────────────────────────

class Indicators:
    """All technical indicator calculations for Black Jarvis"""

    @staticmethod
    def ema(series: pd.Series, period: int) -> pd.Series:
        return series.ewm(span=period, adjust=False).mean()

    @staticmethod
    def rsi(series: pd.Series, period: int = 14) -> pd.Series:
        delta = series.diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)
        avg_gain = gain.ewm(span=period, adjust=False).mean()
        avg_loss = loss.ewm(span=period, adjust=False).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        return 100 - (100 / (1 + rs))

    @staticmethod
    def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
        tr1 = high - low
        tr2 = (high - close.shift()).abs()
        tr3 = (low - close.shift()).abs()
        true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        return true_range.ewm(span=period, adjust=False).mean()

    @staticmethod
    def vwap(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series) -> pd.Series:
        typical_price = (high + low + close) / 3
        return (typical_price * volume).cumsum() / volume.cumsum()

    @staticmethod
    def bollinger_bands(series: pd.Series, period: int = 20, std: float = 2.0):
        mid = series.rolling(period).mean()
        std_dev = series.rolling(period).std()
        upper = mid + (std * std_dev)
        lower = mid - (std * std_dev)
        return upper, mid, lower

    @staticmethod
    def macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
        ema_fast = series.ewm(span=fast, adjust=False).mean()
        ema_slow = series.ewm(span=slow, adjust=False).mean()
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal, adjust=False).mean()
        histogram = macd_line - signal_line
        return macd_line, signal_line, histogram

    @staticmethod
    def add_all(df: pd.DataFrame, config: StrategyConfig) -> pd.DataFrame:
        """Add all indicators to dataframe"""
        df = df.copy()
        df['ema_fast'] = Indicators.ema(df['Close'], config.ema_fast)
        df['ema_slow'] = Indicators.ema(df['Close'], config.ema_slow)
        df['ema_trend'] = Indicators.ema(df['Close'], config.ema_trend)
        df['rsi'] = Indicators.rsi(df['Close'], config.rsi_period)
        df['atr'] = Indicators.atr(df['High'], df['Low'], df['Close'], config.atr_period)

        if 'Volume' in df.columns and df['Volume'].sum() > 0:
            df['vwap'] = Indicators.vwap(df['High'], df['Low'], df['Close'], df['Volume'])
        else:
            df['vwap'] = (df['High'] + df['Low'] + df['Close']) / 3

        df['bb_upper'], df['bb_mid'], df['bb_lower'] = Indicators.bollinger_bands(df['Close'])
        df['macd'], df['macd_signal'], df['macd_hist'] = Indicators.macd(df['Close'])

        # Crossover signals
        df['ema_cross_up'] = (df['ema_fast'] > df['ema_slow']) & (df['ema_fast'].shift() <= df['ema_slow'].shift())
        df['ema_cross_down'] = (df['ema_fast'] < df['ema_slow']) & (df['ema_fast'].shift() >= df['ema_slow'].shift())

        # Trend direction
        df['trend_up'] = df['ema_slow'] > df['ema_trend']
        df['trend_down'] = df['ema_slow'] < df['ema_trend']

        # Candle structure
        df['body'] = abs(df['Close'] - df['Open'])
        df['upper_wick'] = df['High'] - df[['Close', 'Open']].max(axis=1)
        df['lower_wick'] = df[['Close', 'Open']].min(axis=1) - df['Low']
        df['is_bullish'] = df['Close'] > df['Open']
        df['is_bearish'] = df['Close'] < df['Open']

        return df


# ─────────────────────────────────────────────
#  PRE-MARKET ANALYSIS
# ─────────────────────────────────────────────

class PreMarketAnalysis:
    """Analyzes pre-market conditions to determine directional bias"""

    @staticmethod
    def get_gap(df: pd.DataFrame, trade_date: str) -> float:
        """Calculate overnight gap percentage"""
        try:
            day_data = df[df.index.date == pd.Timestamp(trade_date).date()]
            prev_day = df[df.index.date < pd.Timestamp(trade_date).date()]
            if day_data.empty or prev_day.empty:
                return 0.0
            prev_close = prev_day['Close'].iloc[-1]
            day_open = day_data['Open'].iloc[0]
            return ((day_open - prev_close) / prev_close) * 100
        except:
            return 0.0

    @staticmethod
    def get_premarket_high_low(df: pd.DataFrame, trade_date: str):
        """Get pre-market high and low (4am - 9:30am)"""
        try:
            day_data = df[df.index.date == pd.Timestamp(trade_date).date()]
            pm_data = day_data.between_time('04:00', '09:29')
            if pm_data.empty:
                return None, None
            return pm_data['High'].max(), pm_data['Low'].min()
        except:
            return None, None

    @staticmethod
    def determine_bias(df: pd.DataFrame, trade_date: str, config: StrategyConfig) -> dict:
        """
        Determine pre-market directional bias using:
        - Gap direction
        - Pre-market trend (EMA on PM data)
        - Key level holds/breaks
        """
        gap = PreMarketAnalysis.get_gap(df, trade_date)
        pm_high, pm_low = PreMarketAnalysis.get_premarket_high_low(df, trade_date)

        bias = "NEUTRAL"
        score = 0

        # Gap analysis
        if gap > 0.15:
            bias = "LONG"
            score += 2
        elif gap < -0.15:
            bias = "SHORT"
            score += 2
        elif gap > 0.05:
            score += 1
        elif gap < -0.05:
            score -= 1

        # Pre-market trend
        try:
            day_data = df[df.index.date == pd.Timestamp(trade_date).date()]
            pm_data = day_data.between_time('04:00', '09:29')
            if len(pm_data) >= 5:
                pm_ema = pm_data['Close'].ewm(span=9).mean()
                if pm_ema.iloc[-1] > pm_ema.iloc[-3]:
                    score += 1
                elif pm_ema.iloc[-1] < pm_ema.iloc[-3]:
                    score -= 1
        except:
            pass

        if score >= 2:
            bias = "LONG"
        elif score <= -2:
            bias = "SHORT"
        else:
            bias = "NEUTRAL"

        return {
            "bias": bias,
            "score": score,
            "gap_pct": gap,
            "pm_high": pm_high,
            "pm_low": pm_low,
            "gap_direction": "UP" if gap > 0 else "DOWN" if gap < 0 else "FLAT"
        }


# ─────────────────────────────────────────────
#  E.A.T. SIGNAL GENERATOR
# ─────────────────────────────────────────────

class EATSignalGenerator:
    """
    Generates Long/Short signals based on E.A.T. rules:

    LONG signal requires:
      1. Trend is UP (EMA slow > EMA trend)
      2. EMA fast crosses above EMA slow
      3. RSI is not overbought (< 65)
      4. Price above VWAP
      5. Pre-market bias is LONG or NEUTRAL
      6. Within entry window (9:30 - 11:00)

    SHORT signal requires:
      1. Trend is DOWN (EMA slow < EMA trend)
      2. EMA fast crosses below EMA slow
      3. RSI is not oversold (> 35)
      4. Price below VWAP
      5. Pre-market bias is SHORT or NEUTRAL
      6. Within entry window (9:30 - 11:00)
    """

    def __init__(self, config: StrategyConfig):
        self.config = config

    def generate(self, df: pd.DataFrame, bias: dict) -> pd.DataFrame:
        df = df.copy()
        entry_start = pd.Timestamp(self.config.entry_start).time()
        entry_end = pd.Timestamp(self.config.entry_end).time()

        in_window = df.index.time >= entry_start
        in_window &= df.index.time <= entry_end

        # LONG conditions
        long_signal = (
            in_window &
            df['ema_cross_up'] &
            df['trend_up'] &
            (df['rsi'] < self.config.rsi_overbought) &
            (df['rsi'] > 40) &
            (df['Close'] > df['vwap']) &
            (bias['bias'] != 'SHORT')
        )

        # SHORT conditions
        short_signal = (
            in_window &
            df['ema_cross_down'] &
            df['trend_down'] &
            (df['rsi'] > self.config.rsi_oversold) &
            (df['rsi'] < 60) &
            (df['Close'] < df['vwap']) &
            (bias['bias'] != 'LONG')
        )

        df['long_signal'] = long_signal
        df['short_signal'] = short_signal
        return df

    def calculate_levels(self, row: pd.Series, direction: str) -> tuple:
        """Calculate stop loss and take profit using ATR"""
        atr = row['atr']
        price = row['Close']

        if direction == 'LONG':
            stop_loss = price - (atr * self.config.atr_sl_mult)
            take_profit = price + (atr * self.config.atr_tp_mult)
        else:
            stop_loss = price + (atr * self.config.atr_sl_mult)
            take_profit = price - (atr * self.config.atr_tp_mult)

        # Verify RRR
        risk = abs(price - stop_loss)
        reward = abs(take_profit - price)
        rrr = reward / risk if risk > 0 else 0

        return stop_loss, take_profit, rrr
