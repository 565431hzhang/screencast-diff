"""Offline audio, job lifecycle and download checks. No model download in CI."""

import hashlib
import io
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import av
import numpy as np

from screencast import speech, speech_model
from screencast.library import Cancelled, Library
from screencast.subtitles import Cue
from screencast.web import create_app


HEADERS = {'X-Screencast-Diff': '1'}


def recording(path, *, audio=True, silent=False):
    """Three seconds of video, with a delayed 8 kHz stereo track."""
    with av.open(str(path), 'w', format='matroska') as output:
        video = output.add_stream('libx264', rate=2)
        video.codec_context.width, video.codec_context.height = 160, 90
        video.codec_context.pix_fmt = 'yuv420p'
        if audio:
            track = output.add_stream('pcm_s16le', rate=8000)
            track.codec_context.layout = 'stereo'
        for i in range(6):
            frame = av.VideoFrame.from_ndarray(np.zeros((90, 160, 3), np.uint8), format='rgb24')
            frame.pts, frame.time_base = i, Fraction(1, 2)
            output.mux(video.encode(frame))
            if audio and i >= 2:
                block = np.zeros((1, 8000), np.int16)
                if not silent:
                    block[:] = np.repeat(2000 * np.sin(np.arange(4000) / 3), 2)
                sound = av.AudioFrame.from_ndarray(block, format='s16', layout='stereo')
                sound.pts, sound.sample_rate, sound.time_base = i * 4000, 8000, Fraction(1, 8000)
                output.mux(track.encode(sound))
        if audio:
            output.mux(track.encode())
        output.mux(video.encode())


class AudioTests(unittest.TestCase):
    def test_native_runtime_is_installed(self):
        from pywhispercpp.model import Model
        self.assertTrue({'zh', 'en'}.issubset(Model.available_languages()))

    def test_resampling_and_delayed_start(self):
        with TemporaryDirectory() as temp, patch.object(speech, '_load_model') as load, \
                patch.object(speech_model, 'prepare', return_value=Path('model')):
            path = Path(temp) / 'lesson.mkv'
            recording(path)
            model = load.return_value
            model.transcribe.return_value = [SimpleNamespace(t0=25, t1=100, text='  上传限制 '),
                                              SimpleNamespace(t0=110, t1=450, text='ending'),
                                              SimpleNamespace(t0=400, t1=500, text='outside')]
            cues = speech.transcribe(path, temp, 'zh', False, lambda *_: None)
            audio = model.transcribe.call_args.args[0]
            self.assertEqual((audio.shape, audio.dtype), ((32000,), np.float32))
            self.assertEqual(model.transcribe.call_args.kwargs['language'], 'zh')
            self.assertEqual(cues, [Cue(1250, 2000, '上传限制'), Cue(2100, 3000, 'ending')])

    def test_silent_and_missing_audio_skip_model(self):
        with TemporaryDirectory() as temp, patch.object(speech_model, 'prepare') as prepare:
            for audio, code in [(True, 'noSpeech'), (False, 'noAudio')]:
                path = Path(temp) / f'{code}.mkv'
                recording(path, audio=audio, silent=True)
                with self.assertRaisesRegex(speech.SpeechError, code):
                    speech.transcribe(path, temp, 'auto', True, lambda *_: None)
            prepare.assert_not_called()

    def test_long_audio_and_timestamp_gap(self):
        rate = speech.RATE
        original = np.arange(62 * rate, dtype=np.float32) / rate
        original[26 * rate:26 * rate + rate // 5] = 0
        windows = list(speech._windows([(0, original), (90 * rate, original[:rate])]))
        self.assertEqual(windows[1][0], 26 * rate + rate // 10)
        self.assertEqual(windows[-1][0], 90 * rate)
        self.assertTrue(all(len(samples) <= speech.WINDOW for _, samples in windows))
        np.testing.assert_array_equal(np.concatenate([pcm for _, pcm in windows[:-1]]), original)
        start, trimmed = speech._voice(np.pad(np.ones(rate), (5 * rate, 2 * rate)))
        self.assertEqual(start, int(4.85 * rate))
        self.assertEqual(len(trimmed), int(1.3 * rate))


class ModelTests(unittest.TestCase):
    def test_download_is_explicit_verified_and_reusable(self):
        data = b'verified weights'
        partial, rest = io.BytesIO(data[:4]), io.BytesIO(data[4:])
        partial.status, rest.status = 200, 206
        rest.headers = {'Content-Range': f'bytes 4-{len(data)-1}/{len(data)}'}
        with TemporaryDirectory() as temp, patch.object(speech_model, 'urlopen', side_effect=[partial, rest]) as fetch, \
                patch.object(speech_model, 'SIZE', len(data)), \
                patch.object(speech_model, 'SHA256', hashlib.sha256(data).hexdigest()):
            with self.assertRaisesRegex(speech_model.ModelError, 'modelMissing'):
                speech_model.prepare(temp)
            fetch.assert_not_called()
            target = speech_model.prepare(temp, download=True)
            self.assertEqual(fetch.call_args.args[0].get_header('Range'), 'bytes=4-')
            self.assertEqual(target.read_bytes(), data)
            self.assertEqual(speech_model.prepare(temp), target)
            self.assertEqual(fetch.call_count, 2)

    def test_corrupt_local_model_requires_explicit_repair(self):
        good = b'good'
        with TemporaryDirectory() as temp, patch.object(speech_model, 'urlopen') as fetch, \
                patch.object(speech_model, 'SIZE', len(good)), \
                patch.object(speech_model, 'SHA256', hashlib.sha256(good).hexdigest()):
            target = speech_model.path(temp)
            target.parent.mkdir()
            target.write_bytes(b'junk')  # Same size as the expected model.
            with self.assertRaisesRegex(speech_model.ModelError, 'modelInvalid'):
                speech_model.prepare(temp)
            fetch.assert_not_called()
            fetch.return_value = io.BytesIO(good)
            fetch.return_value.status = 200
            self.assertEqual(speech_model.prepare(temp, download=True).read_bytes(), good)
            fetch.assert_called_once()

    def test_cancelled_download_keeps_previous_file_and_cleans_up(self):
        response = io.BytesIO(b'partial')
        response.status = 200
        with TemporaryDirectory() as temp, patch.object(speech_model, 'urlopen', return_value=response) as fetch:
            target = speech_model.path(temp)
            target.parent.mkdir()
            target.write_bytes(b'previous')
            def cancel(percent):
                raise Cancelled
            with self.assertRaises(Cancelled):
                speech_model.prepare(temp, download=True, progress=cancel)
            fetch.assert_called_once()
            self.assertEqual(target.read_bytes(), b'previous')
            self.assertEqual(list(target.parent.iterdir()), [target])

    def test_bad_download_never_becomes_a_model(self):
        bad = io.BytesIO(b'bad')
        bad.status = 200
        with TemporaryDirectory() as temp, patch.object(speech_model, 'urlopen', return_value=bad), \
                patch.object(speech_model, 'SIZE', 3):
            with self.assertRaisesRegex(speech_model.ModelError, 'modelInvalid'):
                speech_model.prepare(temp, download=True)
            self.assertFalse(speech_model.present(temp))
            self.assertEqual(list(speech_model.path(temp).parent.iterdir()), [])


class SpeechJobTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.library = Library(temp.name)
        path = Path(temp.name) / 'recording.mkv'
        recording(path)
        self.data = path.read_bytes()
        self.vid, _ = self.library.add(io.BytesIO(self.data), path.name)
        self.client = create_app(temp.name, start_worker=False).test_client()
        self.url = f'/api/videos/{self.vid}/transcription'
        self.cues = [Cue(1250, 2000, 'Local transcript')]

    def video(self):
        return self.client.get('/api/videos').json['videos'][0]

    def test_generate_search_export_and_preserve(self):
        self.library.process(self.vid, lambda _: [{'text': 'command'}])
        frames = self.library.search('command')[0]
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, headers=HEADERS, data={'language': 'bad'}).status_code, 400)
        self.assertEqual(self.client.post('/api/videos/999/transcription', headers=HEADERS).status_code, 404)
        response = self.client.post(self.url, headers=HEADERS, data={'language': 'en'})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(self.client.post(self.url, headers=HEADERS).status_code, 409)
        job = response.json['id']
        self.assertEqual(self.video()['speech_state'], 'queued')
        def recognize(path, root, language, download, progress):
            self.assertEqual((language, download), ('en', False))
            progress('transcribing', 47)
            self.assertEqual(self.video()['speech_percent'], 47)
            self.assertEqual(self.library.track(self.vid), [])
            return self.cues
        with patch.object(speech, 'transcribe', side_effect=recognize):
            self.assertEqual(self.library.run_speech(job), 1)
        self.assertEqual(self.video()['speech_state'], 'ready')
        hit, = self.library.search('LOCALtranscript')[0]
        self.assertEqual((hit['ms'], hit['frame_id']), (1250, frames[0]['id']))
        self.assertIn(b'00:00:01.250 --> 00:00:02.000', self.client.get(f'/api/videos/{self.vid}/subtitles.vtt').data)
        self.assertEqual(self.client.post(self.url, headers=HEADERS).json['error'], 'trackExists')
        self.assertFalse(self.library.cancel_speech(self.vid, job))
        self.assertTrue(self.library.retry(self.vid, 500))
        self.assertEqual(self.library.track(self.vid), self.cues)
        self.library.set_subtitles(self.vid, [], replace=True)
        self.assertIsNone(self.video()['speech_state'])

    def test_manual_import_wins_during_inference(self):
        job = self.library.queue_speech(self.vid)
        manual = [Cue(900, 2100, 'manual')]
        def recognize(*args):
            self.library.set_subtitles(self.vid, manual)
            return self.cues
        with patch.object(speech, 'transcribe', side_effect=recognize):
            self.assertIsNone(self.library.run_speech(job))
        self.assertIsNone(self.video()['speech_id'])
        self.assertEqual(self.library.track(self.vid), manual)

    def test_cancel_retry_and_restart(self):
        old = self.library.queue_speech(self.vid)
        def cancel(*args):
            self.assertEqual(self.client.delete(f'{self.url}/{old}').status_code, 403)
            self.assertEqual(self.client.delete(f'{self.url}/{old}', headers=HEADERS).status_code, 204)
            self.library.queue_speech(self.vid, 'zh')
            return self.cues
        with patch.object(speech, 'transcribe', side_effect=cancel):
            self.assertIsNone(self.library.run_speech(old))
        newer = self.video()['speech_id']
        self.assertNotEqual(newer, old)
        self.assertFalse(self.library.cancel_speech(self.vid, old))
        self.assertEqual(self.library.track(self.vid), [])
        with self.library.db() as db:
            db.execute("UPDATE transcriptions SET state='downloading',percent=20")
        reopened = Library(self.library.root)
        self.assertEqual(reopened.pending_speech(), [newer])
        self.assertEqual(self.video()['speech_percent'], 0)
        self.assertTrue(reopened.delete(self.vid))
        self.assertEqual(reopened.pending_speech(), [])
        self.assertIsNone(reopened.run_speech(newer))

    def test_failure_does_not_affect_screen_index(self):
        self.library.process(self.vid, lambda _: [{'text': 'still searchable'}])
        job = self.library.queue_speech(self.vid)
        with self.assertRaisesRegex(speech_model.ModelError, 'modelMissing'):
            self.library.run_speech(job)
        self.assertEqual(self.video()['speech_error'], 'modelMissing')
        self.assertEqual(self.video()['state'], 'ready')
        self.assertTrue(self.library.search('searchable')[0])
        self.assertEqual(self.library.pending_speech(), [])
        self.assertNotEqual(self.library.queue_speech(self.vid), job)

    def test_batch_upload_prefers_sidecar_and_skips_existing_jobs(self):
        def upload(**extra):
            return self.client.post('/api/videos', headers=HEADERS, data={
                'file': (io.BytesIO(self.data), 'dup.mkv'), 'transcribe': '1', 'download': '1', **extra})
        job = upload().json['speech_id']
        self.assertNotIn('speech_id', upload().json)
        self.assertEqual(self.library.pending_speech(), [job])
        response = upload(subtitles=(io.BytesIO(b'00:00.250 --> 00:01.000\nmanual'), 'dup.srt'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.library.pending_speech(), [])
        self.assertNotIn('speech_id', upload().json)
        self.assertEqual(self.library.track(self.vid)[0].text, 'manual')
