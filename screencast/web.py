"""HTTP interface for the personal, single-process recording library."""

import logging
import queue
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

import av
from flask import Flask, Response, abort, request, send_file
from werkzeug.exceptions import HTTPException

from .demo import make_demo
from .library import Library
from .media import ScreenReader
from .text import diff_lines

MAX_UPLOAD = 2 * 1024**3
TYPES = {'.mp4': 'video/mp4', '.mov': 'video/quicktime', '.webm': 'video/webm', '.mkv': 'video/x-matroska'}


def worker(library, jobs):
    reader = None

    def recognize(image):
        nonlocal reader
        if reader is None:
            reader = ScreenReader()
        return reader(image)

    while True:
        video_id = jobs.get()
        try:
            library.process(video_id, recognize)
        except Exception:
            logging.exception('Indexing video %s failed', video_id)
        finally:
            jobs.task_done()


def create_app(root, *, start_worker=True):
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = MAX_UPLOAD + 1024**2
    library = Library(root)
    jobs = queue.Queue()
    if start_worker:
        for video_id in library.pending():
            jobs.put(video_id)
        threading.Thread(target=worker, args=(library, jobs), daemon=True).start()

    @app.before_request
    def same_site():
        # No cross-origin uploads from unrelated pages open in the browser.
        if request.headers.get('Sec-Fetch-Site') == 'cross-site':
            abort(403)
        if request.method not in ('GET', 'HEAD') and request.headers.get('X-Screencast-Diff') != '1':
            abort(403)

    @app.after_request
    def private(response):
        response.headers['Content-Security-Policy'] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                       "object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.errorhandler(HTTPException)
    def problem(error):
        response = error.get_response()
        response.set_data(app.json.dumps({'error': error.name}))
        response.content_type = 'application/json'
        return response

    @app.get('/')
    def home():
        return app.send_static_file('index.html')

    @app.get('/api/videos')
    def videos():
        return {'videos': library.videos()}

    def enqueue(source, name, interval):
        try:
            video_id, added = library.add(source, name, interval)
        except (av.error.FFmpegError, ValueError):
            abort(422)
        if added:
            jobs.put(video_id)
        return {'id': video_id, 'added': added}, 202 if added else 200

    @app.post('/api/videos')
    def upload():
        file = request.files.get('file')
        if not file or Path(file.filename).suffix.lower() not in TYPES:
            abort(415)
        if file.stream.seek(0, 2) > MAX_UPLOAD:
            abort(413)
        file.stream.seek(0)
        return enqueue(file.stream, file.filename, request.form.get('interval', 1000, type=int))

    @app.post('/api/demo')
    def demo():
        with TemporaryDirectory() as directory:
            sample = Path(directory) / 'nginx-demo.mp4'
            make_demo(sample)
            with sample.open('rb') as source:
                return enqueue(source, sample.name, 1000)

    @app.post('/api/videos/<int:video_id>/reindex')
    def reindex(video_id):
        try:
            changed = library.retry(video_id, request.form.get('interval', 1000, type=int))
        except ValueError:
            abort(400)
        if not changed:
            abort(409)
        jobs.put(video_id)
        return {'id': video_id}, 202

    @app.delete('/api/videos/<int:video_id>')
    def delete(video_id):
        try:
            if not library.delete(video_id):
                abort(404)
        except PermissionError:
            abort(409)
        return '', 204

    @app.get('/api/videos/<int:video_id>/media')
    def media(video_id):
        path = library.path(video_id)
        video = next((v for v in library.videos() if v['id'] == video_id), None)
        if not video or not path.is_file():
            abort(404)
        mime = TYPES.get(Path(video['name']).suffix.lower(), 'application/octet-stream')
        return send_file(path, mimetype=mime, conditional=True)

    @app.get('/api/search')
    def search():
        query = request.args.get('q', '')
        offset = request.args.get('offset', 0, type=int)
        video_id = request.args.get('video', type=int)
        if len(query) > 256 or not 0 <= offset <= 10000000:
            abort(400)
        items, more = library.search(query, video_id, offset=offset)
        return {'items': items, 'more': more}

    @app.get('/api/frames/<int:frame_id>')
    def frame(frame_id):
        item = library.frame(frame_id)
        if not item:
            abort(404)
        previous = item.pop('previous')
        if previous:
            item['previous'] = {'id': previous['id'], 'ms': previous['ms']}
            item['diff'] = diff_lines([l['text'] for l in previous['lines']], [l['text'] for l in item['lines']])
        else:
            item['previous'] = None
            item['diff'] = []
        return item

    @app.get('/api/frames/<int:frame_id>/image')
    def image(frame_id):
        data = library.image(frame_id)
        if not data:
            abort(404)
        return Response(data, mimetype='image/jpeg')

    return app
