import pandas as pd
import numpy as np
from brains.base_brain import BaseCoinBrain


class BNBBrain(BaseCoinBrain):
    def __init__(self, timeframe: str = '1h'):
        super().__init__(symbol='BNB/USDT', timeframe=timeframe)

        # BNB-Specific 82%+ Sniper DNA Profile
        self.config.update({
            'sl_mult': 2.0,           # Wider wick protection for BNB 1h candles
            'tp_mult': 2.7,
            'be_mult': 1.20,          # Faster Break-Even lock at 1.2x ATR
            'trail_mult': 0.90,
            'alloc_mult': 1.0,
            'min_adx': 21.0,
            'min_rvol': 1.00,
            'min_er': 0.21,
            'buy_percentile': 75,     # Top 25% cleanest setups
            'short_percentile': 25,
            'rsi_long_min': 44,
            'rsi_long_max': 68,
            'rsi_short_min': 32,
            'rsi_short_max': 56,
            'use_vwap': False,        # Catch early BNB breakouts just like BTCBrain
            'use_htf_ema20': True,
            'cooldown_bars': 4,
            'horizon': 9
        })

    def compute_triple_barrier_target(self, df: pd.DataFrame) -> pd.Series:
        closes = df['close'].values
        highs = df['high'].values
        lows = df['low'].values
        atrs = df['atr'].values

        tp_mult = 1.20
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

    def add_coin_specific_features(self, df: pd.DataFrame) -> pd.DataFrame:
        df['bnb_vol_surge'] = df['volume'] / df['volume'].rolling(10).mean()
        df['bnb_ema_trend'] = (df['ema_20'] - df['ema_50']) / df['ema_50']
        return df

    def get_feature_columns(self) -> list:
        base_cols = super().get_feature_columns()
        return base_cols + ['bnb_vol_surge', 'bnb_ema_trend']

    def check_entry_signal(self, row: pd.Series, btc_ret: float = 0.0) -> tuple[str | None, float]:
        signal, mult = super().check_entry_signal(row, btc_ret=btc_ret)
        if signal == 'LONG' and row['rsi_slope'] <= 0:
            return None, 1.0
        if signal == 'SHORT' and row['rsi_slope'] >= 0:
            return None, 1.0
        return signal, mult