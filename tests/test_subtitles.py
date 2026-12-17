"""Subtitle parsing, lossless storage, and positions on a mixed timeline."""

import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from screencast import subtitles
from screencast.demo import make_demo
from screencast.library import Library
from screencast.subtitles import Cue, parse, webvtt


class SubtitleTests(unittest.TestCase):
    def test_srt_bom_crlf_and_multiline(self):
        content = '﻿1\r\n01:02:03,004 --> 01:02:04,900\r\n<i>设置</i>\r\nA &amp; B\r\n'
        self.assertEqual(parse(content.encode()), [Cue(3723004, 3724900, '设置\nA & B')])

    def test_webvtt_metadata_voice_and_code(self):
        content = '''WEBVTT example
Kind: captions

NOTE a comment
skip this

STYLE
::cue { color: blue; }

intro
00:03.250 --> 00:05.100 align:start position:20%
<v Teacher><c.code>list&lt;T&gt;</c> &amp; <00:04.100>value_1</v>

00:00:04.500 --> 00:00:06.250
if (x < y && y > 0) { }'''
        cues = parse(content.encode())
        self.assertEqual(cues, [Cue(3250, 5100, 'list<T> & value_1'), Cue(4500, 6250, 'if (x < y && y > 0) { }')])
        output = webvtt(cues)
        self.assertIn('00:00:03.250 --> 00:00:05.100', output)
        self.assertIn('list&lt;T&gt; &amp; value_1', output)
        self.assertEqual(parse(output.encode()), cues)

    def test_srt_preserves_arrows_in_technical_text(self):
        cues = parse(b'1\n00:00:00,500 --> 00:00:02,100\nclient --> proxy\nproxy --> server')
        self.assertEqual(cues, [Cue(500, 2100, 'client --> proxy\nproxy --> server')])
        self.assertIn('client --&gt; proxy', webvtt(cues))
        self.assertEqual(parse(webvtt(cues).encode()), cues)

    def test_reject_incomplete_and_invalid_tracks(self):
        for bad in [b'', b'\xff', b'WEBVTT\n\nNOTE no cues', b'00:01.000 --> 00:00.999\nreversed',
                    b'00:01.000 --> 00:01.000\nzero', b'00:99.100 --> 00:03.200\ninvalid',
                    b'1\n00:00:01,000 --> 00:00:02,000\n', b'00:01.000 --> 00:02.000\na\n\nbroken',
                    b'00:01.000 --> 00:02.000\na\n00:03.000 --> 00:04.000\nb', b'1\n\x00bad']:
            with self.subTest(data=bad), self.assertRaises(ValueError):
                parse(bad)
        with self.assertRaises(ValueError):
            parse(b'x' * (subtitles.MAX_BYTES + 1))


class TimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'video.mp4'
            make_demo(path)
            cls.movie = path.read_bytes()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.library = Library(temp.name)
        self.vid, _ = self.library.add(io.BytesIO(self.movie), 'sample.mp4')

    def test_order_pagination_and_shared_still(self):
        cues = [Cue(6500, 7500, 'ＡＢＣ_1'), Cue(6800, 7200, 'abc_1 again'),
                Cue(6000, 6700, 'abc_1'), Cue(6500, 7000, 'ABC_1\nother')]
        self.library.set_subtitles(self.vid, cues)
        number = iter(range(10))
        self.library.process(self.vid, lambda _: [{'text': f'abc_1 {next(number)}'}])
        screen, _ = self.library.search('abc_1', source='screen')
        at_six = next(s for s in screen if s['ms'] == 6000)
        hits, more = self.library.search('ABC _1', self.vid, limit=3, offset=2)
        self.assertTrue(more)
        self.assertEqual([(h['source'], h['ms']) for h in hits],
                         [('screen', 6000), ('subtitles', 6000), ('subtitles', 6500)])
        self.assertEqual(hits[0]['match'], 0)
        self.assertIsNone(hits[1]['match'])
        self.assertEqual(hits[2]['snippet'], 'ＡＢＣ_1')
        second, more = self.library.search('abc_1', limit=3, offset=5)
        self.assertFalse(more)
        self.assertEqual([h['ms'] for h in second], [6500, 6800, 9000])
        self.assertEqual(second[0]['snippet'], 'ABC_1\nother')
        for cue in hits[1:] + second[:2]:
            self.assertEqual(cue['frame_id'], at_six['id'])
        self.assertEqual(self.library.search('abc_1', self.vid + 1), ([], False))
        self.assertEqual(self.library.search('abc%1'), ([], False))

    def test_cues_survive_reindex_and_follow_video_deletion(self):
        cue = Cue(3250, 4750, 'note')
        self.library.set_subtitles(self.vid, [cue])
        def hit():
            return self.library.search('note', source='subtitles')[0][0]
        self.assertIsNone(hit()['frame_id'])
        self.library.process(self.vid, lambda _: [{'text': 'static'}])
        initial = hit()
        self.assertEqual(self.library.frame(initial['frame_id'])['ms'], 0)
        self.assertTrue(self.library.retry(self.vid, 1000))
        self.assertIsNone(hit()['frame_id'])
        self.library.process(self.vid, lambda _: [])
        self.assertEqual(hit()['id'], initial['id'])
        self.assertNotEqual(hit()['frame_id'], initial['frame_id'])
        self.assertEqual(self.library.track(self.vid), [cue])
        self.assertTrue(self.library.delete(self.vid))
        self.assertEqual(self.library.track(self.vid), [])
        self.assertEqual(self.library.search('note'), ([], False))

    def test_legacy_library_gains_subtitles_without_reindex(self):
        self.library.process(self.vid, lambda _: [{'text': 'old frame'}])
        before = self.library.search('old')
        with self.library.db() as db:
            db.execute('DROP TABLE cues')
        reopened = Library(self.library.root)
        self.assertEqual(reopened.search('old'), before)
        self.assertEqual(reopened.videos()[0]['subtitles'], 0)
        reopened.set_subtitles(self.vid, [Cue(1000, 2100, 'new narration')])
        self.assertEqual(reopened.search('new')[0][0]['frame_id'], before[0][0]['id'])
