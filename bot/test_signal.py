import pandas as pd
from live_bot import LiveTradingBot

def verify_signal_execution():
    print("\n[TEST] Initializing LiveTradingBot to verify signal logic...")
    bot = LiveTradingBot(symbol='BTC/USDT', timeframe='1h', initial_balance=10000.0)
    bot.log_file = 'test_trade_logs.csv'  # Separate log file so live logs stay clean
    bot._init_log_file()

    # Fetch recent 500 candles to find a real historical trigger point
    bars = bot.exchange.fetch_ohlcv('BTC/USDT', timeframe='1h', limit=500)
    df = pd.DataFrame(bars, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
    df = bot.brain.engineer_features(df)
    df = df.dropna().reset_index(drop=True)

    feature_cols = bot.brain.get_feature_columns()
    probs = bot.model.predict_proba(df[feature_cols])[:, 1] * 100
    df['up_prob'] = probs

    print(f"[TEST] Scanning last {len(df)} hours for exact confluence triggers...")
    triggered_count = 0

    for i in range(len(df)):
        row = df.iloc[i]
        price = row['close']
        up_prob = row['up_prob']
        has_volume = row['rvol'] > 0.85

        long_signal = (
            up_prob > bot.buy_threshold and price > row['ema_50']
            and row['adx'] > 18 and row['rsi'] < 68 and has_volume and row['ewo'] > 0
        )
        short_signal = (
            up_prob < bot.short_threshold and price < row['ema_50']
            and row['adx'] > 18 and row['rsi'] > 32 and has_volume and row['ewo'] < 0
        )

        if long_signal or short_signal:
            triggered_count += 1
            side = "LONG" if long_signal else "SHORT"
            atr = row['atr']
            sl = price - (1.5 * atr) if side == "LONG" else price + (1.5 * atr)
            tp = price + (2.2 * atr) if side == "LONG" else price - (2.2 * atr)

            if triggered_count <= 3:  # Print first 3 real signals found
                ts = pd.to_datetime(row['timestamp'], unit='ms')
                print(f"\n✅ REAL SIGNAL #{triggered_count} DETECTED at {ts}:")
                print(f"   Direction   : {side}")
                print(f"   Entry Price : ${price:,.2f}")
                print(f"   Stop-Loss   : ${sl:,.2f}")
                print(f"   Take-Profit : ${tp:,.2f}")
                print(f"   AI Prob     : {up_prob:.2f}% | RSI: {row['rsi']:.1f} | ADX: {row['adx']:.1f} | RVOL: {row['rvol']:.2f}x | EWO: {row['ewo']:.5f}")

    print("\n==================================================")
    print(f"VERIFICATION COMPLETE: {triggered_count} Valid Signals Triggered in Last 500 Hours.")
    print("==================================================\n")

if __name__ == "__main__":
    verify_signal_execution()