import ccxt
import pandas as pd
import numpy as np
import time
import csv
import os
from datetime import datetime
from xgboost import XGBClassifier
from ai_brain import AIBrain
from sentiment_engine import MarketSentimentEngine

class LiveTradingBot:
    def __init__(self, symbol='BTC/USDT', timeframe='1h', initial_balance=10000.0):
        self.symbol = symbol
        self.timeframe = timeframe
        self.balance = initial_balance
        self.brain = AIBrain(symbol, timeframe)
        self.sentiment_engine = MarketSentimentEngine(symbol)
        self.exchange = ccxt.binance()
        self.fee_rate = 0.001
        
        self.position = None
        self.entry_price = 0.0
        self.stop_loss = 0.0
        self.take_profit = 0.0
        self.entry_atr = 0.0
        self.risk_per_trade = 0.25
        
        self.log_file = 'trade_logs.csv'
        self._init_log_file()
        
        self.model = None
        self.buy_threshold = 45.0
        self.short_threshold = 35.0
        self.train_live_brain()

        # Cache macro sentiment every 5 minutes to keep dashboard fast
        self.last_sentiment_time = 0
        self.cached_macro = self.sentiment_engine.analyze_macro_environment()

    def _init_log_file(self):
        if not os.path.exists(self.log_file):
            with open(self.log_file, mode='w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(['Timestamp', 'Symbol', 'Action', 'Side', 'Price', 'PnL ($)', 'New Balance ($)'])

    def log_trade(self, action, side, price, pnl=0.0):
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with open(self.log_file, mode='a', newline='') as f:
            writer = csv.writer(f)
            writer.writerow([timestamp, self.symbol, action, side, f"{price:.2f}", f"{pnl:+.2f}", f"{self.balance:.2f}"])

    def train_live_brain(self):
        print("\n[SYSTEM] Training Live V6 Multi-Strategy AI Brain...")
        df = self.brain.fetch_historical_data(total_candles=4000)
        df = self.brain.engineer_features(df)
        df = df.iloc[:-6].dropna().reset_index(drop=True)
        
        feature_cols = self.brain.get_feature_columns()
        self.model = XGBClassifier(
            n_estimators=250, learning_rate=0.025, max_depth=3,
            subsample=0.8, colsample_bytree=0.8, random_state=42, eval_metric='logloss'
        )
        self.model.fit(df[feature_cols], df['target'])
        
        probs = self.model.predict_proba(df[feature_cols])[:, 1] * 100
        avg_p = probs.mean()
        self.buy_threshold = max(45.0, avg_p + 5.0)
        self.short_threshold = min(35.0, avg_p - 5.0)
        print(f"[SYSTEM] V6 AI Brain Ready! LONG > {self.buy_threshold:.2f}% | SHORT < {self.short_threshold:.2f}%\n")

    def get_live_market_state(self):
        bars = self.exchange.fetch_ohlcv(self.symbol, timeframe=self.timeframe, limit=250)
        df = pd.DataFrame(bars, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df = self.brain.engineer_features(df)
        
        ticker = self.exchange.fetch_ticker(self.symbol)
        live_price = ticker['last']
        
        latest = df.iloc[-1:].copy()
        feature_cols = self.brain.get_feature_columns()
        up_prob = self.model.predict_proba(latest[feature_cols])[0][1] * 100
        return latest.iloc[0], up_prob, df, live_price

    def step(self):
        now = datetime.now().strftime('%H:%M:%S')
        row, up_prob, df, price = self.get_live_market_state()
        atr = row['atr']
        status_msg = "WAITING"

        # Refresh macro sentiment every 300 seconds (5 mins)
        if time.time() - self.last_sentiment_time > 300:
            self.cached_macro = self.sentiment_engine.analyze_macro_environment()
            self.last_sentiment_time = time.time()

        macro = self.cached_macro

        # 7-Factor Confluence Checklist (6 Technical/AI + 1 Macro Sentiment Guardrail)
        long_checks = {
            f"AI Bullish Prob (> {self.buy_threshold:.1f}%)": up_prob > self.buy_threshold,
            f"Trend: Price > EMA 50 (${row['ema_50']:,.0f})": price > row['ema_50'],
            f"Trend Strength: ADX > 18 ({row['adx']:.1f})": row['adx'] > 18,
            f"RSI Safe Zone: < 68 ({row['rsi']:.1f})": row['rsi'] < 68,
            f"Volume Spike: RVOL > 0.85 ({row['rvol']:.2f}x)": row['rvol'] > 0.85,
            f"Elliott Wave Impulse: EWO > 0 ({row['ewo']:.5f})": row['ewo'] > 0,
            f"Macro & News Sentiment Safe ({macro['fng_label']})": macro['allow_long']
        }

        short_checks = {
            f"AI Bearish Prob (< {self.short_threshold:.1f}%)": up_prob < self.short_threshold,
            f"Trend: Price < EMA 50 (${row['ema_50']:,.0f})": price < row['ema_50'],
            f"Trend Strength: ADX > 18 ({row['adx']:.1f})": row['adx'] > 18,
            f"RSI Safe Zone: > 32 ({row['rsi']:.1f})": row['rsi'] > 32,
            f"Volume Spike: RVOL > 0.85 ({row['rvol']:.2f}x)": row['rvol'] > 0.85,
            f"Elliott Wave Impulse: EWO < 0 ({row['ewo']:.5f})": row['ewo'] < 0,
            f"Macro & News Sentiment Safe ({macro['fng_label']})": macro['allow_short']
        }

        # 1. Manage Active LONG
        if self.position == 'LONG':
            if price >= self.entry_price + (1.1 * self.entry_atr):
                self.stop_loss = max(self.stop_loss, self.entry_price * 1.0025)

            if price <= self.stop_loss or price >= self.take_profit:
                status = "TAKE PROFIT" if price >= self.take_profit else "STOP LOSS / BREAK-EVEN"
                pnl_pct = (price - self.entry_price) / self.entry_price
                trade_amt = self.balance * self.risk_per_trade
                profit = (trade_amt * pnl_pct) - (trade_amt * self.fee_rate * 2)
                self.balance += profit
                self.log_trade(f"CLOSE ({status})", "LONG", price, profit)
                self.position = None
                status_msg = f"CLOSED LONG ({status})"
            else:
                status_msg = f"ACTIVE LONG @ ${self.entry_price:,.2f}"

        # 2. Manage Active SHORT
        elif self.position == 'SHORT':
            if price <= self.entry_price - (1.1 * self.entry_atr):
                self.stop_loss = min(self.stop_loss, self.entry_price * 0.9975)

            if price >= self.stop_loss or price <= self.take_profit:
                status = "TAKE PROFIT" if price <= self.take_profit else "STOP LOSS / BREAK-EVEN"
                pnl_pct = (self.entry_price - price) / self.entry_price
                trade_amt = self.balance * self.risk_per_trade
                profit = (trade_amt * pnl_pct) - (trade_amt * self.fee_rate * 2)
                self.balance += profit
                self.log_trade(f"CLOSE ({status})", "SHORT", price, profit)
                self.position = None
                status_msg = f"CLOSED SHORT ({status})"
            else:
                status_msg = f"ACTIVE SHORT @ ${self.entry_price:,.2f}"

        # 3. Look for New Entry if Flat
        if self.position is None:
            if all(long_checks.values()):
                self.position = 'LONG'
                self.entry_price = price
                self.entry_atr = atr
                self.stop_loss = price - (1.5 * atr)
                self.take_profit = price + (2.2 * atr)
                self.log_trade("OPEN", "LONG", price)
                status_msg = f"OPENED LONG @ ${price:,.2f}"

            elif all(short_checks.values()):
                self.position = 'SHORT'
                self.entry_price = price
                self.entry_atr = atr
                self.stop_loss = price + (1.5 * atr)
                self.take_profit = price - (2.2 * atr)
                self.log_trade("OPEN", "SHORT", price)
                status_msg = f"OPENED SHORT @ ${price:,.2f}"

        return {
            'time': now,
            'price': price,
            'up_prob': up_prob,
            'status': status_msg,
            'long_checks': long_checks,
            'short_checks': short_checks,
            'macro': macro,
            'df': df
        }