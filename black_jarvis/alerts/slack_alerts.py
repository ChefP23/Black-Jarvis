"""
╔══════════════════════════════════════════════════════════════════╗
║           BLACK JARVIS - SLACK ALERT SYSTEM                     ║
║       Pushes trade signals & results to your phone              ║
╚══════════════════════════════════════════════════════════════════╝

Usage:
    from alerts.slack_alerts import SlackAlerter
    alerter = SlackAlerter()
    alerter.send_signal(trade)
    alerter.send_daily_summary(result)
"""

import os
import requests
import json
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()


class SlackAlerter:
    """Sends formatted alerts to your Slack workspace"""

    def __init__(self):
        self.webhook_url = os.environ.get("SLACK_WEBHOOK_URL")
        self.bot_token = os.environ.get("SLACK_BOT_TOKEN")
        self.channel = os.environ.get("SLACK_CHANNEL", "#eat-signals")
        if not self.webhook_url and not self.bot_token:
            print("⚠️  No Slack credentials found in .env - alerts disabled")

    def _send(self, blocks: list, text: str = "Black Jarvis Alert") -> bool:
        if not self.webhook_url:
            print(f"[SLACK DISABLED] {text}")
            return False
        payload = {"text": text, "blocks": blocks}
        resp = requests.post(self.webhook_url, json=payload, timeout=10)
        return resp.status_code == 200

    def send_premarket_bias(self, bias: dict, date: str):
        """Send pre-market bias report every morning"""
        gap = bias.get('gap_pct', 0)
        direction = bias['bias']
        score = bias.get('score', 0)

        emoji = "🟢" if direction == "LONG" else "🔴" if direction == "SHORT" else "🟡"
        gap_str = f"+{gap:.2f}%" if gap > 0 else f"{gap:.2f}%"

        blocks = [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": f"🎯 Black Jarvis | Pre-Market Bias — {date}"}
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Bias:*\n{emoji} {direction}"},
                    {"type": "mrkdwn", "text": f"*Confidence Score:*\n{score}/5"},
                    {"type": "mrkdwn", "text": f"*Gap:*\n{gap_str}"},
                    {"type": "mrkdwn", "text": f"*PM High/Low:*\n{bias.get('pm_high', 'N/A')} / {bias.get('pm_low', 'N/A')}"},
                ]
            },
            {"type": "divider"}
        ]
        self._send(blocks, f"Pre-Market Bias: {direction}")
        print(f"📱 Slack: Pre-market bias sent → {direction}")

    def send_entry_signal(self, direction: str, price: float, sl: float,
                          tp: float, rrr: float, atr: float):
        """Alert when E.A.T. entry signal fires"""
        emoji = "🟢 LONG" if direction == "LONG" else "🔴 SHORT"
        risk = abs(price - sl)
        reward = abs(tp - price)
        risk_ticks = int(risk * 4)
        reward_ticks = int(reward * 4)

        blocks = [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": f"⚡ E.A.T. SIGNAL FIRED — {emoji}"}
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Entry:*\n`{price:.2f}`"},
                    {"type": "mrkdwn", "text": f"*Stop Loss:*\n`{sl:.2f}` (-{risk_ticks} ticks)"},
                    {"type": "mrkdwn", "text": f"*Take Profit:*\n`{tp:.2f}` (+{reward_ticks} ticks)"},
                    {"type": "mrkdwn", "text": f"*R:R Ratio:*\n`1:{rrr:.1f}`"},
                    {"type": "mrkdwn", "text": f"*ATR:*\n`{atr:.2f}`"},
                    {"type": "mrkdwn", "text": f"*Time:*\n{datetime.now().strftime('%H:%M:%S')}"},
                ]
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*MES Contract:* 1 unit = ${risk * 4 * 1.25:.2f} risk"
                }
            },
            {"type": "divider"}
        ]
        self._send(blocks, f"SIGNAL: {direction} MES @ {price:.2f}")
        print(f"📱 Slack: {direction} signal sent @ {price:.2f}")

    def send_trade_closed(self, trade):
        """Alert when trade closes"""
        emoji = "✅ WIN" if trade.net_pnl > 0 else "❌ LOSS"
        pnl_str = f"+${trade.net_pnl:.2f}" if trade.net_pnl > 0 else f"-${abs(trade.net_pnl):.2f}"

        blocks = [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": f"{emoji} | Trade Closed — {trade.direction}"}
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Net P&L:*\n`{pnl_str}`"},
                    {"type": "mrkdwn", "text": f"*Exit Reason:*\n{trade.exit_reason}"},
                    {"type": "mrkdwn", "text": f"*Entry:*\n`{trade.entry_price:.2f}`"},
                    {"type": "mrkdwn", "text": f"*Exit:*\n`{trade.exit_price:.2f}`"},
                    {"type": "mrkdwn", "text": f"*Ticks:*\n{trade.pnl_ticks:+d}"},
                    {"type": "mrkdwn", "text": f"*Hold Time:*\n{getattr(trade, 'hold_time_minutes', '?')} min"},
                ]
            },
            {"type": "divider"}
        ]
        self._send(blocks, f"Trade closed: {pnl_str}")
        print(f"📱 Slack: Trade closed → {pnl_str}")

    def send_daily_summary(self, trades: list, daily_pnl: float):
        """End of day P&L summary"""
        wins = [t for t in trades if t.net_pnl > 0]
        losses = [t for t in trades if t.net_pnl <= 0]
        win_rate = (len(wins) / len(trades) * 100) if trades else 0
        pnl_str = f"+${daily_pnl:.2f}" if daily_pnl > 0 else f"-${abs(daily_pnl):.2f}"
        day_grade = "🔥 A" if daily_pnl > 100 else "✅ B" if daily_pnl > 0 else "⚠️ C" if daily_pnl > -100 else "🚨 D"

        blocks = [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": f"📊 Daily Summary — {datetime.now().strftime('%m/%d/%Y')}"}
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Daily P&L:*\n`{pnl_str}`"},
                    {"type": "mrkdwn", "text": f"*Grade:*\n{day_grade}"},
                    {"type": "mrkdwn", "text": f"*Trades:*\n{len(trades)}"},
                    {"type": "mrkdwn", "text": f"*Win Rate:*\n{win_rate:.0f}%"},
                    {"type": "mrkdwn", "text": f"*Wins:*\n{len(wins)}"},
                    {"type": "mrkdwn", "text": f"*Losses:*\n{len(losses)}"},
                ]
            },
            {"type": "divider"}
        ]
        self._send(blocks, f"Daily Summary: {pnl_str}")
        print(f"📱 Slack: Daily summary sent → {pnl_str}")

    def send_backtest_complete(self, result):
        """Notify when a backtest finishes"""
        pnl_str = f"+${result.total_pnl:.2f}" if result.total_pnl > 0 else f"-${abs(result.total_pnl):.2f}"
        blocks = [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": "🤖 Backtest Complete — E.A.T. MES"}
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Total P&L:*\n`{pnl_str}`"},
                    {"type": "mrkdwn", "text": f"*Win Rate:*\n{result.win_rate:.1f}%"},
                    {"type": "mrkdwn", "text": f"*Profit Factor:*\n{result.profit_factor:.2f}"},
                    {"type": "mrkdwn", "text": f"*Trades:*\n{result.total_trades}"},
                    {"type": "mrkdwn", "text": f"*Max Drawdown:*\n${result.max_drawdown:.2f}"},
                    {"type": "mrkdwn", "text": f"*Sharpe:*\n{result.sharpe_ratio:.2f}"},
                ]
            }
        ]
        self._send(blocks, f"Backtest done: {pnl_str}")
        print(f"📱 Slack: Backtest results sent")
