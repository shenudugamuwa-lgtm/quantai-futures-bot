import os
import json
import time
import ccxt
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from multi_scanner import MultiCoinScanner

# Load environment variables from bot/.env or root .env
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"), override=True)
load_dotenv(override=True)

st.set_page_config(
    page_title="QuantAI Pro Futures Terminal",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- CUSTOM INSTITUTIONAL GLASSMORPHISM CSS ---
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&family=JetBrains+Mono:wght@500;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', sans-serif;
    }

    .stApp {
        background: radial-gradient(circle at top right, #111827 0%, #070a10 55%, #05070b 100%);
        color: #e6edf3;
    }

    /* Hero Banner */
    .hero-box {
        background: linear-gradient(135deg, rgba(16, 24, 39, 0.92) 0%, rgba(11, 15, 25, 0.96) 100%);
        border: 1px solid rgba(0, 255, 163, 0.22);
        border-radius: 16px;
        padding: 22px 28px;
        margin-bottom: 20px;
        box-shadow: 0 8px 32px rgba(0, 255, 163, 0.06);
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px;
    }
    .hero-title {
        font-size: 1.75rem;
        font-weight: 800;
        background: linear-gradient(90deg, #ffffff 0%, #00ffa3 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin: 0;
    }
    .hero-sub {
        color: #8b949e;
        font-size: 0.9rem;
        margin-top: 4px;
    }
    .live-pill {
        background: rgba(0, 255, 163, 0.12);
        border: 1px solid rgba(0, 255, 163, 0.45);
        color: #00ffa3;
        padding: 6px 14px;
        border-radius: 999px;
        font-size: 0.82rem;
        font-weight: 700;
        letter-spacing: 0.5px;
    }
    .offline-pill {
        background: rgba(255, 59, 107, 0.12);
        border: 1px solid rgba(255, 59, 107, 0.45);
        color: #ff3b6b;
        padding: 6px 14px;
        border-radius: 999px;
        font-size: 0.82rem;
        font-weight: 700;
    }

    /* Glass KPI Cards */
    .kpi-card {
        background: rgba(22, 27, 34, 0.72);
        backdrop-filter: blur(12px);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 14px;
        padding: 18px 20px;
        transition: transform 0.2s ease, border-color 0.2s ease;
    }
    .kpi-card:hover {
        transform: translateY(-2px);
        border-color: rgba(0, 255, 163, 0.35);
    }
    .kpi-label {
        color: #8b949e;
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.8px;
        font-weight: 600;
    }
    .kpi-value {
        font-family: 'JetBrains Mono', monospace;
        font-size: 1.55rem;
        font-weight: 700;
        color: #ffffff;
        margin: 6px 0 4px 0;
    }
    .kpi-sub {
        font-size: 0.8rem;
        color: #00ffa3;
        font-weight: 600;
    }

    /* Signal Cards */
    .sig-card {
        background: rgba(17, 22, 31, 0.85);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 14px;
        padding: 16px;
        margin-bottom: 12px;
    }
    .sig-long {
        border-left: 4px solid #00ffa3;
        box-shadow: 0 4px 20px rgba(0, 255, 163, 0.07);
    }
    .sig-short {
        border-left: 4px solid #ff3b6b;
        box-shadow: 0 4px 20px rgba(255, 59, 107, 0.07);
    }
    .sig-hold {
        border-left: 4px solid #6e7681;
    }
    .badge-long {
        background: rgba(0, 255, 163, 0.16);
        color: #00ffa3;
        padding: 3px 10px;
        border-radius: 6px;
        font-weight: 700;
        font-size: 0.78rem;
    }
    .badge-short {
        background: rgba(255, 59, 107, 0.16);
        color: #ff3b6b;
        padding: 3px 10px;
        border-radius: 6px;
        font-weight: 700;
        font-size: 0.78rem;
    }
    .badge-hold {
        background: rgba(139, 148, 158, 0.16);
        color: #8b949e;
        padding: 3px 10px;
        border-radius: 6px;
        font-weight: 700;
        font-size: 0.78rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- SIDEBAR CONFIGURATION ---
st.sidebar.markdown("### 🔌 Exchange Connection")

exec_mode = st.sidebar.selectbox(
    "Execution Mode",
    options=["TESTNET", "LIVE"],
    index=0,
)

default_key = os.getenv("BINANCE_API_KEY") or os.getenv("API_KEY") or ""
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
    "Non-US Proxy URL",
    value=os.getenv("PROXY_URL", "").strip(),
    type="password",
    help="Bypasses Binance Error 451 on US cloud servers.",
).strip()

st.sidebar.divider()
st.sidebar.markdown("### ⏱️ Live Engine Controls")
auto_refresh = st.sidebar.toggle("Auto-Refresh & Scan Live", value=True)
refresh_sec = st.sidebar.selectbox(
    "Refresh Interval (Seconds)",
    options=[15, 30, 60, 120],
    index=1,
    disabled=not auto_refresh,
)

st.sidebar.divider()
st.sidebar.markdown("### 🛡️ Prop-Firm Risk Parameters")
leverage = st.sidebar.slider("Default Leverage (x)", min_value=1, max_value=10, value=4)
risk_pct = st.sidebar.slider("Risk per Trade (%)", min_value=0.5, max_value=3.0, value=1.5, step=0.1)

st.sidebar.divider()
st.sidebar.markdown("### 📲 Telegram Telemetry")
tg_token = st.sidebar.text_input("Telegram Bot Token", value=os.getenv("TELEGRAM_BOT_TOKEN", ""), type="password")
tg_chat_id = st.sidebar.text_input("Telegram Chat ID", value=os.getenv("TELEGRAM_CHAT_ID", ""))

# --- DIRECT DEMO / LIVE CONNECTION ---
is_testnet = str(exec_mode).upper() == "TESTNET"
active_exchange = None
connection_ok = False
free_balance = 0.0
total_balance = 0.0
unrealized_total = 0.0
open_positions_list = []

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

        try:
            raw_positions = active_exchange.fetch_positions()
            open_positions_list = [p for p in raw_positions if abs(float(p.get("contracts", 0) or 0)) > 0]
            unrealized_total = sum(float(p.get("unrealizedPnl", 0) or 0) for p in open_positions_list)
        except Exception:
            pass

        connection_ok = True

    except Exception as e:
        st.error(f"Binance Connection Error: {e}")
else:
    st.warning("⚠️ Enter your Binance Futures API Key & Secret in the sidebar to connect.")

# --- HERO HEADER ---
status_badge = (
    f'<span class="live-pill">● SYSTEM ONLINE • {exec_mode}</span>'
    if connection_ok
    else '<span class="offline-pill">● DISCONNECTED</span>'
)

st.markdown(
    f"""
    <div class="hero-box">
        <div>
            <div class="hero-title">⚡ QuantAI Pro Futures Portfolio Terminal</div>
            <div class="hero-sub">Hybrid Multi-Brain AI Engine: BTC & BNB (1H) • ETH & SUI (15M) • Automated Prop-Firm Risk Guard</div>
        </div>
        <div>{status_badge}</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# --- TOP KPI CARDS ---
pnl_color = "#00ffa3" if unrealized_total >= 0 else "#ff3b6b"
pnl_sign = "+" if unrealized_total >= 0 else ""

c1, c2, c3, c4 = st.columns(4)
with c1:
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">Available Margin (USDT)</div>
            <div class="kpi-value">${free_balance:,.2f}</div>
            <div class="kpi-sub">Total Equity: ${total_balance:,.2f}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
with c2:
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">Unrealized Floating PnL</div>
            <div class="kpi-value" style="color:{pnl_color};">{pnl_sign}${unrealized_total:,.2f}</div>
            <div class="kpi-sub" style="color:#8b949e;">Open Positions: {len(open_positions_list)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
with c3:
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">Position Leverage</div>
            <div class="kpi-value">{leverage}x</div>
            <div class="kpi-sub">Isolated Margin Mode</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
with c4:
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">Risk Allocation / Trade</div>
            <div class="kpi-value">{risk_pct}%</div>
            <div class="kpi-sub">Max Risk: ${(total_balance * risk_pct / 100):,.2f}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

st.markdown("<br>", unsafe_allow_html=True)

# --- MAIN TABS ---
tab_scanner, tab_charts, tab_positions, tab_logs = st.tabs(
    [
        "🔍 Live AI Signal Matrix",
        "📈 Interactive Market Chart",
        f"📊 Active Positions ({len(open_positions_list)})",
        "📜 Execution Logs",
    ]
)

# TAB 1: LIVE AI SCANNER
with tab_scanner:
    h_col1, h_col2 = st.columns([4, 1])
    with h_col1:
        st.subheader("Multi-Coin Hybrid AI Predictions")
    with h_col2:
        manual_scan = st.button("🔄 Scan Markets Now", type="primary", use_container_width=True)

    if auto_refresh or manual_scan:
        with st.spinner("Running AI Neural & Gradient Boost Inference across BTC, BNB, ETH, SUI..."):
            try:
                scanner = MultiCoinScanner()
                df_signals = scanner.scan_all_coins()
                display_cols = [c for c in df_signals.columns if not str(c).startswith("_")]

                # Render Attractive Signal Cards
                if not df_signals.empty:
                    card_cols = st.columns(len(df_signals))
                    for idx, (_, row) in enumerate(df_signals.iterrows()):
                        coin_name = str(row.get("Coin", row.get("Symbol", f"Asset {idx+1}")))
                        sig_val = str(row.get("Signal", row.get("Action", "HOLD"))).upper()
                        price_val = row.get("Price", row.get("Close", "—"))
                        conf_val = row.get("Confidence", row.get("Probability", "—"))
                        tf_val = row.get("Timeframe", row.get("TF", ""))

                        if "LONG" in sig_val or "BUY" in sig_val:
                            card_cls, badge_cls = "sig-long", "badge-long"
                        elif "SHORT" in sig_val or "SELL" in sig_val:
                            card_cls, badge_cls = "sig-short", "badge-short"
                        else:
                            card_cls, badge_cls = "sig-hold", "badge-hold"

                        with card_cols[idx]:
                            st.markdown(
                                f"""
                                <div class="sig-card {card_cls}">
                                    <div style="display:flex; justify-content:space-between; align-items:center;">
                                        <span style="font-weight:800; font-size:1.05rem;">{coin_name} <small style="color:#8b949e;">{tf_val}</small></span>
                                        <span class="{badge_cls}">{sig_val}</span>
                                    </div>
                                    <div style="font-family:'JetBrains Mono',monospace; font-size:1.25rem; font-weight:700; margin:10px 0 4px 0;">
                                        {price_val}
                                    </div>
                                    <div style="color:#8b949e; font-size:0.8rem;">AI Confidence: <strong style="color:#e6edf3;">{conf_val}</strong></div>
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )

                st.markdown("#### Detailed Telemetry Table")
                st.dataframe(df_signals[display_cols], use_container_width=True, hide_index=True)
                st.caption(
                    f"🕒 Last Scan: {time.strftime('%Y-%m-%d %H:%M:%S')} | Auto-Refresh: {'ON (' + str(refresh_sec) + 's)' if auto_refresh else 'OFF'}"
                )
            except Exception as e:
                st.error(f"Scanner Error: {e}")
    else:
        st.info("Enable **Auto-Refresh & Scan Live** in the sidebar or click **Scan Markets Now**.")

# TAB 2: INTERACTIVE CANDLESTICK CHART
with tab_charts:
    chart_c1, chart_c2 = st.columns([2, 1])
    with chart_c1:
        selected_pair = st.selectbox("Select Trading Pair", ["BTC/USDT", "ETH/USDT", "BNB/USDT", "SUI/USDT"])
    with chart_c2:
        selected_tf = st.selectbox("Candlestick Timeframe", ["15m", "1h", "4h"], index=1)

    if connection_ok and active_exchange:
        try:
            ohlcv = active_exchange.fetch_ohlcv(selected_pair, timeframe=selected_tf, limit=100)
            df_chart = pd.DataFrame(ohlcv, columns=["timestamp", "open", "high", "low", "close", "volume"])
            df_chart["timestamp"] = pd.to_datetime(df_chart["timestamp"], unit="ms")
            df_chart["EMA20"] = df_chart["close"].ewm(span=20, adjust=False).mean()
            df_chart["EMA50"] = df_chart["close"].ewm(span=50, adjust=False).mean()

            fig = go.Figure()
            fig.add_trace(
                go.Candlestick(
                    x=df_chart["timestamp"],
                    open=df_chart["open"],
                    high=df_chart["high"],
                    low=df_chart["low"],
                    close=df_chart["close"],
                    name="Price",
                    increasing_line_color="#00ffa3",
                    decreasing_line_color="#ff3b6b",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=df_chart["timestamp"],
                    y=df_chart["EMA20"],
                    line=dict(color="#38bdf8", width=1.5),
                    name="EMA 20",
                )
            )
            fig.add_trace(
                go.Scatter(
                    x=df_chart["timestamp"],
                    y=df_chart["EMA50"],
                    line=dict(color="#f59e0b", width=1.5),
                    name="EMA 50",
                )
            )

            # Plot Entry Price Line if position is open for this coin
            clean_selected = selected_pair.replace("/", "")
            for pos in open_positions_list:
                pos_sym = str(pos.get("symbol", "")).replace("/", "").replace(":USDT", "")
                if clean_selected in pos_sym:
                    entry_px = float(pos.get("entryPrice", 0) or 0)
                    if entry_px > 0:
                        fig.add_hline(
                            y=entry_px,
                            line_dash="dash",
                            line_color="#a855f7",
                            annotation_text=f"Active Entry: ${entry_px:,.4f}",
                            annotation_position="top left",
                        )

            fig.update_layout(
                template="plotly_dark",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(13,17,23,0.7)",
                height=520,
                margin=dict(l=10, r=10, t=30, b=10),
                xaxis_rangeslider_visible=False,
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            st.error(f"Chart Data Error: {e}")
    else:
        st.info("Connect your Binance API keys to load live interactive charts.")

# TAB 3: ACTIVE POSITIONS
with tab_positions:
    st.subheader("Live Exchange Positions")
    if open_positions_list:
        pos_df = pd.DataFrame(
            [
                {
                    "Symbol": p.get("symbol"),
                    "Direction": str(p.get("side", "")).upper(),
                    "Contracts": p.get("contracts"),
                    "Entry Price": f"${float(p.get('entryPrice', 0) or 0):,.4f}",
                    "Mark Price": f"${float(p.get('markPrice', 0) or 0):,.4f}",
                    "Unrealized PnL (USDT)": round(float(p.get("unrealizedPnl", 0) or 0), 4),
                }
                for p in open_positions_list
            ]
        )
        st.dataframe(pos_df, use_container_width=True, hide_index=True)
    else:
        st.info("No open positions currently on Binance Futures.")

    st.divider()
    st.subheader("Bot State Memory (active_positions.json)")
    pos_file = os.path.join(os.path.dirname(__file__), "active_positions.json")
    if os.path.exists(pos_file):
        try:
            with open(pos_file, "r") as f:
                active_data = json.load(f)
            if active_data:
                st.json(active_data)
            else:
                st.caption("active_positions.json is currently empty.")
        except Exception as e:
            st.error(f"Error reading active_positions.json: {e}")
    else:
        st.caption("No active_positions.json file found yet.")

# TAB 4: TRADE LOGS
with tab_logs:
    st.subheader("Historical Executed Trades")
    log_file = os.path.join(os.path.dirname(__file__), "trade_logs.csv")
    if os.path.exists(log_file):
        try:
            df_logs = pd.read_csv(log_file)
            st.dataframe(df_logs.tail(50), use_container_width=True, hide_index=True)
        except Exception as e:
            st.error(f"Error reading trade_logs.csv: {e}")
    else:
        st.info("No executed trades logged yet (trade_logs.csv will populate automatically).")

# --- AUTO-REFRESH LOOP ---
if auto_refresh:
    time.sleep(refresh_sec)
    st.rerun()
