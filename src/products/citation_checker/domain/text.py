"""Finding quotes, splitting sentences, reading numbers and ranking passages by shared words."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

import regex

MIN_QUOTE = 12
MAX_PASSAGE = 1000
FOLD = {
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u2212": "-",
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl",  # Common in text from PDFs.
}


def _fold(text: str) -> tuple[str, list[int]]:
    """Lower case with straight quotes and single spaces, and where each character was in the original."""
    chars: list[str] = []
    offsets: list[int] = []
    for i, original in enumerate(text):
        char = " " if original.isspace() else FOLD.get(original, original)
        if char == " " and chars and chars[-1] == " ":
            continue
        for lowered in char.lower():
            chars.append(lowered)
            offsets.append(i)
    return "".join(chars), offsets


class QuoteFinder:
    """Quotes must start and end at the edge of a word, so "effective" is not found in "ineffective"."""

    def __init__(self, source: str):
        self._source = source
        self._folded, self._offsets = _fold(source)

    def find(self, quote: str) -> str | None:
        """The quote as the source has it, or None if the source does not have it."""
        needle, text = _fold(quote)[0].strip(), self._folded
        if len(needle) < MIN_QUOTE:
            return None
        start = text.find(needle)
        while start >= 0:
            end = start + len(needle)
            clean_start = start == 0 or not (text[start - 1].isalnum() and needle[0].isalnum())
            clean_end = end == len(text) or not (text[end].isalnum() and needle[-1].isalnum())
            if clean_start and clean_end:
                return " ".join(self._source[self._offsets[start] : self._offsets[end - 1] + 1].split())
            start = text.find(needle, start + 1)
        return None


OPENING = "\"'“‘«([¿¡"
SENTENCE_END = re.compile(r"[.!?؟।][\"'”’»)\]]*\s+(?=[\"'“‘«(\[¿¡]*(?:[^\W_]|[\[@]))|[。！？]+[”’」』）]*\s*")
ABBREVIATION = re.compile(r"\b(?:et al|e\.g|i\.e|vs|cf|fig|figs|eq|dr|prof|approx|no|ca|st)\.$", re.I)
LONGEST_ABBREVIATION = 8


def split_sentences(text: str) -> list[str]:
    """Common academic abbreviations do not end a sentence."""
    sentences: list[str] = []
    for block in re.split(r"\n\s*\n", text):
        paragraph = " ".join(block.split())
        start = 0
        for match in SENTENCE_END.finditer(paragraph):
            following = paragraph[match.end() : match.end() + 8].lstrip(OPENING)[:1]
            end = match.start() + len(match[0].rstrip())
            if following.islower() or ABBREVIATION.search(paragraph, max(start, end - LONGEST_ABBREVIATION), end):
                continue
            sentences.append(paragraph[start:end])
            start = match.end()
        if start < len(paragraph):
            sentences.append(paragraph[start:])
    return sentences


SMALL = {
    word: value
    for value, word in enumerate(
        "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen".split(),
        start=2,
    )
}
TENS = {w: (i + 2) * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
UNITS = {"one": 1} | {w: v for w, v in SMALL.items() if v < 10}
PERCENT = r"(?:\s*%|\s*per\s?cent(?:age)?\b)"
SEPARATOR = r"\s*(?:-|\u2013|to)\s*"
DIGITS = re.compile(
    rf"(?<![\w.])(?P<value>\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    rf"(?P<percent>{PERCENT})?(?P<range>(?P<separator>{SEPARATOR})\d+(?:\.\d+)?{PERCENT})?",
    re.I,
)
WORDS = re.compile(
    rf"\b(?:(?P<tens>{'|'.join(TENS)})(?:[- ](?P<unit>{'|'.join(UNITS)}))?|(?P<small>{'|'.join(SMALL)}))\b"
    rf"(?P<percent>{PERCENT})?",
    re.I,
)

type Number = tuple[float, bool]  # The value, and whether it is a percentage.


def extract_numbers(text: str) -> list[Number]:
    """From digits and from words. "One" on its own is left out, because it is rarely a quantity."""
    found: list[Number] = []
    position = 0
    while match := DIGITS.search(text, position):
        found.append((float(match["value"].replace(",", "")), bool(match["percent"] or match["range"])))
        # Continue inside "10-20%", so that its second half is read as a number of its own.
        position = match.end("separator") if match["range"] else match.end()
    for match in WORDS.finditer(text):
        if match["tens"]:
            value = TENS[match["tens"].lower()] + UNITS.get((match["unit"] or "").lower(), 0)
        else:
            value = SMALL[match["small"].lower()]
        found.append((float(value), bool(match["percent"])))
    return found


STOP = frozenset(
    "a an and are as at be been but by for from had has have in is it its of on or that the their there "
    "these this those to was were which with we our than then they he she who not no".split()
)
WORD = regex.compile(r"[^\W\d_][^\W_]+")


def terms(text: str) -> list[str]:
    words = WORD.findall(text.lower())
    return [re.sub(r"(?:ing|ed|es|s)$", "", w) if len(w) > 5 else w for w in words if w not in STOP]


def _passages(text: str) -> list[str]:
    """Sentences. Text without sentence ends is cut into pieces that a person can read."""
    pieces = []
    for sentence in split_sentences(text):
        while len(sentence) > MAX_PASSAGE:
            cut = sentence.rfind(" ", 1, MAX_PASSAGE)
            cut = cut if cut > 0 else MAX_PASSAGE
            pieces.append(sentence[:cut])
            sentence = sentence[cut:].lstrip()
        if sentence:
            pieces.append(sentence)
    return pieces


class SourceIndex:
    """One source, prepared once and compared with every claim that cites it."""

    def __init__(self, text: str):
        self._passages = _passages(text)
        self._numbers = set(extract_numbers(text))
        tokens = [terms(p) for p in self._passages]
        self._lengths = [len(t) for t in tokens]
        self._average = sum(self._lengths) / (len(tokens) or 1) or 1
        self._places: defaultdict[str, list[tuple[int, int]]] = defaultdict(list)
        for i, words in enumerate(tokens):
            for word, count in Counter(words).items():
                self._places[word].append((i, count))

    def rank(self, claim: str, limit: int = 3) -> list[tuple[float, str]]:
        """The closest passages by BM25. A score measures shared words, not support."""
        scores: defaultdict[int, float] = defaultdict(float)
        for word in sorted(set(terms(claim))):
            places = self._places.get(word, [])
            rarity = math.log(1 + (len(self._passages) - len(places) + 0.5) / (len(places) + 0.5))
            for i, count in places:
                norm = 1.5 * (0.25 + 0.75 * self._lengths[i] / self._average)
                scores[i] += rarity * count * 2.5 / (count + norm)
        best = sorted(scores, key=lambda i: (-round(scores[i], 2), i))[:limit]
        return [(round(scores[i], 2), self._passages[i]) for i in best]

    def missing_numbers(self, claim: str) -> list[str]:
        """Numbers in the claim that are nowhere in the source."""
        return [
            f"{value:g}{'%' if percent else ''}"
            for value, percent in dict.fromkeys(extract_numbers(claim))
            if (value, percent) not in self._numbers
        ]
