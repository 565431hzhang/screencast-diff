"""A single-user SQLite library. Each operation owns its connection."""

import hashlib
import json
import sqlite3
import tempfile
from contextlib import contextmanager
from itertools import groupby
from pathlib import Path

from . import media, notes, speech, speech_model, subtitles
from .text import change_blocks, change_summary, change_text, searchable


SOURCES = ('all', 'screen', 'subtitles', 'changes')
DIRECTIONS = ('any', 'added', 'removed')


def positive_id(value):
    """Reject invalid scopes instead of falling back to the whole library."""
    if not (value.isascii() and value.isdecimal()):
        raise ValueError('Expected a numeric recording or frame ID')
    number = int(value)
    if not 0 < number < 2**63:
        raise ValueError('Recording or frame ID out of range')
    return number


class Cancelled(Exception):
    pass


class Library:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript("""
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS videos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL, digest TEXT NOT NULL UNIQUE,
                    state TEXT NOT NULL DEFAULT 'queued',
                    interval_ms INTEGER NOT NULL, progress_ms INTEGER DEFAULT 0,
                    duration_ms INTEGER DEFAULT 0, size INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS frames (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
                    ms INTEGER NOT NULL, lines TEXT NOT NULL, normalized TEXT NOT NULL,
                    image BLOB NOT NULL, UNIQUE(video_id, ms));
                CREATE TABLE IF NOT EXISTS cues (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
                    ms INTEGER NOT NULL, end_ms INTEGER NOT NULL,
                    text TEXT NOT NULL, normalized TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS cues_by_time ON cues(video_id, ms);
                CREATE TABLE IF NOT EXISTS transcriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    video_id INTEGER NOT NULL UNIQUE REFERENCES videos(id) ON DELETE CASCADE,
                    language TEXT NOT NULL, download INTEGER NOT NULL,
                    state TEXT NOT NULL DEFAULT 'queued', percent INTEGER NOT NULL DEFAULT 0,
                    error TEXT);
            """)
            self._ensure_changes(db)

    @staticmethod
    def _save_change(db, frame_id, previous, texts):
        previous_id, before = previous
        removed, added = change_text(before, texts)
        db.execute('INSERT INTO frame_changes(frame_id,previous_id,removed,added) VALUES (?,?,?,?)',
                   (frame_id, previous_id, removed, added))

    @classmethod
    def _ensure_changes(cls, db):
        # Create and backfill atomically. A restart after an interrupted upgrade
        # retries the migration without decoding media or touching frame IDs.
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='frame_changes'").fetchone():
            return
        db.execute('''CREATE TABLE frame_changes (
            frame_id INTEGER PRIMARY KEY REFERENCES frames(id) ON DELETE CASCADE,
            previous_id INTEGER NOT NULL REFERENCES frames(id) ON DELETE CASCADE,
            removed TEXT, added TEXT)''')
        db.execute('CREATE INDEX changes_by_previous ON frame_changes(previous_id)')
        video_id = previous = None
        for row in db.execute('SELECT id,video_id,lines FROM frames ORDER BY video_id,ms'):
            texts = [line['text'] for line in json.loads(row['lines'])]
            if row['video_id'] == video_id:
                cls._save_change(db, row['id'], previous, texts)
            video_id = row['video_id']
            previous = row['id'], texts

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.root / 'library.sqlite', timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA foreign_keys = ON')
            with db:
                yield db
        finally:
            db.close()

    def path(self, video_id):
        return self.root / f'{video_id}.video'

    def add(self, stream, name, interval_ms=1000, *, cues=None):
        """Copy an upload once; deduplicate independently of the supplied filename."""
        if interval_ms not in (500, 1000, 2000, 5000):
            raise ValueError('Invalid interval')
        name = name.replace('\\', '/').split('/')[-1].strip()[:250]
        digest = hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as temp:
            path = Path(temp.name)
        try:
            with path.open('wb') as out:
                while block := stream.read(1024 * 1024):
                    digest.update(block)
                    out.write(block)
            with media.recording(path) as (video, track):
                duration = media.duration_ms(video, track)
            with self.db() as db:
                db.execute('BEGIN IMMEDIATE')
                existing = db.execute('SELECT id FROM videos WHERE digest=?', (digest.hexdigest(),)).fetchone()
                if existing:
                    video_id = existing['id']
                else:
                    video_id = db.execute('''INSERT INTO videos(name, digest, interval_ms, duration_ms, size)
                                             VALUES (?, ?, ?, ?, ?)''',
                                          (name, digest.hexdigest(), interval_ms, duration, path.stat().st_size)).lastrowid
                if cues:
                    self._store_cues(db, video_id, cues, replace=False)
                    db.execute('DELETE FROM transcriptions WHERE video_id=?', (video_id,))
                if not existing:
                    path.replace(self.path(video_id))
            return video_id, not existing
        finally:
            path.unlink(missing_ok=True)

    def videos(self):
        with self.db() as db:
            return [dict(row) for row in db.execute('''
                SELECT videos.id,name,videos.state,interval_ms,progress_ms,duration_ms,size,
                    (SELECT count(*) FROM frames WHERE video_id=videos.id) AS frames,
                    (SELECT count(*) FROM cues WHERE video_id=videos.id) AS subtitles,
                    t.id AS speech_id, t.state AS speech_state, t.error AS speech_error,
                    t.percent AS speech_percent, t.language AS speech_language
                FROM videos LEFT JOIN transcriptions t ON t.video_id=videos.id ORDER BY videos.id DESC''')]

    @staticmethod
    def _store_cues(db, video_id, cues, replace):
        video = db.execute('SELECT duration_ms FROM videos WHERE id=?', (video_id,)).fetchone()
        if not video:
            raise FileNotFoundError('Recording not found')
        if not replace and db.execute('SELECT 1 FROM cues WHERE video_id=? LIMIT 1', (video_id,)).fetchone():
            raise FileExistsError('Recording already has subtitles')
        if video['duration_ms'] and any(c.ms >= video['duration_ms'] for c in cues):
            raise subtitles.OutOfRange('Subtitle starts beyond the end of the recording')
        db.execute('DELETE FROM cues WHERE video_id=?', (video_id,))
        db.executemany('INSERT INTO cues(video_id,ms,end_ms,text,normalized) VALUES (?,?,?,?,?)',
                       ((video_id, c.ms, c.end_ms, c.text, searchable(c.text)) for c in cues))

    def set_subtitles(self, video_id, cues, *, replace=False):
        """Attach a validated track, or clear it with an explicit empty replacement."""
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self._store_cues(db, video_id, cues, replace)
            # A manual change supersedes even an in-flight inference request.
            db.execute('DELETE FROM transcriptions WHERE video_id=?', (video_id,))

    def queue_speech(self, video_id, language='auto', *, download=False):
        if language not in speech.LANGUAGES:
            raise ValueError('Unsupported speech language')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM videos WHERE id=?', (video_id,)).fetchone():
                raise FileNotFoundError('Recording not found')
            if db.execute('SELECT 1 FROM cues WHERE video_id=? LIMIT 1', (video_id,)).fetchone():
                raise FileExistsError('Recording already has subtitles')
            db.execute("DELETE FROM transcriptions WHERE video_id=? AND state='failed'", (video_id,))
            row = db.execute('''INSERT INTO transcriptions(video_id,language,download) VALUES (?,?,?)
                                ON CONFLICT(video_id) DO NOTHING RETURNING id''', (video_id, language, download)).fetchone()
            if not row:
                raise BlockingIOError('Transcription already queued')
            return row['id']

    def pending_speech(self):
        with self.db() as db:
            db.execute("""UPDATE transcriptions SET state='queued',percent=0
                          WHERE state IN ('transcribing','downloading')""")
            return [row[0] for row in db.execute("SELECT id FROM transcriptions WHERE state='queued' ORDER BY id")]

    def cancel_speech(self, video_id, job_id):
        with self.db() as db:
            return bool(db.execute("""DELETE FROM transcriptions WHERE video_id=? AND id=? AND state!='ready'""",
                                   (video_id, job_id)).rowcount)

    def run_speech(self, job_id):
        with self.db() as db:
            job = db.execute("""UPDATE transcriptions SET state='transcribing'
                                WHERE id=? AND state='queued' RETURNING video_id,language,download""", (job_id,)).fetchone()
        if not job:
            return
        video_id = job['video_id']

        def progress(state, percent):
            with self.db() as db:
                if not db.execute('UPDATE transcriptions SET state=?,percent=? WHERE id=?',
                                  (state, percent, job_id)).rowcount:
                    raise Cancelled

        try:
            cues = speech.transcribe(self.path(video_id), self.root, job['language'], job['download'], progress)
            with self.db() as db:
                # Check the job identity and publish the entire track in one transaction.
                # A cancelled job cannot finish over a manual import or a newer job.
                if not db.execute("UPDATE transcriptions SET state='ready',percent=100 WHERE id=?", (job_id,)).rowcount:
                    return
                self._store_cues(db, video_id, cues, replace=False)
            return len(cues)
        except Cancelled:
            return
        except Exception as error:
            code = str(error) if isinstance(error, (speech.SpeechError, speech_model.ModelError)) else 'speechFailed'
            with self.db() as db:
                if not db.execute("UPDATE transcriptions SET state='failed',error=? WHERE id=?", (code, job_id)).rowcount:
                    return
            raise

    def track(self, video_id):
        with self.db() as db:
            return [subtitles.Cue(*row) for row in db.execute('''
                SELECT ms,end_ms,text FROM cues WHERE video_id=? ORDER BY ms,id''', (video_id,))]

    def pending(self):
        with self.db() as db:
            db.execute("UPDATE videos SET state='queued' WHERE state='indexing'")
            return [r[0] for r in db.execute("SELECT id FROM videos WHERE state='queued' ORDER BY id")]

    def retry(self, video_id, interval):
        if interval not in (500, 1000, 2000, 5000):
            raise ValueError('Invalid interval')
        with self.db() as db:
            return bool(db.execute("""UPDATE videos SET state='queued',progress_ms=0,interval_ms=?
                WHERE id=? AND state IN ('failed','ready')""", (interval, video_id)).rowcount)

    def delete(self, video_id):
        with self.db() as db:
            if not db.execute('DELETE FROM videos WHERE id=?', (video_id,)).rowcount:
                return False
            # If Windows is still streaming the file, let the transaction roll
            # back on PermissionError rather than orphaning the video.
            self.path(video_id).unlink(missing_ok=True)
        return True

    def process(self, video_id, reader):
        with self.db() as db:
            job = db.execute("""UPDATE videos SET state='indexing',progress_ms=0
                                WHERE id=? AND state='queued' RETURNING interval_ms""", (video_id,)).fetchone()
            if not job:
                return
            db.execute('DELETE FROM frames WHERE video_id=?', (video_id,))

        def progress(ms, duration):
            with self.db() as db:
                if not db.execute('UPDATE videos SET progress_ms=?,duration_ms=? WHERE id=?',
                                  (ms, duration, video_id)).rowcount:
                    raise Cancelled

        previous = None

        def save(ms, lines, image):
            nonlocal previous
            texts = [line['text'] for line in lines]
            content = '\n'.join(map(searchable, texts))
            with self.db() as db:
                frame_id = db.execute('''INSERT INTO frames (video_id, ms, lines, normalized, image)
                                         VALUES (?, ?, ?, ?, ?)''',
                                      (video_id, ms, json.dumps(lines, ensure_ascii=False), content, image)).lastrowid
                if previous is not None:
                    self._save_change(db, frame_id, previous, texts)
            previous = frame_id, texts

        try:
            duration = media.index(self.path(video_id), reader, job[0], progress, save)
            with self.db() as db:
                db.execute("UPDATE videos SET state='ready', progress_ms=?, duration_ms=? WHERE id=?",
                           (duration, duration, video_id))
        except Cancelled:
            return
        except Exception:
            with self.db() as db:
                db.execute("UPDATE videos SET state='failed' WHERE id=?", (video_id,))
            raise

    @staticmethod
    def _change_rows(db, needle, video_id, direction, *, limit=-1, offset=0, frame_id=None):
        # Keep videos outermost so SQLite can walk the (video_id, ms) index
        # forward per recording, without sorting a whole export of OCR text.
        scope = 'AND v.id=:video' if video_id is not None else ''
        if frame_id is not None:
            scope += ' AND f.id=:frame'
        return db.execute(f'''
            SELECT f.id, f.video_id, v.name, f.ms, c.previous_id, p.ms AS previous_ms,
                p.lines AS old_lines, f.lines AS new_lines,
                (SELECT ms FROM frames WHERE video_id=f.video_id AND ms>f.ms ORDER BY ms LIMIT 1) AS next_ms
            FROM videos v CROSS JOIN frames f ON f.video_id=v.id
            JOIN frame_changes c ON c.frame_id=f.id JOIN frames p ON p.id=c.previous_id
            WHERE v.state!='queued' {scope}
              AND ((:direction != 'removed' AND instr(c.added,:needle)>0)
                OR (:direction != 'added' AND instr(c.removed,:needle)>0))
            ORDER BY v.id DESC,f.ms LIMIT :limit OFFSET :offset''',
            dict(needle=needle, direction=direction, video=video_id, frame=frame_id, limit=limit, offset=offset))

    @staticmethod
    def _texts(row):
        return ([line['text'] for line in json.loads(row[key])] for key in ('old_lines', 'new_lines'))

    def _search_changes(self, needle, video_id, limit, offset, direction):
        with self.db() as db:
            rows = self._change_rows(db, needle, video_id, direction, limit=limit + 1, offset=offset).fetchall()
        items = []
        for row in rows[:limit]:
            before, after = self._texts(row)
            summary = change_summary(before, after, needle, direction)
            hit = {key: row[key] for key in ('id', 'video_id', 'ms', 'previous_id', 'previous_ms')}
            items.append(dict(hit, source='changes', frame_id=hit['id'], end_ms=None, **summary))
        return items, len(rows) > limit

    def edit_notes(self, query='', video_id=None, *, direction='any', frame_id=None,
                   language='en', include_subtitles=True):
        """Yield one Markdown section per matching edit from a single read snapshot."""
        if direction not in DIRECTIONS or language not in notes.LABELS:
            raise ValueError('Unknown direction or language')
        needle = searchable(query)
        labels = notes.LABELS[language]
        prefix = notes.heading(labels, query, direction)
        with self.db() as db:
            db.execute('BEGIN')
            rows = self._change_rows(db, needle, video_id, direction, frame_id=frame_id)
            for (vid, name), edits in groupby(rows, key=lambda row: (row['video_id'], row['name'])):
                prefix += notes.recording(labels, vid, name)
                cues = iter(())
                if include_subtitles:
                    cues = (subtitles.Cue(*row) for row in db.execute('''SELECT ms,end_ms,text FROM cues
                            WHERE video_id=? ORDER BY ms,id''', (vid,)))
                for row, cue in notes.with_captions(edits, cues):
                    before, after = self._texts(row)
                    blocks = change_blocks(before, after, needle, direction)
                    yield prefix + notes.edit(row['previous_ms'], row['ms'], blocks, cue)
                    prefix = '\n'

    def search(self, query='', video_id=None, limit=60, offset=0, *, source='all', direction='any'):
        """Changes are an alternate view of screen frames, separate from the combined timeline."""
        if source not in SOURCES or direction not in DIRECTIONS or (source != 'changes' and direction != 'any'):
            raise ValueError('Unknown search source or change direction')
        needle = searchable(query)
        if source == 'changes':
            return self._search_changes(needle, video_id, limit, offset, direction)
        where = 'instr(normalized, :needle) > 0'
        if video_id is not None:
            where += ' AND video_id=:video'
        # A cue retains its own playback time and identity even if many cues
        # share a still. Reindexing replaces frame IDs, so resolve them live.
        with self.db() as db:
            rows = db.execute(f'''
                WITH hits AS (
                    SELECT id,video_id,ms,'screen' AS source FROM frames
                    WHERE :source != 'subtitles' AND {where}
                      AND video_id NOT IN (SELECT id FROM videos WHERE state='queued')
                    UNION ALL
                    SELECT id,video_id,ms,'subtitles' AS source FROM cues
                    WHERE :source != 'screen' AND {where}
                    ORDER BY video_id DESC,ms,source,id LIMIT :limit OFFSET :offset
                )
                SELECT h.*,f.lines,c.text,c.end_ms,
                    CASE WHEN h.source='screen' THEN h.id
                         WHEN v.state='ready' OR (v.state='indexing' AND v.progress_ms>=h.ms)
                         THEN (SELECT id FROM frames WHERE video_id=h.video_id AND ms<=h.ms
                               ORDER BY ms DESC LIMIT 1) END AS frame_id
                FROM hits h JOIN videos v ON v.id=h.video_id
                LEFT JOIN frames f ON h.source='screen' AND f.id=h.id
                LEFT JOIN cues c ON h.source='subtitles' AND c.id=h.id
                ORDER BY h.video_id DESC,h.ms,h.source,h.id''',
                dict(needle=needle, video=video_id, source=source, limit=limit + 1, offset=offset)).fetchall()
        items = []
        for row in rows[:limit]:
            item = dict(row)
            lines, snippet = item.pop('lines'), item.pop('text')
            match = None
            if lines is not None:
                lines = json.loads(lines)
                match = next((i for i, line in enumerate(lines) if needle in searchable(line['text'])), None)
                snippet = lines[match]['text'] if match is not None else ''
            items.append(dict(item, snippet=snippet, match=match if needle else None))
        return items, len(rows) > limit

    def frame(self, frame_id):
        with self.db() as db:
            row = db.execute('SELECT id,video_id,ms,lines FROM frames WHERE id=?', (frame_id,)).fetchone()
            if not row:
                return None
            item = dict(row)
            item['lines'] = json.loads(item['lines'])
            prior = db.execute('''SELECT id,ms,lines FROM frames WHERE video_id=? AND ms<?
                                  ORDER BY ms DESC LIMIT 1''', (row['video_id'], row['ms'])).fetchone()
            item['previous'] = {**prior, 'lines': json.loads(prior['lines'])} if prior else None
            return item

    def image(self, frame_id):
        with self.db() as db:
            row = db.execute('SELECT image FROM frames WHERE id=?', (frame_id,)).fetchone()
            return row[0] if row else None
