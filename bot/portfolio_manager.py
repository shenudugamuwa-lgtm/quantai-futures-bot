import csv
import json
import os
import time
from datetime import datetime
from sentiment_engine import MarketSentimentEngine
from multi_scanner import MultiCoinScanner
from binance_executor import BinanceExchangeExecutor
from telegram_notifier import TelegramNotifier

class MultiCoinPortfolioManager:
    def __init__(self, symbols=None, timeframe='1h', initial_balance=10000.0, max_open_trades=3, alloc_per_trade=0.20, mode="PAPER", api_key="", secret_key="", tg_token="", tg_chat_id="", leverage=3):
        self.symbols = symbols or ['BTC/USDT', 'ETH/USDT', 'SOL/USDT', 'BNB/USDT', 'XRP/USDT', 'ADA/USDT']
        self.timeframe = timeframe
        self.max_open_trades = max_open_trades
        self.alloc_per_trade = alloc_per_trade
        self.leverage = int(leverage)
        self.fee_rate = 0.0005  # Binance Futures standard taker fee (0.05%)

        self.executor = BinanceExchangeExecutor(api_key=api_key, secret_key=secret_key, mode=mode, leverage=self.leverage)
        self.notifier = TelegramNotifier(bot_token=tg_token, chat_id=tg_chat_id)
        self.balance = self.executor.get_usdt_balance(initial_balance)
        self.initial_balance = self.balance

        self.pos_file = 'active_positions.json'
        self.active_positions = self._load_positions()

        self.scanner = MultiCoinScanner(symbols=self.symbols, timeframe=timeframe)
        self.sentiment_engine = MarketSentimentEngine(self.symbols[0])

        self.log_file = 'trade_logs.csv'
        self._init_log_file()

        self.last_sentiment_time = 0
        self.cached_macro = self.sentiment_engine.analyze_macro_environment()

    def _load_positions(self):
        if os.path.exists(self.pos_file):
            try:
                with open(self.pos_file, 'r') as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def save_positions(self):
        with open(self.pos_file, 'w') as f:
            json.dump(self.active_positions, f, indent=2)

    def _init_log_file(self):
        if not os.path.exists(self.log_file):
            with open(self.log_file, mode='w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(['Timestamp', 'Symbol', 'Action', 'Side', 'Price', 'PnL ($)', 'New Balance ($)'])

    def log_trade(self, symbol, action, side, price, pnl=0.0):
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with open(self.log_file, mode='a', newline='') as f:
            writer = csv.writer(f)
            writer.writerow([timestamp, symbol, action, side, f"{price:.4f}", f"{pnl:+.2f}", f"{self.balance:.2f}"])

    def step(self):
        now = datetime.now().strftime('%H:%M:%S')

        if self.executor.connected:
            self.balance = self.executor.get_usdt_balance(self.balance)

        if time.time() - self.last_sentiment_time > 300:
            self.cached_macro = self.sentiment_engine.analyze_macro_environment()
            self.last_sentiment_time = time.time()

        macro = self.cached_macro
        scan_df = self.scanner.scan_market(macro)
        recent_events = []
        state_changed = False

        for _, row in scan_df.iterrows():
            sym = row['Coin']
            price = row['_raw_price']
            atr = row['_raw_atr']
            if price <= 0:
                continue

            # 1. Manage Existing Active Futures Position
            if sym in self.active_positions:
                pos = self.active_positions[sym]
                pos_lev = pos.get('leverage', self.leverage)
                notional = pos['allocated_usd'] * pos_lev

                if pos['side'] == 'LONG':
                    if price >= pos['entry_price'] + (1.1 * pos['entry_atr']):
                        new_sl = max(pos['stop_loss'], pos['entry_price'] * 1.0025)
                        if new_sl != pos['stop_loss']:
                            pos['stop_loss'] = new_sl
                            state_changed = True

                    if price <= pos['stop_loss'] or price >= pos['take_profit']:
                        res = self.executor.close_market_order(sym, 'LONG', pos['qty'], price)
                        exit_p = res.get('filled_price', price)
                        status = "TAKE PROFIT" if exit_p >= pos['take_profit'] else "STOP LOSS / BE"
                        pnl_pct = (exit_p - pos['entry_price']) / pos['entry_price']
                        profit = (notional * pnl_pct) - (notional * self.fee_rate * 2)
                        if not self.executor.connected:
                            self.balance += profit
                        self.log_trade(sym, f"CLOSE ({status})", f"LONG {pos_lev}x", exit_p, profit)
                        recent_events.append(f"CLOSED LONG {sym} ({status}): {profit:+.2f} USD")
                        self.notifier.send_alert(f"🔔 *FUTURES CLOSED*\nPair: `{sym}` (LONG {pos_lev}x)\nReason: {status}\nPnL: `{profit:+.2f} USD`")
                        del self.active_positions[sym]
                        state_changed = True

                elif pos['side'] == 'SHORT':
                    if price <= pos['entry_price'] - (1.1 * pos['entry_atr']):
                        new_sl = min(pos['stop_loss'], pos['entry_price'] * 0.9975)
                        if new_sl != pos['stop_loss']:
                            pos['stop_loss'] = new_sl
                            state_changed = True

                    if price >= pos['stop_loss'] or price <= pos['take_profit']:
                        res = self.executor.close_market_order(sym, 'SHORT', pos['qty'], price)
                        exit_p = res.get('filled_price', price)
                        status = "TAKE PROFIT" if exit_p <= pos['take_profit'] else "STOP LOSS / BE"
                        pnl_pct = (pos['entry_price'] - exit_p) / pos['entry_price']
                        profit = (notional * pnl_pct) - (notional * self.fee_rate * 2)
                        if not self.executor.connected:
                            self.balance += profit
                        self.log_trade(sym, f"CLOSE ({status})", f"SHORT {pos_lev}x", exit_p, profit)
                        recent_events.append(f"CLOSED SHORT {sym} ({status}): {profit:+.2f} USD")
                        self.notifier.send_alert(f"🔔 *FUTURES CLOSED*\nPair: `{sym}` (SHORT {pos_lev}x)\nReason: {status}\nPnL: `{profit:+.2f} USD`")
                        del self.active_positions[sym]
                        state_changed = True

            # 2. Check for New 7/7 Futures Entry (Both LONG and SHORT)
            elif len(self.active_positions) < self.max_open_trades:
                if row['_long_score'] == 7:
                    allocated = self.balance * self.alloc_per_trade
                    sl_p = price - (1.5 * atr)
                    tp_p = price + (2.2 * atr)
                    order_res = self.executor.execute_market_order(sym, 'LONG', allocated, price, stop_loss=sl_p, take_profit=tp_p)
                    if order_res.get('success'):
                        fill_p = order_res['filled_price']
                        self.active_positions[sym] = {
                            'side': 'LONG',
                            'leverage': self.leverage,
                            'entry_price': fill_p,
                            'entry_atr': atr,
                            'stop_loss': fill_p - (1.5 * atr),
                            'take_profit': fill_p + (2.2 * atr),
                            'allocated_usd': allocated,
                            'qty': order_res['qty'],
                            'opened_at': now
                        }
                        self.log_trade(sym, f"OPEN [{self.executor.mode}]", f"LONG {self.leverage}x", fill_p)
                        recent_events.append(f"OPENED FUTURES LONG {sym} ({self.leverage}x) @ ${fill_p:,.4f}")
                        self.notifier.send_alert(f"🚀 *7/7 FUTURES LONG ({self.leverage}x)*\nPair: `{sym}`\nEntry: `${fill_p:,.4f}`\nSL: `${fill_p - (1.5 * atr):,.4f}` | TP: `${fill_p + (2.2 * atr):,.4f}`")
                        state_changed = True
                    else:
                        recent_events.append(f"LONG ORDER FAILED {sym}: {order_res.get('error')}")

                elif row['_short_score'] == 7:
                    allocated = self.balance * self.alloc_per_trade
                    sl_p = price + (1.5 * atr)
                    tp_p = price - (2.2 * atr)
                    order_res = self.executor.execute_market_order(sym, 'SHORT', allocated, price, stop_loss=sl_p, take_profit=tp_p)
                    if order_res.get('success'):
                        fill_p = order_res['filled_price']
                        self.active_positions[sym] = {
                            'side': 'SHORT',
                            'leverage': self.leverage,
                            'entry_price': fill_p,
                            'entry_atr': atr,
                            'stop_loss': fill_p + (1.5 * atr),
                            'take_profit': fill_p - (2.2 * atr),
                            'allocated_usd': allocated,
                            'qty': order_res['qty'],
                            'opened_at': now
                        }
                        self.log_trade(sym, f"OPEN [{self.executor.mode}]", f"SHORT {self.leverage}x", fill_p)
                        recent_events.append(f"OPENED FUTURES SHORT {sym} ({self.leverage}x) @ ${fill_p:,.4f}")
                        self.notifier.send_alert(f"🔻 *7/7 FUTURES SHORT ({self.leverage}x)*\nPair: `{sym}`\nEntry: `${fill_p:,.4f}`\nSL: `${fill_p + (1.5 * atr):,.4f}` | TP: `${fill_p - (2.2 * atr):,.4f}`")
                        state_changed = True
                    else:
                        recent_events.append(f"SHORT ORDER FAILED {sym}: {order_res.get('error')}")

        if state_changed:
            self.save_positions()

        return {
            'time': now,
            'scan_df': scan_df,
            'macro': macro,
            'events': recent_events
        }