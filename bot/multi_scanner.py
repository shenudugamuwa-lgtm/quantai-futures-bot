import os
import time
import ccxt
import joblib
import pandas as pd
import numpy as np
from dotenv import load_dotenv
from concurrent.futures import ThreadPoolExecutor
from brains.btc_brain import BTCBrain
from brains.bnb_brain import BNBBrain
from brains.alt_brains import ETHBrain, SUIBrain
from order_flow import OrderFlowEngine

load_dotenv(os.path.join(os.path.dirname(__file__), '.env'), override=True)
load_dotenv(override=True)

# Hybrid Daily-Active Portfolio: BTC/BNB on 1H + ETH/SUI on 15M
PROVEN_COINS = ['BTC/USDT', 'BNB/USDT', 'ETH/USDT', 'SUI/USDT']
DEFAULT_COINS = PROVEN_COINS

# Dedicated public market-data client with optional Non-US Proxy support
_proxy = os.getenv("PROXY_URL", "").strip()
_feed_cfg = {
    'enableRateLimit': True,
    'timeout': 15000,
    'options': {'defaultType': 'future'}
}
if _proxy:
    _feed_cfg['proxies'] = {'http': _proxy, 'https': _proxy}

_PUBLIC_FEED = ccxt.binance(_feed_cfg)


def _safe_fetch_ohlcv(exchange, symbol, timeframe, limit=400, retries=3):
    for attempt in range(retries):
        try:
            bars = _PUBLIC_FEED.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
            if bars and len(bars) > 50:
                return bars
        except Exception as e:
            if attempt == retries - 1:
                print(f"[DATA FEED ERROR] {symbol} ({timeframe}): {e}")
            time.sleep(1.0 * (attempt + 1))
    return []


def _compute_4h_trend(df: pd.DataFrame) -> pd.DataFrame:
    df_tmp = df.set_index('timestamp').sort_index()
    df_4h = df_tmp.resample('4h').agg({
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
        'volume': 'sum'
    }).dropna().reset_index()

    df_4h['ema_20_4h'] = df_4h['close'].ewm(span=20, adjust=False).mean()
    df_4h['ema_50_4h'] = df_4h['close'].ewm(span=50, adjust=False).mean()
    df_4h['htf_bull'] = ((df_4h['close'] > df_4h['ema_50_4h']) & (df_4h['ema_20_4h'] > df_4h['ema_50_4h'])).astype(int)
    df_4h['htf_bear'] = ((df_4h['close'] < df_4h['ema_50_4h']) & (df_4h['ema_20_4h'] < df_4h['ema_50_4h'])).astype(int)
    return df_4h[['timestamp', 'htf_bull', 'htf_bear']]


class MultiCoinScanner:
    def __init__(self, symbols=None, timeframe='1h'):
        self.symbols = [s for s in (symbols or DEFAULT_COINS) if s in PROVEN_COINS] or PROVEN_COINS
        self.brains = {
            'BTC/USDT': BTCBrain(timeframe='1h'),
            'BNB/USDT': BNBBrain(timeframe='1h'),
            'ETH/USDT': ETHBrain(timeframe='15m'),
            'SUI/USDT': SUIBrain(timeframe='15m'),
        }
        self.models = {}
        self.thresholds = {}
        self.of_engine = OrderFlowEngine()
        self.is_trained = False

    def _load_single_frozen_brain(self, symbol: str):
        brain = self.brains[symbol]
        if not os.path.exists(brain.model_path):
            brain.save_live_model(total_candles=2400)
        bundle = joblib.load(brain.model_path)
        brain.config.update(bundle['config'])
        if 'timeframe' in bundle:
            brain.timeframe = bundle['timeframe']
        return symbol, bundle['model'], (float(bundle['buy_th']), float(bundle['short_th']))

    def train_all_models(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(self._load_single_frozen_brain, self.symbols))
        for sym, model, th in results:
            self.models[sym] = model
            self.thresholds[sym] = th
        self.is_trained = True

    def _scan_single_coin(self, symbol: str, btc_ret_1h: float):
        brain = self.brains[symbol]
        cfg = brain.config
        tf = brain.timeframe
        tier_map = {
            'BTC/USDT': '1H Core Swing (66.7%)',
            'BNB/USDT': '1H Core Swing (100.0%)',
            'ETH/USDT': '15M Daily Active (63.6%)',
            'SUI/USDT': '15M Daily Active (80.0%)',
        }
        tier_label = tier_map.get(symbol, f'{tf.upper()} Core')

        fetch_limit = 500 if tf == '15m' else 300
        bars = _safe_fetch_ohlcv(brain.exchange, symbol, tf, limit=fetch_limit)
        if not bars or len(bars) < 60:
            return {
                'Coin': symbol, 'Tier': tier_label, 'Live Price ($)': 0.0,
                'AI Up-Prob (%)': 0.0, 'Pattern (1H)': '⏳ Retrying...',
                '4H Trend': 'NEUTRAL', 'Order Flow (OBI/CVD)': 'N/A',
                'RSI': 50.0, 'RVOL': '0.00x', 'LONG Score': '0 / 10',
                'SHORT Score': '0 / 10', 'Signal': 'WAIT',
                '_raw_price': 0.0, '_atr': 0.0, '_sl': 0.0, '_tp': 0.0,
                '_long_score': 0, '_short_score': 0, '_up_prob': 0.0,
                '_adx': 0.0, '_htf_trend': 'NEUTRAL', '_obi': 0.0,
                '_cvd_delta': 0.0, '_pattern_label': f'{tf.upper()} Brain', '_tier_cfg': cfg
            }

        df = pd.DataFrame(bars, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')

        df_4h = _compute_4h_trend(df)
        df = brain.engineer_features(df)
        df = pd.merge_asof(
            df.sort_values('timestamp'),
            df_4h.sort_values('timestamp'),
            on='timestamp',
            direction='backward'
        )
        df['htf_bull'] = df['htf_bull'].fillna(0)
        df['htf_bear'] = df['htf_bear'].fillna(0)

        # Evaluate the most recently CLOSED candle (-2) so RVOL and indicators are 100% complete
        closed_df = df.iloc[:-1].copy()
        latest = closed_df.iloc[-1].copy()
        live_price = float(df.iloc[-1]['close'])

        feature_cols = brain.get_feature_columns()
        X_live = closed_df[feature_cols].iloc[-1:]

        up_prob = float(self.models[symbol].predict_proba(X_live)[0][1] * 100)
        buy_th, short_th = self.thresholds[symbol]
        latest['up_prob'] = up_prob
        latest['buy_th'] = buy_th
        latest['short_th'] = short_th

        htf_trend = "BULLISH" if latest['htf_bull'] == 1 else ("BEARISH" if latest['htf_bear'] == 1 else "NEUTRAL")

        of_data = self.of_engine.analyze_order_flow(symbol, closed_df)
        obi = of_data['obi']
        cvd_delta = of_data['cvd_delta']

        price = float(latest['close'])
        atr = float(latest['atr'])
        adx = float(latest['adx'])
        rsi = float(latest['rsi'])
        rvol = float(latest['rvol'])
        ewo = float(latest['ewo'])
        ema_50 = float(latest['ema_50'])

        dna_signal, _ = brain.check_entry_signal(latest, btc_ret=btc_ret_1h)
        of_long_ok = (obi > -0.20) and (cvd_delta >= -0.05 or obi > 0.10)
        of_short_ok = (obi < 0.20) and (cvd_delta <= 0.05 or obi < -0.10)

        long_checks = [
            up_prob > buy_th,
            price > ema_50,
            adx > cfg['min_adx'],
            cfg['rsi_long_min'] < rsi < cfg['rsi_long_max'],
            rvol > cfg['min_rvol'],
            ewo > 0,
            latest['htf_bull'] == 1,
            of_long_ok,
            dna_signal == 'LONG',
            latest['efficiency_ratio'] > cfg['min_er']
        ]

        short_checks = [
            up_prob < short_th,
            price < ema_50,
            adx > cfg['min_adx'],
            cfg['rsi_short_min'] < rsi < cfg['rsi_short_max'],
            rvol > cfg['min_rvol'],
            ewo < 0,
            latest['htf_bear'] == 1,
            of_short_ok,
            dna_signal == 'SHORT',
            latest['efficiency_ratio'] > cfg['min_er']
        ]

        long_score = sum(long_checks)
        short_score = sum(short_checks)

        # Require full Brain DNA alignment + >= 9/10 confirmation score
        if dna_signal == 'LONG' and long_score >= 9:
            signal = "BUY (LONG)"
            sl = live_price - (cfg['sl_mult'] * atr)
            tp = live_price + (cfg['tp_mult'] * atr)
        elif dna_signal == 'SHORT' and short_score >= 9:
            signal = "SELL (SHORT)"
            sl = live_price + (cfg['sl_mult'] * atr)
            tp = live_price - (cfg['tp_mult'] * atr)
        else:
            signal = "WAIT"
            sl = 0.0
            tp = 0.0

        return {
            'Coin': symbol,
            'Tier': tier_label,
            'Live Price ($)': round(live_price, 4),
            'AI Up-Prob (%)': round(up_prob, 2),
            'Pattern (1H)': f"[{tf.upper()}] {dna_signal or 'FILTERED'}",
            '4H Trend': htf_trend,
            'Order Flow (OBI/CVD)': f"OBI:{obi:+.2f} | CVD:{cvd_delta:+.2f}",
            'RSI': round(rsi, 1),
            'RVOL': f"{rvol:.2f}x",
            'LONG Score': f"{long_score} / 10",
            'SHORT Score': f"{short_score} / 10",
            'Signal': signal,
            '_raw_price': live_price,
            '_atr': atr,
            '_sl': sl,
            '_tp': tp,
            '_long_score': long_score,
            '_short_score': short_score,
            '_up_prob': up_prob,
            '_adx': adx,
            '_htf_trend': htf_trend,
            '_obi': obi,
            '_cvd_delta': cvd_delta,
            '_pattern_label': f"[{tf.upper()}] {dna_signal or 'WAIT'}",
            '_tier_cfg': cfg
        }

    def scan_all_coins(self) -> pd.DataFrame:
        if not self.is_trained:
            self.train_all_models()

        try:
            btc_bars = _safe_fetch_ohlcv(self.brains['BTC/USDT'].exchange, 'BTC/USDT', '1h', limit=60)
            # Use closed 1H candle return (-2 vs -3)
            btc_ret_1h = (btc_bars[-2][4] - btc_bars[-3][4]) / btc_bars[-3][4] if len(btc_bars) >= 3 else 0.0
        except Exception:
            btc_ret_1h = 0.0

        rows = [self._scan_single_coin(s, btc_ret_1h) for s in self.symbols]
        return pd.DataFrame(rows)