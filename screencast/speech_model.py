"""One pinned multilingual whisper.cpp model, installed only on explicit request."""

import hashlib
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen


FILENAME = 'ggml-small-q5_1.bin'
REVISION = '5359861c739e955e79d9a303bcbc70fb988958b1'
URL = f'https://huggingface.co/ggerganov/whisper.cpp/resolve/{REVISION}/{FILENAME}'
SIZE = 190_085_487
SHA256 = 'ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb'


class ModelError(Exception):
    pass


def path(root):
    return Path(root) / 'models' / FILENAME


def present(root):
    file = path(root)
    return file.is_file() and file.stat().st_size == SIZE


def _verified(file):
    with file.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest() == SHA256


def _download(file, progress):
    # Only resume from this request's own temporary file. Some proxies close
    # large responses early, even when the server supports byte ranges.
    offset = 0
    for attempt in range(3):
        headers = {'Range': f'bytes={offset}-'} if offset else {}
        try:
            with urlopen(Request(URL, headers=headers), timeout=45) as response:
                if response.status == 200:
                    offset = 0
                elif response.status != 206 or response.headers.get('Content-Range') != f'bytes {offset}-{SIZE-1}/{SIZE}':
                    raise ModelError('downloadFailed')
                with file.open('ab' if offset else 'wb') as output:
                    while chunk := response.read(1024 * 1024):
                        if offset + len(chunk) > SIZE:
                            raise ModelError('downloadFailed')
                        output.write(chunk)
                        offset += len(chunk)
                        progress(offset * 100 // SIZE)
            if offset == SIZE:
                return
        except (OSError, HTTPException) as error:
            if attempt == 2:
                raise ModelError('downloadFailed') from error
    raise ModelError('downloadFailed')


def prepare(root, *, download=False, progress=lambda percent: None):
    target = path(root)
    if present(root) and _verified(target):
        return target
    if not download:
        raise ModelError('modelMissing' if not target.exists() else 'modelInvalid')
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        pending = Path(temp) / FILENAME
        _download(pending, progress)
        if not _verified(pending):
            raise ModelError('modelInvalid')
        pending.replace(target)
    return target
