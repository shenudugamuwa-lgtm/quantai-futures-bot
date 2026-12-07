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
        background: rgba(17, 22, 31, 0.88);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 14px;
        padding: 16px;
        margin-bottom: 12px;
    }
    .sig-long {
        border-left: 4px solid #00ffa3;
        box-shadow: 0 4px 20px rgba(0, 255, 163, 0.08);
    }
    .sig-short {
        border-left: 4px solid #ff3b6b;
        box-shadow: 0 4px 20px rgba(255, 59, 107, 0.08);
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
open_sl_tp_map = {}  # { "BTCUSDT": {"sl": 65000.0, "tp": 70000.0} }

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

            # Fetch Open SL / TP Conditional Orders from Binance
            open_orders = active_exchange.fetch_open_orders()
            for o in open_orders:
                sym_clean = str(o.get("symbol", "")).replace("/", "").replace(":USDT", "")
                o_type = str(o.get("type", "")).upper()
                stop_px = float(o.get("stopPrice") or o.get("info", {}).get("stopPrice") or 0)
                if sym_clean not in open_sl_tp_map:
                    open_sl_tp_map[sym_clean] = {"sl": None, "tp": None}
                if "STOP" in o_type and "PROFIT" not in o_type and stop_px > 0:
                    open_sl_tp_map[sym_clean]["sl"] = stop_px
                elif "TAKE_PROFIT" in o_type and stop_px > 0:
                    open_sl_tp_map[sym_clean]["tp"] = stop_px
        except Exception:
            pass

        connection_ok = True

    except Exception as e:
        st.error(f"Binance Connection Error: {e}")
else:
    st.warning("⚠️ Enter your Binance Futures API Key & Secret in the sidebar to connect.")

# Also merge SL/TP from local active_positions.json if present
pos_file = os.path.join(os.path.dirname(__file__), "active_positions.json")
local_active_data = {}
if os.path.exists(pos_file):
    try:
        with open(pos_file, "r") as f:
            local_active_data = json.load(f)
        if isinstance(local_active_data, dict):
            for k, v in local_active_data.items():
                if isinstance(v, dict):
                    sym_k = k.replace("/", "").replace(":USDT", "")
                    if sym_k not in open_sl_tp_map:
                        open_sl_tp_map[sym_k] = {"sl": None, "tp": None}
                    if not open_sl_tp_map[sym_k]["sl"]:
                        open_sl_tp_map[sym_k]["sl"] = v.get("sl") or v.get("stop_loss")
                    if not open_sl_tp_map[sym_k]["tp"]:
                        open_sl_tp_map[sym_k]["tp"] = v.get("tp") or v.get("take_profit")
    except Exception:
        pass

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
        "📈 Interactive Market Chart (SL/TP)",
        f"📊 Active Positions ({len(open_positions_list)})",
        "📜 Execution Logs",
    ]
)

# TAB 1: LIVE AI SCANNER
with tab_scanner:
    h_col1, h_col2 = st.columns([4, 1])
    with h_col1:
        st.subheader("Multi-Coin Hybrid AI Predictions & SL/TP Levels")
    with h_col2:
        manual_scan = st.button("🔄 Scan Markets Now", type="primary", use_container_width=True)

    if auto_refresh or manual_scan:
        with st.spinner("Running AI Neural & Gradient Boost Inference across BTC, BNB, ETH, SUI..."):
            try:
                scanner = MultiCoinScanner()
                df_signals = scanner.scan_all_coins()

                # Add Est. SL and Est. TP columns if not already in df_signals
                if not df_signals.empty:
                    est_sl_list = []
                    est_tp_list = []
                    for _, r in df_signals.iterrows():
                        px = float(r.get("Live Price ($)", r.get("Price", 0)) or 0)
                        sig = str(r.get("Signal", "WAIT")).upper()
                        # Check hidden SL/TP keys if scanner returned them
                        raw_sl = r.get("_sl") or r.get("Stop Loss ($)") or r.get("SL")
                        raw_tp = r.get("_tp") or r.get("Take Profit ($)") or r.get("TP")
                        if raw_sl and raw_tp:
                            est_sl_list.append(round(float(raw_sl), 4))
                            est_tp_list.append(round(float(raw_tp), 4))
                        elif px > 0:
                            if "SHORT" in sig or "SELL" in sig:
                                est_sl_list.append(round(px * 1.015, 4))
                                est_tp_list.append(round(px * 0.970, 4))
                            else:
                                # Default Long setup reference levels (1.5% SL / 3.0% TP -> 1:2 RR)
                                est_sl_list.append(round(px * 0.985, 4))
                                est_tp_list.append(round(px * 1.030, 4))
                        else:
                            est_sl_list.append("—")
                            est_tp_list.append("—")

                    if "Stop Loss ($)" not in df_signals.columns:
                        df_signals["Est. SL ($)"] = est_sl_list
                    if "Take Profit ($)" not in df_signals.columns:
                        df_signals["Est. TP ($)"] = est_tp_list

                    # Render Attractive Signal Cards with exact columns
                    card_cols = st.columns(len(df_signals))
                    default_names = ["BTC/USDT", "BNB/USDT", "ETH/USDT", "SUI/USDT"]
                    for idx, (row_idx, row) in enumerate(df_signals.iterrows()):
                        coin_name = str(
                            row.get("Coin")
                            or row.get("Symbol")
                            or (row_idx if isinstance(row_idx, str) else default_names[idx % len(default_names)])
                        )
                        sig_val = str(row.get("Signal", "WAIT")).upper()
                        price_val = row.get("Live Price ($)", row.get("Price", "—"))
                        prob_val = row.get("AI Up-Prob (%)", row.get("Confidence", "—"))
                        sl_val = row.get("Stop Loss ($)", row.get("Est. SL ($)", "—"))
                        tp_val = row.get("Take Profit ($)", row.get("Est. TP ($)", "—"))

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
                                        <span style="font-weight:800; font-size:1.02rem;">{coin_name}</span>
                                        <span class="{badge_cls}">{sig_val}</span>
                                    </div>
                                    <div style="font-family:'JetBrains Mono',monospace; font-size:1.25rem; font-weight:700; margin:8px 0 4px 0;">
                                        ${price_val}
                                    </div>
                                    <div style="color:#8b949e; font-size:0.78rem; margin-bottom:6px;">
                                        AI Up-Prob: <strong style="color:#e6edf3;">{prob_val}%</strong>
                                    </div>
                                    <div style="display:flex; justify-content:space-between; font-family:'JetBrains Mono',monospace; font-size:0.75rem; border-top:1px solid rgba(255,255,255,0.06); padding-top:6px;">
                                        <span style="color:#ff3b6b;">SL: ${sl_val}</span>
                                        <span style="color:#00ffa3;">TP: ${tp_val}</span>
                                    </div>
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )

                display_cols = [c for c in df_signals.columns if not str(c).startswith("_")]
                st.markdown("#### Detailed Telemetry Table")
                st.dataframe(df_signals[display_cols], use_container_width=True)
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

            # Plot Entry, SL, and TP Horizontal Lines if position is active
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
                            annotation_text=f"Entry: ${entry_px:,.4f}",
                            annotation_position="top left",
                        )

            sl_tp_info = open_sl_tp_map.get(clean_selected, {})
            if sl_tp_info.get("sl"):
                fig.add_hline(
                    y=float(sl_tp_info["sl"]),
                    line_dash="dot",
                    line_color="#ff3b6b",
                    annotation_text=f"Stop Loss: ${float(sl_tp_info['sl']):,.4f}",
                    annotation_position="bottom left",
                )
            if sl_tp_info.get("tp"):
                fig.add_hline(
                    y=float(sl_tp_info["tp"]),
                    line_dash="dot",
                    line_color="#00ffa3",
                    annotation_text=f"Take Profit: ${float(sl_tp_info['tp']):,.4f}",
                    annotation_position="top right",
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
    st.subheader("Live Exchange Positions (with SL / TP)")
    if open_positions_list:
        rows_pos = []
        for p in open_positions_list:
            sym_raw = str(p.get("symbol", ""))
            sym_clean = sym_raw.replace("/", "").replace(":USDT", "")
            sl_val = open_sl_tp_map.get(sym_clean, {}).get("sl")
            tp_val = open_sl_tp_map.get(sym_clean, {}).get("tp")
            rows_pos.append(
                {
                    "Symbol": sym_raw,
                    "Direction": str(p.get("side", "")).upper(),
                    "Contracts": p.get("contracts"),
                    "Entry Price": f"${float(p.get('entryPrice', 0) or 0):,.4f}",
                    "Mark Price": f"${float(p.get('markPrice', 0) or 0):,.4f}",
                    "Stop Loss (SL)": f"${float(sl_val):,.4f}" if sl_val else "Not Set",
                    "Take Profit (TP)": f"${float(tp_val):,.4f}" if tp_val else "Not Set",
                    "Unrealized PnL (USDT)": round(float(p.get("unrealizedPnl", 0) or 0), 4),
                }
            )
        st.dataframe(pd.DataFrame(rows_pos), use_container_width=True, hide_index=True)
    else:
        st.info("No open positions currently on Binance Futures.")

    st.divider()
    st.subheader("Bot State Memory (active_positions.json)")
    if local_active_data:
        st.json(local_active_data)
    else:
        st.caption("active_positions.json is currently empty.")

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
