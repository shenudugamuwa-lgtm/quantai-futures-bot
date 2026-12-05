import pandas as pd
from brains.base_brain import BaseCoinBrain


class InstitutionalAltBrain(BaseCoinBrain):
    def __init__(self, symbol: str, timeframe: str = '1h'):
        super().__init__(symbol=symbol, timeframe=timeframe)
        # Balanced Risk-to-Reward Profile (Tighter SL + Wider Profit Runner)
        self.config.update({
            'sl_mult': 1.45,
            'tp_mult': 3.20,
            'be_mult': 1.75,
            'trail_mult': 1.15,
            'alloc_mult': 0.90,
            'min_adx': 22.0,
            'min_rvol': 1.00,
            'min_er': 0.22,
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
        df['ema_spread'] = (df['ema_20'] - df['ema_50']) / df['ema_50']
        df['vol_trend'] = df['volume'].rolling(6).mean() / df['volume'].rolling(24).mean()
        return df

    def get_feature_columns(self) -> list:
        return super().get_feature_columns() + ['ema_spread', 'vol_trend']

    def check_entry_signal(self, row: pd.Series, btc_ret: float = 0.0) -> tuple[str | None, float]:
        signal, mult = super().check_entry_signal(row, btc_ret=btc_ret)
        if signal == 'LONG' and (btc_ret < -0.004 or row['rsi_slope'] <= 0):
            return None, 1.0
        if signal == 'SHORT' and (btc_ret > 0.004 or row['rsi_slope'] >= 0):
            return None, 1.0
        return signal, mult


class ETHBrain(InstitutionalAltBrain):
    def __init__(self, timeframe: str = '1h'):
        super().__init__(symbol='ETH/USDT', timeframe=timeframe)


class LINKBrain(InstitutionalAltBrain):
    def __init__(self, timeframe: str = '1h'):
        super().__init__(symbol='LINK/USDT', timeframe=timeframe)
        # Stricter filter for LINK volatility
        self.config.update({
            'min_adx': 25.0,
            'min_er': 0.25,
            'alloc_mult': 0.75
        })


class SUIBrain(InstitutionalAltBrain):
    def __init__(self, timeframe: str = '1h'):
        super().__init__(symbol='SUI/USDT', timeframe=timeframe)