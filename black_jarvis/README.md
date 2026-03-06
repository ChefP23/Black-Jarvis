# ⚡ BLACK JARVIS — AI Trading System
### E.A.T. (Early Advantage Trading) | MES Futures | Powered by Claude

---

## 🗂️ File Structure

```
Black-Jarvis/
├── run.py                          ← Master entry point
├── requirements.txt
├── .env.example                    ← Copy to .env, fill in keys
│
├── strategies/
│   └── eat_strategy.py             ← E.A.T. core logic, indicators, signals
│
├── backtests/
│   └── backtest_engine.py          ← Full backtesting engine with metrics
│
├── trade_log/
│   └── logger.py                   ← Supabase trade & backtest logger
│
└── alerts/
    └── slack_alerts.py             ← Slack signal & summary alerts
```

---

## 🚀 Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Set up environment
cp .env.example .env
# Edit .env with your Supabase and Slack keys

# 3. Run backtest (last 90 days)
python run.py backtest

# 4. Run backtest (custom range)
python run.py backtest --days 30

# 5. View live stats from Supabase
python run.py stats

# 6. Generate today's bias signal
python run.py signal
```

---

## 📊 E.A.T. Strategy Rules

**Pre-Market Analysis (4:00am – 9:30am)**
- Calculates overnight gap %
- Determines directional bias (LONG / SHORT / NEUTRAL)
- Maps pre-market high and low

**Entry Window (9:30am – 11:00am EST)**

| Signal | Conditions Required |
|--------|-------------------|
| LONG  | Trend UP + EMA 9 crosses above EMA 21 + RSI < 65 + Price above VWAP + Bias not SHORT |
| SHORT | Trend DOWN + EMA 9 crosses below EMA 21 + RSI > 35 + Price below VWAP + Bias not LONG |

**Risk Management**
- Stop Loss: 1.5x ATR
- Take Profit: 2.5x ATR
- Min R:R Ratio: 1.5:1
- Max 2 trades/day
- Daily loss limit: -$200

---

## 🗄️ Supabase Tables

| Table | Description |
|-------|-------------|
| `trade_log` | Every trade entry/exit with P&L |
| `backtest_results` | Full backtest run metrics |
| `strategy_signals` | Real-time signal log |
| `daily_journal` | Pre-market bias & notes |
| `market_data` | OHLCV bar storage |
| `strategy_config` | Strategy parameters |

---

## 📱 Slack Alerts

Connects to your `#eat-signals` channel and sends:
- 🎯 Pre-market bias every morning
- ⚡ Entry signal when conditions fire
- ✅/❌ Trade close notification  
- 📊 End-of-day P&L summary
- 🤖 Backtest completion report

---

## 🔧 Customize Parameters

Edit `StrategyConfig` in `strategies/eat_strategy.py`:

```python
config = StrategyConfig(
    ema_fast=9,          # Fast EMA period
    ema_slow=21,         # Slow EMA period  
    ema_trend=50,        # Trend filter EMA
    atr_sl_mult=1.5,     # Stop loss ATR multiplier
    atr_tp_mult=2.5,     # Take profit ATR multiplier
    max_daily_trades=2,  # Max trades per day
    max_daily_loss=-200  # Kill switch loss limit
)
```

---

*Built by Chef Papi | Powered by Claude AI | Black Jarvis v1.0*
