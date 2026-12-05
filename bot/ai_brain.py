import ccxt
import pandas as pd
import numpy as np
import ta
from xgboost import XGBClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import accuracy_score
import joblib
import time

TIER1_MAJORS = {'BTC/USDT', 'ETH/USDT', 'BNB/USDT', 'SOL/USDT'}


def get_coin_tier_config(symbol: str) -> dict:
    """Returns adaptive parameters for Tier-1 Majors vs Tier-2 Altcoins."""
    if symbol in TIER1_MAJORS:
        return {
            'tier': 'T1-MAJOR',
            'target_pct': 0.012,
            'min_adx': 21.0,
            'min_rvol': 0.90,
            'sl_mult': 1.8,
            'tp_mult': 2.8,
            'be_mult': 1.4,
            'alloc_mult': 1.0
        }
    return {
        'tier': 'T2-ALT',
        'target_pct': 0.022,
        'min_adx': 25.0,
        'min_rvol': 1.20,
        'sl_mult': 2.4,
        'tp_mult': 3.8,
        'be_mult': 1.8,
        'alloc_mult': 0.65
    }


class AIBrain:
    def __init__(self, symbol='BTC/USDT', timeframe='1h', target_pct=None):
        self.symbol = symbol
        self.timeframe = timeframe
        self.tier_cfg = get_coin_tier_config(symbol)
        self.target_pct = target_pct if target_pct is not None else self.tier_cfg['target_pct']
        self.exchange = ccxt.binance()
        self.model_path = 'bot/btc_xgb_optimized_v11.pkl'
        self.model = None

    def fetch_historical_data(self, total_candles=4000):
        print(f"[AI V11] Fetching {total_candles} historical candles for {self.symbol} ({self.tier_cfg['tier']})...")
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

    def detect_price_action_patterns(self, df: pd.DataFrame) -> pd.DataFrame:
        o, h, l, c = df['open'], df['high'], df['low'], df['close']
        body = (c - o).abs()
        candle_range = (h - l).replace(0, np.nan)

        upper_wick = h - np.maximum(o, c)
        lower_wick = np.minimum(o, c) - l

        prev_o, prev_c = o.shift(1), c.shift(1)
        prev_body = (prev_c - prev_o).abs()

        bull_engulf = ((prev_c < prev_o) & (c > o) & (o <= prev_c) & (c >= prev_o) & (body > prev_body)).astype(int)
        bear_engulf = ((prev_c > prev_o) & (c < o) & (o >= prev_c) & (c <= prev_o) & (body > prev_body)).astype(int)

        hammer = ((lower_wick >= 2.0 * body) & (upper_wick <= 0.35 * candle_range) & (body > 0)).astype(int)
        shooting_star = ((upper_wick >= 2.0 * body) & (lower_wick <= 0.35 * candle_range) & (body > 0)).astype(int)

        c2, o2 = c.shift(2), o.shift(2)
        body2 = (c2 - o2).abs()
        morning_star = ((c2 < o2) & (body2 > candle_range.shift(2) * 0.5) &
                        (prev_body < body2 * 0.4) & (c > o) & (c > (o2 + c2) / 2)).astype(int)
        evening_star = ((c2 > o2) & (body2 > candle_range.shift(2) * 0.5) &
                        (prev_body < body2 * 0.4) & (c < o) & (c < (o2 + c2) / 2)).astype(int)

        rolling_low_20 = l.shift(2).rolling(18).min()
        rolling_high_20 = h.shift(2).rolling(18).max()
        double_bottom = ((l <= rolling_low_20 * 1.003) & (l >= rolling_low_20 * 0.995) & (c > o)).astype(int)
        double_top = ((h >= rolling_high_20 * 0.997) & (h <= rolling_high_20 * 1.005) & (c < o)).astype(int)

        bull_fvg = (l > h.shift(2)).astype(int)
        bear_fvg = (h < l.shift(2)).astype(int)

        df['pattern_score'] = (
            (bull_engulf + hammer + morning_star + double_bottom + bull_fvg) -
            (bear_engulf + shooting_star + evening_star + double_top + bear_fvg)
        )
        df['lower_wick_ratio'] = (lower_wick / candle_range).fillna(0)
        df['upper_wick_ratio'] = (upper_wick / candle_range).fillna(0)

        labels = []
        for i in range(len(df)):
            if bull_engulf.iloc[i]:
                labels.append("🟢 Bull Engulfing")
            elif bear_engulf.iloc[i]:
                labels.append("🔴 Bear Engulfing")
            elif morning_star.iloc[i]:
                labels.append("🟢 Morning Star")
            elif evening_star.iloc[i]:
                labels.append("🔴 Evening Star")
            elif double_bottom.iloc[i]:
                labels.append("🟢 Double Bottom")
            elif double_top.iloc[i]:
                labels.append("🔴 Double Top")
            elif hammer.iloc[i]:
                labels.append("🟢 Hammer Pin")
            elif shooting_star.iloc[i]:
                labels.append("🔴 Shooting Star")
            elif bull_fvg.iloc[i]:
                labels.append("🟢 Bullish FVG")
            elif bear_fvg.iloc[i]:
                labels.append("🔴 Bearish FVG")
            else:
                labels.append("➖ Neutral")
        df['pattern_label'] = labels
        return df

    def _compute_triple_barrier_target(self, df: pd.DataFrame, horizon: int = 12) -> pd.Series:
        """Triple-Barrier Labeling: 1 ONLY if TP1 (be_mult * ATR) hits BEFORE Stop-Loss (sl_mult * ATR)."""
        closes = df['close'].values
        highs = df['high'].values
        lows = df['low'].values
        atrs = df['atr'].values

        tp_mult = self.tier_cfg['be_mult']
        sl_mult = self.tier_cfg['sl_mult']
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

    def engineer_features(self, df):
        df['rsi'] = ta.momentum.RSIIndicator(close=df['close'], window=14).rsi()
        df['rsi_slope'] = df['rsi'].diff(3)

        df['ema_20'] = ta.trend.EMAIndicator(close=df['close'], window=20).ema_indicator()
        df['ema_50'] = ta.trend.EMAIndicator(close=df['close'], window=50).ema_indicator()
        df['ema_200'] = ta.trend.EMAIndicator(close=df['close'], window=200).ema_indicator()

        atr = ta.volatility.AverageTrueRange(high=df['high'], low=df['low'], close=df['close'], window=14)
        df['atr'] = atr.average_true_range()
        df['atr_pct'] = df['atr'] / df['close']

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
        df = self.detect_price_action_patterns(df)

        df['vol_ma20'] = df['volume'].rolling(window=20).mean()
        df['rvol'] = df['volume'] / df['vol_ma20']

        ema_5 = ta.trend.EMAIndicator(close=df['close'], window=5).ema_indicator()
        ema_35 = ta.trend.EMAIndicator(close=df['close'], window=35).ema_indicator()
        df['ewo'] = (ema_5 - ema_35) / df['close']

        df['target'] = self._compute_triple_barrier_target(df, horizon=12)
        return df

    def get_feature_columns(self):
        return [
            'rsi', 'rsi_slope', 'atr_pct', 'macd_diff', 'adx', 'bb_width',
            'dist_vwap', 'efficiency_ratio', 'return_1h', 'return_4h',
            'return_12h', 'return_24h', 'dist_ema20', 'dist_ema50', 'dist_ema200',
            'body_ratio', 'lower_wick_ratio', 'upper_wick_ratio', 'pattern_score', 'rvol', 'ewo'
        ]

    def train_model(self):
        df = self.fetch_historical_data(total_candles=4000)
        df = self.engineer_features(df)

        latest_features = df.iloc[-1:].copy()
        train_df = df.iloc[:-12].dropna().copy()

        feature_cols = self.get_feature_columns()
        X = train_df[feature_cols]
        y = train_df['target']

        split = int(len(X) * 0.8)
        X_train, X_test = X.iloc[:split], X.iloc[split:]
        y_train, y_test = y.iloc[:split], y.iloc[split:]

        base_xgb = XGBClassifier(
            n_estimators=220, learning_rate=0.02, max_depth=3,
            min_child_weight=5, subsample=0.8, colsample_bytree=0.75,
            reg_alpha=0.5, reg_lambda=1.5, random_state=42, eval_metric='logloss'
        )
        self.model = CalibratedClassifierCV(base_xgb, method='sigmoid', cv=3)
        self.model.fit(X_train, y_train)

        preds = self.model.predict(X_test)
        acc = accuracy_score(y_test, preds) * 100
        print(f"[AI V11] Calibrated Triple-Barrier Model Ready! Out-of-Sample Accuracy: {acc:.2f}%")

        joblib.dump(self.model, self.model_path)
        return latest_features