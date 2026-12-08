import os
import time
import requests
from datetime import datetime, timezone
from dotenv import load_dotenv

# Load .env locally if present, and force system-wide proxy BEFORE importing ccxt/scanners
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"), override=True)
load_dotenv(override=True)

PROXY_URL = os.getenv("PROXY_URL", "").strip()
if PROXY_URL:
    os.environ["HTTP_PROXY"] = PROXY_URL
    os.environ["HTTPS_PROXY"] = PROXY_URL
    os.environ["http_proxy"] = PROXY_URL
    os.environ["https_proxy"] = PROXY_URL

from multi_scanner import MultiCoinScanner
from binance_executor import BinanceFuturesExecutor


def send_telegram_alert(message: str):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        return
    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        # Telegram does not need Binance proxy; bypass proxy for fast delivery
        requests.post(
            url,
            json={"chat_id": chat_id, "text": message, "parse_mode": "HTML"},
            timeout=10,
            proxies={"http": None, "https": None},
        )
    except Exception as e:
        print(f"[TELEGRAM WARNING] Failed to send alert: {e}", flush=True)


def run_24_7_hybrid_bot(testnet: bool = True, default_leverage: int = 4, max_runtime_minutes: int = 53):
    mode_label = "BINANCE TESTNET (PAPER)" if testnet else "BINANCE LIVE REAL ACCOUNT"
    print("\n================================================================================", flush=True)
    print(f"  AI HYBRID TRADING BOT STARTED — {mode_label}", flush=True)
    print(f"  Proxy Status : {'ENABLED' if PROXY_URL else 'DIRECT (NO PROXY)'}", flush=True)
    print(f"  Portfolio    : BTC/USDT (1H), BNB/USDT (1H), ETH/USDT (15M), SUI/USDT (15M)", flush=True)
    print(f"  Base Leverage: {default_leverage}x | Daily Loss Guard : -3.50% Max", flush=True)
    print("================================================================================\n", flush=True)

    scanner = MultiCoinScanner()
    scanner.train_all_models()
    executor = BinanceFuturesExecutor(testnet=testnet, default_leverage=default_leverage, max_daily_loss_pct=3.5)

    bal = executor.get_usdt_balance()
    print(f"[ACCOUNT] Connected Successfully | Available USDT Balance: ${bal:,.2f}\n", flush=True)

    start_ts = time.time()
    max_runtime_sec = max_runtime_minutes * 60
    last_scanned_quarter = None
    first_boot_scan = True

    while True:
        try:
            if (time.time() - start_ts) >= max_runtime_sec:
                print("\n[SESSION COMPLETE] 53-minute cloud cycle finished cleanly. Awaiting next schedule...", flush=True)
                break

            now = datetime.now(timezone.utc)
            current_quarter = (now.year, now.month, now.day, now.hour, now.minute // 15)

            if first_boot_scan or (current_quarter != last_scanned_quarter and now.second >= 5):
                is_startup = first_boot_scan
                first_boot_scan = False
                last_scanned_quarter = current_quarter
                is_hour_close = (now.minute < 15)

                scan_reason = "STARTUP IMMEDIATE SCAN" if is_startup else "15M CANDLE CLOSE SCAN"
                print(f"\n[{now.strftime('%Y-%m-%d %H:%M:%S')} UTC] ({scan_reason}) Scanning Hybrid Portfolio...", flush=True)
                df_scan = scanner.scan_all_coins()

                for _, row in df_scan.iterrows():
                    sym = row['Coin']
                    sig = row['Signal']
                    price = row['_raw_price']
                    l_score = row['LONG Score']
                    s_score = row['SHORT Score']
                    tf = scanner.brains[sym].timeframe

                    if tf == '1h' and not is_hour_close and not is_startup:
                        print(f"  {sym:<10} [1H]  Price: ${price:<10} | L:{l_score} S:{s_score} | Waiting for 1H close", flush=True)
                        continue

                    print(f"  {sym:<10} [{tf.upper():<3}] Price: ${price:<10} | L:{l_score} S:{s_score} | Signal: {sig}", flush=True)

                    if sig in ("BUY (LONG)", "SELL (SHORT)") and price > 0:
                        side = "LONG" if sig == "BUY (LONG)" else "SHORT"
                        alloc_mult = row['_tier_cfg'].get('alloc_mult', 1.0)
                        res = executor.execute_trade(
                            symbol=sym,
                            side=side,
                            price=price,
                            sl=row['_sl'],
                            tp=row['_tp'],
                            alloc_mult=alloc_mult
                        )
                        if res.get("status") == "EXECUTED":
                            msg = (
                                f"⚡ <b>QuantAI Futures Trade Executed</b>\n\n"
                                f"• <b>Pair:</b> {sym} ({tf.upper()})\n"
                                f"• <b>Direction:</b> {side}\n"
                                f"• <b>Entry Est:</b> ${price:,.4f}\n"
                                f"• <b>Stop Loss:</b> ${res['sl']:,.4f}\n"
                                f"• <b>Take Profit:</b> ${res['tp']:,.4f}\n"
                                f"• <b>Leverage:</b> {res['leverage']}x\n"
                                f"• <b>Position Size:</b> ${res['notional_usd']:,.2f}"
                            )
                            send_telegram_alert(msg)

            time.sleep(5)

        except KeyboardInterrupt:
            print("\n[STOPPED] Hybrid Trading Bot stopped cleanly by user.", flush=True)
            break
        except Exception as e:
            print(f"[LOOP WARNING] {e} — Retrying in 15 seconds...", flush=True)
            time.sleep(15)


if __name__ == "__main__":
    run_24_7_hybrid_bot(testnet=True, default_leverage=4, max_runtime_minutes=53)
