"""
╔══════════════════════════════════════════════════════════════════╗
║           BLACK JARVIS - SUPABASE TRADE LOGGER                  ║
║       Auto-saves all trades & backtest results to database      ║
╚══════════════════════════════════════════════════════════════════╝

Usage:
    from trade_log.logger import TradeLogger
    logger = TradeLogger()
    logger.log_trade(trade)
    logger.log_backtest(result)
"""

import os
import json
import uuid
from datetime import datetime
from supabase import create_client, Client
from dotenv import load_dotenv

load_dotenv()


class TradeLogger:
    """Handles all Supabase logging for Black Jarvis"""

    def __init__(self):
        url = os.environ.get("SUPABASE_URL")
        key = os.environ.get("SUPABASE_KEY")
        if not url or not key:
            raise EnvironmentError(
                "Missing SUPABASE_URL or SUPABASE_KEY in .env file"
            )
        self.client: Client = create_client(url, key)
        print("✅ Connected to Supabase")

    def log_trade(self, trade) -> dict:
        """Log a single completed trade"""
        data = {
            "trade_id": trade.trade_id,
            "symbol": trade.symbol,
            "strategy_name": trade.strategy,
            "direction": trade.direction,
            "entry_time": trade.entry_time.isoformat() if trade.entry_time else None,
            "entry_price": float(trade.entry_price) if trade.entry_price else None,
            "exit_time": trade.exit_time.isoformat() if trade.exit_time else None,
            "exit_price": float(trade.exit_price) if trade.exit_price else None,
            "quantity": trade.quantity,
            "gross_pnl": round(float(trade.gross_pnl), 2),
            "commission": round(float(trade.commission), 2),
            "net_pnl": round(float(trade.net_pnl), 2),
            "pnl_ticks": int(trade.pnl_ticks),
            "mae": round(float(trade.mae), 4),
            "mfe": round(float(trade.mfe), 4),
            "hold_time_minutes": getattr(trade, 'hold_time_minutes', None),
            "exit_reason": trade.exit_reason,
            "pre_market_gap": round(float(trade.pre_market_gap), 4),
            "notes": trade.notes,
        }

        result = self.client.table("trade_log").upsert(data).execute()
        print(f"  💾 Trade logged: {trade.trade_id} | P&L: ${trade.net_pnl:+.2f}")
        return result.data

    def log_all_trades(self, trades: list) -> int:
        """Bulk log all trades from a backtest"""
        count = 0
        for trade in trades:
            if trade.exit_price is not None:
                self.log_trade(trade)
                count += 1
        print(f"\n✅ Logged {count} trades to Supabase")
        return count

    def log_backtest(self, result) -> dict:
        """Save full backtest result to database"""
        run_id = str(uuid.uuid4())[:12]
        data = {
            "run_id": run_id,
            "strategy_name": result.strategy_name,
            "symbol": result.symbol,
            "start_date": result.start_date,
            "end_date": result.end_date,
            "total_trades": result.total_trades,
            "winning_trades": result.winning_trades,
            "losing_trades": result.losing_trades,
            "win_rate": round(float(result.win_rate), 2),
            "total_pnl": round(float(result.total_pnl), 2),
            "avg_win": round(float(result.avg_win), 2),
            "avg_loss": round(float(result.avg_loss), 2),
            "profit_factor": round(float(result.profit_factor), 4),
            "max_drawdown": round(float(result.max_drawdown), 2),
            "max_drawdown_pct": round(float(result.max_drawdown_pct), 4),
            "sharpe_ratio": round(float(result.sharpe_ratio), 4),
            "avg_hold_minutes": round(float(result.avg_hold_minutes), 2),
            "best_trade": round(float(result.best_trade), 2),
            "worst_trade": round(float(result.worst_trade), 2),
            "expectancy": round(float(result.expectancy), 4),
            "equity_curve": json.dumps(result.equity_curve),
            "monthly_pnl": json.dumps(result.monthly_pnl),
        }

        res = self.client.table("backtest_results").insert(data).execute()
        print(f"\n✅ Backtest saved | Run ID: {run_id}")
        return res.data

    def log_signal(self, strategy: str, symbol: str, signal_type: str,
                   price: float, timeframe: str = "5min", notes: str = "") -> dict:
        """Log a live trading signal"""
        data = {
            "strategy_name": strategy,
            "symbol": symbol,
            "signal_type": signal_type,
            "signal_time": datetime.now().isoformat(),
            "price": float(price),
            "timeframe": timeframe,
            "notes": notes,
            "triggered": False,
        }
        result = self.client.table("strategy_signals").insert(data).execute()
        return result.data

    def log_journal(self, trade_date: str, bias: str, gap: float,
                    plan: str, key_levels: str = "") -> dict:
        """Log daily pre-market journal entry"""
        data = {
            "trade_date": trade_date,
            "pre_market_bias": bias,
            "spy_premarket_gap": round(float(gap), 4),
            "plan": plan,
            "key_levels": key_levels,
        }
        result = self.client.table("daily_journal").upsert(data).execute()
        print(f"  📓 Journal logged for {trade_date}")
        return result.data

    def get_performance_summary(self, strategy: str = "EAT_PreMarket_MES") -> dict:
        """Pull live performance stats from database"""
        result = self.client.table("trade_log") \
            .select("*") \
            .eq("strategy_name", strategy) \
            .execute()

        trades = result.data
        if not trades:
            return {"message": "No trades found"}

        pnls = [t['net_pnl'] for t in trades if t['net_pnl'] is not None]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]

        return {
            "total_trades": len(trades),
            "win_rate": round(len(wins) / len(trades) * 100, 1),
            "total_pnl": round(sum(pnls), 2),
            "avg_win": round(sum(wins) / len(wins), 2) if wins else 0,
            "avg_loss": round(sum(losses) / len(losses), 2) if losses else 0,
            "profit_factor": round(sum(wins) / abs(sum(losses)), 2) if losses else 999,
        }

    def get_recent_trades(self, limit: int = 10) -> list:
        """Pull most recent trades"""
        result = self.client.table("trade_log") \
            .select("*") \
            .order("entry_time", desc=True) \
            .limit(limit) \
            .execute()
        return result.data
