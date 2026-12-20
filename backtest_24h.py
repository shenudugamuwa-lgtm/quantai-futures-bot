import os
import sys
from datetime import datetime, timedelta, timezone
import joblib
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "bot"))
from multi_scanner import MultiCoinScanner


def run_backtest(hours: int = 48):
    print("\n================================================================================")
    print(f"  QUANTAI HYBRID PORTFOLIO — PAST {hours} HOURS BACKTEST")
    print("================================================================================")

    scanner = MultiCoinScanner()
    scanner.train_all_models()

    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc - timedelta(hours=hours)
    print(f"Window : {cutoff_utc.strftime('%Y-%m-%d %H:%M UTC')}  -->  {now_utc.strftime('%Y-%m-%d %H:%M UTC')}\n")

    # Fetch BTC returns first for altcoin correlation filter (cover full requested window + warmup)
    btc_brain = scanner.brains.get("BTC/USDT")
    btc_ret_map = {}
    if btc_brain is not None:
        btc_candles = max(450, hours + 260)
        btc_raw = btc_brain.fetch_data(total_candles=btc_candles)
        if btc_raw is not None and not btc_raw.empty:
            btc_raw["btc_ret"] = btc_raw["close"].pct_change(1).fillna(0.0)
            btc_raw["ts_hour"] = pd.to_datetime(btc_raw["timestamp"], utc=True).dt.floor("h")
            btc_ret_map = dict(zip(btc_raw["ts_hour"], btc_raw["btc_ret"]))

    trades = []
    starting_balance = 5000.0
    leverage = 4

    for sym, brain in scanner.brains.items():
        tf = brain.timeframe
        # Ensure enough candles for the FULL requested hours + 260 warmup bars for EMA200/4H trend
        if tf == "15m":
            candles_needed = max(950, (hours * 4) + 260)
        else:
            candles_needed = max(450, hours + 260)

        print(f"Scanning {sym:<10} [{tf.upper():<3}] ({candles_needed} candles) over past {hours} hours...")

        df = brain.fetch_data(total_candles=candles_needed)
        if df is None or df.empty:
            print(f"  [WARNING] Could not fetch data for {sym}")
            continue

        df_4h = brain.compute_4h_trend_from_1h(df)
        df_feat = brain.engineer_features(df)
        df_feat = pd.merge_asof(
            df_feat.sort_values("timestamp"),
            df_4h.sort_values("timestamp"),
            on="timestamp",
            direction="backward",
        )

        # Load trained model, thresholds & config directly from saved .pkl bundle
        model = getattr(brain, "model", None)
        buy_th = getattr(brain, "buy_th", 55.0)
        short_th = getattr(brain, "short_th", 45.0)
        feature_cols = brain.get_feature_columns()

        if os.path.exists(brain.model_path):
            bundle = joblib.load(brain.model_path)
            if model is None:
                model = bundle["model"]
            buy_th = bundle["buy_th"]
            short_th = bundle["short_th"]
            feature_cols = bundle.get("features", feature_cols)
            if "config" in bundle:
                brain.config.update(bundle["config"])

        df_clean = df_feat.dropna(subset=feature_cols + ["atr", "htf_bull", "htf_bear"]).reset_index(drop=True)
        if df_clean.empty:
            continue

        if model is not None:
            df_clean["up_prob"] = model.predict_proba(df_clean[feature_cols])[:, 1] * 100.0
        else:
            df_clean["up_prob"] = 50.0

        df_clean["buy_th"] = buy_th
        df_clean["short_th"] = short_th

        last_entry_idx = -999
        cooldown = brain.config.get("cooldown_bars", 4)

        for i in range(len(df_clean) - 1):
            row = df_clean.iloc[i]
            ts = pd.to_datetime(row["timestamp"], utc=True)

            if ts < cutoff_utc:
                continue
            if (i - last_entry_idx) < cooldown:
                continue

            btc_ret = btc_ret_map.get(ts.floor("h"), 0.0)
            side, edge_mult = brain.check_entry_signal(row, btc_ret=btc_ret)

            if side in ("LONG", "SHORT"):
                last_entry_idx = i
                entry = float(row["close"])
                atr_val = float(row["atr"])
                sl_mult = brain.config["sl_mult"]
                tp_mult = brain.config["tp_mult"]

                if side == "LONG":
                    sl = entry - (sl_mult * atr_val)
                    tp = entry + (tp_mult * atr_val)
                else:
                    sl = entry + (sl_mult * atr_val)
                    tp = entry - (tp_mult * atr_val)

                future = df_clean.iloc[i + 1 :]
                result = "OPEN / RUNNING"
                exit_price = float(df_clean.iloc[-1]["close"])

                for _, f_row in future.iterrows():
                    hi = float(f_row["high"])
                    lo = float(f_row["low"])
                    if side == "LONG":
                        if lo <= sl:
                            result = "SL LOSS ❌"
                            exit_price = sl
                            break
                        if hi >= tp:
                            result = "TP WIN  ✅"
                            exit_price = tp
                            break
                    else:
                        if hi >= sl:
                            result = "SL LOSS ❌"
                            exit_price = sl
                            break
                        if lo <= tp:
                            result = "TP WIN  ✅"
                            exit_price = tp
                            break

                base_alloc = brain.config.get("alloc_mult", 1.0) * edge_mult
                notional = starting_balance * 0.25 * base_alloc * leverage
                pnl_pct = ((exit_price - entry) / entry) if side == "LONG" else ((entry - exit_price) / entry)
                pnl_usd = notional * pnl_pct

                trades.append({
                    "entry_time": ts.strftime("%Y-%m-%d %H:%M"),
                    "symbol": sym,
                    "tf": tf.upper(),
                    "side": side,
                    "entry": round(entry, 4),
                    "sl": round(sl, 4),
                    "tp": round(tp, 4),
                    "result": result,
                    "pnl_usd": round(pnl_usd, 2),
                })

    print("\n================================================================================")
    if not trades:
        print(f"  Past {hours} Hours Signals : 0 Trades (Market remained in WAIT / no valid setups)")
    else:
        res_df = pd.DataFrame(trades).sort_values("entry_time")
        print(res_df.to_string(index=False))
        wins = sum(1 for t in trades if "WIN" in t["result"])
        losses = sum(1 for t in trades if "LOSS" in t["result"])
        net_pnl = sum(t["pnl_usd"] for t in trades)
        print("--------------------------------------------------------------------------------")
        print(f"  Total Signals ({hours}H): {len(trades)} | Wins: {wins} | Losses: {losses}")
        print(f"  Net Profit / Loss  : ${net_pnl:+,.2f} ({(net_pnl / starting_balance) * 100:+.2f}%)")
    print("================================================================================\n")


if __name__ == "__main__":
    hours_arg = int(sys.argv[1]) if len(sys.argv) > 1 else 48
    run_backtest(hours=hours_arg)