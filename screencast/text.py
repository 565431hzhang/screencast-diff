"""Normalize queries without changing copied OCR text or dropping punctuation."""

from difflib import SequenceMatcher
from unicodedata import normalize


def searchable(text):
    return "".join(normalize("NFKC", text).casefold().split())


def _changed_rows(before, after):
    # Keep the source row numbers: identical text may occur more than once.
    blocks = SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
    for block, (tag, a1, a2, b1, b2) in enumerate(blocks):
        if tag == 'equal':
            continue
        for i in range(a1, a2):
            yield block, 'removed', i, before[i]
        for i in range(b1, b2):
            yield block, 'added', i, after[i]


def diff_lines(before, after):
    return [{'type': side, 'text': text} for _, side, _, text in _changed_rows(before, after)]


def change_text(before, after):
    """Index just the changed lines, with a boundary that a folded query can't cross."""
    sides = {'removed': [], 'added': []}
    for _, side, _, text in _changed_rows(before, after):
        sides[side].append(searchable(text))
    return tuple('\n'.join(sides[side]) if sides[side] else None for side in ('removed', 'added'))


def change_summary(before, after, needle, direction):
    """One hit per transition. Only pair lines for an unambiguous 1:1 edit."""
    rows = list(_changed_rows(before, after))
    matches = [i for i, (_, side, _, text) in enumerate(rows)
               if direction in ('any', side) and needle in searchable(text)]
    first = matches[0]
    block = rows[first][0]
    group = [i for i, row in enumerate(rows) if row[0] == block]
    preview = matches
    if len(matches) == 1 and len(group) == 2 and rows[group[0]][1] != rows[group[1]][1]:
        preview = group
    positions = {}
    for i in matches:
        _, side, index, _ = rows[i]
        positions.setdefault(side, index)
    selected = set(matches)
    return {
        'snippet': rows[first][3], 'match': positions.get('added'),
        'before_match': positions.get('removed'), 'matches': matches,
        'preview': [{'type': rows[i][1], 'text': rows[i][3], 'matched': i in selected} for i in preview],
    }
