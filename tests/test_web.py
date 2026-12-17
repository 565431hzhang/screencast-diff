import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from screencast.demo import make_demo
from screencast.library import Library
from screencast.web import create_app

HEADERS = {'X-Screencast-Diff': '1'}


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with TemporaryDirectory() as root:
            clip = Path(root) / 'sample.mp4'
            make_demo(clip)
            cls.movie = clip.read_bytes()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.library = Library(temp.name)
        self.app = create_app(temp.name, start_worker=False)
        self.app.testing = True
        self.client = self.app.test_client()

    def upload(self, data, name, interval=1000):
        return self.client.post('/api/videos', headers=HEADERS,
                                data={'file': (io.BytesIO(data), name), 'interval': str(interval)})

    def test_upload_media_and_delete(self):
        response = self.upload(self.movie, '../../样片.mp4')
        self.assertEqual(response.status_code, 202)
        vid = response.json['id']
        self.assertFalse(self.upload(self.movie, 'new.mp4').json['added'])
        self.assertEqual(self.client.get('/api/videos').json['videos'][0]['name'], '样片.mp4')
        url = f'/api/videos/{vid}'
        with self.client.get(url + '/media', headers={'Range': 'bytes=5-42'}) as clip:
            self.assertEqual(clip.status_code, 206)
            self.assertEqual(clip.data, self.movie[5:43])
            self.assertEqual(clip.mimetype, 'video/mp4')
        self.assertEqual(self.client.delete(url, headers=HEADERS).status_code, 204)
        self.assertEqual(self.client.get(url + '/media').status_code, 404)
        self.assertEqual(self.client.get('/api/videos').json['videos'], [])

    def test_input_limits(self):
        self.assertEqual(self.client.post('/api/demo').status_code, 403)
        self.assertEqual(self.client.get('/api/videos', headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)
        self.assertEqual(self.upload(b'123', 'test.mp4').status_code, 422)
        self.assertEqual(self.upload(b'123', 'test.xyz').status_code, 415)
        self.assertEqual(self.upload(self.movie, 'clip.mp4', 1).status_code, 422)
        self.assertEqual(self.client.get('/api/search?offset=-5').status_code, 400)
        self.assertEqual(self.client.get('/api/frames/100/image').status_code, 404)
        self.assertEqual(self.client.get('/api/videos').json['videos'], [])

    def test_search_and_compare(self):
        vid = self.upload(self.movie, 'clip.mp4').json['id']
        count = 0

        def read(_):
            nonlocal count
            count += 1
            return [{'text': f'监听端口 {count}', 'box': [0, 0, .5, .5], 'confidence': .99}]

        self.library.process(vid, read)
        hits = self.client.get('/api/search', query_string={'q': '端口2', 'video': vid}).json['items']
        self.assertEqual(len(hits), 1)
        url = f"/api/frames/{hits[0]['id']}"
        detail = self.client.get(url).json
        self.assertEqual(detail['previous']['ms'], 0)
        self.assertEqual([line['text'] for line in detail['diff']], ['监听端口 1', '监听端口 2'])
        self.assertEqual(self.client.get(url + '/image').mimetype, 'image/jpeg')
        retry = f'/api/videos/{vid}/reindex'
        self.assertEqual(self.client.post(retry, headers=HEADERS, data={'interval': '500'}).status_code, 202)
        self.assertEqual(self.client.post(retry, headers=HEADERS).status_code, 409)
        # Reindex is queued but the worker hasn't discarded the old frames yet.
        self.assertEqual(self.client.get('/api/search').json['items'], [])
        self.assertEqual(self.library.pending(), [vid])
        self.library.process(vid, read)
        fresh = self.client.get('/api/search').json['items']
        self.assertTrue(fresh)
        self.assertNotIn(hits[0]['id'], [row['id'] for row in fresh])

    def test_demo_and_assets(self):
        for path in ['/', '/static/ui.js', '/static/app.js', '/static/style.css', '/static/mark.svg']:
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn("default-src 'self'", response.headers['Content-Security-Policy'])
        self.assertEqual(self.client.post('/api/demo', headers=HEADERS).status_code, 202)
        self.assertEqual(self.client.post('/api/demo', headers=HEADERS).status_code, 200)
