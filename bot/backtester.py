import pandas as pd
import numpy as np
from xgboost import XGBClassifier
from ai_brain import AIBrain

class Backtester:
    def __init__(self, symbol='BTC/USDT', timeframe='1h', initial_balance=10000):
        self.symbol = symbol
        self.timeframe = timeframe
        self.initial_balance = initial_balance
        self.brain = AIBrain(symbol, timeframe)
        self.fee_rate = 0.001

    def run_backtest(self):
        print(f"\n[BACKTEST V6] Running Optimized Multi-Strategy Simulation...")
        df = self.brain.fetch_historical_data(total_candles=4000)
        df = self.brain.engineer_features(df)
        df = df.iloc[:-6].dropna().reset_index(drop=True)

        split = int(len(df) * 0.75)
        train_df = df.iloc[:split]
        test_df = df.iloc[split:].reset_index(drop=True)

        feature_cols = self.brain.get_feature_columns()
        
        model = XGBClassifier(
            n_estimators=250, learning_rate=0.025, max_depth=3,
            subsample=0.8, colsample_bytree=0.8, random_state=42, eval_metric='logloss'
        )
        model.fit(train_df[feature_cols], train_df['target'])

        probs = model.predict_proba(test_df[feature_cols])
        test_df['up_prob'] = probs[:, 1] * 100

        avg_p = test_df['up_prob'].mean()
        buy_threshold = max(45.0, avg_p + 5.0)
        short_threshold = min(35.0, avg_p - 5.0)

        balance = self.initial_balance
        position = None
        entry_price = 0
        stop_loss = 0
        take_profit = 0
        entry_atr = 0
        trades = []
        risk_per_trade = 0.25

        for i in range(len(test_df)):
            row = test_df.iloc[i]
            current_price = row['close']
            atr = row['atr']

            # Manage Active LONG Position with Break-Even Protection
            if position == 'LONG':
                if row['high'] >= entry_price + (1.1 * entry_atr):
                    stop_loss = max(stop_loss, entry_price * 1.0025)

                if row['low'] <= stop_loss:
                    pnl = (stop_loss - entry_price) / entry_price
                    trade_amount = balance * risk_per_trade
                    profit = (trade_amount * pnl) - (trade_amount * self.fee_rate * 2)
                    balance += profit
                    trades.append({'side': 'LONG', 'profit': profit})
                    position = None
                elif row['high'] >= take_profit:
                    pnl = (take_profit - entry_price) / entry_price
                    trade_amount = balance * risk_per_trade
                    profit = (trade_amount * pnl) - (trade_amount * self.fee_rate * 2)
                    balance += profit
                    trades.append({'side': 'LONG', 'profit': profit})
                    position = None

            # Manage Active SHORT Position with Break-Even Protection
            elif position == 'SHORT':
                if row['low'] <= entry_price - (1.1 * entry_atr):
                    stop_loss = min(stop_loss, entry_price * 0.9975)

                if row['high'] >= stop_loss:
                    pnl = (entry_price - stop_loss) / entry_price
                    trade_amount = balance * risk_per_trade
                    profit = (trade_amount * pnl) - (trade_amount * self.fee_rate * 2)
                    balance += profit
                    trades.append({'side': 'SHORT', 'profit': profit})
                    position = None
                elif row['low'] <= take_profit:
                    pnl = (entry_price - take_profit) / entry_price
                    trade_amount = balance * risk_per_trade
                    profit = (trade_amount * pnl) - (trade_amount * self.fee_rate * 2)
                    balance += profit
                    trades.append({'side': 'SHORT', 'profit': profit})
                    position = None

            # Optimized Confluence Entry Rules (AI + Trend + Volume + Elliott Wave)
            if position is None:
                has_volume = row['rvol'] > 0.85
                
                # LONG: AI Bullish + Above EMA50 + Positive Elliott Wave Impulse (ewo > 0) + Volume
                if (row['up_prob'] > buy_threshold and current_price > row['ema_50'] 
                    and row['adx'] > 18 and row['rsi'] < 68 and has_volume and row['ewo'] > 0):
                    position = 'LONG'
                    entry_price = current_price
                    entry_atr = atr
                    stop_loss = entry_price - (1.5 * atr)
                    take_profit = entry_price + (2.2 * atr)

                # SHORT: AI Bearish + Below EMA50 + Negative Elliott Wave Impulse (ewo < 0) + Volume
                elif (row['up_prob'] < short_threshold and current_price < row['ema_50'] 
                      and row['adx'] > 18 and row['rsi'] > 32 and has_volume and row['ewo'] < 0):
                    position = 'SHORT'
                    entry_price = current_price
                    entry_atr = atr
                    stop_loss = entry_price + (1.5 * atr)
                    take_profit = entry_price - (2.2 * atr)

        total_trades = len(trades)
        winning_trades = len([t for t in trades if t['profit'] > 0])
        losing_trades = len([t for t in trades if t['profit'] <= 0])
        win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0
        net_profit = balance - self.initial_balance
        roi = (net_profit / self.initial_balance) * 100

        print("\n==================================================")
        print(f"BACKTEST V6 OPTIMIZED REPORT ({len(test_df)} Hours)")
        print("==================================================")
        print(f"Initial Capital  : ${self.initial_balance:,.2f}")
        print(f"Final Balance    : ${balance:,.2f}")
        print(f"Net Profit/Loss  : ${net_profit:,.2f} ({roi:+.2f}%)")
        print("--------------------------------------------------")
        print(f"Total Trades     : {total_trades}")
        print(f"Winning Trades   : {winning_trades}")
        print(f"Losing Trades    : {losing_trades}")
        print(f"Win Rate         : {win_rate:.2f}%")
        print("==================================================\n")

if __name__ == "__main__":
    bt = Backtester('BTC/USDT', '1h', initial_balance=10000)
    bt.run_backtest()