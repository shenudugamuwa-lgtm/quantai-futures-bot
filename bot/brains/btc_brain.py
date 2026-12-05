import pandas as pd
import numpy as np
from brains.base_brain import BaseCoinBrain


class BTCBrain(BaseCoinBrain):
    def __init__(self, timeframe: str = '1h'):
        super().__init__(symbol='BTC/USDT', timeframe=timeframe)

        # BTC-Specific Institutional Trend DNA Profile (85%+ Target)
        self.config.update({
            'sl_mult': 1.85,
            'tp_mult': 3.00,
            'be_mult': 1.35,
            'trail_mult': 0.90,
            'alloc_mult': 1.00,
            'min_adx': 21.5,
            'min_rvol': 0.90,
            'min_er': 0.21,
            'buy_percentile': 74,
            'short_percentile': 26,
            'prob_margin': 0.0,
            'rsi_long_min': 45,
            'rsi_long_max': 68,
            'rsi_short_min': 32,
            'rsi_short_max': 55,
            'use_vwap': True,
            'use_htf_ema20': True,
            'cooldown_bars': 4,
            'horizon': 10
        })

    def add_coin_specific_features(self, df: pd.DataFrame) -> pd.DataFrame:
        df['btc_ema_spread'] = (df['ema_20'] - df['ema_50']) / df['ema_50']
        df['btc_vol_trend'] = df['volume'].rolling(6).mean() / df['volume'].rolling(24).mean()
        return df

    def get_feature_columns(self) -> list:
        base_cols = super().get_feature_columns()
        return base_cols + ['btc_ema_spread', 'btc_vol_trend']

    def check_entry_signal(self, row: pd.Series, btc_ret: float = 0.0) -> tuple[str | None, float]:
        signal, mult = super().check_entry_signal(row, btc_ret=btc_ret)
        if signal == 'LONG' and row['rsi_slope'] <= 0:
            return None, 1.0
        if signal == 'SHORT' and row['rsi_slope'] >= 0:
            return None, 1.0
        return signal, mult