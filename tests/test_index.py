import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import av
import numpy as np

from screencast.demo import make_demo
from screencast.library import Library
from screencast.media import changed
from screencast.text import diff_lines, searchable


class IndexTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.library = Library(self.root / 'data')
        self.clip = self.root / 'clip.mp4'
        make_demo(self.clip)

    def add(self, name='clip.mp4'):
        with self.clip.open('rb') as source:
            return self.library.add(source, name)

    def test_import_and_search(self):
        vid, added = self.add('../课件.mp4')
        self.assertTrue(added)
        self.assertEqual(self.add('another.mp4'), (vid, False))
        self.assertEqual(self.library.videos()[0]['name'], '课件.mp4')
        self.assertEqual(self.library.pending(), [vid])
        self.assertEqual(self.library.search('nginx'), ([], False))
        self.library.process(vid, lambda image: [{'text': '测试 ＡＢＣ  nginx.conf'}])
        items, more = self.library.search('测试abc NGINX.')
        self.assertEqual(len(items), 1)
        self.assertFalse(more)
        self.assertEqual(items[0]['ms'], 0)
        self.assertEqual(self.library.search('%'), ([], False))
        self.assertEqual(self.library.search('_'), ([], False))
        self.assertEqual(self.library.search('abc', vid + 1), ([], False))
        self.assertEqual(self.library.videos()[0]['duration_ms'], 12000)
        self.assertEqual(self.library.videos()[0]['state'], 'ready')
        frame_id = items[0]['id']
        self.assertTrue(self.library.image(frame_id).startswith(b'\xff\xd8'))
        self.assertIsNone(self.library.frame(frame_id)['previous'])
        self.assertTrue(self.library.delete(vid))
        self.assertIsNone(self.library.frame(frame_id))
        self.assertFalse(self.library.path(vid).exists())
        self.assertFalse(self.library.delete(vid))

    def test_timestamps_and_pagination(self):
        vid, _ = self.add()
        count = 0

        def reader(_):
            nonlocal count
            count += 1
            return [{'text': f'key_{count}'}]

        self.library.process(vid, reader)
        first, more = self.library.search('key_', limit=2)
        self.assertTrue(more)
        self.assertEqual(first[0]['ms'], 0)
        second, _ = self.library.search('key_', limit=2, offset=2)
        frame = self.library.frame(second[0]['id'])
        self.assertEqual(frame['previous']['id'], first[-1]['id'])
        self.assertGreater(frame['ms'], frame['previous']['ms'])

    def test_invalid_input_and_retry(self):
        for data in [b'not a video', b'#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5,\nfile.m4s\n']:
            with self.assertRaises((av.error.FFmpegError, ValueError)):
                self.library.add(io.BytesIO(data), 'bad.mp4')
        self.assertEqual(self.library.videos(), [])
        vid, _ = self.add()
        with self.assertRaises(ZeroDivisionError):
            self.library.process(vid, lambda _: 1 / 0)
        self.assertEqual(self.library.videos()[0]['state'], 'failed')
        self.assertTrue(self.library.retry(vid, 500))
        self.assertFalse(self.library.retry(vid, 500))
        self.library.process(vid, lambda _: [])
        self.assertEqual(self.library.videos()[0]['state'], 'ready')
        self.assertEqual(self.library.search('nothing'), ([], False))

    def test_restart(self):
        vid, _ = self.add()
        with self.library.db() as db:
            db.execute("UPDATE videos SET state='indexing'")
        self.assertEqual(Library(self.library.root).pending(), [vid])


class TextTests(unittest.TestCase):
    def test_diff(self):
        self.assertEqual(diff_lines(['a', 'port 80'], ['a', 'port 8080']), [
            {'type': 'removed', 'text': 'port 80'}, {'type': 'added', 'text': 'port 8080'}])
        self.assertEqual(searchable('A_B　配置 ：80'), 'a_b配置:80')

    def test_small_but_significant_edit(self):
        old = np.zeros((1080, 1920), dtype=np.uint8)
        new = old.copy()
        self.assertFalse(changed(old, new))
        new[100:105, 101:105] = 220
        self.assertTrue(changed(old, new))
