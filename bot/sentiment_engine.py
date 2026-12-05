import requests


class MacroSentimentEngine:
    def __init__(self):
        self.api_url = "https://api.alternative.me/fng/?limit=1"

    def get_macro_sentiment(self) -> dict:
        fng_val = 50
        classification = "Neutral"
        try:
            resp = requests.get(self.api_url, timeout=5)
            if resp.status_code == 200:
                data = resp.json().get("data", [{}])[0]
                fng_val = int(data.get("value", 50))
                classification = data.get("value_classification", "Neutral")
        except Exception:
            pass

        # Extreme panic (< 15) or extreme euphoria (> 90) pauses new entries
        allow_trading = 15 <= fng_val <= 90
        status = f"ACTIVE ({classification})" if allow_trading else f"PAUSED ({classification})"

        return {
            "fng_value": fng_val,
            "classification": classification,
            "allow_trading": allow_trading,
            "status": status
        }


SentimentEngine = MacroSentimentEngine