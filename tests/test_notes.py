"""A document is a snapshot of matching changes, not a page of search cards."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from tempfile import TemporaryDirectory
from unittest.mock import patch

from screencast import media, notes
from screencast.__main__ import main
from screencast.library import Library
from screencast.subtitles import Cue
from screencast.web import create_app


class NoteTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(tmp.name)

    def index(self, screens, name='lesson.mp4', cues=()):
        # Save exact OCR through the normal indexing callback. The resulting
        # library has no media files: notes must only need the index.
        with self.lib.db() as db:
            vid = db.execute('INSERT INTO videos(name,digest,interval_ms,size) VALUES (?,?,1000,0)',
                             (name, name)).lastrowid

        def decode(path, reader, interval, progress, save):
            for i, lines in enumerate(screens):
                save(i * 1000, [{'text': text} for text in lines], b'image')
            return len(screens) * 1000

        with patch.object(media, 'index', side_effect=decode):
            self.lib.process(vid, None)
        if cues:
            self.lib.set_subtitles(vid, cues)
        return vid

    def document(self, *args, **kwargs):
        return ''.join(self.lib.edit_notes(*args, **kwargs))

    def test_full_matching_block_not_other_changes_or_previews(self):
        self.index([['    limit 10m;', 'anchor', 'other'],
                    ['    limit 100m;', '\tpath /api;', '    }', 'anchor', 'unrelated']],
                   cues=[Cue(1250, 1800, '放宽限制。\nRaise the limit.')])
        doc = self.document('１０Ｍ', direction='removed', language='zh')
        self.assertEqual(doc, '# 变更笔记\n\n匹配移除行 · `１０Ｍ`\n\n## `lesson.mp4` · 录屏 1\n\n'
                              '### 00:00 → 00:01\n\n```diff\n-     limit 10m;\n+     limit 100m;\n'
                              '+ \tpath /api;\n+     }\n```\n\n> **00:01.250** 放宽限制。  \n> Raise the limit.\n')
        self.assertEqual(self.document('10m', direction='added'), '')
        self.assertEqual(self.document('anchor'), '')
        all_edits = self.document(include_subtitles=False)
        self.assertEqual(all_edits.count('### '), 1)
        self.assertEqual(all_edits.count('```diff'), 2)
        self.assertIn('```diff\n- other\n+ unrelated\n```', all_edits)
        self.assertNotIn('Raise', all_edits)

    def test_blank_screen_directions_and_next_unmatched_screen(self):
        self.index([['gone'], [], ['new']], cues=[Cue(2000, 2500, 'next screen')])
        removed = self.document(direction='removed')
        self.assertIn('```diff\n- gone\n```', removed)
        self.assertNotIn('next screen', removed)
        self.assertEqual(self.document('gone').count('> **'), 0)
        added = self.document(direction='added')
        self.assertIn('```diff\n+ new\n```', added)
        self.assertIn('> **00:02** next screen', added)
        self.assertNotIn('gone', added)

    def test_all_pages_recording_scope_and_selected_edit(self):
        first = self.index([[f'v{i}'] for i in range(64)])
        second = self.index([['a'], ['b']], 'two.mp4')
        doc = self.document()
        self.assertEqual(doc.count('### '), 64)
        self.assertLess(doc.index('two.mp4'), doc.index('lesson.mp4'))
        self.assertEqual(doc.count('lesson.mp4'), 1)
        self.assertIn('### 01:02 → 01:03', doc)
        self.assertEqual(self.document(video_id=first).count('### '), 63)
        hit, = self.lib.search('v63', source='changes')[0]
        selected = self.document(frame_id=hit['id'])
        self.assertEqual(selected.count('### '), 1)
        self.assertIn('- v62\n+ v63', selected)
        self.assertEqual(self.document('v60', frame_id=hit['id']), '')
        self.assertEqual(self.document(video_id=second, frame_id=hit['id']), '')
        self.assertTrue(self.lib.retry(first, 1000))
        self.assertEqual(self.document(frame_id=hit['id']), '')

    def test_download_matches_filters_and_selected_frame(self):
        vid = self.index([['first'], ['    old'], ['    new', 'one', 'two']], '课程.mp4',
                         [Cue(2050, 2800, '跟着修改')])
        self.index([['old'], ['different']], 'other.mp4')
        hit, = self.lib.search('old', vid, source='changes', direction='removed')[0]
        client = create_app(self.lib.root, start_worker=False).test_client()
        url = f"/api/notes.md?q=old&video={vid}&direction=removed&frame={hit['id']}&language=zh"
        with client.get(url) as response:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content_type, 'text/markdown; charset=utf-8')
            self.assertEqual(response.headers['Content-Disposition'], 'attachment; filename="screencast-edits.md"')
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
            text = response.get_data(as_text=True)
            self.assertEqual(text, self.document('old', vid, direction='removed', language='zh'))
            self.assertIn('课程.mp4', text)
            self.assertIn('-     old\n+     new\n+ one\n+ two', text)
            self.assertIn('跟着修改', text)
            self.assertNotIn('other.mp4', text)
        with client.get(url + '&subtitles=0') as response:
            self.assertNotIn('跟着修改', response.get_data(as_text=True))
        with client.get(f"/api/notes.md?frame={hit['previous_id']}&direction=removed&q=old") as response:
            self.assertEqual(response.status_code, 404)

    def test_invalid_or_empty_download_never_expands_scope(self):
        self.index([['a'], ['b']])
        client = create_app(self.lib.root, start_worker=False).test_client()
        for params in ['video=abc', 'video=', 'video=0', 'frame=-1', 'frame=9223372036854775808',
                       'video=1&video=2', 'id=1', 'subtitles=yes', 'language=fr', 'direction=both', 'q=' + 'a' * 257]:
            with self.subTest(params=params), client.get('/api/notes.md?' + params) as response:
                self.assertEqual(response.status_code, 400)
                self.assertNotIn('Content-Disposition', response.headers)
        for params in ['q=absent', 'video=999', 'frame=1']:
            with self.subTest(params=params), client.get('/api/notes.md?' + params) as response:
                self.assertEqual(response.status_code, 404)
                self.assertNotIn('Content-Disposition', response.headers)
        self.assertEqual(client.get('/api/notes.md', headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)

    def test_cancelled_download_releases_snapshot(self):
        self.index([['one'], ['two'], ['three']])
        client = create_app(self.lib.root, start_worker=False).test_client()
        with client.get('/api/notes.md', buffered=False) as response:
            self.assertIn(b'one', next(response.response))
            self.lib.set_subtitles(1, [Cue(0, 800, 'updated')])
        with self.lib.db() as db:
            db.execute('PRAGMA busy_timeout = 0')
            self.assertEqual(db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0], 0)

    def test_cli_stdout_file_and_no_overwrite(self):
        vid = self.index([['first'], ['    旧值'], ['    新值']], cues=[Cue(2000, 2400, '改设置')])
        args = ['screencast', '--data', str(self.lib.root), 'notes', '--video', str(vid), '--language', 'zh']
        output = io.TextIOWrapper(io.BytesIO(), encoding='ascii')
        self.addCleanup(output.close)
        with patch('sys.argv', args + ['旧值', '--direction', 'removed']), redirect_stdout(output):
            main()
        self.assertEqual(output.buffer.getvalue().decode('utf-8'),
                         self.document('旧值', vid, direction='removed', language='zh'))
        path = self.lib.root / '笔记.md'
        with patch('sys.argv', args + ['--no-subtitles', '-o', str(path)]):
            main()
        expected = self.document(video_id=vid, language='zh', include_subtitles=False).encode('utf-8')
        self.assertEqual(path.read_bytes(), expected)
        empty = self.lib.root / 'absent.md'
        for extra, error in [(['-o', str(path)], 'already exists'), (['absent', '-o', str(empty)], 'No matching edits')]:
            with patch('sys.argv', args + extra), redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
                main()
            self.assertIn(error, err.getvalue())
        self.assertFalse(empty.exists())
        self.assertEqual(path.read_bytes(), expected)

    def test_one_snapshot_during_subtitle_replacement(self):
        first = self.index([['a'], ['b']], cues=[Cue(0, 1500, 'original')])
        self.index([['c'], ['d']], 'two.mp4')
        sections = self.lib.edit_notes()
        self.addCleanup(sections.close)
        self.assertIn('two.mp4', next(sections))
        self.lib.set_subtitles(first, [Cue(0, 1500, 'replaced')], replace=True)
        self.assertIn('original', ''.join(sections))
        self.assertIn('replaced', self.document())


class FormatTests(unittest.TestCase):
    def test_overlap_end_exclusive_and_two_second_limit(self):
        cues = [Cue(100, 3000, 'outer'), Cue(1000, 1500, 'inner'), Cue(5001, 6000, 'later')]
        rows = [{'ms': ms, 'next_ms': None} for ms in [900, 1000, 1500, 3000, 3001, 6000]]
        self.assertEqual([cue and cue.text for _, cue in notes.with_captions(rows, iter(cues))],
                         ['outer', 'inner', 'outer', None, 'later', None])

    def test_code_and_captions_stay_literal(self):
        title = notes.heading(notes.LABELS['en'], '`a``b`\n# title', 'any')
        self.assertIn('``` `a``b` # title ```', title)
        self.assertIn('``a`b.mp4``', notes.recording(notes.LABELS['en'], 3, 'a`b.mp4'))
        cue = Cue(3600123, 3601000, '<img src="x"> & ![x](file)\n  # header\n1. list\n```')
        doc = notes.edit(3599000, 3600123, [[('added', '```\n<img>')]], cue)
        self.assertIn('### 59:59 → 01:00:00.123', doc)
        self.assertIn('```diff\n+ ```\n+ <img>\n```', doc)
        self.assertIn(r'&lt;img src="x"&gt; &amp; !\[x\](file)', doc)
        self.assertIn(r'>   \# header', doc)
        self.assertIn(r'> 1\. list', doc)
        self.assertIn(r'> \`\`\`', doc)
