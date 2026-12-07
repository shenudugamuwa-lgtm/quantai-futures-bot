import os
import json
import time
import ccxt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from multi_scanner import MultiCoinScanner

# Load environment variables from bot/.env or root .env
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"), override=True)
load_dotenv(override=True)

st.set_page_config(
    page_title="QuantAI Futures Portfolio Terminal",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .metric-card {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 10px;
        padding: 16px;
        text-align: center;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- SIDEBAR CONFIGURATION ---
st.sidebar.header("🔌 Binance Futures Connection")

exec_mode = st.sidebar.selectbox(
    "Execution Mode",
    options=["TESTNET", "LIVE"],
    index=0,
)

default_key = (
    os.getenv("BINANCE_API_KEY")
    or os.getenv("API_KEY")
    or ""
)
default_secret = (
    os.getenv("BINANCE_SECRET_KEY")
    or os.getenv("BINANCE_API_SECRET")
    or os.getenv("BINANCE_SECRET")
    or os.getenv("SECRET_KEY")
    or ""
)

api_key = st.sidebar.text_input("Futures API Key", value=default_key, type="password").strip()
api_secret = st.sidebar.text_input("Futures Secret Key", value=default_secret, type="password").strip()

proxy_url = st.sidebar.text_input(
    "Non-US Proxy URL (Optional)",
    value=os.getenv("PROXY_URL", "").strip(),
    type="password",
    help="Required only when hosted on US cloud servers (Streamlit Cloud / Hugging Face) to bypass Binance Error 451.",
).strip()

st.sidebar.caption("Get free Futures Demo/Testnet keys at testnet.binancefuture.com")
st.sidebar.divider()

st.sidebar.header("⏱️ Live Auto-Refresh")
auto_refresh = st.sidebar.toggle("Auto-Refresh & Scan Live", value=True)
refresh_sec = st.sidebar.selectbox(
    "Refresh Interval (Seconds)",
    options=[15, 30, 60, 120],
    index=1,
    disabled=not auto_refresh,
)

st.sidebar.divider()

st.sidebar.header("📲 Telegram Alerts")
tg_token = st.sidebar.text_input(
    "Telegram Bot Token",
    value=os.getenv("TELEGRAM_BOT_TOKEN", ""),
    type="password",
)
tg_chat_id = st.sidebar.text_input(
    "Telegram Chat ID",
    value=os.getenv("TELEGRAM_CHAT_ID", ""),
)

st.sidebar.divider()
leverage = st.sidebar.slider("Default Leverage (x)", min_value=1, max_value=10, value=4)
risk_pct = st.sidebar.slider("Risk per Trade (%)", min_value=0.5, max_value=3.0, value=1.5, step=0.1)

# --- MAIN HEADER ---
st.title("⚡ QuantAI Hybrid Futures Portfolio Terminal")
st.caption("Hybrid AI Strategy: BTC & BNB (1H) | ETH & SUI (15M) — Prop-Firm Safe Risk Engine")

# --- DIRECT DEMO / LIVE CONNECTION ---
is_testnet = True if str(exec_mode).upper() == "TESTNET" else False
active_exchange = None
connection_ok = False
free_balance = 0.0
total_balance = 0.0

if api_key and api_secret:
    try:
        proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None
        exchange_config = {
            "apiKey": api_key,
            "secret": api_secret,
            "enableRateLimit": True,
            "options": {"defaultType": "future"},
        }
        if proxies:
            exchange_config["proxies"] = proxies

        active_exchange = ccxt.binanceusdm(exchange_config)

        if is_testnet:
            if hasattr(active_exchange, "enable_demo_trading"):
                active_exchange.enable_demo_trading(True)
            else:
                active_exchange.urls["api"]["fapiPublic"] = "https://demo-fapi.binance.com/fapi/v1"
                active_exchange.urls["api"]["fapiPrivate"] = "https://demo-fapi.binance.com/fapi/v1"
                active_exchange.urls["api"]["fapiPrivateV2"] = "https://demo-fapi.binance.com/fapi/v2"

        # Fetch exact USDT balance
        bal_data = active_exchange.fetch_balance()
        usdt_info = bal_data.get("USDT", {})
        free_balance = float(usdt_info.get("free", 0.0) or 0.0)
        total_balance = float(usdt_info.get("total", 0.0) or 0.0)

        if total_balance == 0.0 and "info" in bal_data and "assets" in bal_data["info"]:
            for asset in bal_data["info"]["assets"]:
                if asset.get("asset") == "USDT":
                    free_balance = float(asset.get("availableBalance", 0.0) or 0.0)
                    total_balance = float(asset.get("walletBalance", 0.0) or 0.0)
                    break

        connection_ok = True

    except Exception as e:
        st.error(f"Binance Connection Error: {e}")
else:
    st.warning("⚠️ Enter your Binance Futures API Key & Secret in the sidebar to connect.")

# --- TOP KPI METRICS ---
col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric(
        "Mode",
        exec_mode,
        "Demo Connected" if (is_testnet and connection_ok) else ("Live Connected" if connection_ok else "Disconnected"),
    )
with col2:
    st.metric("Available USDT Balance", f"${free_balance:,.2f}", f"Total: ${total_balance:,.2f}")
with col3:
    st.metric("Active Leverage", f"{leverage}x")
with col4:
    st.metric("Max Risk / Trade", f"{risk_pct}%")

st.divider()

# --- TABS ---
tab_scanner, tab_positions, tab_logs = st.tabs(
    ["🔍 Live AI Market Scanner", "📊 Active Positions", "📜 Trade History Logs"]
)

# TAB 1: LIVE AI SCANNER
with tab_scanner:
    header_col1, header_col2 = st.columns([3, 1])
    with header_col1:
        st.subheader("Multi-Coin Hybrid AI Signal Scanner")
    with header_col2:
        manual_scan = st.button("🔄 Scan Now", type="primary", width="stretch")

    if auto_refresh or manual_scan:
        with st.spinner("Scanning BTC (1H), BNB (1H), ETH (15M), SUI (15M)..."):
            try:
                scanner = MultiCoinScanner()
                df_signals = scanner.scan_all_coins()
                display_cols = [c for c in df_signals.columns if not str(c).startswith("_")]
                st.dataframe(df_signals[display_cols], width="stretch")
                st.caption(f"Last updated: {time.strftime('%Y-%m-%d %H:%M:%S')} | Auto-Refresh: {'ON (' + str(refresh_sec) + 's)' if auto_refresh else 'OFF'}")
            except Exception as e:
                st.error(f"Scanner Error: {e}")
    else:
        st.info("Turn on **Auto-Refresh & Scan Live** in the sidebar or click **Scan Now**.")

# TAB 2: ACTIVE POSITIONS
with tab_positions:
    st.subheader("Open Futures Positions & Active Bot State")
    pos_file = os.path.join(os.path.dirname(__file__), "active_positions.json")
    if os.path.exists(pos_file):
        try:
            with open(pos_file, "r") as f:
                active_data = json.load(f)
            if active_data:
                st.json(active_data)
            else:
                st.info("No active positions recorded in active_positions.json.")
        except Exception as e:
            st.error(f"Error reading active_positions.json: {e}")
    else:
        st.info("No active_positions.json file found yet.")

    if connection_ok and active_exchange:
        try:
            positions = active_exchange.fetch_positions()
            open_pos = [p for p in positions if abs(float(p.get("contracts", 0) or 0)) > 0]
            if open_pos:
                pos_df = pd.DataFrame(
                    [
                        {
                            "Symbol": p.get("symbol"),
                            "Side": p.get("side"),
                            "Size": p.get("contracts"),
                            "Entry Price": p.get("entryPrice"),
                            "Mark Price": p.get("markPrice"),
                            "Unrealized PnL (USDT)": round(float(p.get("unrealizedPnl", 0) or 0), 4),
                        }
                        for p in open_pos
                    ]
                )
                st.dataframe(pos_df, width="stretch")
            else:
                st.info("No open positions currently on Binance Futures.")
        except Exception as e:
            st.warning(f"Could not fetch live exchange positions: {e}")

# TAB 3: TRADE LOGS
with tab_logs:
    st.subheader("Executed Trade Logs")
    log_file = os.path.join(os.path.dirname(__file__), "trade_logs.csv")
    if os.path.exists(log_file):
        try:
            df_logs = pd.read_csv(log_file)
            st.dataframe(df_logs.tail(50), width="stretch")
        except Exception as e:
            st.error(f"Error reading trade_logs.csv: {e}")
    else:
        st.info("No trades executed yet (trade_logs.csv will appear automatically after the first trade).")

# --- AUTO-REFRESH LOOP ---
if auto_refresh:
    time.sleep(refresh_sec)
    st.rerun()