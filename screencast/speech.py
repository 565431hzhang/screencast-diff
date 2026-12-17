"""Decode the first audio track in bounded windows on the recording's clock."""

import av
import numpy as np

from . import media, speech_model
from .subtitles import Cue, MAX_CUES

RATE = 16_000
WINDOW = 28 * RATE
LANGUAGES = ('auto', 'zh', 'en')


class SpeechError(Exception):
    pass


def _pcm(video):
    if not video.streams.audio:
        raise SpeechError('noAudio')
    resampler = av.AudioResampler(format='flt', layout='mono', rate=RATE)
    origin = (video.start_time or 0) / av.time_base
    position = 0
    for packet in video.demux(video.streams.audio[0]):
        for frame in packet.decode():
            for mono in resampler.resample(frame):
                if mono.time is not None:
                    position = round((mono.time - origin) * RATE)
                yield position, mono.to_ndarray()[0]
                position += mono.samples
    for mono in resampler.resample(None):
        yield position, mono.to_ndarray()[0]
        position += mono.samples


def _windows(blocks):
    # Split at a quiet point before Whisper's 30-second limit. Keep the tail
    # for the next window. A timestamp jump starts a new window, not a large
    # buffer of invented silence or a shift of all subsequent captions.
    buffer = np.empty(WINDOW, dtype=np.float32)
    start = used = 0
    for position, samples in blocks:
        if used and abs(position - start - used) > RATE // 20:
            yield start, buffer[:used].copy()
            used = 0
        if not used:
            start = position
        while len(samples):
            count = min(len(samples), WINDOW - used)
            buffer[used:used + count] = samples[:count]
            used += count
            samples = samples[count:]
            if used == WINDOW:
                step = RATE // 5
                tail = buffer[-4 * RATE:].reshape(-1, step)
                quiet = int(np.argmin(np.mean(tail * tail, axis=1)))
                cut = WINDOW - 4 * RATE + quiet * step + step // 2
                yield start, buffer[:cut].copy()
                start += cut
                used -= cut
                buffer[:used] = buffer[cut:]
    if used:
        yield start, buffer[:used].copy()


def _voice(samples):
    # Trim long digital silence so a first word several seconds in doesn't
    # get timestamped at the start of the window. Keep 150 ms of context.
    step = RATE // 50
    padded = np.pad(samples, (0, -len(samples) % step))
    energy = np.mean(padded.reshape(-1, step) ** 2, axis=1)
    active = np.flatnonzero(energy > 0.001 ** 2)
    if len(active) < 5:
        return 0, samples[:0]
    margin = RATE * 150 // 1000
    start = max(0, int(active[0]) * step - margin)
    end = (int(active[-1]) + 1) * step + margin
    return start, samples[start:end]


def _load_model(file):
    from pywhispercpp.model import Model

    return Model(str(file), context_params={'use_gpu': False}, n_threads=2,
                 print_progress=False, print_realtime=False, print_timestamps=False,
                 no_context=True, translate=False)


def transcribe(path, root, language, download, progress):
    """Return complete, video-relative cues. No intermediate track is published."""
    cues = []
    model = None
    with media.recording(path) as (video, stream):
        duration = media.duration_ms(video, stream)
        for position, samples in _windows(_pcm(video)):
            skip, audio = _voice(samples)
            start = round((position + skip) * 1000 / RATE)
            end = start + round(len(audio) * 1000 / RATE)
            if duration:
                end = min(end, duration)
            percent = min(99, max(0, start * 100 // duration)) if duration else 0
            if not len(audio) or end <= 0 or end <= start:
                progress('transcribing', percent)
                continue
            if model is None:
                file = speech_model.prepare(root, download=download,
                                            progress=lambda p: progress('downloading', p))
                model = _load_model(file)
            progress('transcribing', percent)
            # One encoder position covers 20 ms. Leave context for the last
            # word without processing a full 30 seconds for short clips.
            context = min(1500, max(500, (len(audio) + RATE * 2) // 320))
            if len(audio) < RATE:
                audio = np.pad(audio, (0, RATE - len(audio)))
            segments = model.transcribe(audio, language='' if language == 'auto' else language, audio_ctx=context)
            for segment in segments:
                # whisper.cpp t0/t1 are centiseconds relative to this window.
                left = max(0, start + 10 * int(segment.t0))
                right = min(end, start + 10 * int(segment.t1))
                text = segment.text.strip()
                if text and left < right:
                    if len(cues) >= MAX_CUES or len(text) > 8192:
                        raise SpeechError('speechFailed')
                    cues.append(Cue(left, right, text))
    if not cues:
        raise SpeechError('noSpeech')
    return cues
