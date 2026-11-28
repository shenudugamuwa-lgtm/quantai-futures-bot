import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import os
import time
from portfolio_manager import MultiCoinPortfolioManager
from telegram_notifier import TelegramNotifier

def load_env_vars():
    env_dict = {}
    for path in ['bot/.env', '.env', '../.env']:
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        k, v = line.split('=', 1)
                        env_dict[k.strip()] = v.strip().strip('"').strip("'")
            break
    return env_dict

saved_env = load_env_vars()

st.set_page_config(page_title="QuantAI Futures Portfolio Terminal", page_icon="⚡", layout="wide")

st.title("⚡ QuantAI Autonomous USDT-M Futures Terminal")
st.caption("Parallel V6 Multi-Strategy XGBoost + Real-Time Macro Sentiment + Binance Futures Execution (LONG & SHORT)")

# Sidebar Configuration
st.sidebar.header("🔌 Binance Futures Connection")
exec_mode = st.sidebar.selectbox("Execution Mode", ["PAPER", "TESTNET", "LIVE"], index=1)
api_key = st.sidebar.text_input("Futures API Key", value=saved_env.get("BINANCE_API_KEY", ""), type="password")
secret_key = st.sidebar.text_input("Futures Secret Key", value=saved_env.get("BINANCE_SECRET_KEY", ""), type="password")
st.sidebar.caption("Get free Futures Testnet keys at testnet.binancefuture.com")

st.sidebar.markdown("---")
st.sidebar.subheader("📲 Telegram Alerts")
tg_token = st.sidebar.text_input("Telegram Bot Token", value=saved_env.get("TELEGRAM_BOT_TOKEN", ""), type="password")
tg_chat_id = st.sidebar.text_input("Telegram Chat ID", value=saved_env.get("TELEGRAM_CHAT_ID", ""))

if st.sidebar.button("📩 Send Test Telegram Alert"):
    tn = TelegramNotifier(tg_token, tg_chat_id)
    if tn.send_alert("✅ *QuantAI Futures Terminal Connected!* LONG & SHORT alerts are active."):
        st.sidebar.success("Test message sent to your phone!")
    else:
        st.sidebar.error("Failed! Check your Bot Token & Chat ID.")

st.sidebar.markdown("---")
st.sidebar.header("⚙️ Futures Risk & Leverage")
all_coins = ['BTC/USDT', 'ETH/USDT', 'SOL/USDT', 'BNB/USDT', 'XRP/USDT', 'ADA/USDT', 'DOGE/USDT', 'AVAX/USDT']
selected_coins = st.sidebar.multiselect("Active Futures Watchlist", all_coins, default=['BTC/USDT', 'ETH/USDT', 'SOL/USDT', 'BNB/USDT', 'XRP/USDT', 'ADA/USDT'])
inspect_coin = st.sidebar.selectbox("Inspect Chart Pair", selected_coins or ['BTC/USDT'])
timeframe = st.sidebar.selectbox("Timeframe", ["15m", "1h", "4h"], index=0)
leverage = st.sidebar.slider("Isolated Leverage (x)", 1, 10, 3)
initial_cap = st.sidebar.number_input("Paper Margin Capital ($)", min_value=100.0, value=10000.0, step=500.0)
max_trades = st.sidebar.slider("Max Concurrent Open Trades", 1, 6, 3)
alloc_pct = st.sidebar.slider("Margin Allocation per Trade (%)", 5, 50, 15) / 100.0
auto_refresh = st.sidebar.checkbox("Enable Auto-Live Execution (Every 20s)", value=True)

col_t1, col_t2 = st.sidebar.columns(2)
if col_t1.button("🟢 Test LONG"):
    pm_temp = st.session_state.get('pm')
    if pm_temp:
        test_sym = "BTC/USDT"
        curr_p = float(pm_temp.scanner.exchange.fetch_ticker(test_sym)['last'])
        sl_p, tp_p = curr_p * 0.985, curr_p * 1.022
        res = pm_temp.executor.execute_market_order(test_sym, 'LONG', 200.0, curr_p, sl_p, tp_p)
        if res.get('success'):
            fill_p = res['filled_price']
            pm_temp.active_positions[test_sym] = {
                'side': 'LONG', 'leverage': leverage, 'entry_price': fill_p,
                'entry_atr': curr_p * 0.01, 'stop_loss': sl_p, 'take_profit': tp_p,
                'allocated_usd': 200.0, 'qty': res['qty'], 'opened_at': time.strftime('%H:%M:%S')
            }
            pm_temp.log_trade(test_sym, f"TEST OPEN [{pm_temp.executor.mode}]", f"LONG {leverage}x", fill_p)
            pm_temp.save_positions()
            st.rerun()
        else:
            st.sidebar.error(res.get('error'))

if col_t2.button("🔴 Test SHORT"):
    pm_temp = st.session_state.get('pm')
    if pm_temp:
        test_sym = "BTC/USDT"
        curr_p = float(pm_temp.scanner.exchange.fetch_ticker(test_sym)['last'])
        sl_p, tp_p = curr_p * 1.015, curr_p * 0.978
        res = pm_temp.executor.execute_market_order(test_sym, 'SHORT', 200.0, curr_p, sl_p, tp_p)
        if res.get('success'):
            fill_p = res['filled_price']
            pm_temp.active_positions[test_sym] = {
                'side': 'SHORT', 'leverage': leverage, 'entry_price': fill_p,
                'entry_atr': curr_p * 0.01, 'stop_loss': sl_p, 'take_profit': tp_p,
                'allocated_usd': 200.0, 'qty': res['qty'], 'opened_at': time.strftime('%H:%M:%S')
            }
            pm_temp.log_trade(test_sym, f"TEST OPEN [{pm_temp.executor.mode}]", f"SHORT {leverage}x", fill_p)
            pm_temp.save_positions()
            st.rerun()
        else:
            st.sidebar.error(res.get('error'))

# Initialize or Re-initialize Portfolio Manager
config_sig = f"{selected_coins}_{timeframe}_{exec_mode}_{leverage}_{api_key[:6] if api_key else ''}_{tg_token[:6] if tg_token else ''}_{tg_chat_id}"
if 'pm' not in st.session_state or st.sidebar.button("🔄 Connect & Retrain Futures AI") or st.session_state.get('config_sig') != config_sig:
    with st.spinner("Connecting Binance Futures & Training Parallel AI Models..."):
        st.session_state.pm = MultiCoinPortfolioManager(
            symbols=selected_coins,
            timeframe=timeframe,
            initial_balance=initial_cap,
            max_open_trades=max_trades,
            alloc_per_trade=alloc_pct,
            mode=exec_mode,
            api_key=api_key,
            secret_key=secret_key,
            tg_token=tg_token,
            tg_chat_id=tg_chat_id,
            leverage=leverage
        )
        st.session_state.config_sig = config_sig

pm = st.session_state.pm
pm.max_open_trades = max_trades
pm.alloc_per_trade = alloc_pct

# Connection Status Badge
if pm.executor.connected:
    st.sidebar.success(f"✅ {pm.executor.status_msg}")
elif exec_mode != "PAPER":
    st.sidebar.error(f"❌ {pm.executor.status_msg}")
else:
    st.sidebar.info(f"🧪 {pm.executor.status_msg}")

# Execute Live Multi-Coin Scan & Portfolio Step
state = pm.step()
scan_df = state['scan_df']
macro = state['macro']

# Calculate Leveraged Unrealized PnL across all active positions
unrealized_pnl = 0.0
active_rows = []
for sym, pos in pm.active_positions.items():
    match = scan_df[scan_df['Coin'] == sym]
    curr_p = float(match['_raw_price'].iloc[0]) if not match.empty else pos['entry_price']
    pos_lev = pos.get('leverage', leverage)
    notional = pos['allocated_usd'] * pos_lev
    pnl_pct = (curr_p - pos['entry_price']) / pos['entry_price'] if pos['side'] == 'LONG' else (pos['entry_price'] - curr_p) / pos['entry_price']
    u_pnl = (notional * pnl_pct) - (notional * pm.fee_rate * 2)
    unrealized_pnl += u_pnl
    active_rows.append({
        'Coin': sym,
        'Side': f"{pos['side']} ({pos_lev}x)",
        'Entry Price ($)': round(pos['entry_price'], 4),
        'Current Price ($)': round(curr_p, 4),
        'Stop-Loss ($)': round(pos['stop_loss'], 4),
        'Take-Profit ($)': round(pos['take_profit'], 4),
        'Margin ($)': round(pos['allocated_usd'], 2),
        'Unrealized PnL ($)': round(u_pnl, 2),
        'Opened At': pos['opened_at']
    })

total_equity = pm.balance + unrealized_pnl
net_pnl = total_equity - pm.initial_balance

# Top Portfolio KPIs
k1, k2, k3, k4 = st.columns(4)
k1.metric(f"Futures Equity ({exec_mode})", f"${total_equity:,.2f}", f"{net_pnl:+.2f} USD Net")
k2.metric("Available Margin (USDT)", f"${pm.balance:,.2f}", f"Unrealized: {unrealized_pnl:+.2f} USD")
k3.metric("Active Positions", f"{len(pm.active_positions)} / {max_trades}", f"Leverage: {leverage}x Isolated")
k4.metric("Macro Risk Guardrail", macro.get('fg_label', 'Neutral'), f"F&G: {macro.get('fg_value', 50)}/100")

for ev in state['events']:
    st.success(f"🚨 **FUTURES EXECUTION:** {ev}")

# Active Multi-Coin Positions Panel with Manual Close Controls
st.subheader(f"💼 Active Futures Positions ({len(active_rows)} / {max_trades} Slots Used)")
if active_rows:
    st.dataframe(pd.DataFrame(active_rows), use_container_width=True, hide_index=True)

    close_cols = st.columns(len(active_rows) + 1)
    for idx, row_item in enumerate(active_rows):
        sym_to_close = row_item['Coin']
        if close_cols[idx].button(f"❌ Close {sym_to_close} ({row_item['Unrealized PnL ($)']:+.2f}$)", key=f"close_{sym_to_close}"):
            pos = pm.active_positions[sym_to_close]
            pos_lev = pos.get('leverage', leverage)
            notional = pos['allocated_usd'] * pos_lev
            curr_p = row_item['Current Price ($)']
            res = pm.executor.close_market_order(sym_to_close, pos['side'], pos['qty'], curr_p)
            exit_p = res.get('filled_price', curr_p)
            pnl_pct = (exit_p - pos['entry_price']) / pos['entry_price'] if pos['side'] == 'LONG' else (pos['entry_price'] - exit_p) / pos['entry_price']
            profit = (notional * pnl_pct) - (notional * pm.fee_rate * 2)
            if not pm.executor.connected:
                pm.balance += profit
            pm.log_trade(sym_to_close, "MANUAL CLOSE", f"{pos['side']} {pos_lev}x", exit_p, profit)
            pm.notifier.send_alert(f"🔔 *MANUAL FUTURES CLOSE*\nPair: `{sym_to_close}`\nPnL: `{profit:+.2f} USD`")
            del pm.active_positions[sym_to_close]
            pm.save_positions()
            st.rerun()

    if close_cols[-1].button("🚨 Close ALL Positions", key="close_all_btn"):
        for row_item in active_rows:
            sym_to_close = row_item['Coin']
            pos = pm.active_positions[sym_to_close]
            pos_lev = pos.get('leverage', leverage)
            notional = pos['allocated_usd'] * pos_lev
            curr_p = row_item['Current Price ($)']
            res = pm.executor.close_market_order(sym_to_close, pos['side'], pos['qty'], curr_p)
            exit_p = res.get('filled_price', curr_p)
            pnl_pct = (exit_p - pos['entry_price']) / pos['entry_price'] if pos['side'] == 'LONG' else (pos['entry_price'] - exit_p) / pos['entry_price']
            profit = (notional * pnl_pct) - (notional * pm.fee_rate * 2)
            if not pm.executor.connected:
                pm.balance += profit
            pm.log_trade(sym_to_close, "MANUAL CLOSE ALL", f"{pos['side']} {pos_lev}x", exit_p, profit)
            del pm.active_positions[sym_to_close]
        pm.notifier.send_alert("🚨 *PANIC EXIT:* All Futures positions closed.")
        pm.save_positions()
        st.rerun()
else:
    st.info(f"Scanning all {len(selected_coins)} coins in parallel ({exec_mode} Futures {leverage}x). Auto-trade triggers at 7/7 LONG or SHORT.")

# Multi-Coin Live Radar Table
st.subheader(f"📡 Multi-Coin Parallel AI Radar ({len(selected_coins)} Coins Live)")
display_cols = [c for c in scan_df.columns if not c.startswith('_')]
st.dataframe(scan_df[display_cols], use_container_width=True, hide_index=True)

st.divider()

# Chart & Live Financial News Feed
chart_col, news_col = st.columns([2, 1])

with chart_col:
    st.subheader(f"📈 Live Chart Inspection: {inspect_coin} ({timeframe})")
    try:
        ohlcv = pm.scanner.exchange.fetch_ohlcv(inspect_coin, timeframe=timeframe, limit=80)
        df_chart = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df_chart['timestamp'] = pd.to_datetime(df_chart['timestamp'], unit='ms')
        df_chart['ema_20'] = df_chart['close'].ewm(span=20, adjust=False).mean()
        df_chart['ema_200'] = df_chart['close'].ewm(span=200, adjust=False).mean()
    except Exception:
        df_chart = None

    if df_chart is not None:
        fig = go.Figure(data=[go.Candlestick(
            x=df_chart['timestamp'], open=df_chart['open'], high=df_chart['high'],
            low=df_chart['low'], close=df_chart['close'], name='Price'
        )])
        fig.add_trace(go.Scatter(x=df_chart['timestamp'], y=df_chart['ema_20'], line=dict(color='#00ffcc', width=1.5), name='EMA 20'))
        fig.add_trace(go.Scatter(x=df_chart['timestamp'], y=df_chart['ema_200'], line=dict(color='#ffaa00', width=1.5), name='EMA 200'))
        fig.update_layout(height=400, margin=dict(l=0, r=0, t=10, b=0), xaxis_rangeslider_visible=False, template="plotly_dark")
        st.plotly_chart(fig, use_container_width=True)

with news_col:
    st.subheader(f"📰 Macro Sentiment ({macro.get('news_label', 'Neutral')})")
    for item in macro.get('headlines', []):
        score = item.get('score', 0.0)
        label = item.get('label', 'NEWS')
        title = item.get('title', '')
        badge = "🟢" if score > 0.05 else ("🔴" if score < -0.05 else "⚪")
        st.markdown(f"{badge} **{label} ({score:+.2f}):** {title}")

# Persistent Trade Log History
st.subheader("📜 Futures Trade Execution History")
if os.path.exists('trade_logs.csv'):
    logs_df = pd.read_csv('trade_logs.csv')
    if not logs_df.empty:
        st.dataframe(logs_df.iloc[::-1], use_container_width=True, hide_index=True)

if auto_refresh:
    time.sleep(20)
    st.rerun()