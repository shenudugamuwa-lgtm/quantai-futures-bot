import pandas as pd
import numpy as np
from brains.base_brain import BaseCoinBrain


class XRPBrain(BaseCoinBrain):
    def __init__(self, timeframe: str = '1h'):
        super().__init__(symbol='XRP/USDT', timeframe=timeframe)

        # XRP-Specific Institutional VWAP & Clean Trend Profile
        self.config.update({
            'sl_mult': 1.95,
            'tp_mult': 2.80,
            'be_mult': 1.20,          # Fast Break-Even lock at 1.20x ATR
            'trail_mult': 0.90,
            'alloc_mult': 0.85,
            'min_adx': 21.5,
            'min_rvol': 0.90,         # Standard liquidity (do not over-filter volume)
            'min_er': 0.22,           # Smooth directional trend only
            'buy_percentile': 72,
            'short_percentile': 28,
            'rsi_long_min': 45,
            'rsi_long_max': 68,
            'rsi_short_min': 32,
            'rsi_short_max': 55,
            'use_vwap': True,         # XRP respects institutional VWAP strictly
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
        df['xrp_vol_impulse'] = df['volume'] / df['volume'].rolling(15).mean()
        df['xrp_range_exp'] = (df['high'] - df['low']) / df['atr'].replace(0, np.nan)
        return df

    def get_feature_columns(self) -> list:
        base_cols = super().get_feature_columns()
        return base_cols + ['xrp_vol_impulse', 'xrp_range_exp']

    def check_entry_signal(self, row: pd.Series, btc_ret: float = 0.0) -> tuple[str | None, float]:
        signal, mult = super().check_entry_signal(row, btc_ret=btc_ret)
        if signal == 'LONG' and (btc_ret < -0.003 or row['rsi_slope'] <= 0):
            return None, 1.0
        if signal == 'SHORT' and (btc_ret > 0.003 or row['rsi_slope'] >= 0):
            return None, 1.0
        return signal, mult