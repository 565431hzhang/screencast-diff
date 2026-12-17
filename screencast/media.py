"""Decode local screen recordings in presentation order and OCR changed frames."""

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import av
import cv2
import numpy as np

from .code_layout import recover_code


@dataclass(frozen=True)
class Sample:
    ms: int
    image: np.ndarray


@contextmanager
def recording(path: Path):
    # Restrict input to self-contained video containers. A renamed playlist must
    # never cause the decoder to open an external URL or another local file.
    options = {"format_whitelist": "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm", "protocol_whitelist": ""}
    with path.open("rb") as source, av.open(source, options=options) as video:
        if not video.streams.video:
            raise ValueError("No video stream")
        stream = video.streams.video[0]
        if not (0 < stream.codec_context.width * stream.codec_context.height <= 16_777_216):
            raise ValueError("Invalid frame size")
        yield video, stream


def duration_ms(video, stream):
    if stream.duration is not None:
        return round(stream.duration * stream.time_base * 1000)
    return round((video.duration or 0) * 1000 / av.time_base)


def sample_frames(video, stream, interval_ms):
    """Sample actual frame timestamps, including variable frame rate recordings."""
    start = video.start_time / av.time_base if video.start_time is not None else None
    due = 0
    for frame in video.decode(stream):
        if frame.time is None:
            continue
        if start is None:
            start = frame.time
        ms = max(0, round((frame.time - start) * 1000))
        if ms < due:
            continue
        due = (ms // interval_ms + 1) * interval_ms
        if frame.width * frame.height > 16_777_216:
            raise ValueError("Frame too large")
        image = frame.to_ndarray(format="bgr24")
        rotation = getattr(frame, "rotation", 0)
        if rotation:
            image = np.ascontiguousarray(np.rot90(image, round(rotation / 90)))
        if max(image.shape[:2]) > 1920:
            scale = 1920 / max(image.shape[:2])
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        yield Sample(ms, image)


def changed(previous, current):
    """Count strong pixel changes locally so an edit of one digit can survive."""
    if previous is None or previous.shape != current.shape:
        return True
    return cv2.countNonZero(cv2.threshold(cv2.absdiff(previous, current), 28, 255, cv2.THRESH_BINARY)[1]) >= 12


class ScreenReader:
    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR

        self.engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1,
                               det_limit_type='max', det_limit_side_len=1280)

    def __call__(self, image):
        result, _ = self.engine(image, use_cls=False)
        height, width = image.shape[:2]
        lines = []
        for points, text, score in result or []:
            if not text.strip():
                continue
            x, y = zip(*points)
            rect = (min(x) / width, min(y) / height, max(x) / width, max(y) / height)
            lines.append({"text": text.strip(), "box": [round(float(v), 5) for v in rect],
                          "confidence": round(float(score), 3)})
        return recover_code(image, lines)


def index(path, reader, interval_ms, progress, save):
    previous = last_text = None
    last_update = -2000
    last_ms = None
    with recording(path) as (video, stream):
        duration = duration_ms(video, stream)
        for sample in sample_frames(video, stream, interval_ms):
            last_ms = sample.ms
            if last_ms - last_update >= 2000:
                progress(last_ms, duration)
                last_update = last_ms
            gray = cv2.cvtColor(sample.image, cv2.COLOR_BGR2GRAY)
            if not changed(previous, gray):
                continue
            previous = gray
            lines = reader(sample.image)
            text = "\n".join(line["text"] for line in lines)
            if text == last_text:
                continue
            last_text = text
            # Include transitions to a blank screen. If the same text returns
            # after a blank interval it is a separate occurrence.
            ok, jpeg = cv2.imencode(".jpg", sample.image, [cv2.IMWRITE_JPEG_QUALITY, 87])
            if not ok:
                raise ValueError("Could not encode frame")
            save(last_ms, lines, jpeg.tobytes())
    if last_ms is None:
        raise ValueError("No timed frames")
    return max(duration, last_ms + 1)
