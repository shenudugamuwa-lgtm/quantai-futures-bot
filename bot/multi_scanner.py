import ccxt
import pandas as pd
from concurrent.futures import ThreadPoolExecutor
from xgboost import XGBClassifier
from ai_brain import AIBrain

class MultiCoinScanner:
    def __init__(self, symbols=None, timeframe='1h'):
        self.symbols = symbols or [
            'BTC/USDT', 'ETH/USDT', 'SOL/USDT', 'BNB/USDT', 
            'XRP/USDT', 'ADA/USDT'
        ]
        self.timeframe = timeframe
        self.exchange = ccxt.binance()
        self.brain = AIBrain('BTC/USDT', timeframe)
        self.models = {}
        self.thresholds = {}
        self.train_all_models()

    def _train_single_coin(self, symbol):
        brain = AIBrain(symbol, self.timeframe)
        df = brain.fetch_historical_data(total_candles=2500)
        df = brain.engineer_features(df)
        df = df.iloc[:-6].dropna().reset_index(drop=True)

        feature_cols = brain.get_feature_columns()
        model = XGBClassifier(
            n_estimators=200, learning_rate=0.025, max_depth=3,
            subsample=0.8, colsample_bytree=0.8, random_state=42, eval_metric='logloss'
        )
        model.fit(df[feature_cols], df['target'])

        probs = model.predict_proba(df[feature_cols])[:, 1] * 100
        avg_p = probs.mean()
        buy_th = max(45.0, avg_p + 5.0)
        short_th = min(35.0, avg_p - 5.0)
        return symbol, model, (buy_th, short_th)

    def train_all_models(self):
        print(f"\n[PORTFOLIO ENGINE] Training V6 AI Models for {len(self.symbols)} Coins in Parallel...")
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = executor.map(self._train_single_coin, self.symbols)
            for symbol, model, th in results:
                self.models[symbol] = model
                self.thresholds[symbol] = th
        print("[PORTFOLIO ENGINE] All Multi-Coin AI Models Ready!\n")

    def _scan_single_coin(self, symbol, macro):
        try:
            bars = self.exchange.fetch_ohlcv(symbol, timeframe=self.timeframe, limit=250)
            df = pd.DataFrame(bars, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df = self.brain.engineer_features(df)
            
            ticker = self.exchange.fetch_ticker(symbol)
            price = float(ticker['last'])
            
            latest = df.iloc[-1:].copy()
            feature_cols = self.brain.get_feature_columns()
            up_prob = float(self.models[symbol].predict_proba(latest[feature_cols])[0][1] * 100)
            
            row = latest.iloc[0]
            buy_th, short_th = self.thresholds[symbol]
            has_vol = row['rvol'] > 0.85

            long_checks = [
                up_prob > buy_th,
                price > row['ema_50'],
                row['adx'] > 18,
                row['rsi'] < 68,
                has_vol,
                row['ewo'] > 0,
                macro['allow_long']
            ]
            short_checks = [
                up_prob < short_th,
                price < row['ema_50'],
                row['adx'] > 18,
                row['rsi'] > 32,
                has_vol,
                row['ewo'] < 0,
                macro['allow_short']
            ]

            long_score = sum(long_checks)
            short_score = sum(short_checks)

            if long_score == 7:
                signal = "🟢 STRONG BUY (7/7)"
            elif short_score == 7:
                signal = "🔴 STRONG SELL (7/7)"
            elif long_score >= 5:
                signal = f"🟡 WATCH LONG ({long_score}/7)"
            elif short_score >= 5:
                signal = f"🟠 WATCH SHORT ({short_score}/7)"
            else:
                signal = "⚪ WAITING"

            atr = float(row['atr'])
            return {
                'Coin': symbol,
                'Live Price ($)': round(price, 4),
                'AI Up-Prob (%)': round(up_prob, 2),
                'RSI': round(float(row['rsi']), 1),
                'RVOL': f"{row['rvol']:.2f}x",
                'LONG Score': f"{long_score} / 7",
                'SHORT Score': f"{short_score} / 7",
                'Signal Status': signal,
                'Suggested SL': round(price - 1.5 * atr, 4) if long_score >= short_score else round(price + 1.5 * atr, 4),
                'Suggested TP': round(price + 2.2 * atr, 4) if long_score >= short_score else round(price - 2.2 * atr, 4),
                '_raw_price': price,
                '_raw_atr': atr,
                '_long_score': long_score,
                '_short_score': short_score,
                '_df': df
            }
        except Exception as e:
            return {
                'Coin': symbol, 'Live Price ($)': 0, 'AI Up-Prob (%)': 0,
                'RSI': 0, 'RVOL': '0x', 'LONG Score': '0 / 7', 'SHORT Score': '0 / 7',
                'Signal Status': f"Error: {str(e)[:20]}", 'Suggested SL': 0, 'Suggested TP': 0,
                '_raw_price': 0, '_raw_atr': 0, '_long_score': 0, '_short_score': 0, '_df': None
            }

    def scan_market(self, macro):
        with ThreadPoolExecutor(max_workers=6) as executor:
            futures = [executor.submit(self._scan_single_coin, sym, macro) for sym in self.symbols]
            results = [f.result() for f in futures]
        return pd.DataFrame(results)
    def fetch_latest_df(self, symbol, limit=80):
        try:
            ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe=self.timeframe, limit=limit)
            df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            df['ema_20'] = df['close'].ewm(span=20, adjust=False).mean()
            df['ema_200'] = df['close'].ewm(span=200, adjust=False).mean()
            return df
        except Exception:
            return None