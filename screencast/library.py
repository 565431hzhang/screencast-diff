"""A single-user SQLite library. Each operation owns its connection."""

import hashlib
import json
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path

from . import media
from .text import searchable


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
            """)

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

    def add(self, stream, name, interval_ms=1000):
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
                    return existing['id'], False
                video_id = db.execute('''INSERT INTO videos(name, digest, interval_ms, duration_ms, size)
                                         VALUES (?, ?, ?, ?, ?)''',
                                      (name, digest.hexdigest(), interval_ms, duration, path.stat().st_size)).lastrowid
                path.replace(self.path(video_id))
            return video_id, True
        finally:
            path.unlink(missing_ok=True)

    def videos(self):
        with self.db() as db:
            return [dict(row) for row in db.execute('''
                SELECT id,name,state,interval_ms,progress_ms,duration_ms,size,
                    (SELECT count(*) FROM frames WHERE video_id=videos.id) AS frames
                FROM videos ORDER BY id DESC''')]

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

        def save(ms, lines, image):
            with self.db() as db:
                content = '\n'.join(searchable(line['text']) for line in lines)
                db.execute('''INSERT INTO frames (video_id, ms, lines, normalized, image)
                              VALUES (?, ?, ?, ?, ?)''',
                           (video_id, ms, json.dumps(lines, ensure_ascii=False), content, image))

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

    def search(self, query='', video_id=None, limit=60, offset=0):
        needle = searchable(query)
        params = [needle]
        # Queued recordings can still have hits from the previous index.
        # The worker clears them atomically when it starts the new one.
        where = "video_id NOT IN (SELECT id FROM videos WHERE state='queued') AND instr(normalized, ?) > 0"
        if video_id is not None:
            where += ' AND video_id=?'
            params.append(video_id)
        with self.db() as db:
            rows = db.execute(f'''SELECT id,video_id,ms,lines FROM frames WHERE {where}
                                  ORDER BY video_id DESC,ms LIMIT ? OFFSET ?''',
                              (*params, limit + 1, offset)).fetchall()
        items = []
        for row in rows[:limit]:
            lines = json.loads(row['lines'])
            match = next((i for i, line in enumerate(lines) if needle in searchable(line['text'])), None)
            items.append({'id': row['id'], 'video_id': row['video_id'], 'ms': row['ms'],
                          'snippet': lines[match]['text'] if match is not None else '',
                          'match': match if needle else None})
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
