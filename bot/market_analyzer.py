import ccxt
import pandas as pd
import ta

def fetch_and_analyze(symbol='BTC/USDT', timeframe='1h', limit=100):
    print(f"\n[INFO] Connecting to Binance to fetch {symbol} ({timeframe}) data...")
    exchange = ccxt.binance()
    
    # Fetch OHLCV (Open, High, Low, Close, Volume) candlestick data
    bars = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    
    # Convert raw data into a structured Pandas DataFrame
    df = pd.DataFrame(bars, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
    df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
    
    # Calculate Technical Indicators
    # 1. RSI (14-period) - Measures overbought (>70) or oversold (<30) conditions
    df['rsi'] = ta.momentum.RSIIndicator(close=df['close'], window=14).rsi()
    
    # 2. EMA 20 & EMA 50 - Measures short-term vs medium-term trend
    df['ema_20'] = ta.trend.EMAIndicator(close=df['close'], window=20).ema_indicator()
    df['ema_50'] = ta.trend.EMAIndicator(close=df['close'], window=50).ema_indicator()
    
    # Get the latest completed candle data
    latest = df.iloc[-1]
    
    print("==================================================")
    print(f"MARKET ANALYSIS REPORT: {symbol} ({timeframe})")
    print("==================================================")
    print(f"Timestamp (UTC) : {latest['timestamp']}")
    print(f"Current Price   : ${latest['close']:,.2f}")
    print(f"RSI (14)        : {latest['rsi']:.2f}")
    print(f"EMA 20          : ${latest['ema_20']:,.2f}")
    print(f"EMA 50          : ${latest['ema_50']:,.2f}")
    print("--------------------------------------------------")
    
    # Basic Signal Logic
    if latest['rsi'] < 35 and latest['ema_20'] > latest['ema_50']:
        signal = "STRONG BUY (Oversold in Uptrend)"
    elif latest['rsi'] > 65 and latest['ema_20'] < latest['ema_50']:
        signal = "STRONG SELL (Overbought in Downtrend)"
    elif latest['ema_20'] > latest['ema_50']:
        signal = "BULLISH TREND (Hold / Look for Buy)"
    else:
        signal = "BEARISH TREND (Hold / Look for Sell)"
        
    print(f"AI ENGINE SIGNAL: {signal}")
    print("==================================================\n")

if __name__ == "__main__":
    fetch_and_analyze('BTC/USDT', '1h')