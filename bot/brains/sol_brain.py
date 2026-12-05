import pandas as pd
import numpy as np
from brains.base_brain import BaseCoinBrain


class SOLBrain(BaseCoinBrain):
    def __init__(self, timeframe: str = '1h'):
        super().__init__(symbol='SOL/USDT', timeframe=timeframe)

        # SOL-Specific 80%+ High-Momentum Trend Profile
        self.config.update({
            'sl_mult': 1.90,
            'tp_mult': 3.20,
            'be_mult': 1.25,          # Fast Break-Even lock at 1.25x ATR
            'trail_mult': 0.90,
            'alloc_mult': 0.80,
            'min_adx': 23.0,
            'min_rvol': 1.05,
            'min_er': 0.22,
            'buy_percentile': 74,
            'short_percentile': 26,
            'prob_margin': 0.0,
            'rsi_long_min': 45,
            'rsi_long_max': 69,
            'rsi_short_min': 31,
            'rsi_short_max': 55,
            'use_vwap': False,
            'use_htf_ema20': True,
            'cooldown_bars': 4,
            'horizon': 9
        })

    def compute_triple_barrier_target(self, df: pd.DataFrame) -> pd.Series:
        closes = df['close'].values
        highs = df['high'].values
        lows = df['low'].values
        atrs = df['atr'].values

        tp_mult = 1.25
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
        df['sol_mom_3h'] = df['close'].pct_change(3) / df['atr_pct'].replace(0, np.nan)
        df['sol_vol_ratio'] = df['volume'] / df['volume'].rolling(12).mean()
        return df

    def get_feature_columns(self) -> list:
        base_cols = super().get_feature_columns()
        return base_cols + ['sol_mom_3h', 'sol_vol_ratio']

    def check_entry_signal(self, row: pd.Series, btc_ret: float = 0.0) -> tuple[str | None, float]:
        signal, mult = super().check_entry_signal(row, btc_ret=btc_ret)
        if signal == 'LONG' and (btc_ret < -0.002 or row['rsi_slope'] <= 0):
            return None, 1.0
        if signal == 'SHORT' and (btc_ret > 0.002 or row['rsi_slope'] >= 0):
            return None, 1.0
        return signal, mult