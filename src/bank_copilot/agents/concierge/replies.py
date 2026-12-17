"""Reply wording of the Concierge in English and Turkish.

Templates are the deterministic, grounded form of every reply: they are used as-is
without an LLM (or when it fails) and serve as the factual draft the LLM rewrites.
English account replies are the Account agent's own summary; Turkish ones are rendered
here from its structured result (`outcome` + `data`).
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

from bank_copilot.schemas import AccountResult, ChatTurn, Language

TEXT: dict[str, dict[Language, str]] = {
    "greeting": {
        "en": (
            "Hello! I can show your balances, recent transactions, spending by category "
            "and card status, or freeze a card. I can also answer general questions about "
            "IBAN, fees, transfers (EFT/FAST, SWIFT), working hours and branches. "
            "How can I help?"
        ),
        "tr": (
            "Merhaba! Bakiyelerinizi, son işlemlerinizi, kategorilere göre harcamalarınızı "
            "ve kart durumunuzu gösterebilir, kartınızı dondurabilirim. Ayrıca IBAN, "
            "ücretler, havale (EFT/FAST, SWIFT), çalışma saatleri ve şubeler hakkındaki "
            "genel soruları yanıtlayabilirim. Nasıl yardımcı olabilirim?"
        ),
    },
    # General question, but no FAQ entry matched: say which topics are covered.
    "faq_topics": {
        "en": (
            "I can answer general questions about IBAN, fees, domestic transfers (EFT/FAST), "
            "international transfers (SWIFT), working hours and branches. "
            "Which one would you like to know about?"
        ),
        "tr": (
            "IBAN, ücretler, yurt içi havale (EFT/FAST), yurt dışı havale (SWIFT), çalışma "
            "saatleri ve şubeler hakkındaki genel soruları yanıtlayabilirim. "
            "Hangisini öğrenmek istersiniz?"
        ),
    },
    # Outside what the assistant does: say so plainly instead of asking to rephrase.
    "out_of_scope": {
        "en": (
            "Sorry, I can't help with that. I can help with your balances, transactions, "
            "spending and cards, and with general banking questions such as fees, transfers "
            "and branches."
        ),
        "tr": (
            "Üzgünüm, bu konuda yardımcı olamıyorum. Bakiyeleriniz, işlemleriniz, "
            "harcamalarınız ve kartlarınızla; ayrıca ücretler, havaleler ve şubeler gibi "
            "genel bankacılık sorularıyla ilgili yardımcı olabilirim."
        ),
    },
    "security": {
        "en": (
            "For your security, please never share card numbers, PINs, passwords or "
            "one-time codes in chat. I did not process this message."
        ),
        "tr": (
            "Güvenliğiniz için kart numaranızı, PIN'inizi, şifrenizi veya tek kullanımlık "
            "kodlarınızı sohbette asla paylaşmayın. Bu mesajı işleme almadım."
        ),
    },
}

ACCOUNT_TYPES_TR = {"checking": "Vadesiz hesap", "savings": "Birikim hesabı"}
CARD_KINDS_TR = {"debit": "banka kartı", "credit": "kredi kartı"}
CARD_STATUS_TR = {"active": "aktif", "frozen": "dondurulmuş", "closed": "kapalı"}
CATEGORIES_TR = {
    "dining": "yeme-içme",
    "groceries": "market",
    "rent": "kira",
    "salary": "maaş",
    "shopping": "alışveriş",
    "subscriptions": "abonelikler",
    "transfer": "transfer",
    "transport": "ulaşım",
}


def text(key: str, language: Language) -> str:
    return TEXT[key][language]


def account_reply(result: AccountResult, language: Language) -> str:
    """The grounded reply for an Account agent result, in `language`."""
    if language == "en" or not result.outcome:
        return result.summary if result.ok else f"Sorry, I couldn't complete that. {result.summary}"
    return _account_reply_tr(result.outcome, result.data)


def _card_tr(card: dict[str, Any]) -> str:
    return f"{card['last4']} ile biten {CARD_KINDS_TR.get(card['kind'], card['kind'])}"


def _account_reply_tr(outcome: str, data: dict[str, Any]) -> str:
    if outcome == "balance":
        lines = [
            f"- {ACCOUNT_TYPES_TR.get(a['type'], a['type'])} ({a['iban_masked']}): "
            f"{a['balance']} {a['currency']}"
            for a in data["accounts"]
        ]
        return "Hesaplarınız:\n" + "\n".join(lines)
    if outcome == "transactions":
        lines = [
            f"- {t['date']}  {t['description']}: {t['amount']} {t['currency']}"
            for t in data["transactions"]
        ]
        return "Son işlemleriniz:\n" + "\n".join(lines)
    if outcome == "spending":
        lines = [
            f"- {CATEGORIES_TR.get(cat, cat)}: {amount} {currency}"
            for currency, cats in data["by_currency"].items()
            for cat, amount in cats.items()
        ]
        return "Kategorilere göre harcamalarınız:\n" + "\n".join(lines)
    if outcome == "cards":
        lines = [
            f"- {_card_tr(c)}: {CARD_STATUS_TR.get(c['status'], c['status'])}"
            for c in data["cards"]
        ]
        return "Kartlarınız:\n" + "\n".join(lines)
    if outcome == "freeze_which_card":
        options = ", ".join(_card_tr(c) for c in data["cards"])
        return f"Hangi kartı dondurmamı istersiniz? Lütfen son 4 hanesini yazın ({options})."
    if outcome == "freeze_needs_confirmation":
        return f"{_card_tr(data['card'])}nızı dondurabilirim. Devam etmek için lütfen onaylayın."
    if outcome == "frozen":
        return f"{_card_tr(data['card'])}nız artık donduruldu."
    return "Üzgünüm, bu işlemi tamamlayamadım."


# --- language ---------------------------------------------------------------------------

TR_CHARS = set("çğıöşüÇĞİÖŞÜ")
TR_WORDS = {
    "merhaba", "selam", "nedir", "ne", "nasıl", "kaç", "bakiye", "bakiyem", "kart",
    "kartım", "kartlarım", "hesap", "hesabım", "ver", "getir", "göster", "lütfen", "tamam",
    "evet", "hayır", "dondur", "işlem", "harcama", "şube", "neler", "hangi", "mı", "mi",
    "mu", "mü", "ve", "bir", "bu", "için", "var", "yok", "teşekkürler", "sağol",
}  # fmt: skip
EN_WORDS = {
    "the", "my", "what", "is", "how", "show", "hello", "hi", "please", "balance", "card",
    "cards", "i", "you", "me", "do", "can", "freeze", "transactions", "yes", "no", "thanks",
    "spending", "are", "much", "which",
}  # fmt: skip


def guess_language(message: str) -> Language | None:
    """Cheap offline guess: Turkish letters or more Turkish than English words."""
    if any(ch in TR_CHARS for ch in message):
        return "tr"
    words = re.findall(r"[a-z]+", message.lower())
    tr = sum(w in TR_WORDS for w in words)
    en = sum(w in EN_WORDS for w in words)
    if tr > en:
        return "tr"
    if en > tr:
        return "en"
    return None


def detect_language(message: str, history: Sequence[ChatTurn] = ()) -> Language:
    """Language of the message; if unclear, of the customer's earlier messages; else en."""
    guess = guess_language(message)
    if guess:
        return guess
    for turn in reversed(history):
        if turn.role == "user" and (guess := guess_language(turn.content)):
            return guess
    return "en"


# --- grounding --------------------------------------------------------------------------

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _numbers(value: str) -> set[str]:
    # Integers compare without leading zeros, so "9 Aralık" matches the "09" of a date.
    return {n if not n.isdigit() else (n.lstrip("0") or "0") for n in _NUMBER_RE.findall(value)}


def ungrounded_numbers(reply: str, sources: Sequence[Any]) -> set[str]:
    """Numbers in `reply` that appear in none of `sources` (the draft and tool results)."""
    known: set[str] = set()
    for source in sources:
        known |= _numbers(source if isinstance(source, str) else json.dumps(source, default=str))
    return _numbers(reply) - known
