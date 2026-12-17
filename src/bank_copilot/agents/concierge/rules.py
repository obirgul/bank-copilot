"""Deterministic rules of the Concierge: safety screening and the keyword intent router.

The keyword router is the offline path and the fallback when the LLM fails.
"""

from __future__ import annotations

import re

from bank_copilot.schemas import Intent

# Order matters: the first matching intent wins.
INTENT_KEYWORDS: list[tuple[Intent, tuple[str, ...]]] = [
    (
        Intent.FREEZE_CARD,
        ("freeze", "block my card", "lost my card", "stolen", "dondur", "kayboldu"),
    ),
    # Itemised requests ("kalem kalem harcamalarım") want the list, not the category totals.
    (Intent.TRANSACTIONS, ("kalem kalem", "tek tek", "itemi", "one by one")),
    (Intent.SPENDING_SUMMARY, ("spending", "spent", "spend", "harcama")),
    (Intent.TRANSACTIONS, ("transaction", "history", "statement", "hareket", "işlem")),
    (Intent.CARD_STATUS, ("card", "kart")),
    (Intent.BALANCE, ("balance", "how much money", "bakiye")),
    # Questions about the assistant itself; before FAQ so "havale ile ilgili neye
    # yardımcı olabilirsin" is about capabilities, not the EFT answer.
    (
        Intent.CAPABILITIES,
        (
            "what can you",
            "what else can you",
            "can you help",
            "capabilit",
            "neler yapabil",
            "ne yapabil",
            "neye yardımcı",
            "nelere yardımcı",
            "cevap verebil",
            "yapabildik",
            "başka ne",
        ),
    ),
    (
        Intent.GENERAL_FAQ,
        (
            "iban",
            "fee",
            "opening hours",
            "working hours",
            "eft",
            "swift",
            "branch",
            "ücret",
            "masraf",
            "havale",
            "yurt dışı",
            "şube",
            "çalışma saat",
        ),
    ),
    (
        Intent.GREETING,
        (
            "hello",
            "hi",
            "hey",
            "merhaba",
            "selam",
            "nasılsın",
            "how are you",
        ),
    ),
]

# Very small guardrail: customers must never share full card numbers, PINs or passwords.
CARD_NUMBER_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
SECRET_WORDS = ("pin", "password", "passcode", "cvv", "cvc", "otp")
# Turkish words take suffixes ("şifrem", "parolamı", "pinim"): match them as prefixes.
SECRET_WORDS_TR = ("şifre", "parola", "pinim", "pini", "pin kod", "tek kullanımlık")


def matches(keyword: str, text: str) -> bool:
    # Prefix match ("transaction" also hits "transactions"); short words must match whole.
    suffix = r"\b" if len(keyword) <= 3 else ""
    return re.search(rf"\b{re.escape(keyword)}{suffix}", text) is not None


def classify(message: str) -> Intent:
    text = message.lower()
    for intent, keywords in INTENT_KEYWORDS:
        if any(matches(k, text) for k in keywords):
            return intent
    return Intent.OUT_OF_SCOPE


def safety_warnings(message: str) -> list[str]:
    warnings = []
    if CARD_NUMBER_RE.search(message):
        warnings.append("possible_card_number")
    text = message.lower()
    if any(re.search(rf"\b{w}\b", text) for w in SECRET_WORDS) or any(
        re.search(rf"\b{w}", text) for w in SECRET_WORDS_TR
    ):
        warnings.append("possible_secret")
    return warnings
