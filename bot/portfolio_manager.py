import os
import json
import csv
from datetime import datetime
import pandas as pd


class PortfolioManager:
    def __init__(self, initial_balance=10000.0, max_positions=3, alloc_pct=0.20, leverage=3):
        self.initial_balance = float(initial_balance)
        self.balance = float(initial_balance)
        self.max_positions = int(max_positions)
        self.alloc_pct = float(alloc_pct)
        self.leverage = int(leverage)
        self.fee_rate = 0.0004
        self.state_file = "active_positions.json"
        self.log_file = "trade_logs.csv"
        self.daily_start_balance = float(initial_balance)
        self.current_day = datetime.utcnow().strftime("%Y-%m-%d")
        self.active_positions = {}
        self._load_state()

    def _load_state(self):
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, "r") as f:
                    data = json.load(f)
                    self.balance = float(data.get("balance", self.initial_balance))
                    self.active_positions = data.get("active_positions", {})
            except Exception:
                self.active_positions = {}

    def _save_state(self):
        try:
            with open(self.state_file, "w") as f:
                json.dump({
                    "balance": round(self.balance, 4),
                    "active_positions": self.active_positions
                }, f, indent=2)
        except Exception:
            pass

    def _log_closed_trade(self, symbol, side, entry_price, exit_price, pnl_usd, reason):
        file_exists = os.path.exists(self.log_file)
        try:
            with open(self.log_file, "a", newline="") as f:
                writer = csv.writer(f)
                if not file_exists:
                    writer.writerow(["Closed At", "Symbol", "Side", "Entry ($)", "Exit ($)", "Net PnL ($)", "Reason"])
                writer.writerow([
                    datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
                    symbol,
                    side,
                    round(entry_price, 4),
                    round(exit_price, 4),
                    round(pnl_usd, 2),
                    reason
                ])
        except Exception:
            pass

    def _check_daily_kill_switch(self) -> bool:
        today = datetime.utcnow().strftime("%Y-%m-%d")
        if today != self.current_day:
            self.current_day = today
            self.daily_start_balance = self.balance
        dd_pct = (self.daily_start_balance - self.balance) / self.daily_start_balance if self.daily_start_balance > 0 else 0.0
        return dd_pct >= 0.04

    def sync_with_exchange(self, executor):
        if getattr(executor, "mode", "PAPER") == "PAPER":
            return
        try:
            if hasattr(executor, "get_open_positions"):
                live_pos = executor.get_open_positions()
                if isinstance(live_pos, dict):
                    for sym in list(self.active_positions.keys()):
                        if sym not in live_pos:
                            del self.active_positions[sym]
                    self._save_state()
        except Exception:
            pass

    def update_positions(self, scan_df: pd.DataFrame, executor, notifier):
        if not self.active_positions or scan_df.empty:
            return

        price_map = {}
        atr_map = {}
        cfg_map = {}
        for _, row in scan_df.iterrows():
            sym = row["Coin"]
            price_map[sym] = float(row["_raw_price"])
            atr_map[sym] = float(row["_atr"])
            cfg_map[sym] = row["_tier_cfg"]

        closed_symbols = []

        for sym, pos in list(self.active_positions.items()):
            if sym not in price_map:
                continue

            curr_price = price_map[sym]
            atr = atr_map[sym]
            cfg = cfg_map[sym]
            entry = float(pos["entry_price"])
            side = pos["side"]
            notional = float(pos["notional_usd"])
            partial_taken = bool(pos.get("partial_taken", False))

            pos["current_price"] = curr_price
            rem_factor = 0.5 if partial_taken else 1.0

            if side == "LONG":
                unrealized = (notional * rem_factor) * ((curr_price - entry) / entry)
                pos["unrealized_pnl"] = unrealized

                # 1. Partial TP1 + Break-Even Lock
                if not partial_taken and curr_price >= entry + (cfg["be_mult"] * atr):
                    pos["partial_taken"] = True
                    half_notional = notional * 0.5
                    p1 = (half_notional * ((curr_price - entry) / entry)) - (half_notional * self.fee_rate * 2)
                    self.balance += p1
                    pos["realized_partial"] = pos.get("realized_partial", 0.0) + p1
                    pos["stop_loss"] = max(float(pos["stop_loss"]), entry * 1.002)

                # 2. Trailing Stop after TP1
                if pos.get("partial_taken", False):
                    pos["stop_loss"] = max(float(pos["stop_loss"]), curr_price - (cfg["sl_mult"] * 0.85 * atr))

                # 3. Check Exit (SL or TP)
                if curr_price <= float(pos["stop_loss"]):
                    pnl_rem = (notional * rem_factor) * ((curr_price - entry) / entry) - (notional * rem_factor * self.fee_rate * 2)
                    self.balance += pnl_rem
                    total_pnl = pos.get("realized_partial", 0.0) + pnl_rem
                    self._close_trade(sym, pos, curr_price, total_pnl, "Stop Loss / Trail", executor, notifier)
                    closed_symbols.append(sym)
                elif curr_price >= float(pos["take_profit"]):
                    pnl_rem = (notional * rem_factor) * ((curr_price - entry) / entry) - (notional * rem_factor * self.fee_rate * 2)
                    self.balance += pnl_rem
                    total_pnl = pos.get("realized_partial", 0.0) + pnl_rem
                    self._close_trade(sym, pos, curr_price, total_pnl, "Take Profit", executor, notifier)
                    closed_symbols.append(sym)

            elif side == "SHORT":
                unrealized = (notional * rem_factor) * ((entry - curr_price) / entry)
                pos["unrealized_pnl"] = unrealized

                if not partial_taken and curr_price <= entry - (cfg["be_mult"] * atr):
                    pos["partial_taken"] = True
                    half_notional = notional * 0.5
                    p1 = (half_notional * ((entry - curr_price) / entry)) - (half_notional * self.fee_rate * 2)
                    self.balance += p1
                    pos["realized_partial"] = pos.get("realized_partial", 0.0) + p1
                    pos["stop_loss"] = min(float(pos["stop_loss"]), entry * 0.998)

                if pos.get("partial_taken", False):
                    pos["stop_loss"] = min(float(pos["stop_loss"]), curr_price + (cfg["sl_mult"] * 0.85 * atr))

                if curr_price >= float(pos["stop_loss"]):
                    pnl_rem = (notional * rem_factor) * ((entry - curr_price) / entry) - (notional * rem_factor * self.fee_rate * 2)
                    self.balance += pnl_rem
                    total_pnl = pos.get("realized_partial", 0.0) + pnl_rem
                    self._close_trade(sym, pos, curr_price, total_pnl, "Stop Loss / Trail", executor, notifier)
                    closed_symbols.append(sym)
                elif curr_price <= float(pos["take_profit"]):
                    pnl_rem = (notional * rem_factor) * ((entry - curr_price) / entry) - (notional * rem_factor * self.fee_rate * 2)
                    self.balance += pnl_rem
                    total_pnl = pos.get("realized_partial", 0.0) + pnl_rem
                    self._close_trade(sym, pos, curr_price, total_pnl, "Take Profit", executor, notifier)
                    closed_symbols.append(sym)

        for sym in closed_symbols:
            self.active_positions.pop(sym, None)

        self._save_state()

    def _close_trade(self, sym, pos, exit_price, total_pnl, reason, executor, notifier):
        try:
            if hasattr(executor, "close_position"):
                executor.close_position(sym, pos["side"])
        except Exception:
            pass

        self._log_closed_trade(sym, pos["side"], float(pos["entry_price"]), exit_price, total_pnl, reason)
        try:
            if hasattr(notifier, "send_message"):
                notifier.send_message(
                    f"🔔 CLOSED {pos['side']} {sym}\n"
                    f"Reason: {reason} | Exit: ${exit_price:.4f}\n"
                    f"Net PnL: ${total_pnl:+.2f}"
                )
        except Exception:
            pass

    def process_new_signals(self, scan_df: pd.DataFrame, macro: dict, executor, notifier):
        if scan_df.empty or self._check_daily_kill_switch():
            return

        if len(self.active_positions) >= self.max_positions:
            return

        for _, row in scan_df.iterrows():
            if len(self.active_positions) >= self.max_positions:
                break

            sym = row["Coin"]
            sig = row["Signal"]
            if sym in self.active_positions or sig == "WAIT":
                continue

            side = "LONG" if "LONG" in sig else "SHORT"
            price = float(row["_raw_price"])
            sl = float(row["_sl"])
            tp = float(row["_tp"])
            cfg = row["_tier_cfg"]

            eff_alloc = self.alloc_pct * cfg["alloc_mult"]
            notional_usd = (self.balance * eff_alloc) * self.leverage

            try:
                if hasattr(executor, "open_position"):
                    executor.open_position(sym, side, notional_usd, sl, tp, self.leverage)
            except Exception:
                pass

            self.active_positions[sym] = {
                "side": side,
                "entry_price": price,
                "current_price": price,
                "stop_loss": sl,
                "take_profit": tp,
                "notional_usd": round(notional_usd, 2),
                "unrealized_pnl": 0.0,
                "partial_taken": False,
                "realized_partial": 0.0,
                "opened_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
            }

            try:
                if hasattr(notifier, "send_message"):
                    notifier.send_message(
                        f"🚀 NEW 10/10 {side} SIGNAL: {sym}\n"
                        f"Entry: ${price:.4f} | SL: ${sl:.4f} | TP: ${tp:.4f}\n"
                        f"Notional: ${notional_usd:.2f} ({self.leverage}x)"
                    )
            except Exception:
                pass

        self._save_state()


# Backward-compatible alias
RiskPortfolioManager = PortfolioManager