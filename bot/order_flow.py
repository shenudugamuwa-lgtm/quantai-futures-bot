import ccxt
import pandas as pd
import numpy as np


class OrderFlowEngine:
    def __init__(self):
        self.exchange = ccxt.binance()

    def analyze_order_flow(self, symbol: str, df: pd.DataFrame) -> dict:
        # 1. Live Order Book Imbalance (OBI) from top 15 bid/ask levels
        obi = 0.0
        try:
            ob = self.exchange.fetch_order_book(symbol, limit=15)
            bid_vol = sum(b[1] for b in ob.get('bids', [])[:15])
            ask_vol = sum(a[1] for a in ob.get('asks', [])[:15])
            total_vol = bid_vol + ask_vol
            if total_vol > 0:
                obi = (bid_vol - ask_vol) / total_vol
        except Exception:
            obi = 0.0

        # 2. Cumulative Volume Delta (CVD) proxy over last 6 candles
        cvd_delta = 0.0
        try:
            recent = df.tail(6)
            candle_range = (recent['high'] - recent['low']).replace(0, np.nan)
            buy_ratio = ((recent['close'] - recent['low']) / candle_range).fillna(0.5)
            buy_vol = (recent['volume'] * buy_ratio).sum()
            sell_vol = (recent['volume'] * (1.0 - buy_ratio)).sum()
            tot_v = buy_vol + sell_vol
            if tot_v > 0:
                cvd_delta = (buy_vol - sell_vol) / tot_v
        except Exception:
            cvd_delta = 0.0

        return {
            'obi': round(float(obi), 4),
            'cvd_delta': round(float(cvd_delta), 4)
        }


# Backward-compatible alias if any older script imports OrderFlowAnalyzer
OrderFlowAnalyzer = OrderFlowEngine