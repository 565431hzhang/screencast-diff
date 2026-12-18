"""Changes are transitions between stored screens, not hits on every visible line."""

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from screencast import media
from screencast.__main__ import main
from screencast.demo import make_demo
from screencast.library import Library
from screencast.subtitles import Cue
from screencast.web import create_app


class ChangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with TemporaryDirectory() as tmp:
            clip = Path(tmp) / 'lesson.mp4'
            make_demo(clip)
            cls.video = clip.read_bytes()

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lib = Library(tmp.name)
        self.vid, _ = self.lib.add(io.BytesIO(self.video), 'lesson.mp4')

    def index(self, screens, video=None):
        # Supply exact OCR rows to the production save callback, including
        # repeated text, blank screens and multiple edits per transition.
        def decode(path, reader, interval, progress, save):
            for i, lines in enumerate(screens):
                save(i * 500, [{'text': line} for line in lines], b'image')
            return 12000
        with patch.object(media, 'index', side_effect=decode):
            self.lib.process(video or self.vid, None)

    def changes(self, query='', direction='any', **kwargs):
        return self.lib.search(query, source='changes', direction=direction, **kwargs)[0]

    def test_old_and_new_values_share_a_transition(self):
        self.index([['port 80', 'keep'], ['port 443', 'keep'], ['port 443', 'keep', 'new']])
        self.lib.set_subtitles(self.vid, [Cue(500, 1200, 'port 443')])
        hit, = self.changes('ＰＯＲＴ')
        self.assertEqual((hit['previous_ms'], hit['ms'], hit['source']), (0, 500, 'changes'))
        self.assertEqual((hit['match'], hit['before_match'], hit['matches']), (0, 0, [0, 1]))
        self.assertEqual(hit['previous_id'], self.lib.frame(hit['frame_id'])['previous']['id'])
        old, = self.changes('80', 'removed')
        self.assertEqual((old['id'], old['snippet'], old['match']), (hit['id'], 'port 80', None))
        self.assertEqual(old['preview'], [{'type': 'removed', 'text': 'port 80', 'matched': True},
                                          {'type': 'added', 'text': 'port 443', 'matched': False}])
        self.assertEqual(self.changes('443', 'added')[0]['id'], hit['id'])
        self.assertEqual(self.changes('443', 'removed'), [])
        self.assertEqual(self.changes('keep'), [])
        self.assertEqual([r['source'] for r in self.lib.search('443')[0]], ['screen', 'subtitles', 'screen'])

    def test_blank_screen_and_direction_without_query(self):
        self.index([['only'], [], ['only'], ['only', 'end']])
        self.assertEqual([h['ms'] for h in self.changes()], [500, 1000, 1500])
        self.assertEqual([h['ms'] for h in self.changes(direction='added')], [1000, 1500])
        hit, = self.changes(direction='removed')
        self.assertEqual((hit['ms'], hit['snippet'], hit['match']), (500, 'only', None))
        self.assertEqual(self.lib.frame(hit['id'])['lines'], [])
        self.assertEqual(self.changes('onlyend'), [])

    def test_match_indices_preserve_duplicate_rows_and_separate_edits(self):
        self.index([['key', 'same', 'key', 'anchor', 'old'],
                    ['key', 'same', 'new', 'anchor', '  配置_Ａ 50%', 'more']])
        removed, = self.changes('key')
        self.assertEqual((removed['before_match'], removed['match']), (2, None))
        hit, = self.changes('配 置_a50%')
        self.assertEqual((hit['matches'], hit['match'], hit['before_match']), ([3], 4, None))
        self.assertEqual(hit['preview'], [{'type': 'added', 'text': '  配置_Ａ 50%', 'matched': True}])
        self.assertEqual(self.changes('50%more'), [])
        self.assertEqual(self.changes('配置%'), [])
        self.assertEqual(self.changes('anchor'), [])
        self.assertEqual(len(self.changes()), 1)

    def test_paging_scope_and_reindex(self):
        self.index([['A'], ['B'], ['C']])
        other, _ = self.lib.add(io.BytesIO(self.video + b'\0\0\0\x08free'), 'second.mp4')
        self.index([['D'], ['E'], ['F']], other)
        first, more = self.lib.search(source='changes', limit=2)
        self.assertTrue(more)
        self.assertEqual([(h['video_id'], h['ms']) for h in first], [(other, 500), (other, 1000)])
        second, more = self.lib.search(source='changes', limit=2, offset=2)
        self.assertFalse(more)
        self.assertEqual(second, self.changes(video_id=self.vid))
        self.assertTrue(self.lib.retry(self.vid, 500))
        self.assertEqual(self.changes(), first)
        self.index([['X'], ['Y']])
        fresh, = self.changes(video_id=self.vid)
        self.assertGreater(fresh['id'], second[-1]['id'])
        self.assertEqual(self.changes('A'), [])
        self.assertTrue(self.lib.delete(other))
        self.assertEqual(self.changes(), [fresh])
        with self.lib.db() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM frame_changes').fetchone()[0], 1)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_upgrade_uses_only_existing_frame_text_once(self):
        self.index([['alpha'], ['beta'], [], ['gamma']])
        previous, screens = self.changes(), self.lib.search()
        with self.lib.db() as db:
            db.execute('DROP TABLE frame_changes')
        with patch.object(media, 'recording', side_effect=AssertionError('unexpected video read')):
            self.lib = Library(self.lib.root)
        self.assertEqual(self.changes(), previous)
        self.assertEqual(self.lib.search(), screens)
        with patch('screencast.library.change_text', side_effect=AssertionError('repeated migration')):
            Library(self.lib.root)

    def test_interrupted_upgrade_rolls_back_and_retries(self):
        self.index([['one'], ['two'], ['three']])
        expected = self.changes()
        with self.lib.db() as db:
            db.execute('DROP TABLE frame_changes')
        # Interrupt after inserting one transition. Table creation must roll back too.
        with patch('screencast.library.change_text', side_effect=[('one', 'two'), OSError('interrupted')]):
            with self.assertRaisesRegex(OSError, 'interrupted'):
                Library(self.lib.root)
        with self.lib.db() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_schema WHERE name='frame_changes'").fetchone())
        self.lib = Library(self.lib.root)
        self.assertEqual(self.changes(), expected)

    def test_short_http_preview_keeps_all_matches_in_detail_and_cli(self):
        self.index([['old'], ['  new A', '  new B', '  new C']])
        client = create_app(self.lib.root, start_worker=False).test_client()
        hit, = client.get('/api/search?source=changes&q=new').json['items']
        self.assertEqual([row['text'] for row in hit['preview']], ['  new A', '  new B'])
        detail = client.get(f"/api/frames/{hit['frame_id']}").json
        self.assertEqual([detail['diff'][i]['text'] for i in hit['matches']], ['  new A', '  new B', '  new C'])
        args = ['screencast', '--data', str(self.lib.root), 'search', '--source', 'changes']
        output = io.StringIO()
        with patch('sys.argv', args), redirect_stdout(output):
            main()
        self.assertEqual(output.getvalue().splitlines(), [
            'lesson.mp4\t0.000s -> 0.500s', '- old', '+   new A', '+   new B', '+   new C'])

    def test_http_filters_and_invalid_combinations(self):
        self.index([['listen 80'], ['listen 443']])
        client = create_app(self.lib.root, start_worker=False).test_client()
        for url in ['?source=changes&direction=other', '?source=screen&direction=added', '?direction=removed']:
            self.assertEqual(client.get('/api/search' + url).status_code, 400)
        result = client.get('/api/search?source=changes&direction=removed&q=80').json
        self.assertFalse(result['more'])
        hit, = result['items']
        detail = client.get(f"/api/frames/{hit['frame_id']}").json
        self.assertEqual(detail['previous']['id'], hit['previous_id'])
        self.assertNotIn('lines', detail['previous'])
        both = client.get(f"/api/frames/{hit['frame_id']}?include_previous=1").json
        self.assertEqual(both['previous']['lines'][hit['before_match']]['text'], 'listen 80')
        self.assertEqual(both['lines'][0]['text'], 'listen 443')
        self.assertEqual(detail['diff'][hit['matches'][0]], {'type': 'removed', 'text': 'listen 80'})
        self.assertEqual(client.get('/api/search?source=changes&direction=added&q=80').json['items'], [])
