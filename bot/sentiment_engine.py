import requests
import feedparser
import ccxt
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

class MarketSentimentEngine:
    def __init__(self, symbol='BTC/USDT'):
        self.symbol = symbol
        self.analyzer = SentimentIntensityAnalyzer()
        # Use Binance Futures public endpoint for Funding Rate
        self.futures_exchange = ccxt.binanceusdm()

    def get_fear_and_greed(self):
        """Fetches live Crypto Fear & Greed Index (0 = Extreme Fear, 100 = Extreme Greed)."""
        try:
            url = "https://api.alternative.me/fng/?limit=1"
            res = requests.get(url, timeout=5).json()
            data = res['data'][0]
            return int(data['value']), data['value_classification']
        except Exception:
            return 50, "Neutral (Offline Fallback)"

    def get_funding_rate(self):
        """Fetches live perpetual futures funding rate to gauge institutional leverage."""
        try:
            clean_symbol = self.symbol.replace('/', '')
            funding = self.futures_exchange.fetch_funding_rate(clean_symbol)
            rate_pct = float(funding['fundingRate']) * 100
            return rate_pct
        except Exception:
            return 0.01

    def get_news_sentiment(self):
        """Scrapes latest crypto & financial news RSS feeds and scores headlines via NLP."""
        feeds = [
            "https://cointelegraph.com/rss",
            "https://www.coindesk.com/arc/outboundfeeds/rss/"
        ]
        headlines = []
        scores = []

        for url in feeds:
            try:
                feed = feedparser.parse(url)
                for entry in feed.entries[:8]:
                    title = entry.title
                    vs = self.analyzer.polarity_scores(title)
                    compound = vs['compound']  # -1.0 (Very Bearish) to +1.0 (Very Bullish)
                    scores.append(compound)
                    headlines.append({
                        'title': title,
                        'score': compound,
                        'sentiment': 'BULLISH' if compound > 0.15 else ('BEARISH' if compound < -0.15 else 'NEUTRAL')
                    })
            except Exception:
                continue

        avg_score = sum(scores) / len(scores) if scores else 0.0
        if avg_score > 0.10:
            label = "BULLISH NEWS FLOW"
        elif avg_score < -0.10:
            label = "BEARISH / FUD ALERT"
        else:
            label = "NEUTRAL MARKET"

        return avg_score, label, headlines[:6]

    def analyze_macro_environment(self):
        fng_val, fng_label = self.get_fear_and_greed()
        funding_rate = self.get_funding_rate()
        news_score, news_label, headlines = self.get_news_sentiment()

        # Macro Guardrail Logic (Protects against extreme market traps)
        allow_long = True
        allow_short = True
        guardrail_note = "Macro Conditions Normal"

        if fng_val >= 82 or funding_rate > 0.05:
            allow_long = False
            guardrail_note = "LONG Blocked: Extreme Greed / Overheated Funding"
        elif news_score < -0.25:
            allow_long = False
            guardrail_note = "LONG Blocked: Severe Negative Breaking News"

        if fng_val <= 18 or funding_rate < -0.03:
            allow_short = False
            guardrail_note = "SHORT Blocked: Extreme Fear / Short Squeeze Risk"
        elif news_score > 0.25:
            allow_short = False
            guardrail_note = "SHORT Blocked: Strong Positive Breaking News"

        return {
            'fng_value': fng_val,
            'fng_label': fng_label,
            'funding_rate': funding_rate,
            'news_score': news_score,
            'news_label': news_label,
            'headlines': headlines,
            'allow_long': allow_long,
            'allow_short': allow_short,
            'guardrail_note': guardrail_note
        }

if __name__ == "__main__":
    engine = MarketSentimentEngine('BTC/USDT')
    print(engine.analyze_macro_environment())