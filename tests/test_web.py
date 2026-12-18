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

    def test_import_subtitles_and_serve_native_captions(self):
        track = b'1\n00:00:06,500 --> 00:00:08,950\n<i>Upload</i> limit &amp; list&lt;T&gt;'
        def upload(data):
            return self.client.post('/api/videos', headers=HEADERS, data={
                'file': (io.BytesIO(self.movie), 'lesson.mp4'), 'subtitles': (io.BytesIO(data), 'lesson.srt')})
        self.assertEqual(upload(track.replace(b'06,500', b'12,500').replace(b'08,950', b'13,950')).status_code, 422)
        self.assertEqual(self.library.videos(), [])
        self.assertEqual(list(self.library.root.glob('*.video')), [])
        response = upload(track)
        self.assertEqual(response.status_code, 202)
        vid = response.json['id']
        self.assertEqual(upload(track).status_code, 409)
        self.assertEqual(self.library.videos()[0]['subtitles'], 1)
        self.assertEqual(self.client.get('/api/search?source=screen').json['items'], [])
        self.assertEqual(self.client.get('/api/search?source=invalid').status_code, 400)
        hit, = self.client.get('/api/search?q=uploadlimit&source=subtitles').json['items']
        self.assertEqual((hit['ms'], hit['end_ms'], hit['snippet']), (6500, 8950, 'Upload limit & list<T>'))
        self.assertIsNone(hit['frame_id'])
        vtt = self.client.get(f'/api/videos/{vid}/subtitles.vtt')
        self.assertEqual(vtt.mimetype, 'text/vtt')
        self.assertIn(b'Upload limit &amp; list&lt;T&gt;', vtt.data)

    def test_replace_subtitles_is_atomic(self):
        vid = self.upload(self.movie, 'old.mp4').json['id']
        url = f'/api/videos/{vid}/subtitles'
        def attach(data, name='track.vtt', replace='1'):
            return self.client.post(url, headers=HEADERS, data={
                'subtitles': (io.BytesIO(data), name), 'replace': replace})
        original = b'WEBVTT\n\n00:01.100 --> 00:03.500\noriginal'
        self.assertEqual(attach(original, replace='0').status_code, 200)
        self.assertEqual(attach(original, 'file.txt').status_code, 415)
        # Werkzeug spools large multipart test requests to a temporary file.
        with attach(b'x' * (2 * 1024**2 + 1)) as response, response.request.input_stream:
            self.assertEqual(response.status_code, 413)
            self.assertEqual(response.json['error'], 'largeSubtitles')
        self.assertEqual(attach(original + b'\n\nbroken').json['error'], 'badSubtitles')
        self.assertEqual(attach(b'00:12.000 --> 00:13.000\ninvalid').json['error'], 'subtitleTime')
        self.assertEqual(self.library.track(vid)[0].text, 'original')
        self.assertEqual(attach(original.replace(b'original', b'replaced')).json['subtitles'], 1)
        self.assertEqual(self.library.track(vid)[0].text, 'replaced')
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.assertEqual(self.client.delete(url, headers=HEADERS).status_code, 200)
        self.assertEqual(self.client.get(url + '.vtt').status_code, 404)
        self.assertEqual(self.client.delete('/api/videos/999/subtitles', headers=HEADERS).status_code, 404)
        self.assertEqual(self.library.videos()[0]['subtitles'], 0)

    def test_demo_and_assets(self):
        for path in ['/', '/static/ui.js', '/static/selection.js', '/static/app.js', '/static/style.css', '/static/mark.svg']:
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn("default-src 'self'", response.headers['Content-Security-Policy'])
        self.assertEqual(self.client.post('/api/demo', headers=HEADERS).status_code, 202)
        self.assertEqual(self.client.post('/api/demo', headers=HEADERS).status_code, 200)
        hits = self.client.get('/api/search', query_string={'q': '上传限制'}).json['items']
        self.assertEqual([(h['source'], h['ms']) for h in hits], [('subtitles', 6500)])
        vid = hits[0]['video_id']
        url = f'/api/videos/{vid}/subtitles'
        custom = b'00:00.500 --> 00:01.500\ncustom demo text'
        response = self.client.post(url, headers=HEADERS, data={
            'subtitles': (io.BytesIO(custom), 'custom.srt'), 'replace': '1'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.post('/api/demo', headers=HEADERS).json['id'], vid)
        self.assertEqual([cue.text for cue in self.library.track(vid)], ['custom demo text'])
