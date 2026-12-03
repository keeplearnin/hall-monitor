"""Finding amounts in claim text: shared by the routing rule and the eval scoring."""

from __future__ import annotations

import re

from hall_monitor.claims.models import ClaimSubmission

# Any space but a line break: a figure on the next line isn't marked, but a non-breaking space
# (common in text taken from PDFs) or a run of spaces is still a space.
_SP = r"[^\S\n]"
# A dollar sign that isn't part of another currency's (C$, A$, NZ$, HK$), or USD/US$, with at
# most one space before the figure.
_USD_BEFORE = rf"(?:(?<![A-Za-z])\$|\bUS\$|\bUSD){_SP}?"
_USD_AFTER = rf"{_SP}?USD\b"
# Only USD or US$: used when the documents name another currency, where a bare "$" may be it.
_USD_ONLY_BEFORE = rf"(?:\bUS\$|\bUSD){_SP}?"
# Not part of a date (2026-08-14, 14/08/2026), a time (21:45) or a reference (BA2026, #2026).
_NOT_BEFORE = r"(?<![\w,.:/#-])"
_NOT_AFTER = r"(?!\d|[.,]\d|[-/:]\d)"
# Another currency named next to the dollar mark or the figure (CAD $450, HK $450, Cdn. $450,
# $450 CAD, $450 in CAD, €450 USD), or a minus sign touching the mark (a refund line). This is a
# list of common spellings, a backstop behind the intake's currency label and the rule that a
# non-USD claim needs a senior adjuster; it doesn't parse currency. Any three capitals other than
# USD count; codes and names below count in any case. Two-letter forms that are also English
# words or US state codes (CA, CO, AR, AU) are left out, so ordinary US receipts aren't refused.
_OTHER_CODES = (
    "aud|cad|nzd|hkd|sgd|twd|mxn|ars|clp|cop|brl|php|uyu|jmd|ttd|bsd|bbd|bzd|fjd|lrd|nad|srd|"
    "xcd|kyd|bmd|gyd|sbd|cdn|aus|hk|nz|sg|nt|mx|"
    r"canadian|australian|mexican|singapore|hong\s?kong|new\s?zealand|pesos?|euros?"
)
_SEP = rf"(?:{_SP}|[:()\[\].,=]){{0,4}}"  # spaces and punctuation between a code and the mark
_CODE = rf"(?:(?!USD\b)[A-Z]{{3}}|(?i:{_OTHER_CODES}))\b"
_OTHER_BEFORE = re.compile(rf"(?:\b{_CODE}{_SEP}|[€£¥]{_SEP}|[-\u2212\u2013\u2014])$")
_OTHER_AFTER = re.compile(rf"^{_SEP}(?:(?i:in){_SP}+{_SEP})?(?:{_CODE}|[€£¥])")
# Accounting negatives, refunds like the minus sign: the marked figure followed by CR
# ($150.00 CR), or the marked figure alone in parentheses, ($200.00) or (USD 200.00), when it is
# a ledger value (nothing but spaces or CR after it on the line) or the line says refund, credit
# or return. Prices listed in brackets in a narrative, "a suit ($480.00), shoes ($220.00)",
# aren't refunds (review 38b).
_OPEN_PAREN = re.compile(rf"\({_SP}*$")
_CLOSE_PAREN = re.compile(rf"^{_SP}*\)")
_CREDIT_AFTER = re.compile(rf"^{_SP}*\)?{_SP}*(?i:cr)\b")
_LEDGER_END = re.compile(rf"^{_SP}*\){_SP}*(?:(?i:cr)\b{_SP}*)?\r?(?:\n|$)")
_REFUND_WORD = re.compile(
    r"(?i)\b(?:refund(?:ed|s)?|credit(?:ed|s)?|returned|returns?(?!\s+(?:flight|trip|journey|"
    r"ticket|fare|leg)\b)|reversal|reversed|chargeback)\b"
)


def _pattern(amount: float, usd: bool, strict: bool = False) -> re.Pattern[str]:
    forms = {f"{amount:,.2f}", f"{amount:.2f}"}
    if float(amount).is_integer():
        forms |= {f"{int(amount):,}", f"{int(amount)}"}
    figure = "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True))
    if not usd:
        return re.compile(rf"{_NOT_BEFORE}(?P<a>{figure}){_NOT_AFTER}")
    return re.compile(
        rf"(?P<m>{_USD_ONLY_BEFORE if strict else _USD_BEFORE})(?P<a>{figure}){_NOT_AFTER}"
        rf"|{_NOT_BEFORE}(?P<b>{figure}){_NOT_AFTER}(?={_USD_AFTER})"
    )


def _spans(amount: float, text: str, usd: bool, strict: bool = False) -> list[tuple[int, int]]:
    spans = []
    for m in _pattern(amount, usd, strict).finditer(text):
        group = "a" if m.group("a") is not None else "b"
        start, end = m.span(group)
        if usd:
            marked_from = m.start("m") if group == "a" else start
            after = end if group == "a" else m.end()
            if _OTHER_BEFORE.search(text[max(0, marked_from - 24) : marked_from]):
                continue
            if _OTHER_AFTER.search(text[after : after + 24]):
                continue
            if group == "b":  # past the USD after the figure
                after += re.match(_USD_AFTER, text[after:]).end()
            tail = text[after : after + 24]
            if _CREDIT_AFTER.search(tail):
                continue
            if _OPEN_PAREN.search(text[max(0, marked_from - 24) : marked_from]) and (
                _CLOSE_PAREN.search(tail)
            ):
                line = text[text.rfind("\n", 0, start) + 1 : _line_end(text, after)]
                if _LEDGER_END.search(text[after:]) or _REFUND_WORD.search(line):
                    continue
        spans.append((start, end))
    return spans


def _line_end(text: str, at: int) -> int:
    end = text.find("\n", at)
    return len(text) if end < 0 else end


def amount_in(amount: float, text: str, *, usd: bool = False, strict: bool = False) -> bool:
    """The amount appears as a whole number in the text, with or without cents for a whole
    amount ($1,000 or 1,000.00), but never as part of another: 100 doesn't match inside 1,100,
    1,000 doesn't match 1,000.50, and 2026 doesn't match a date, a time or a reference
    (2026-08-14, BA2026). With usd, only a figure the text marks as US dollars counts ($, US$ or
    USD next to it, on the same line) and nothing names another currency beside it: a bare
    number, EUR 450, CAD $450, Cdn. $450, $450 in CAD or a refund (-$20, $20.00 CR, or ($20.00)
    alone at the end of its line or on a line saying refund, credit or return) doesn't. An
    unrelated capitalised three-letter word beside the figure ($45.00 ATM fee) doesn't count
    either; that claim goes to a person. The other-currency list is in _OTHER_CODES; see HM-04's
    gaps for what it misses."""
    return bool(_spans(amount, text, usd, strict))


def untraced(
    amounts: list[float], text: str, *, usd: bool = False, strict: bool = False
) -> list[float]:
    """The amounts that don't each have their own place in the text. Every amount uses up the
    occurrence it matched, so an item listed twice needs to appear twice."""
    used: set[tuple[int, int]] = set()
    missing = []
    for amount in amounts:
        span = next((s for s in _spans(amount, text, usd, strict) if s not in used), None)
        if span is None:
            missing.append(amount)
        else:
            used.add(span)
    return missing


# A currency the documents name: a code or a sign anywhere (EUR, €, C$120), or a currency's name
# next to a figure or in a header phrase ("all amounts in CAD", "prices shown in euros",
# "currency: sterling", "converted from yen"). When the documents name one, a bare "$" may be
# that currency, so the routing rule then counts only figures marked USD or US$ (strict); "Total:
# USD 38.50 (converted from JPY)" still traces. Codes are a fixed list of common currencies,
# upper case only. Codes that are also English words (PEN, SAR, COP, PHP; ALL, TOP, CUP and TRY
# aren't listed at all) count only next to a figure or in a header phrase, and names never count
# on their own, so "won't", the Sterling Hotel, a Euro rail pass or a BLUE PEN on an item line
# don't make a US claim strict (review 38b). "won" and "rand" count only as "Korean won" and
# "South African rand".
_NAMED_CURRENCIES: dict[str, str] = {
    **{
        code: code
        for code in (
            "EUR GBP CAD AUD NZD JPY CNY RMB CHF HKD SGD MXN INR BRL ZAR SEK NOK DKK KRW THB "
            "IDR MYR TWD AED ILS PLN CZK HUF ARS CLP"
        ).split()
    },
    "RMB": "CNY",
}
_WORD_CODES = ("PEN", "SAR", "COP", "PHP")
_CURRENCY_CODES = re.compile(r"(?<![A-Za-z])(" + "|".join(_NAMED_CURRENCIES) + r")(?![A-Za-z])")
_FIGURE = r"\d[\d,]*(?:\.\d+)?"
# A header phrase before a currency's name or code: "in", "currency:", "converted from".
_HEADER = r"(?i:\bin|\bcurrency\s*[:=-]?|\bconverted\s+from)\s+(?:the\s+)?"


def _named(name: str, *, case_sensitive: bool = False) -> re.Pattern[str]:
    """The name or code next to a figure (with at most one space), or after a header phrase."""
    word = name if case_sensitive else f"(?i:{name})"
    return re.compile(
        rf"(?<![A-Za-z]){word}{_SP}?{_FIGURE}"
        rf"|{_FIGURE}{_SP}?{word}(?![A-Za-z])"
        rf"|{_HEADER}{word}(?![A-Za-z])"
    )


_WORD_CODE_PATTERNS = [(_named(code, case_sensitive=True), code) for code in _WORD_CODES]
_CURRENCY_SIGNS = {
    "€": "EUR",
    "£": "GBP",
    "¥": "JPY",
    "₹": "INR",
    "₩": "KRW",
    "₱": "PHP",
    "₪": "ILS",
}
_PREFIXED_DOLLARS = re.compile(r"(?<![A-Za-z])(C|CA|A|AU|NZ|HK|S|NT|MX|R)\$")
_PREFIX_CODES = {
    "C": "CAD",
    "CA": "CAD",
    "A": "AUD",
    "AU": "AUD",
    "NZ": "NZD",
    "HK": "HKD",
    "S": "SGD",
    "NT": "TWD",
    "MX": "MXN",
    "R": "BRL",
}
_CURRENCY_NAMES = [
    (_named(name), code)
    for name, code in (
        (r"euros?", "EUR"),
        (r"pounds?\s+sterling|sterling|british\s+pounds?", "GBP"),
        (r"canadian\s+dollars?|loonies?", "CAD"),
        (r"australian\s+dollars?", "AUD"),
        (r"new\s+zealand\s+dollars?", "NZD"),
        (r"hong\s+kong\s+dollars?", "HKD"),
        (r"singapore\s+dollars?", "SGD"),
        (r"mexican\s+pesos?|pesos?", "MXN"),
        (r"(?:japanese\s+)?yen", "JPY"),
        (r"yuan|renminbi", "CNY"),
        (r"swiss\s+francs?|francs?", "CHF"),
        (r"rupees?", "INR"),
        (r"reais|real\s+brasileiro", "BRL"),
        (r"south\s+african\s+rand", "ZAR"),
        (r"kron(?:a|or|e|er)", "SEK"),
        (r"(?:south\s+)?korean\s+won", "KRW"),
        (r"baht", "THB"),
        (r"dirhams?", "AED"),
        (r"zloty", "PLN"),
        (r"shekels?", "ILS"),
    )
]


def other_currencies(text: str) -> list[str]:
    """Every currency other than the US dollar the text names, as codes, sorted: codes and signs
    anywhere, names and word-like codes only next to a figure or after a header phrase."""
    found = {_NAMED_CURRENCIES[m.group(1)] for m in _CURRENCY_CODES.finditer(text)}
    found |= {code for pattern, code in _WORD_CODE_PATTERNS if pattern.search(text)}
    found |= {code for sign, code in _CURRENCY_SIGNS.items() if sign in text}
    found |= {_PREFIX_CODES[m.group(1)] for m in _PREFIXED_DOLLARS.finditer(text)}
    found |= {code for pattern, code in _CURRENCY_NAMES if pattern.search(text)}
    return sorted(found)


def source_text(claim: ClaimSubmission) -> str:
    """The narrative and every attachment: all the claimant sent."""
    return "\n".join([claim.narrative, *(a.text for a in claim.attachments)])


def documents_text(claim: ClaimSubmission) -> str:
    """The attachments only: the documents, without the claimant's own narrative."""
    return "\n".join(a.text for a in claim.attachments)


_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?"
# A dollar mark with no letter before it (HK$, C$, A$ and NZ$ are other currencies: review 55).
_USD_FIGURE = re.compile(
    rf"(?<![A-Za-z])(?:US\$|USD|\$)\s?({_NUMBER})"
    rf"|({_NUMBER})\s?(?:USD|US dollars|dollars)\b",
    re.IGNORECASE,
)
# A figure shaped like money with no mark: thousands separators or two decimals.
_MONEY_SHAPED = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d+\.\d{2})(?![\d,])")


def usd_figures(text: str, *, bare: bool = False) -> list[float]:
    """Every figure written as dollars ("$8,200.00", "USD 842", "120.00 USD", "80,000
    dollars"). With bare, also every money-shaped figure with no mark at all ("80,000.00"
    under an "All amounts in USD" header), for a claim known to be in USD."""
    found = [float((a or b).replace(",", "")) for a, b in _USD_FIGURE.findall(text)]
    if bare:
        found += [float(m.replace(",", "")) for m in _MONEY_SHAPED.findall(text)]
    return found


_SCALES = {
    "k": 1e3,
    "thousand": 1e3,
    "m": 1e6,
    "mn": 1e6,
    "million": 1e6,
    "bn": 1e9,
    "billion": 1e9,
}
_WHOLE = r"\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?"
# A scale word after a figure, with or without a space: "$2.5 million", "80 thousand dollars".
_WORD_SCALE = rf"(?:{_WHOLE}){_SP}?(?:thousand|million|billion)\b"
# A scale letter touching the figure, and never after cents: "$80k", "$1.2m", "$1bn", "$1,500k".
# "$35.00 M" (a size) and "$4.50 MN" (a state's tax) aren't scales (review 69).
_LETTER_SCALE = r"(?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d)?)(?:k|mn|m|bn)\b"
_SCALED = rf"({_WORD_SCALE}|{_LETTER_SCALE})"
# A dollar figure with a scale, the mark before it or "dollars" after it.
_SCALED_FIGURE = re.compile(
    rf"(?<![A-Za-z])(?:US\$|USD|\$){_SP}?{_SCALED}"
    rf"|(?<![\w.,]){_SCALED}{_SP}?(?:USD|US{_SP}dollars?|dollars?)\b",
    re.IGNORECASE,
)
_SCALE_PARTS = re.compile(r"([\d,.]+)\s*([a-z]+)", re.IGNORECASE)


def _scaled_value(text: str) -> float:
    figure, scale = _SCALE_PARTS.fullmatch(text.strip()).groups()
    return float(figure.replace(",", "")) * _SCALES[scale.lower()]


_UNITS = {
    w: n
    for n, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen".split()
    )
}
_TENS = {
    w: 10 * n
    for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)
}
_WORD_SCALES = {"hundred": 100, "thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
_NUMBER_WORD = "|".join([*_UNITS, *_TENS, *_WORD_SCALES])
# Number words, joined by spaces, hyphens or "and", ending in dollars: "eighty thousand dollars",
# "twelve hundred and fifty US dollars", "a forty-thousand-dollar necklace" (review 70). Without
# "dollars" a number in words isn't money.
_WORDED_FIGURE = re.compile(
    rf"\b((?:{_NUMBER_WORD})(?:(?:[\s-]+(?:and[\s-]+)?)(?:{_NUMBER_WORD}))*)"
    rf"[\s-]+(?:US[\s-]+)?(?:dollars?|USD)\b",
    re.IGNORECASE,
)


def _words_value(words: str) -> float:
    total, current = 0, 0
    for word in re.split(r"[\s-]+", words.lower()):
        if word in _UNITS:
            current += _UNITS[word]
        elif word in _TENS:
            current += _TENS[word]
        elif word == "hundred":
            current = max(current, 1) * 100
        elif word in _WORD_SCALES:
            total += max(current, 1) * _WORD_SCALES[word]
            current = 0
    return float(total + current)


def stated_figures(text: str) -> list[float]:
    """Every dollar figure in the forms a claimant commonly writes one: usd_figures with bare,
    plus a scale ("$80k", "$2.5 million", "$1bn") and number words ending in dollars ("eighty
    thousand dollars", "an eighty thousand dollar necklace", "a forty-thousand-dollar
    necklace"). Not read: "$80 000", "USD eighty thousand", a scale letter after cents or a
    space ("$1.25m", "$80 k"). The adjuster gate's
    bound on what may be refused when a claim's total can't be traced; the routing rule's amount
    trace doesn't use it."""
    found = usd_figures(text, bare=True)
    found += [_scaled_value(a or b) for a, b in _SCALED_FIGURE.findall(text)]
    found += [_words_value(m) for m in _WORDED_FIGURE.findall(text)]
    return found
