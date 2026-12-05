import time
from datetime import datetime, timezone
from multi_scanner import MultiCoinScanner
from binance_executor import BinanceFuturesExecutor


def run_24_7_hybrid_bot(testnet: bool = True, default_leverage: int = 4):
    mode_label = "BINANCE TESTNET (PAPER)" if testnet else "BINANCE LIVE REAL ACCOUNT"
    print("\n================================================================================")
    print(f"  AI HYBRID TRADING BOT STARTED — {mode_label}")
    print(f"  Portfolio : BTC/USDT (1H), BNB/USDT (1H), ETH/USDT (15M), SUI/USDT (15M)")
    print(f"  Base Leverage : {default_leverage}x | Daily Loss Guard : -3.50% Max")
    print("================================================================================\n")

    scanner = MultiCoinScanner()
    scanner.train_all_models()
    executor = BinanceFuturesExecutor(testnet=testnet, default_leverage=default_leverage, max_daily_loss_pct=3.5)

    bal = executor.get_usdt_balance()
    print(f"[ACCOUNT] Connected Successfully | Available USDT Balance: ${bal:,.2f}\n")

    last_scanned_quarter = None

    while True:
        try:
            now = datetime.now(timezone.utc)
            # Scan right after every 15-minute candle close (00, 15, 30, 45 + 10 seconds)
            current_quarter = (now.year, now.month, now.day, now.hour, now.minute // 15)

            if current_quarter != last_scanned_quarter and now.second >= 10:
                last_scanned_quarter = current_quarter
                is_hour_close = (now.minute < 15)

                print(f"\n[{now.strftime('%Y-%m-%d %H:%M:%S')} UTC] Scanning Hybrid Portfolio...")
                df_scan = scanner.scan_all_coins()

                for _, row in df_scan.iterrows():
                    sym = row['Coin']
                    sig = row['Signal']
                    price = row['_raw_price']
                    l_score = row['LONG Score']
                    s_score = row['SHORT Score']
                    tf = scanner.brains[sym].timeframe

                    # 1H coins only trigger on top-of-hour candle close; 15M coins trigger every 15m
                    if tf == '1h' and not is_hour_close:
                        print(f"  {sym:<10} [1H]  Price: ${price:<10} | L:{l_score} S:{s_score} | Waiting for 1H close")
                        continue

                    print(f"  {sym:<10} [{tf.upper():<3}] Price: ${price:<10} | L:{l_score} S:{s_score} | Signal: {sig}")

                    if sig in ("BUY (LONG)", "SELL (SHORT)"):
                        side = "LONG" if sig == "BUY (LONG)" else "SHORT"
                        alloc_mult = row['_tier_cfg'].get('alloc_mult', 1.0)
                        executor.execute_trade(
                            symbol=sym,
                            side=side,
                            price=price,
                            sl=row['_sl'],
                            tp=row['_tp'],
                            alloc_mult=alloc_mult
                        )

            time.sleep(5)

        except KeyboardInterrupt:
            print("\n[STOPPED] Hybrid Trading Bot stopped cleanly by user.")
            break
        except Exception as e:
            print(f"[LOOP WARNING] {e} — Retrying in 15 seconds...")
            time.sleep(15)


if __name__ == "__main__":
    # Keep testnet=True until verified on Testnet, then switch to False for Real Account
    run_24_7_hybrid_bot(testnet=True, default_leverage=4)