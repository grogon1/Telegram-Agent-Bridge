"""Minimal Telegram Bot API client; no token or request body in exception messages."""
import json
import urllib.request
import urllib.error

class TelegramError(Exception):
    pass

class Telegram:
    def __init__(self, token):
        if not token or any(c in token for c in "/?#\r\n "):
            raise ValueError("invalid or missing TELEGRAM_BOT_TOKEN")
        self.base = "https://api.telegram.org/bot" + token + "/"

    def call(self, method, payload, timeout=25):
        request = urllib.request.Request(self.base + method,
            data=json.dumps(payload).encode(), headers={"Content-Type":"application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result = json.load(response)
            if result.get("ok") is not True:
                raise TelegramError("Bot API rejected request")
            return result["result"]
        except urllib.error.HTTPError as error:
            raise TelegramError(f"Bot API HTTP {error.code}") from None
        except (OSError, ValueError, KeyError):
            raise TelegramError("Bot API request failed") from None

    def send(self, owner, text):
        # Plain text, no markup or preview of untrusted agent output.
        for start in range(0, len(text), 3500):
            self.call("sendMessage", {"chat_id": owner, "text": text[start:start+3500], "link_preview_options":{"is_disabled":True}})

    def updates(self, offset):
        return self.call("getUpdates", {"offset":offset,"timeout":10,"allowed_updates":["message"]}, timeout=18)
