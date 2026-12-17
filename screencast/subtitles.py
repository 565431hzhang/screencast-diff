"""Parse a local SRT or WebVTT track into timed plain text."""

import re
from html import escape, unescape
from typing import NamedTuple


MAX_BYTES = 2 * 1024 * 1024
MAX_CUES = 50_000
STAMP = r'(?:[0-9]{1,6}:)?[0-5][0-9]:[0-5][0-9][.,][0-9]{3}'
TIMING = re.compile(rf'({STAMP})[ \t]+-->[ \t]+({STAMP})(?:[ \t]+.*)?')
# Strip subtitle formatting, not arbitrary angle brackets in a code example.
MARKUP = re.compile(rf'</?(?:b|u|i|ruby|rt|c|v|lang|font)(?:[. \t][^<>\n]*)?>|<{STAMP}>', re.I)


class OutOfRange(ValueError):
    pass


class Cue(NamedTuple):
    ms: int
    end_ms: int
    text: str


def _ms(stamp):
    *hours, minutes, seconds = stamp[:-4].split(':')
    total = (int(hours[0]) if hours else 0) * 3600 + int(minutes) * 60 + int(seconds)
    return total * 1000 + int(stamp[-3:])


def parse(data):
    """Validate the whole file before the library can replace an existing track."""
    if len(data) > MAX_BYTES:
        raise ValueError('Subtitle file exceeds 2 MiB')
    text = data.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n').strip()
    if not text or '\x00' in text:
        raise ValueError('Empty or binary subtitle file')
    blocks = re.split(r'\n[ \t]*\n', text)
    vtt = bool(re.match(r'WEBVTT(?:[ \t\n]|$)', text))
    if vtt:
        if '-->' in blocks[0]:
            raise ValueError('Expected a blank line after the WebVTT header')
        blocks = blocks[1:]
    cues = []
    for block in blocks:
        lines = block.strip().split('\n')
        if not lines[0]:
            continue
        if vtt and re.match(r'^(?:NOTE|STYLE|REGION)(?:[ \t]|$)', lines[0]):
            continue
        # SRT numbers and WebVTT cue identifiers are optional.
        offset = int('-->' not in lines[0] and (vtt or lines[0].isdecimal()))
        timing = TIMING.fullmatch(lines[offset].strip()) if offset < len(lines) else None
        if not timing:
            raise ValueError('Invalid subtitle timing')
        start, end = map(_ms, timing.groups())
        payload = lines[offset + 1:]
        body = '\n'.join(payload)
        # A second timing line signals a missing separator. Arrows in code are text.
        if end <= start or len(body) > 8192 or any(TIMING.fullmatch(line.strip()) for line in payload):
            raise ValueError('Invalid subtitle cue')
        body = unescape(MARKUP.sub('', body)).strip()
        if not body or len(cues) >= MAX_CUES:
            raise ValueError('Empty cue or too many subtitles')
        cues.append(Cue(start, end, body))
    if not cues:
        raise ValueError('No subtitles found')
    return cues


def _stamp(ms):
    seconds, fraction = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours:02}:{minutes:02}:{seconds:02}.{fraction:03}'


def webvtt(cues):
    """Serve both input formats as a plain-text track for native video controls."""
    return 'WEBVTT\n\n' + ''.join(
        f'{_stamp(c.ms)} --> {_stamp(c.end_ms)}\n{escape(c.text, quote=False)}\n\n'
        for c in cues)
