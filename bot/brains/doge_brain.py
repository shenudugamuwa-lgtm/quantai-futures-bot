import pandas as pd
import numpy as np
from brains.base_brain import BaseCoinBrain


class DOGEBrain(BaseCoinBrain):
    def __init__(self, timeframe: str = '1h'):
        super().__init__(symbol='DOGE/USDT', timeframe=timeframe)

        # DOGE-Specific Fast-Entry & Early Break-Even Profile (83%+ Target)
        self.config.update({
            'sl_mult': 1.85,          # Tighter SL stops oversized reversal losses
            'tp_mult': 3.30,
            'be_mult': 1.25,          # Fast Break-Even lock at 1.25x ATR
            'trail_mult': 0.85,
            'alloc_mult': 0.85,
            'min_adx': 22.5,
            'min_rvol': 1.25,
            'min_er': 0.22,
            'buy_percentile': 75,
            'short_percentile': 25,
            'prob_margin': 0.0,
            'rsi_long_min': 46,
            'rsi_long_max': 70,
            'rsi_short_min': 30,
            'rsi_short_max': 54,
            'use_vwap': False,
            'use_htf_ema20': False,   # Avoid late 4H EMA20 lag on fast DOGE moves
            'cooldown_bars': 5,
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
        df['doge_vol_spike'] = df['volume'] / df['volume'].rolling(12).mean()
        df['doge_mom_accel'] = df['return_1h'] - df['return_4h'] / 4.0
        return df

    def get_feature_columns(self) -> list:
        base_cols = super().get_feature_columns()
        return base_cols + ['doge_vol_spike', 'doge_mom_accel']

    def check_entry_signal(self, row: pd.Series, btc_ret: float = 0.0) -> tuple[str | None, float]:
        signal, mult = super().check_entry_signal(row, btc_ret=btc_ret)
        if signal == 'LONG' and (btc_ret < -0.003 or row['rsi_slope'] <= 0):
            return None, 1.0
        if signal == 'SHORT' and (btc_ret > 0.003 or row['rsi_slope'] >= 0):
            return None, 1.0
        return signal, mult