"""Find a model's quote in the paper and return the paper's own words.

Matching ignores case, spacing, line breaks, hyphens and curly quotes. A quote
counts when it appears exactly, or is at least MIN_SIMILARITY similar (for small
copying slips). The returned quote is always the paper's text, never the model's.
The whole paper is searched, because small models often cite the passage next to
the right one; the page returned is where the quote really is.
"""

import re
from difflib import SequenceMatcher

MIN_SIMILARITY = 0.9
MIN_QUOTE_CHARS = 8
_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


def normalize(text: str) -> tuple[str, list[int]]:
    """Return the normalized text and, for each of its characters, its index in `text`."""
    out: list[str] = []
    index: list[int] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "-­‐‑":
            i += 1
            # A hyphen at a line break joins the word ("half-\ntones" -> "halftones").
            j = i
            while j < n and text[j].isspace():
                j += 1
            if "\n" in text[i:j]:
                i = j
            continue
        if ch.isspace():
            if out and out[-1] != " ":
                out.append(" ")
                index.append(i)
            i += 1
            continue
        for lowered in ch.translate(_QUOTES).casefold():
            out.append(lowered)
            index.append(i)
        i += 1
    while out and out[-1] == " ":
        out.pop()
        index.pop()
    return "".join(out), index


def _original(text: str, index: list[int], start: int, end: int) -> str:
    """The paper's own words for normalized[start:end], widened to whole words."""
    first, last = index[start], index[end - 1] + 1
    if text[first].isalnum():
        while first > 0 and text[first - 1].isalnum():
            first -= 1
    if text[last - 1].isalnum():
        while last < len(text) and text[last].isalnum():
            last += 1
    return re.sub(r"\s+", " ", text[first:last]).strip()


def _cuts_word(page: str, position: int) -> bool:
    return 0 < position < len(page) and page[position - 1].isalnum() and page[position].isalnum()


def _best_window(page: str, quote: str) -> tuple[float, int, int]:
    """Most similar slice of `page` to `quote`, anchored on their longest shared run."""
    match = SequenceMatcher(None, page, quote, autojunk=False).find_longest_match(
        0, len(page), 0, len(quote)
    )
    if match.size == 0:
        return 0.0, 0, 0
    best = (0.0, 0, 0)
    anchor = match.a - match.b
    for shift in range(-10, 11):
        for stretch in (-4, -2, 0, 2, 4):
            start = max(anchor + shift, 0)
            end = min(start + len(quote) + stretch, len(page))
            if end <= start or _cuts_word(page, start) or _cuts_word(page, end):
                continue
            ratio = SequenceMatcher(None, page[start:end], quote, autojunk=False).ratio()
            if ratio > best[0]:
                best = (ratio, start, end)
    return best


def locate_quote(quote: str, passages: list[dict], preferred: dict | None = None):
    """Return (passage, paper_quote) for the passage containing `quote`, or None."""
    target, _ = normalize(quote)
    if len(target) < MIN_QUOTE_CHARS:
        return None

    ordered = ([preferred] if preferred else []) + [p for p in passages if p is not preferred]
    prepared = [(p, *normalize(p["text"])) for p in ordered]

    for passage, page, index in prepared:
        start = page.find(target)
        if start != -1:
            return passage, _original(passage["text"], index, start, start + len(target))

    best = None
    for passage, page, index in prepared:
        ratio, start, end = _best_window(page, target)
        if ratio >= MIN_SIMILARITY and (best is None or ratio > best[0]):
            best = (ratio, passage, _original(passage["text"], index, start, end))
    return (best[1], best[2]) if best else None
