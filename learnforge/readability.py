"""Measure the US school grade a text reads at (Flesch-Kincaid).

Long sentences and long words raise the grade. Syllables are estimated, so treat
the result as accurate to about one grade. The formula only suits English.
"""

import re

_FENCE = re.compile(r"```.*?(```|\Z)", re.DOTALL)
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_LIST_MARK = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_WORD = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)?")


def _sentences(markdown: str) -> list[str]:
    text = _LINK.sub(r"\1", _FENCE.sub("", markdown))
    blocks, paragraph = [], []
    for line in text.splitlines():
        stripped = line.strip()
        # Headings and tables are not sentences, so they would skew the score.
        skip = not stripped or stripped.startswith(("#", "|"))
        if skip or _LIST_MARK.match(line):
            blocks.append(" ".join(paragraph))
            paragraph = []
        if not skip:
            paragraph.append(_LIST_MARK.sub("", line).strip(" >"))
    blocks.append(" ".join(paragraph))
    parts = [s for block in blocks for s in re.split(r"(?<=[.!?])[\"'”’)*_]*\s+", block)]
    return [s for s in parts if _WORD.search(s)]


def count_syllables(word: str) -> int:
    word = re.sub(r"[^a-z]", "", word.lower())
    groups = len(re.findall(r"[aeiouy]+", word))
    if word.endswith("e") and not word.endswith(("le", "ee", "ye")):
        groups -= 1
    elif word.endswith("ed") and not word.endswith(("ted", "ded", "eed")):
        groups -= 1
    return max(groups, 1)


def grade_level(markdown: str) -> float:
    sentences = _sentences(markdown)
    words = [word for sentence in sentences for word in _WORD.findall(sentence)]
    if not words:
        return 0.0
    syllables = sum(map(count_syllables, words))
    grade = 0.39 * len(words) / len(sentences) + 11.8 * syllables / len(words) - 15.59
    return round(max(grade, 0.0), 1)
