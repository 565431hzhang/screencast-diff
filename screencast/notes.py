"""Align edits and captions on the recording clock and render portable Markdown."""

import re
from html import escape


LABELS = {
    'en': {'title': 'Edit notes', 'video': 'Recording', 'any': 'All edits',
           'added': 'Added lines', 'removed': 'Removed lines'},
    'zh': {'title': '变更笔记', 'video': '录屏', 'any': '全部变更',
           'added': '匹配新增行', 'removed': '匹配移除行'},
}


def with_captions(rows, cues):
    """Walk two sorted streams once, keeping the latest still-active cue."""
    upcoming = next(cues, None)
    active = []
    for row in rows:
        ms = row['ms']
        while upcoming and upcoming.ms <= ms:
            # An older overlapping cue only matters if it outlasts this one.
            while active and active[-1].end_ms <= upcoming.end_ms:
                active.pop()
            active.append(upcoming)
            upcoming = next(cues, None)
        while active and active[-1].end_ms <= ms:
            active.pop()
        cue = active[-1] if active else None
        # A speaker may explain the edit a little later. Stop at the next
        # indexed screen, including screens excluded by the search filter.
        if not cue and upcoming and upcoming.ms <= ms + 2000:
            if row['next_ms'] is None or upcoming.ms < row['next_ms']:
                cue = upcoming
        yield row, cue


def _clock(ms):
    seconds, fraction = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return (f'{hours:02}:' if hours else '') + f'{minutes:02}:{seconds:02}' + (f'.{fraction:03}' if fraction else '')


def _inline(value):
    # Keep file names and queries literal, even with newlines or embedded ticks.
    value = ' '.join(value.splitlines())
    ticks = '`' * (1 + max((len(run) for run in re.findall('`+', value)), default=0))
    if value.startswith('`') or value.endswith('`'):
        value = f' {value} '
    return ticks + value + ticks


def _quote(cue):
    # Captions can contain code, HTML or Markdown image syntax. Quote every
    # physical line, with hard breaks for bilingual cues.
    text = escape(cue.text, quote=False)
    text = re.sub(r'([\\`*_\[\]~|$])', r'\\\1', text)
    text = re.sub(r'(?m)^([ \t]*)([#\-+=])', r'\1\\\2', text)
    lines = [re.sub(r'^(\s*\d{1,9})([.)])', r'\1\\\2', line) for line in text.splitlines()]
    return f'> **{_clock(cue.ms)}** ' + '  \n> '.join(lines)


def heading(labels, query, direction):
    topic = ' · ' + _inline(query) if query.strip() else ''
    return f"# {labels['title']}\n\n{labels[direction]}{topic}\n\n"


def recording(labels, video_id, name):
    return f"## {_inline(name)} · {labels['video']} {video_id}\n\n"


def edit(previous_ms, ms, blocks, cue):
    sections = [f'### {_clock(previous_ms)} → {_clock(ms)}']
    for block in blocks:
        lines = []
        for side, text in block:
            prefix = '+ ' if side == 'added' else '- '
            # Prefix every line so embedded backticks cannot close the fence.
            lines.extend(prefix + line for line in text.splitlines() or [''])
        sections.append('```diff\n' + '\n'.join(lines) + '\n```')
    if cue:
        sections.append(_quote(cue))
    return '\n\n'.join(sections) + '\n'
