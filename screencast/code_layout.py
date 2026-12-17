"""Recover spacing and small symbols when an editor's character grid is visible."""

from collections import Counter
from dataclasses import dataclass
from statistics import median
from unicodedata import normalize

import cv2
import numpy as np


QUOTES = str.maketrans('‘’“”', "''\"\"")


@dataclass
class Row:
    left: int
    top: int
    right: int
    bottom: int
    text: str
    sources: list[int]

    @property
    def center(self):
        return (self.top + self.bottom) / 2

    @property
    def height(self):
        return self.bottom - self.top


def _blocks(lines, width, height):
    """Group nearby Latin fragments without pulling in gutters or distant columns."""
    rows = []
    for i, line in enumerate(lines):
        text = normalize('NFKC', line['text']).translate(QUOTES)
        if not text.isascii() or text.isdecimal():
            continue
        left, top, right, bottom = (max(0, min(size, round(v * size)))
                                    for v, size in zip(line['box'], (width, height) * 2))
        if right > left and bottom > top:
            rows.append(Row(left, top, right, bottom, text, [i]))

    block = []
    for row in sorted(rows, key=lambda r: (r.center, r.left)):
        if block:
            prev = block[-1]
            dy = row.center - prev.center
            scale = max(row.height, prev.height)
            gap = max(row.left - prev.right, prev.left - row.right)
            if dy < .38 * scale and gap <= scale:
                first, second = sorted((prev, row), key=lambda r: r.left)
                block[-1] = Row(first.left, min(prev.top, row.top), max(prev.right, row.right),
                                max(prev.bottom, row.bottom), first.text + ' ' + second.text,
                                first.sources + second.sources)
                continue
            if dy < .55 * scale or dy > 3.6 * scale or gap > 5 * scale:
                yield block
                block = []
        block.append(row)
    if block:
        yield block


def _fit(gray, block):
    """Fit a lattice to the centres of connected strokes, independent of OCR spelling."""
    if sum(any(c in r.text for c in '_={}();[]') for r in block) < 2:
        return None
    long_rows = [row for row in block if len(row.text) >= 4]
    if len(long_rows) < 2:
        return None
    height = median(r.height for r in long_rows)
    centers = []
    backgrounds = []
    for row in long_rows:
        roi = gray[row.top:row.bottom, row.left:row.right]
        bg = int(np.median(roi))
        backgrounds.append(bg)
        strokes = (cv2.absdiff(roi, bg) > 50).astype('uint8')
        for x, _, w, h, _ in cv2.connectedComponentsWithStats(strokes)[2][1:]:
            if h > .22 * height and .1 * height < w < .85 * height:
                centers.append(row.left + x + w / 2)
    if len(centers) < 16:
        return None

    # A common pitch makes character centres line up modulo that pitch. Sample
    # a bounded number of strokes even for dense, full-screen terminals.
    xs = np.asarray(centers)[::(len(centers) + 255) // 256]
    pitches = np.arange(max(5, height * .27), min(48, height * .82), .04)
    if not len(pitches):
        return None
    for _ in range(2):
        phases = np.exp(2j * np.pi * xs / pitches[:, None]).mean(axis=1)
        best = np.argmax(abs(phases))
        pitch, phase = pitches[best], phases[best]
        pitches = np.linspace(pitch - .04, pitch + .04, 41)
    if abs(phase) < .65:
        return None
    edge = (np.angle(phase) / (2 * np.pi) - .5) * pitch
    return float(pitch), float(edge), int(median(backgrounds))


def _symbol(cell, pitch):
    """Recognize only distinctive shapes. A missing mark needs actual pixels."""
    y, x = np.nonzero(cell)
    if not len(x):
        return None
    w, h = np.ptp(x) + 1, np.ptp(y) + 1
    if h <= .32 * pitch and w >= .65 * pitch and y.min() > len(cell) * .65:
        return '_'
    if h <= .6 * pitch and y.max() < len(cell) * .47:
        strokes = np.count_nonzero(np.diff(np.r_[False, cell.any(axis=0)].astype(int)) == 1)
        if strokes == 2 and w >= .4 * pitch:
            return '"'
        if strokes == 1 and w <= .32 * pitch and h >= 1.5 * w:
            return "'"
    if not 1.25 * pitch <= h <= 2.2 * pitch:
        return None
    y -= y.min()
    widths = np.bincount(y)
    if widths.min() == 0:
        return None
    if w <= .28 * pitch and h >= 1.55 * pitch:
        return '|'
    if not .4 * pitch <= w <= .95 * pitch:
        return None

    # At the middle of a brace the stroke widens and points away from
    # both ends. The width check separates the spur from a smooth curve.
    middle = slice(round(.37 * h), round(.63 * h))
    profile = np.bincount(y, weights=x) / widths
    stem = (profile[h // 4] + profile[3 * h // 4]) / 2
    for direction, symbol in ((1, '}'), (-1, '{')):
        ends = (profile[[0, -1]] - stem) * direction
        spur = (profile[middle] - stem) * direction
        tip = np.argmax(spur)
        if (max(ends) < -.09 * pitch and spur[tip] > max(.085 * pitch, -.55 * max(ends))
                and widths[middle][tip] >= 1.3 * np.median(widths)):
            return symbol
    return None


def _shape(cell):
    """Compare glyphs within this block, ignoring vertical box jitter."""
    rows = np.flatnonzero(cell.any(axis=1))
    return cell.shape[1], cell[rows[0]:rows[-1] + 1].tobytes()


def _restore(text, slots, pitch, delimiters):
    """Match OCR characters to occupied cells, retaining ambiguous text as-is."""
    chars = list(''.join(text.split()))
    missing = len(slots) - len(chars)
    if missing < 0:
        return None
    symbols = [_symbol(cell, pitch) for _, cell in slots]
    if missing:
        # Only insert marks verified by their shape or an exact match to
        # a delimiter on an aligned row. Keep all OCR characters in order.
        symbols = [delimiters.get(_shape(cell), mark) for (_, cell), mark in zip(slots, symbols)]
        marks = Counter(s for s in symbols if s) - Counter(chars)
        if marks.total() != missing:
            return None
        rest = iter(c for c in chars if c not in marks)
        candidate = [s if s in marks else next(rest) for s in symbols]
        check = iter(candidate)
        if not all(c in check for c in chars):
            return None
        chars = candidate
    result = []
    last = slots[0][0] - 1
    bars = {col for (col, _), symbol in zip(slots, symbols) if symbol == '|'}
    for (col, _), mark, char in zip(slots, symbols, chars):
        if mark == '|' and char in 'lI1' and (col - 1 in bars or col + 1 in bars):
            char = '|'
        if mark == '_' and char in '-.':
            char = '_'
        result.append(' ' * (col - last - 1) + char)
        last = col
    return ''.join(result)


def _refine(gray, block, lines):
    fit = _fit(gray, block)
    if fit is None:
        return {}, []
    pitch, edge, bg = fit
    distances = [b.center - a.center for a, b in zip(block, block[1:])]
    step = median(distances)
    if not 1.8 * pitch <= step <= 4.5 * pitch:
        return {}, []
    height, width = gray.shape
    radius = min(1.25 * pitch, .47 * step)
    ink = cv2.absdiff(gray, bg) > 50

    def boundary(col):
        return round(edge + pitch * col)

    def cells(cy, left, right):
        top, bottom = max(0, round(cy - radius)), min(height, round(cy + radius))
        slots = []
        for col in range(left, right):
            x, end = boundary(col), boundary(col + 1)
            if x < 0 or end > width:
                continue
            cell = ink[top:bottom, x:end]
            if np.count_nonzero(cell[:, 1:-1]) >= max(2, pitch * .34):
                slots.append((col, cell))
        return slots

    found, pending, delimiters = [], [], {}
    starts = set()
    for row in block:
        left = round((row.left - edge) / pitch)
        right = round((row.right - edge) / pitch)
        slots = cells(row.center, left - 1, right + 2)
        if not slots:
            continue
        start, end = slots[0][0], slots[-1][0]
        # A misspelling later on the line need not hide its left margin.
        if abs(start - left) <= 1:
            starts.add(start)
        text = _restore(row.text, slots, pitch, {})
        if not text:
            pending.append((row, slots))
            continue
        found.append((row, start, end, text))
        for char, (_, cell) in zip(text.replace(' ', ''), slots):
            if char in '()[]':
                shape = _shape(cell)
                if delimiters.setdefault(shape, char) != char:
                    delimiters[shape] = None

    # Use only independently aligned rows as references. A recovered
    # delimiter cannot serve as another row's evidence.
    for row, slots in pending:
        text = _restore(row.text, slots, pitch, delimiters)
        if text:
            found.append((row, slots[0][0], slots[-1][0], text))
    if len(found) < 2 or len(found) < len(block) * .6:
        return {}, []

    stops = starts | {start for _, start, _, _ in found}
    origin = min(stops)
    changes, extras = {}, []
    for row, start, end, text in found:
        box = [max(0, boundary(start)) / width, row.top / height,
               min(width, boundary(end + 1)) / width, row.bottom / height]
        first, *rest = row.sources
        changes[first] = dict(lines[first], text=' ' * (start - origin) + text, box=box,
                              confidence=min(lines[i]['confidence'] for i in row.sources))
        changes.update(dict.fromkeys(rest))

    # Check missing rows and the next few baselines. Short closing braces are
    # often absent from text detection entirely, especially beside a gutter.
    right = max(end for _, _, end, _ in found) + 1
    for i, row in enumerate(block):
        for offset in range(1, 4):
            cy = row.center + offset * step
            if cy >= height or (i + 1 < len(block) and cy >= block[i + 1].center - .5 * step):
                break
            slots = cells(cy, origin, right)
            if len(slots) != 1 or slots[0][0] not in stops:
                break
            col, cell = slots[0]
            symbol = _symbol(cell, pitch)
            if symbol not in ('{', '}'):
                break
            x, y = boundary(col) / width, cy / height
            end = boundary(col + 1) / width
            if any(l < end and r > x and t < y < b for l, t, r, b in (line['box'] for line in lines)):
                break
            box = [x, max(0, (cy - radius) / height), end, min(1, (cy + radius) / height)]
            # This line comes from pixels only; it has no OCR model score.
            extras.append(dict(text=' ' * (col - origin) + symbol, box=box, confidence=0.0))

    # Only suppress a narrow number to the left if several other baselines
    # have ink in that same gutter (one isolated digit may be real content).
    centers = [r.center for r in block] + [height * (l['box'][1] + l['box'][3]) / 2 for l in extras]
    for i, line in enumerate(lines):
        if not line['text'].isdecimal():
            continue
        x, top, right, bottom = (round(a * b) for a, b in zip(line['box'], (width, height) * 2))
        if not pitch < boundary(origin) - right < 8 * pitch:
            continue
        if min(abs((top + bottom) / 2 - cy) for cy in centers) > .3 * step:
            continue
        if sum(ink[max(0, round(cy - pitch)):round(cy + pitch), x:right].any() for cy in centers) >= 3:
            changes[i] = None
    return changes, extras


def recover_code(image, lines):
    if len(lines) < 2:
        return lines
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape
    output = dict(enumerate(lines))
    additions = []
    for block in _blocks(lines, width, height):
        changes, extras = _refine(gray, block, lines)
        output.update(changes)
        additions.extend(extras)
    result = [line for line in output.values() if line] + additions
    if additions:
        result.sort(key=lambda line: line['box'][1] + line['box'][3])
    return result
