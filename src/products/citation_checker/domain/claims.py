"""Finding the sentences of a draft that cite a source."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .text import split_sentences

CITATION = re.compile(r"\[(?:-?@[^\]]{1,500}|\d{1,6}(?:\s*[-\u2013,;]\s*\d{1,6})*)\](?!\()")
KEY = re.compile(r"@([\w:.#$%&+?<>~/-]+)")
BLANKS = r"[^\S\n]*"
REFERENCES = re.compile(  # Also "7. References" and "**References**", as other editors write them.
    rf"^#*{BLANKS}(?:\d{{1,2}}\.?{BLANKS})?[*_]{{0,2}}(?:references|bibliography|works cited)[*_:]{{0,3}}{BLANKS}$",
    re.I | re.M,
)
HEADING = re.compile(r"^#+ .*$", re.M)
LIST_ITEM = re.compile(rf"^{BLANKS}(?:[-*]|\d+\.)\s+", re.M)
BLOCK_ENDS = {"```": "```", "<!--": "-->"}
BLOCK = re.compile("|".join(BLOCK_ENDS))
MAX_RANGE = 50


@dataclass
class Claim:
    text: str
    keys: list[str]


def keys_of(citation: str) -> list[str]:
    body = citation[1:-1]
    if "@" in body:
        return list(dict.fromkeys(k.rstrip(".") for k in KEY.findall(body)))
    keys: list[int] = []
    for part in re.split(r"[,;]", body):
        ends = [int(n) for n in re.findall(r"\d+", part)]
        if len(ends) == 2 and 0 <= ends[1] - ends[0] <= MAX_RANGE:
            keys += range(ends[0], ends[1] + 1)
        else:
            keys += ends
    return [str(k) for k in dict.fromkeys(keys)]


def _without_blocks(text: str) -> str:
    """Leaves out code and comments. A block that never ends is kept as text."""
    kept, position, endless = [], 0, set()
    for opened in BLOCK.finditer(text):
        end = BLOCK_ENDS[opened[0]]
        if opened.start() < position or end in endless:
            continue
        closed = text.find(end, opened.end())
        if closed < 0:
            endless.add(end)
            continue
        kept.append(text[position : opened.start()])
        position = closed + len(end)
    return "".join(kept) + text[position:]


def _without_locators(match: re.Match[str]) -> str:
    """The full stop in "[@key, p. 4]" would look like the end of a sentence."""
    return match[0] if "@" not in match[0] else f"[{'; '.join('@' + k for k in keys_of(match[0]))}]"


def extract_claims(draft: str) -> list[Claim]:
    """Sentences with [@key] or [1]. Headings, code, comments and the reference list are left out."""
    text = CITATION.sub(_without_locators, _without_blocks(draft))
    text = REFERENCES.split(text, maxsplit=1)[0]
    text = LIST_ITEM.sub("\n\n", HEADING.sub("\n", text))
    claims: list[Claim] = []
    previous = ""
    for sentence in split_sentences(text):
        position = 0
        # "A claim. [1] The next one." puts the citation at the start of the next sentence.
        while previous and (lead := CITATION.match(sentence, position)):
            _cite(claims, previous, keys_of(lead[0]))
            position = lead.end() + (sentence[lead.end() : lead.end() + 1] == " ")
        rest = sentence[position:]
        plain = re.sub(r" ([.,;:!?])", r"\1", " ".join(CITATION.sub("", rest).split()))
        if not re.search(r"\w", plain):
            continue
        if citations := CITATION.findall(rest):
            claims.append(Claim(plain, list(dict.fromkeys(k for c in citations for k in keys_of(c)))))
        previous = plain
    return claims


def _cite(claims: list[Claim], text: str, keys: list[str]) -> None:
    if claims and claims[-1].text == text:
        claims[-1].keys = list(dict.fromkeys([*claims[-1].keys, *keys]))
    else:
        claims.append(Claim(text, keys))
