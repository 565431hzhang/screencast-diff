"""Exercise the full decoder and bundled model, not a mock OCR result."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from screencast.demo import make_demo
from screencast.library import Library
from screencast.media import ScreenReader


class RealOCRTest(unittest.TestCase):
    def test_find_config_changes(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'demo.mp4'
            make_demo(path)
            library = Library(Path(tmp) / 'data')
            with path.open('rb') as source:
                video_id, _ = library.add(source, path.name)
            library.process(video_id, ScreenReader())
            hits, _ = library.search('client_max_body_size')
            self.assertTrue(any(h['ms'] < 3000 for h in hits), hits)
            self.assertTrue(any(h['ms'] >= 6000 and '100' in h['snippet'] for h in hits), hits)

            frame = library.frame(hits[0]['id'])
            text = [line['text'] for line in frame['lines']]
            self.assertTrue(hits[0]['snippet'].startswith('    client_max_body_size'), text)
            self.assertTrue(any(line.startswith('        proxy_pass') for line in text), text)
            self.assertEqual(text[-2:], ['    }', '}'])
            self.assertNotIn('8', text)
            braces, _ = library.search('}')
            self.assertEqual(braces[0]['snippet'], '    }')

            # The last scene edits the timeout, not the still-visible limit.
            edits, _ = library.search('client_max_body_size', source='changes')
            self.assertEqual([row['ms'] for row in edits], [3000, 6000])
            self.assertEqual(edits[-1]['previous_ms'], 3000)
            self.assertIn('100', edits[-1]['preview'][-1]['text'])
