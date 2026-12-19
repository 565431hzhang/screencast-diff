"""HTTP interface for the personal, single-process recording library."""

import logging
import queue
import threading
from itertools import chain
from pathlib import Path
from tempfile import TemporaryDirectory

import av
from flask import Flask, Response, abort, request, send_file
from werkzeug.exceptions import HTTPException

from . import speech, speech_model, subtitles
from .demo import DEMO_SUBTITLES, make_demo
from .library import Library, positive_id
from .media import ScreenReader
from .text import diff_lines

MAX_UPLOAD = 2 * 1024**3
MAX_REQUEST = MAX_UPLOAD + subtitles.MAX_BYTES + 1024**2  # Video, optional track and multipart headers.
TYPES = {'.mp4': 'video/mp4', '.mov': 'video/quicktime', '.webm': 'video/webm', '.mkv': 'video/x-matroska'}


def worker(jobs, process):
    while True:
        job_id = jobs.get()
        try:
            process(job_id)
        except (speech.SpeechError, speech_model.ModelError) as error:
            logging.info('Speech job %s: %s', job_id, error)
        except Exception:
            logging.exception('Background job %s failed', job_id)
        finally:
            jobs.task_done()


def create_app(root, *, start_worker=True):
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = MAX_REQUEST
    library = Library(root)
    jobs = queue.Queue()
    speech_jobs = queue.Queue()
    if start_worker:
        reader = None

        def recognize(image):
            nonlocal reader
            if reader is None:
                reader = ScreenReader()
            return reader(image)

        for video_id in library.pending():
            jobs.put(video_id)
        for job_id in library.pending_speech():
            speech_jobs.put(job_id)
        # A long transcription or first-time download must not block OCR.
        threading.Thread(target=worker, args=(jobs, lambda vid: library.process(vid, recognize)), daemon=True).start()
        threading.Thread(target=worker, args=(speech_jobs, library.run_speech), daemon=True).start()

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
        code = error.description if error.description in ('badSubtitles', 'largeSubtitles') else error.name
        response.set_data(app.json.dumps({'error': code}))
        response.content_type = 'application/json'
        return response

    @app.get('/')
    def home():
        return app.send_static_file('index.html')

    @app.get('/api/videos')
    def videos():
        return {'videos': library.videos(), 'speech_model': speech_model.present(library.root)}

    @app.post('/api/videos/<int:video_id>/transcription')
    def transcribe(video_id):
        try:
            job_id = library.queue_speech(video_id, request.form.get('language', 'auto'),
                                          download=request.form.get('download') == '1')
        except FileNotFoundError:
            abort(404)
        except BlockingIOError:
            abort(409)
        except ValueError:
            abort(400)
        speech_jobs.put(job_id)
        return {'id': job_id}, 202

    @app.delete('/api/videos/<int:video_id>/transcription/<int:job_id>')
    def cancel_transcription(video_id, job_id):
        if not library.cancel_speech(video_id, job_id):
            abort(409)
        return '', 204

    def read_subtitles():
        file = request.files.get('subtitles')
        if not file or Path(file.filename).suffix.lower() not in ('.srt', '.vtt'):
            abort(415, description='badSubtitles')
        data = file.stream.read(subtitles.MAX_BYTES + 1)
        if len(data) > subtitles.MAX_BYTES:
            abort(413, description='largeSubtitles')
        try:
            return subtitles.parse(data)
        except ValueError:
            abort(422, description='badSubtitles')

    @app.errorhandler(subtitles.OutOfRange)
    def subtitle_time(_):
        return {'error': 'subtitleTime'}, 422

    @app.errorhandler(FileExistsError)
    def existing_track(_):
        return {'error': 'trackExists'}, 409

    def enqueue(source, name, interval, cues=None):
        try:
            video_id, added = library.add(source, name, interval, cues=cues)
        except subtitles.OutOfRange:
            raise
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
        cues = read_subtitles() if 'subtitles' in request.files else None
        result, status = enqueue(file.stream, file.filename, request.form.get('interval', 1000, type=int), cues)
        if not cues and request.form.get('transcribe') == '1':
            try:
                job_id = library.queue_speech(result['id'], download=request.form.get('download') == '1')
            except (FileExistsError, BlockingIOError):
                pass  # A duplicate upload retains its track or current job.
            else:
                speech_jobs.put(job_id)
                result['speech_id'] = job_id
        return result, status

    @app.post('/api/demo')
    def demo():
        with TemporaryDirectory() as directory:
            sample = Path(directory) / 'nginx-demo.mp4'
            make_demo(sample)
            with sample.open('rb') as source:
                result, status = enqueue(source, sample.name, 1000)
            try:
                library.set_subtitles(result['id'], subtitles.parse(DEMO_SUBTITLES))
            except FileExistsError:
                pass  # Keep any custom track on a previously imported demo.
            return result, status

    @app.route('/api/videos/<int:video_id>/subtitles', methods=['POST', 'DELETE'])
    def update_subtitles(video_id):
        remove = request.method == 'DELETE'
        cues = [] if remove else read_subtitles()
        try:
            library.set_subtitles(video_id, cues, replace=remove or request.form.get('replace') == '1')
        except FileNotFoundError:
            abort(404)
        return {'subtitles': len(cues)}

    @app.get('/api/videos/<int:video_id>/subtitles.vtt')
    def subtitle_track(video_id):
        track = library.track(video_id)
        if not track:
            abort(404)
        return Response(subtitles.webvtt(track), mimetype='text/vtt')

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
        source = request.args.get('source', 'all')
        direction = request.args.get('direction', 'any')
        if len(query) > 256 or not 0 <= offset <= 10000000:
            abort(400)
        try:
            items, more = library.search(query, video_id, offset=offset, source=source, direction=direction)
        except ValueError:
            abort(400)
        if source == 'changes':
            for item in items:
                item['preview'] = item['preview'][:2]
        return {'items': items, 'more': more}

    @app.get('/api/notes.md')
    def edit_notes():
        args = request.args
        allowed = {'q', 'video', 'frame', 'direction', 'language', 'subtitles'}
        if any(key not in allowed or len(args.getlist(key)) != 1 for key in args):
            abort(400)
        query = args.get('q', '')
        include = args.get('subtitles', '1')
        if len(query) > 256 or include not in ('0', '1'):
            abort(400)
        try:
            video_id = positive_id(args['video']) if 'video' in args else None
            frame_id = positive_id(args['frame']) if 'frame' in args else None
            sections = library.edit_notes(query, video_id, frame_id=frame_id, direction=args.get('direction', 'any'),
                                          language=args.get('language', 'en'), include_subtitles=include == '1')
            # Validate and check for matches before sending the download headers.
            first = next(sections, None)
        except ValueError:
            abort(400)
        if first is None:
            abort(404)
        response = Response(chain([first], sections), mimetype='text/markdown')
        response.headers['Content-Disposition'] = 'attachment; filename="screencast-edits.md"'
        response.call_on_close(sections.close)  # Release the snapshot even if the download is cancelled.
        return response

    @app.get('/api/frames/<int:frame_id>')
    def frame(frame_id):
        item = library.frame(frame_id)
        if not item:
            abort(404)
        previous = item.pop('previous')
        if previous:
            item['previous'] = {'id': previous['id'], 'ms': previous['ms']}
            if request.args.get('include_previous') == '1':
                item['previous']['lines'] = previous['lines']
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
