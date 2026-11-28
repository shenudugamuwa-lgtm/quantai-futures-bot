import ccxt

class BinanceExchangeExecutor:
    def __init__(self, api_key="", secret_key="", mode="PAPER", leverage=3):
        self.mode = mode
        self.leverage = int(leverage)
        self.exchange = None
        self.connected = False
        self.status_msg = f"Paper Futures Active ({self.leverage}x)"

        if mode in ["TESTNET", "LIVE"] and api_key and secret_key:
            try:
                self.exchange = ccxt.binance({
                    'apiKey': api_key.strip(),
                    'secret': secret_key.strip(),
                    'enableRateLimit': True,
                    'timeout': 30000,
                    'options': {
                        'defaultType': 'future',
                        'fetchMarkets': ['linear'],
                        'adjustForTimeDifference': True
                    }
                })
                if mode == "TESTNET":
                 if hasattr(self.exchange, 'enable_demo_trading'):
                     self.exchange.enable_demo_trading(True)
                 else:
                     self.exchange.urls['api']['fapiPublic'] = 'https://demo-fapi.binance.com/fapi/v1'
                     self.exchange.urls['api']['fapiPrivate'] = 'https://demo-fapi.binance.com/fapi/v1'
                     self.exchange.urls['api']['fapiPrivateV2'] = 'https://demo-fapi.binance.com/fapi/v2'

                self.exchange.load_markets()
                bal = self.exchange.fetch_balance()
                usdt_free = float(bal.get('USDT', {}).get('free', 0.0))
                self.connected = True
                self.status_msg = f"Futures Connected ({mode} | {self.leverage}x) | Free USDT: ${usdt_free:,.2f}"
            except Exception as e:
                self.connected = False
                self.status_msg = f"Futures API Error: {str(e)[:45]}"

    def _to_futures_symbol(self, symbol):
        # Convert 'BTC/USDT' -> 'BTC/USDT:USDT' for CCXT USDT-M Futures
        if ':USDT' not in symbol and symbol.endswith('/USDT'):
            return f"{symbol}:USDT"
        return symbol

    def get_usdt_balance(self, fallback_balance):
        if self.connected and self.exchange:
            try:
                bal = self.exchange.fetch_balance()
                return float(bal.get('USDT', {}).get('free', fallback_balance))
            except Exception:
                return fallback_balance
        return fallback_balance

    def setup_margin_and_leverage(self, f_symbol):
        try:
            self.exchange.set_margin_mode('isolated', f_symbol)
        except Exception:
            pass  # Ignore if already set to isolated
        try:
            self.exchange.set_leverage(self.leverage, f_symbol)
        except Exception:
            pass

    def execute_market_order(self, symbol, side, usd_amount, current_price, stop_loss=None, take_profit=None):
        notional_usd = usd_amount * self.leverage

        if not self.connected or not self.exchange:
            return {
                'success': True,
                'mode': 'PAPER_FUTURES',
                'filled_price': current_price,
                'qty': notional_usd / current_price,
                'leverage': self.leverage
            }

        try:
            f_symbol = self._to_futures_symbol(symbol)
            self.setup_margin_and_leverage(f_symbol)

            raw_qty = notional_usd / current_price
            qty = float(self.exchange.amount_to_precision(f_symbol, raw_qty))

            order_side = 'buy' if side == 'LONG' else 'sell'
            close_side = 'sell' if side == 'LONG' else 'buy'

            # 1. Execute Main Futures Market Entry
            order = self.exchange.create_market_order(f_symbol, order_side, qty)
            filled_price = float(order.get('average') or order.get('price') or current_price)

            # 2. Place Exchange-Level Stop-Loss Order
            if stop_loss:
                try:
                    sl_price = float(self.exchange.price_to_precision(f_symbol, stop_loss))
                    self.exchange.create_order(
                        f_symbol, 'STOP_MARKET', close_side, qty,
                        params={'stopPrice': sl_price, 'reduceOnly': True}
                    )
                except Exception:
                    pass

            # 3. Place Exchange-Level Take-Profit Order
            if take_profit:
                try:
                    tp_price = float(self.exchange.price_to_precision(f_symbol, take_profit))
                    self.exchange.create_order(
                        f_symbol, 'TAKE_PROFIT_MARKET', close_side, qty,
                        params={'stopPrice': tp_price, 'reduceOnly': True}
                    )
                except Exception:
                    pass

            return {
                'success': True,
                'mode': f"{self.mode}_FUTURES",
                'order_id': order.get('id'),
                'filled_price': filled_price,
                'qty': qty,
                'leverage': self.leverage
            }
        except Exception as e:
            return {'success': False, 'error': str(e)}

    def close_market_order(self, symbol, side, qty, current_price):
        if not self.connected or not self.exchange:
            return {'success': True, 'filled_price': current_price}

        try:
            f_symbol = self._to_futures_symbol(symbol)
            # Cancel any open SL/TP orders for this symbol first
            try:
                self.exchange.cancel_all_orders(f_symbol)
            except Exception:
                pass

            close_side = 'sell' if side == 'LONG' else 'buy'
            clean_qty = float(self.exchange.amount_to_precision(f_symbol, qty))
            order = self.exchange.create_market_order(
                f_symbol, close_side, clean_qty, params={'reduceOnly': True}
            )
            filled_price = float(order.get('average') or order.get('price') or current_price)
            return {'success': True, 'filled_price': filled_price}
        except Exception as e:
            return {'success': False, 'error': str(e)}