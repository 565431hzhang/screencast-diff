"""Normalize queries without changing copied OCR text or dropping punctuation."""

from difflib import SequenceMatcher
from unicodedata import normalize


def searchable(text):
    return "".join(normalize("NFKC", text).casefold().split())


def diff_lines(before, after):
    result = []
    for tag, a1, a2, b1, b2 in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if tag in ("delete", "replace"):
            result.extend({"type": "removed", "text": line} for line in before[a1:a2])
        if tag in ("insert", "replace"):
            result.extend({"type": "added", "text": line} for line in after[b1:b2])
    return result
