"""The initial text interface. A response is always plain text, never an action."""
from core.contracts import TextProvider, RequestError


class TextEngine:
    def __init__(self, provider: TextProvider):
        self.provider = provider

    def ask(self, message):
        if not message.strip() or len(message) > 8000:
            raise RequestError("invalid_input")
        return self.provider.generate(message.strip())

    def ping(self):
        if self.ask("Reply with exactly OK") != "OK":
            raise RequestError("unexpected_reply")
        return "Gemini replied OK."
