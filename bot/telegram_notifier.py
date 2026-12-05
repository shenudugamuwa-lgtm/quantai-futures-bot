import requests


class TelegramNotifier:
    def __init__(self, bot_token="", chat_id=""):
        self.bot_token = bot_token.strip() if bot_token else ""
        self.chat_id = str(chat_id).strip() if chat_id else ""

    def send_message(self, text: str):
        if not self.bot_token or not self.chat_id:
            return False
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        try:
            resp = requests.post(url, json={"chat_id": self.chat_id, "text": text}, timeout=5)
            return resp.status_code == 200
        except Exception:
            return False