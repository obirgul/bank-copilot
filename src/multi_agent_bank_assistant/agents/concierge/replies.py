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

from multi_agent_bank_assistant.schemas import AccountResult, ChatTurn, Language, ToolCall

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
    # What the assistant can and cannot do. Sent as-is without an LLM; with one, it is the
    # REFERENCE the model answers capability questions from. Keep it true to the code.
    "capabilities": {
        "en": (
            "What I can and can't do, by topic:\n"
            "- Accounts: I can show your balances. I can't open or close accounts.\n"
            "- Transactions and spending: I can list your most recent transactions (up to "
            "20, also by category such as groceries, rent or dining) and sum up your "
            "spending by category. I can't filter them by card.\n"
            "- Transfers (EFT/FAST, SWIFT): I can show the transfers you sent or received "
            "among your recent transactions, and answer general questions: how fast EFT/FAST "
            "is, how long SWIFT takes and what transfers cost. I can't send money, make "
            "transfers or pay bills.\n"
            "- Cards: I can show your cards and their status, and freeze a lost or stolen "
            "card after you confirm. I can't unfreeze a card, change limits or PINs, or order "
            "a new card.\n"
            "- General questions: IBAN, fees, working hours and branches.\n"
            "- Not available: loans, and financial or investment advice.\n"
            "For what I can't do, please use the mobile app or contact the bank."
        ),
        "tr": (
            "Konulara göre yapabildiklerim ve yapamadıklarım:\n"
            "- Hesaplar: Bakiyelerinizi gösterebilirim. Hesap açamam veya kapatamam.\n"
            "- İşlemler ve harcamalar: Son işlemlerinizi (en fazla 20, isterseniz market, "
            "kira, yeme-içme gibi bir kategoriye göre) listeleyebilir, harcamalarınızı "
            "kategorilere göre özetleyebilirim. İşlemleri karta göre ayıramam.\n"
            "- Havaleler (EFT/FAST, SWIFT): Son işlemleriniz arasındaki gönderdiğiniz ve "
            "aldığınız havaleleri gösterebilir; EFT/FAST'in ne kadar hızlı olduğu, SWIFT'in "
            "ne kadar sürdüğü ve havale ücretleri gibi genel soruları yanıtlayabilirim. Para "
            "gönderemem, havale yapamam, fatura ödeyemem.\n"
            "- Kartlar: Kartlarınızı ve durumlarını gösterebilir, kaybolan veya çalınan bir "
            "kartı onayınızı aldıktan sonra dondurabilirim. Dondurmayı kaldıramam, limit veya "
            "PIN değiştiremem, yeni kart isteyemem.\n"
            "- Genel sorular: IBAN, ücretler, çalışma saatleri ve şubeler.\n"
            "- Sunamadıklarım: kredi başvurusu, finansal veya yatırım tavsiyesi.\n"
            "Yapamadıklarım için lütfen mobil uygulamayı kullanın veya bankayla iletişime "
            "geçin."
        ),
    },
    # A capability follow-up ("başka?") whose answer would repeat the previous one.
    "capabilities_no_more": {
        "en": (
            "That's everything I can do on this topic. I can also help with your accounts, "
            "transactions and spending, cards, and general questions such as fees and "
            "branches."
        ),
        "tr": (
            "Bu konuda yapabileceklerim bu kadar. Hesaplarınız, işlemleriniz ve "
            "harcamalarınız, kartlarınız ve ücretler, şubeler gibi genel sorularla ilgili de "
            "yardımcı olabilirim."
        ),
    },
    # A general answer that says nothing new after the customer asked for more detail.
    "no_more_detail": {
        "en": (
            "I don't have more detailed information on this than in my previous answer. "
            "For anything more specific, customer service can help."
        ),
        "tr": (
            "Bu konuda bir önceki cevabımdakinden daha ayrıntılı bilgim yok. Daha özel bir "
            "bilgi için müşteri hizmetleri yardımcı olabilir."
        ),
    },
    # Added to the template when the reply writer found a part it could not answer.
    "partial_answer": {
        "en": "I can't answer every part of your question with the information I have.",
        "tr": "Sorunuzun her kısmını elimdeki bilgilerle cevaplayamıyorum.",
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
    # The customer says the previous answer was wrong: apologise, say how it was understood
    # ({understood}, may be empty), ask what they meant, offer what can be done.
    "complaint": {
        "en": (
            "Sorry, that answer didn't help. {understood}Could you tell me a bit more about "
            "what you need? For example, I can:\n"
            "- show your account balances\n"
            "- list your recent transactions, also by category (e.g. groceries)\n"
            "- sum up your spending by category\n"
            "- show your cards, or freeze one\n"
            "- answer general questions on fees, transfers and branches"
        ),
        "tr": (
            "Üzgünüm, bu cevap işinize yaramadı. {understood}Ne istediğinizi biraz daha "
            "açar mısınız? Örneğin şunları yapabilirim:\n"
            "- hesap bakiyelerinizi göstermek\n"
            "- son işlemlerinizi, isterseniz kategoriye göre (ör. market) listelemek\n"
            "- harcamalarınızı kategorilere göre özetlemek\n"
            "- kartlarınızı göstermek ya da birini dondurmak\n"
            "- ücretler, havaleler ve şubelerle ilgili genel soruları yanıtlamak"
        ),
    },
    "complaint_understood": {
        "en": "I took your last message as {what}. ",
        "tr": "Son mesajınızı {what} olarak anladım. ",
    },
    # A second complaint in a row: asking again would go in circles.
    "complaint_repeat": {
        "en": (
            "I'm sorry I still couldn't help. This may be something I can't do in chat: "
            "our customer service team can help you through the app or by phone. If you'd "
            "like to try once more, a short description of what you need works best "
            '(e.g. "show my last 5 transactions").'
        ),
        "tr": (
            "Üzgünüm, hâlâ yardımcı olamadım. Bu, sohbette yapamadığım bir işlem olabilir: "
            "müşteri hizmetlerimiz uygulama ya da telefon üzerinden yardımcı olabilir. "
            "Bir kez daha denemek isterseniz, ne istediğinizi kısaca yazmanız en iyisi "
            '(ör. "son 5 işlemimi göster").'
        ),
    },
    "thanks": {
        "en": "You're welcome! Is there anything else I can help with?",
        "tr": "Rica ederim! Başka bir konuda yardımcı olabilir miyim?",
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


# How an earlier reply understood the customer, for "I took your last message as ...".
INTENT_AS: dict[str, dict[Language, str]] = {
    "greeting": {"en": "a greeting", "tr": "bir selamlaşma"},
    "capabilities": {
        "en": "a question about what I can do",
        "tr": "yapabileceklerimle ilgili bir soru",
    },
    "balance": {"en": "a question about your balance", "tr": "bakiye sorusu"},
    "transactions": {
        "en": "a request for your recent transactions",
        "tr": "son işlemlerinizi görme isteği",
    },
    "spending_summary": {
        "en": "a question about your spending totals",
        "tr": "harcama toplamlarınızla ilgili bir soru",
    },
    "card_status": {"en": "a question about your cards", "tr": "kartlarınızla ilgili bir soru"},
    "freeze_card": {"en": "a request to freeze a card", "tr": "kart dondurma isteği"},
    "general_faq": {"en": "a general banking question", "tr": "genel bir bankacılık sorusu"},
    "out_of_scope": {
        "en": "something outside what I can help with",
        "tr": "yardımcı olabildiğim konuların dışında bir soru",
    },
}


def last_reply_intent(history: Sequence[ChatTurn]) -> str | None:
    """The intent of the most recent assistant reply in the history, if any."""
    return next((t.intent for t in reversed(history) if t.role == "assistant"), None)


def complaint_reply(history: Sequence[ChatTurn], language: Language) -> str:
    """Apology + how the last reply understood the customer + what can be done; after a
    complaint that already got this answer, point to customer service instead."""
    previous = last_reply_intent(history)
    if previous == "complaint":
        return text("complaint_repeat", language)
    what = INTENT_AS.get(previous or "", {}).get(language)
    understood = text("complaint_understood", language).format(what=what) if what else ""
    return text("complaint", language).format(understood=understood)


def account_reply(result: AccountResult, language: Language) -> str:
    """The grounded reply for an Account agent result, in `language`."""
    if language == "en" or not result.outcome:
        return result.summary if result.ok else f"Sorry, I couldn't complete that. {result.summary}"
    return _account_reply_tr(result.outcome, result.data)


def _card_tr(card: dict[str, Any]) -> str:
    return f"{card['last4']} ile biten {CARD_KINDS_TR.get(card['kind'], card['kind'])}"


def _account_reply_tr(outcome: str, data: dict[str, Any]) -> str:
    if outcome == "combined":
        return "\n\n".join(_account_reply_tr(p["outcome"], p["data"]) for p in data["parts"])
    if outcome == "balance":
        lines = [
            f"- {ACCOUNT_TYPES_TR.get(a['type'], a['type'])} ({a['iban_masked']}): "
            f"{a['balance']} {a['currency']}"
            for a in data["accounts"]
        ]
        return "Hesaplarınız:\n" + "\n".join(lines)
    if outcome == "transactions":
        if not data["transactions"]:
            return "Bu kritere uyan işlem bulunamadı."
        category = data.get("category")
        title = (
            f"Son işlemleriniz ({CATEGORIES_TR.get(category, category)}):"
            if category
            else "Son işlemleriniz:"
        )
        lines = [
            f"- {t['date']}  {t['description']}: {t['amount']} {t['currency']}"
            for t in data["transactions"]
        ]
        return title + "\n" + "\n".join(lines)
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
    if outcome == "already_frozen":
        return f"{_card_tr(data['card'])}nız zaten dondurulmuş durumda."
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


def detect_language(
    message: str, history: Sequence[ChatTurn] = (), preferred: Language | None = None
) -> Language:
    """Language of the message; if unclear, of the customer's earlier messages; else the
    customer's preferred language; else en."""
    guess = guess_language(message)
    if guess:
        return guess
    for turn in reversed(history):
        if turn.role == "user" and (guess := guess_language(turn.content)):
            return guess
    return preferred or "en"


def quotes_message(part: str, message: str, threshold: float = 0.75) -> bool:
    """True if `part` is (mostly) words of `message`.

    The reply writer must copy the unanswered part from the customer's message; small
    models otherwise fill it with an example from the prompt for every question.
    """
    words = re.findall(r"\w+", part.lower())
    if not words:
        return False
    said = set(re.findall(r"\w+", message.lower()))
    return sum(w in said for w in words) / len(words) >= threshold


def beyond_sources(part: str, sources: Sequence[Any]) -> bool:
    """True if `part` has a word that none of the facts mention.

    Words match by a shared stem of at least 4 letters ("şube" ~ "şubeye"), so Turkish
    suffixes do not count as new; words under 3 letters ("mi", "ne") are ignored. A model
    may call the whole question unanswered although the facts talk about exactly that.
    """
    known = set(re.findall(r"\w+", " ".join(str(s) for s in sources).lower()))

    def mentioned(word: str) -> bool:
        stem = word[: max(4, len(word) - 3)]  # drop up to 3 letters of suffix
        return any(k.startswith(stem) for k in known)

    return any(not mentioned(w) for w in re.findall(r"\w+", part.lower()) if len(w) >= 3)


def repeats(reply: str, history: Sequence[ChatTurn], threshold: float = 0.75) -> bool:
    """True if `reply` mostly says again what the assistant's previous reply said.

    Measured as the share of the reply's words that were already in the previous reply,
    so a reworded or re-ordered repeat is caught too (0.87 for a real repeat vs 0.35 for
    a different topic in a live test).
    """
    previous = next((t.content for t in reversed(history) if t.role == "assistant"), None)
    words = set(re.findall(r"\w+", reply.lower()))
    if not previous or not words:
        return False
    return len(words & set(re.findall(r"\w+", previous.lower()))) / len(words) >= threshold


# Phrases of a model talking to itself about the task. Thinking models sometimes write
# their reasoning into the answer; a reply to a customer never contains these.
REASONING_MARKERS = (
    "the customer",
    "the user",
    "the draft",
    "the reference",
    "the instruction",
    "i should",
    "i must",
    "i need to",
    "thinking process",
)
_REASONING_RE = re.compile(r"\b(?:" + "|".join(map(re.escape, REASONING_MARKERS)) + r")\b")


def leaks_reasoning(reply: str) -> bool:
    return _REASONING_RE.search(reply.lower()) is not None


# --- grounding --------------------------------------------------------------------------

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _numbers(value: str) -> set[str]:
    # Integers compare without leading zeros, so "9 Aralık" matches the "09" of a date.
    return {n if not n.isdigit() else (n.lstrip("0") or "0") for n in _NUMBER_RE.findall(value)}


# What a reply may count, the words for it, the tool whose result lists it and the fields
# a subset may be counted by ("1 aktif kart", "3 market harcaması").
COUNTABLE: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "card": (r"kart|cards?", "get_cards", ("status", "kind")),
    "account": (r"hesap|hesab|accounts?", "get_accounts", ("type", "currency")),
    "transaction": (
        r"işlem|harcama|hareket|transactions?|payments?|purchases?",
        "list_transactions",
        ("category", "currency"),
    ),
}

# "2 kartınız", "1 adet banka kartı", "3 market harcaması", "5 transactions": a small
# number, then at most one word, then the counted noun. Card digits (4) are never counts.
_COUNT_RE = {
    kind: re.compile(
        rf"(?<![\d.,-])(\d{{1,3}})\s+(?:adet\s+|tane\s+)?(?:\w+\s+)?(?:{nouns})",
        re.IGNORECASE,
    )
    for kind, (nouns, _tool, _fields) in COUNTABLE.items()
}


def known_counts(tool_calls: Sequence[ToolCall]) -> dict[str, set[str]]:
    """For each countable kind, the counts the tool results support.

    The whole list, and every subset with the same value of one field (status, category,
    ...). A kind whose tool was not called has no supported count at all.
    """
    counts: dict[str, set[str]] = {}
    for kind, (_nouns, tool, fields) in COUNTABLE.items():
        for call in tool_calls:
            if call.name != tool or not isinstance(call.result, list):
                continue
            items = [i for i in call.result if isinstance(i, dict)]
            found = counts.setdefault(kind, set())
            found.add(str(len(items)))
            for name in fields:
                values = [i.get(name) for i in items]
                found |= {str(values.count(v)) for v in set(values) if v is not None}
    return counts


def ungrounded_numbers(
    reply: str, sources: Sequence[Any], counts: dict[str, set[str]] | None = None
) -> set[str]:
    """Numbers in `reply` that the facts do not support.

    A number must appear in `sources` (the draft and tool results), except a count of
    cards, accounts or transactions ("2 kartınız var"): that must be the size of that list
    (or a subset of it, see `known_counts`), not any number that happens to be in the
    facts. So two transactions do not make "2 kartınız" true.
    """
    counts = counts or {}
    known: set[str] = set()
    for source in sources:
        known |= _numbers(source if isinstance(source, str) else json.dumps(source, default=str))
    unknown = _numbers(reply) - known
    for kind, pattern in _COUNT_RE.items():
        for match in pattern.finditer(reply):
            number = match.group(1).lstrip("0") or "0"
            if number in counts.get(kind, set()):
                unknown.discard(number)
            else:
                unknown.add(number)
    return unknown
