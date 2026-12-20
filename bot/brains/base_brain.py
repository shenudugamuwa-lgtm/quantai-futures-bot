import ccxt
import pandas as pd
import numpy as np
import ta
from xgboost import XGBClassifier
from sklearn.calibration import CalibratedClassifierCV
import joblib
import os
import time


class BaseCoinBrain:
    def __init__(self, symbol: str, timeframe: str = '1h'):
        self.symbol = symbol
        self.timeframe = timeframe
        self.exchange = ccxt.binance()
        self.model = None
        self.buy_th = 55.0
        self.short_th = 45.0

        coin_prefix = symbol.split('/')[0].lower()
        os.makedirs('bot/models', exist_ok=True)
        self.model_path = f'bot/models/{coin_prefix}_brain.pkl'

        self.config = {
            'sl_mult': 1.8,
            'tp_mult': 2.8,
            'be_mult': 1.4,
            'trail_mult': 0.95,
            'alloc_mult': 1.0,
            'min_adx': 17.0,
            'min_rvol': 0.65,
            'min_er': 0.14,
            'buy_percentile': 60,
            'short_percentile': 40,
            'prob_margin': 0.0,
            'rsi_long_min': 44,
            'rsi_long_max': 68,
            'rsi_short_min': 32,
            'rsi_short_max': 56,
            'use_vwap': False,
            'use_htf_ema20': False,
            'cooldown_bars': 4,
            'horizon': 12
        }

    def fetch_data(self, total_candles: int = 4500) -> pd.DataFrame:
        print(f"[{self.symbol} BRAIN] Fetching {total_candles} candles ({self.timeframe})...")
        all_bars = []
        now_hour = (self.exchange.milliseconds() // 3600000) * 3600000
        since = now_hour - (total_candles * 3600000)

        while len(all_bars) < total_candles:
            bars = self.exchange.fetch_ohlcv(self.symbol, timeframe=self.timeframe, since=since, limit=1000)
            if not bars:
                break
            all_bars.extend(bars)
            since = bars[-1][0] + 1
            time.sleep(0.15)

        df = pd.DataFrame(all_bars, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df = df.drop_duplicates(subset=['timestamp']).sort_values('timestamp').reset_index(drop=True)
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        return df

    def compute_4h_trend_from_1h(self, df_1h: pd.DataFrame) -> pd.DataFrame:
        df_4h = df_1h.set_index('timestamp').resample('4h').agg({
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
            'volume': 'sum'
        }).dropna().reset_index()

        df_4h['ema50_4h'] = df_4h['close'].ewm(span=50, adjust=False).mean()
        df_4h['ema20_4h'] = df_4h['close'].ewm(span=20, adjust=False).mean()

        if self.config['use_htf_ema20']:
            df_4h['htf_bull'] = ((df_4h['close'] > df_4h['ema50_4h']) & (df_4h['ema20_4h'] > df_4h['ema50_4h'])).astype(int)
            df_4h['htf_bear'] = ((df_4h['close'] < df_4h['ema50_4h']) & (df_4h['ema20_4h'] < df_4h['ema50_4h'])).astype(int)
        else:
            df_4h['htf_bull'] = (df_4h['close'] > df_4h['ema50_4h']).astype(int)
            df_4h['htf_bear'] = (df_4h['close'] < df_4h['ema50_4h']).astype(int)

        return df_4h[['timestamp', 'htf_bull', 'htf_bear']]

    def compute_triple_barrier_target(self, df: pd.DataFrame) -> pd.Series:
        closes = df['close'].values
        highs = df['high'].values
        lows = df['low'].values
        atrs = df['atr'].values

        tp_mult = self.config['be_mult']
        sl_mult = self.config['sl_mult']
        horizon = self.config['horizon']
        n = len(df)
        targets = np.zeros(n, dtype=int)

        for i in range(n - horizon):
            if np.isnan(atrs[i]) or atrs[i] <= 0:
                continue
            entry = closes[i]
            tp_level = entry + (tp_mult * atrs[i])
            sl_level = entry - (sl_mult * atrs[i])

            for j in range(1, horizon + 1):
                if lows[i + j] <= sl_level:
                    targets[i] = 0
                    break
                if highs[i + j] >= tp_level:
                    targets[i] = 1
                    break

        return pd.Series(targets, index=df.index)

    def engineer_features(self, df: pd.DataFrame) -> pd.DataFrame:
        df['rsi'] = ta.momentum.RSIIndicator(close=df['close'], window=14).rsi()
        df['rsi_slope'] = df['rsi'].diff(3)

        df['ema_20'] = ta.trend.EMAIndicator(close=df['close'], window=20).ema_indicator()
        df['ema_50'] = ta.trend.EMAIndicator(close=df['close'], window=50).ema_indicator()
        df['ema_200'] = ta.trend.EMAIndicator(close=df['close'], window=200).ema_indicator()

        atr = ta.volatility.AverageTrueRange(high=df['high'], low=df['low'], close=df['close'], window=14)
        df['atr'] = atr.average_true_range()
        df['atr_pct'] = df['atr'] / df['close']
        df['atr_pct_ma'] = df['atr_pct'].rolling(50).mean()

        macd = ta.trend.MACD(close=df['close'])
        df['macd_diff'] = macd.macd_diff() / df['close']

        adx = ta.trend.ADXIndicator(high=df['high'], low=df['low'], close=df['close'], window=14)
        df['adx'] = adx.adx()

        bb = ta.volatility.BollingerBands(close=df['close'], window=20, window_dev=2)
        df['bb_width'] = (bb.bollinger_hband() - bb.bollinger_lband()) / df['close']

        typical_price = (df['high'] + df['low'] + df['close']) / 3.0
        pv = typical_price * df['volume']
        df['vwap_24'] = pv.rolling(24).sum() / df['volume'].rolling(24).sum().replace(0, np.nan)
        df['dist_vwap'] = (df['close'] - df['vwap_24']) / df['vwap_24']

        change_14 = (df['close'] - df['close'].shift(14)).abs()
        vol_14 = df['close'].diff().abs().rolling(14).sum()
        df['efficiency_ratio'] = (change_14 / vol_14.replace(0, np.nan)).fillna(0.0)

        df['return_1h'] = df['close'].pct_change(1)
        df['return_4h'] = df['close'].pct_change(4)
        df['return_12h'] = df['close'].pct_change(12)
        df['return_24h'] = df['close'].pct_change(24)

        df['dist_ema20'] = (df['close'] - df['ema_20']) / df['ema_20']
        df['dist_ema50'] = (df['close'] - df['ema_50']) / df['ema_50']
        df['dist_ema200'] = (df['close'] - df['ema_200']) / df['ema_200']

        candle_range = (df['high'] - df['low']).replace(0, np.nan)
        df['body_ratio'] = ((df['close'] - df['open']) / candle_range).fillna(0)

        df['vol_ma20'] = df['volume'].rolling(window=20).mean()
        df['rvol'] = df['volume'] / df['vol_ma20']

        ema_5 = ta.trend.EMAIndicator(close=df['close'], window=5).ema_indicator()
        ema_35 = ta.trend.EMAIndicator(close=df['close'], window=35).ema_indicator()
        df['ewo'] = (ema_5 - ema_35) / df['close']

        df = self.add_coin_specific_features(df)
        df['target'] = self.compute_triple_barrier_target(df)
        return df

    def add_coin_specific_features(self, df: pd.DataFrame) -> pd.DataFrame:
        return df

    def get_feature_columns(self) -> list:
        return [
            'rsi', 'rsi_slope', 'atr_pct', 'macd_diff', 'adx', 'bb_width',
            'dist_vwap', 'efficiency_ratio', 'return_1h', 'return_4h',
            'return_12h', 'return_24h', 'dist_ema20', 'dist_ema50', 'dist_ema200',
            'body_ratio', 'rvol', 'ewo'
        ]

    def fit_calibrated_xgb(self, train_df: pd.DataFrame):
        feature_cols = self.get_feature_columns()
        base_xgb = XGBClassifier(
            n_estimators=220,
            learning_rate=0.02,
            max_depth=3,
            min_child_weight=5,
            subsample=0.8,
            colsample_bytree=0.75,
            reg_alpha=0.5,
            reg_lambda=1.5,
            random_state=42,
            n_jobs=1,
            eval_metric='logloss'
        )
        cal_model = CalibratedClassifierCV(base_xgb, method='sigmoid', cv=3)
        cal_model.fit(train_df[feature_cols], train_df['target'])

        probs = cal_model.predict_proba(train_df[feature_cols])[:, 1] * 100
        b_th = np.percentile(probs, self.config['buy_percentile'])
        s_th = np.percentile(probs, self.config['short_percentile'])
        return cal_model, b_th, s_th

    def check_entry_signal(self, row: pd.Series, btc_ret: float = 0.0) -> tuple[str | None, float]:
        cfg = self.config
        margin = cfg.get('prob_margin', 0.0)

        clean_trend = (
            (row['efficiency_ratio'] > cfg['min_er']) and
            (row['atr_pct'] > row['atr_pct_ma'] * 0.65)
        )
        if not clean_trend:
            return None, 1.0

        vwap_long_ok = (row['dist_vwap'] > 0) if cfg['use_vwap'] else True
        vwap_short_ok = (row['dist_vwap'] < 0) if cfg['use_vwap'] else True

        btc_long_ok = True if self.symbol == 'BTC/USDT' else (btc_ret > -0.006)
        btc_short_ok = True if self.symbol == 'BTC/USDT' else (btc_ret < 0.006)

        long_ok = all([
            row['up_prob'] > (row['buy_th'] + margin),
            row['close'] > row['ema_50'],
            row['adx'] > cfg['min_adx'],
            cfg['rsi_long_min'] < row['rsi'] < cfg['rsi_long_max'],
            row['rvol'] > cfg['min_rvol'],
            row['ewo'] > 0,
            row['htf_bull'] == 1,
            row['body_ratio'] > -0.25,
            vwap_long_ok,
            btc_long_ok
        ])

        short_ok = all([
            row['up_prob'] < (row['short_th'] - margin),
            row['close'] < row['ema_50'],
            row['adx'] > cfg['min_adx'],
            cfg['rsi_short_min'] < row['rsi'] < cfg['rsi_short_max'],
            row['rvol'] > cfg['min_rvol'],
            row['ewo'] < 0,
            row['htf_bear'] == 1,
            row['body_ratio'] < 0.25,
            vwap_short_ok,
            btc_short_ok
        ])

        if long_ok:
            edge = row['up_prob'] - row['buy_th']
            return 'LONG', (1.0 if edge >= 3.0 else 0.75)
        if short_ok:
            edge = row['short_th'] - row['up_prob']
            return 'SHORT', (1.0 if edge >= 3.0 else 0.75)
        return None, 1.0

    def save_live_model(self, total_candles: int = 2200):
        df = self.fetch_data(total_candles=total_candles)
        df_4h = self.compute_4h_trend_from_1h(df)
        df = self.engineer_features(df)
        df = pd.merge_asof(df.sort_values('timestamp'), df_4h.sort_values('timestamp'), on='timestamp', direction='backward')
        train_df = df.iloc[:-self.config['horizon']].dropna().reset_index(drop=True)
        self.model, self.buy_th, self.short_th = self.fit_calibrated_xgb(train_df)
        joblib.dump({
            'model': self.model,
            'buy_th': self.buy_th,
            'short_th': self.short_th,
            'config': self.config,
            'features': self.get_feature_columns()
        }, self.model_path)
        print(f"[{self.symbol} BRAIN] Saved frozen live model -> {self.model_path}")