import os
import json
import math
import ccxt
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), '.env'), override=True)
load_dotenv(override=True)


class BinanceFuturesExecutor:
    def __init__(self, testnet: bool = True, default_leverage: int = 4, max_daily_loss_pct: float = 3.5):
        self.testnet = testnet
        self.default_leverage = default_leverage
        self.max_daily_loss_pct = max_daily_loss_pct
        self.state_file = os.path.join(os.path.dirname(__file__), 'active_positions.json')

        if testnet:
            api_key = (
                os.getenv('BINANCE_TESTNET_API_KEY')
                or os.getenv('BINANCE_API_KEY')
                or os.getenv('API_KEY')
            )
            api_secret = (
                os.getenv('BINANCE_TESTNET_SECRET')
                or os.getenv('BINANCE_SECRET_KEY')
                or os.getenv('BINANCE_API_SECRET')
                or os.getenv('BINANCE_SECRET')
            )
        else:
            api_key = os.getenv('BINANCE_API_KEY') or os.getenv('API_KEY')
            api_secret = (
                os.getenv('BINANCE_SECRET_KEY')
                or os.getenv('BINANCE_API_SECRET')
                or os.getenv('BINANCE_SECRET')
            )

        proxy_url = os.getenv('PROXY_URL', '').strip()
        proxies = {'http': proxy_url, 'https': proxy_url} if proxy_url else None

        exchange_config = {
            'apiKey': (api_key or '').strip(),
            'secret': (api_secret or '').strip(),
            'enableRateLimit': True,
            'options': {
                'defaultType': 'future',
                'adjustForTimeDifference': True,
            }
        }
        if proxies:
            exchange_config['proxies'] = proxies

        self.exchange = ccxt.binanceusdm(exchange_config)

        if self.testnet:
            if hasattr(self.exchange, 'enable_demo_trading'):
                self.exchange.enable_demo_trading(True)
            else:
                self.exchange.urls['api']['fapiPublic'] = 'https://demo-fapi.binance.com/fapi/v1'
                self.exchange.urls['api']['fapiPrivate'] = 'https://demo-fapi.binance.com/fapi/v1'
                self.exchange.urls['api']['fapiPrivateV2'] = 'https://demo-fapi.binance.com/fapi/v2'

        self.markets_loaded = False
        self.daily_start_balance = None
        self.daily_date = None

    def _ensure_markets(self):
        if not self.markets_loaded:
            self.exchange.load_markets()
            self.markets_loaded = True

    def _resolve_symbol(self, symbol: str) -> str:
        """Converts spot-style 'BNB/USDT' to Binance USD-M Futures unified symbol 'BNB/USDT:USDT'."""
        self._ensure_markets()
        if symbol in self.exchange.markets:
            return symbol
        if ':USDT' not in symbol and symbol.endswith('/USDT'):
            futures_sym = f"{symbol}:USDT"
            if futures_sym in self.exchange.markets:
                return futures_sym
        return symbol

    def get_usdt_balance(self) -> float:
        try:
            bal = self.exchange.fetch_balance()
            free_usdt = float(bal.get('USDT', {}).get('free', 0.0) or 0.0)
            total_usdt = float(bal.get('USDT', {}).get('total', free_usdt) or 0.0)
            if total_usdt == 0.0 and 'info' in bal and 'assets' in bal['info']:
                for asset in bal['info']['assets']:
                    if asset.get('asset') == 'USDT':
                        total_usdt = float(asset.get('walletBalance', 0.0) or 0.0)
                        free_usdt = float(asset.get('availableBalance', 0.0) or 0.0)
                        break
            return total_usdt if total_usdt > 0 else free_usdt
        except Exception as e:
            print(f"[EXECUTOR ERROR] Failed to fetch USDT balance: {e}")
            return 0.0

    def check_daily_loss_guard(self) -> tuple[bool, float]:
        """Prop Firm Safety: Halts new entries if daily drawdown exceeds max_daily_loss_pct (default 3.5%)."""
        today_utc = datetime.now(timezone.utc).date()
        current_bal = self.get_usdt_balance()
        if current_bal <= 0:
            return False, 0.0

        if self.daily_date != today_utc or self.daily_start_balance is None:
            self.daily_date = today_utc
            self.daily_start_balance = current_bal

        dd_pct = ((self.daily_start_balance - current_bal) / self.daily_start_balance) * 100.0
        if dd_pct >= self.max_daily_loss_pct:
            print(f"[RISK GUARD] Daily Loss Limit Hit (-{dd_pct:.2f}% >= -{self.max_daily_loss_pct:.2f}%). Trading paused until 00:00 UTC.")
            return False, dd_pct
        return True, dd_pct

    def get_open_positions(self) -> dict:
        """Returns active Binance Futures positions keyed by symbol (e.g. 'BTC/USDT')."""
        try:
            positions = self.exchange.fetch_positions()
            active = {}
            for p in positions:
                contracts = abs(float(p.get('contracts') or 0.0))
                if contracts > 0:
                    sym = p['symbol'].replace(':USDT', '')
                    active[sym] = {
                        'side': 'LONG' if p.get('side') == 'long' else 'SHORT',
                        'contracts': contracts,
                        'entry_price': float(p.get('entryPrice') or 0.0),
                        'unrealized_pnl': float(p.get('unrealizedPnl') or 0.0),
                        'leverage': int(p.get('leverage') or self.default_leverage)
                    }
            return active
        except Exception as e:
            print(f"[EXECUTOR ERROR] Failed to fetch positions: {e}")
            return {}

    def _calculate_order_params(self, symbol: str, price: float, alloc_mult: float) -> tuple[int, float, float]:
        """
        Calculates safe leverage and contract quantity.
        Automatically scales leverage ONLY if account is tiny (< $60) so Binance min notional is satisfied.
        """
        f_sym = self._resolve_symbol(symbol)
        market = self.exchange.market(f_sym)
        min_notional = float(market.get('limits', {}).get('cost', {}).get('min') or 5.5)
        if symbol == 'BTC/USDT' and min_notional < 100.0:
            min_notional = 105.0
        else:
            min_notional = max(min_notional * 1.15, 6.5)

        balance = self.get_usdt_balance()
        margin_usd = balance * (0.25 * alloc_mult)

        leverage = self.default_leverage
        notional_usd = margin_usd * leverage

        if notional_usd < min_notional and margin_usd > 0:
            needed_lev = math.ceil(min_notional / margin_usd)
            if needed_lev <= 20:
                leverage = needed_lev
                notional_usd = margin_usd * leverage

        raw_qty = notional_usd / price
        qty = float(self.exchange.amount_to_precision(f_sym, raw_qty))
        final_notional = qty * price
        return leverage, qty, final_notional

    def execute_trade(self, symbol: str, side: str, price: float, sl: float, tp: float, alloc_mult: float = 1.0) -> dict:
        """Executes Market Entry + Stop-Loss + Take-Profit on Binance USDT-M Futures."""
        allowed, dd_pct = self.check_daily_loss_guard()
        if not allowed:
            return {'status': 'BLOCKED_DAILY_LOSS', 'dd_pct': dd_pct}

        open_pos = self.get_open_positions()
        if symbol in open_pos:
            return {'status': 'SKIPPED_ALREADY_OPEN', 'symbol': symbol}

        try:
            f_sym = self._resolve_symbol(symbol)
            leverage, qty, notional = self._calculate_order_params(symbol, price, alloc_mult)
            if qty <= 0 or notional < 5.5:
                return {'status': 'SKIPPED_INSUFFICIENT_BALANCE', 'symbol': symbol, 'notional': notional}

            try:
                self.exchange.set_margin_mode('isolated', f_sym)
            except Exception:
                pass
            self.exchange.set_leverage(leverage, f_sym)

            entry_side = 'buy' if side == 'LONG' else 'sell'
            exit_side = 'sell' if side == 'LONG' else 'buy'

            order = self.exchange.create_market_order(f_sym, entry_side, qty)
            sl_price = float(self.exchange.price_to_precision(f_sym, sl))
            tp_price = float(self.exchange.price_to_precision(f_sym, tp))

            self.exchange.create_order(
                f_sym, 'STOP_MARKET', exit_side, qty,
                params={'stopPrice': sl_price, 'reduceOnly': True}
            )
            self.exchange.create_order(
                f_sym, 'TAKE_PROFIT_MARKET', exit_side, qty,
                params={'stopPrice': tp_price, 'reduceOnly': True}
            )

            record = {
                'status': 'EXECUTED',
                'time_utc': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
                'symbol': symbol,
                'futures_symbol': f_sym,
                'side': side,
                'qty': qty,
                'leverage': leverage,
                'notional_usd': round(notional, 2),
                'entry_est': price,
                'sl': sl_price,
                'tp': tp_price,
                'order_id': order.get('id')
            }
            self._save_position_state(symbol, record)
            print(f"[TRADE EXECUTED] {symbol} ({f_sym}) {side} | Qty: {qty} | Lev: {leverage}x | Notional: ${notional:.2f} | SL: {sl_price} | TP: {tp_price}")
            return record

        except Exception as e:
            print(f"[EXECUTOR ERROR] {symbol} {side} failed: {e}")
            return {'status': 'ERROR', 'symbol': symbol, 'error': str(e)}

    def _save_position_state(self, symbol: str, record: dict):
        data = {}
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, 'r') as f:
                    data = json.load(f)
            except Exception:
                data = {}
        data[symbol] = record
        with open(self.state_file, 'w') as f:
            json.dump(data, f, indent=2)