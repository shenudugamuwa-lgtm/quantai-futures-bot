import ccxt
import pandas as pd
import numpy as np
import ta
from xgboost import XGBClassifier
from sklearn.metrics import accuracy_score
import joblib
import time

class AIBrain:
    def __init__(self, symbol='BTC/USDT', timeframe='1h'):
        self.symbol = symbol
        self.timeframe = timeframe
        self.exchange = ccxt.binance()
        self.model_path = 'bot/btc_xgb_optimized_v6.pkl'
        self.model = None

    def fetch_historical_data(self, total_candles=4000):
        print(f"[AI V6] Fetching {total_candles} historical candles for {self.symbol}...")
        all_bars = []
        since = self.exchange.milliseconds() - (total_candles * 60 * 60 * 1000)
        
        while len(all_bars) < total_candles:
            bars = self.exchange.fetch_ohlcv(self.symbol, timeframe=self.timeframe, since=since, limit=1000)
            if not bars:
                break
            all_bars.extend(bars)
            since = bars[-1][0] + 1
            time.sleep(0.2)
            
        df = pd.DataFrame(all_bars, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df = df.drop_duplicates(subset=['timestamp']).reset_index(drop=True)
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        return df

    def engineer_features(self, df):
        # 1. Core Trend & Momentum (Proven in V4)
        df['rsi'] = ta.momentum.RSIIndicator(close=df['close'], window=14).rsi()
        df['ema_20'] = ta.trend.EMAIndicator(close=df['close'], window=20).ema_indicator()
        df['ema_50'] = ta.trend.EMAIndicator(close=df['close'], window=50).ema_indicator()
        df['ema_200'] = ta.trend.EMAIndicator(close=df['close'], window=200).ema_indicator()
        
        atr = ta.volatility.AverageTrueRange(high=df['high'], low=df['low'], close=df['close'], window=14)
        df['atr'] = atr.average_true_range()
        df['atr_pct'] = df['atr'] / df['close']
        
        macd = ta.trend.MACD(close=df['close'])
        df['macd_diff'] = macd.macd_diff()
        
        adx = ta.trend.ADXIndicator(high=df['high'], low=df['low'], close=df['close'], window=14)
        df['adx'] = adx.adx()

        df['return_1h'] = df['close'].pct_change(1)
        df['return_4h'] = df['close'].pct_change(4)
        df['dist_ema20'] = (df['close'] - df['ema_20']) / df['ema_20']
        df['dist_ema200'] = (df['close'] - df['ema_200']) / df['ema_200']

        # 2. Best Price Action Feature (Candle Strength)
        candle_range = (df['high'] - df['low']).replace(0, np.nan)
        df['body_ratio'] = (df['close'] - df['open']) / candle_range

        # 3. Best Volume Feature (Relative Volume Spike)
        df['vol_ma20'] = df['volume'].rolling(window=20).mean()
        df['rvol'] = df['volume'] / df['vol_ma20']

        # 4. Best Elliott Wave Feature (Wave 3 Impulse Oscillator)
        ema_5 = ta.trend.EMAIndicator(close=df['close'], window=5).ema_indicator()
        ema_35 = ta.trend.EMAIndicator(close=df['close'], window=35).ema_indicator()
        df['ewo'] = (ema_5 - ema_35) / df['close']

        # SMART TARGET: +1.2% Surge within next 6 hours
        future_max = df['high'].rolling(window=6).max().shift(-6)
        df['target'] = ((future_max - df['close']) / df['close'] >= 0.012).astype(int)
        
        return df

    def get_feature_columns(self):
        return [
            'rsi', 'atr_pct', 'macd_diff', 'adx', 'return_1h', 'return_4h', 
            'dist_ema20', 'dist_ema200', 'body_ratio', 'rvol', 'ewo'
        ]

    def train_model(self):
        df = self.fetch_historical_data(total_candles=4000)
        df = self.engineer_features(df)
        
        latest_features = df.iloc[-1:].copy()
        train_df = df.iloc[:-6].dropna().copy()
        
        feature_cols = self.get_feature_columns()
        X = train_df[feature_cols]
        y = train_df['target']
        
        split = int(len(X) * 0.8)
        X_train, X_test = X.iloc[:split], X.iloc[split:]
        y_train, y_test = y.iloc[:split], y.iloc[split:]
        
        print(f"[AI V6] Training Pruned Multi-Strategy Model ({len(feature_cols)} High-Signal Features)...")
        self.model = XGBClassifier(
            n_estimators=250,
            learning_rate=0.025,
            max_depth=3,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
            eval_metric='logloss'
        )
        self.model.fit(X_train, y_train)
        
        preds = self.model.predict(X_test)
        acc = accuracy_score(y_test, preds) * 100
        print(f"[AI V6] Model Training Complete! Out-of-Sample Accuracy: {acc:.2f}%")
        
        joblib.dump(self.model, self.model_path)
        return latest_features