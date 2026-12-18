"""Index or search a recording without starting a web server."""

import argparse
from pathlib import Path

from . import speech, speech_model, subtitles
from .demo import DEMO_SUBTITLES, make_demo
from .library import DIRECTIONS, SOURCES, Library
from .media import ScreenReader


def main():
    parser = argparse.ArgumentParser(prog='python -m screencast')
    parser.add_argument('--data', type=Path, default=Path('data'))
    commands = parser.add_subparsers(dest='command', required=True)
    add = commands.add_parser('index', help='Import and index a local recording')
    add.add_argument('path', type=Path)
    add.add_argument('--interval-ms', type=int, choices=[500, 1000, 2000, 5000], default=1000)
    add.add_argument('--subtitles', type=Path, help='Import an SRT or WebVTT file with this recording')
    commands.add_parser('demo', help='Create and index a short Nginx recording with subtitles')
    attach = commands.add_parser('subtitles', help='Attach subtitles to an indexed video without redoing OCR')
    attach.add_argument('video_id', type=int)
    attach.add_argument('path', type=Path)
    attach.add_argument('--replace', action='store_true', help='Replace an existing subtitle track')
    commands.add_parser('speech-model', help='Download and verify the 190 MB multilingual Whisper model')
    transcribe = commands.add_parser('transcribe', help='Generate searchable subtitles from a recording without a track')
    transcribe.add_argument('video_id', type=int)
    transcribe.add_argument('--language', choices=speech.LANGUAGES, default='auto')
    transcribe.add_argument('--download-model', action='store_true', help='Fetch the model if not already installed')
    search = commands.add_parser('search', help='Find screen text, subtitles or changed lines across recordings')
    search.add_argument('query', nargs='?', help='Omit to list every edit in changes mode')
    search.add_argument('--source', choices=SOURCES, default='all')
    search.add_argument('--direction', choices=DIRECTIONS, default='any', help='Filter changed lines by side')
    args = parser.parse_args()
    if args.command == 'search' and args.source != 'changes':
        if args.direction != 'any':
            parser.error('--direction requires --source changes')
        if args.query is None:
            parser.error('a search query is required outside changes mode')
    library = Library(args.data)
    if args.command in ('speech-model', 'transcribe'):
        try:
            if args.command == 'speech-model':
                print('Verified:', speech_model.prepare(library.root, download=True))
                return
            job = library.queue_speech(args.video_id, args.language, download=args.download_model)
            try:
                count = library.run_speech(job)
            except KeyboardInterrupt:
                library.cancel_speech(args.video_id, job)
                raise
            print(f'Generated {count} subtitle cue(s) for video {args.video_id}')
        except (speech.SpeechError, speech_model.ModelError) as error:
            message = {'noAudio': 'No audio track in the recording', 'noSpeech': 'No speech detected',
                       'modelMissing': 'Run the speech-model command or pass --download-model',
                       'modelInvalid': 'Model verification failed. Run the speech-model command again',
                       'downloadFailed': 'Could not download the speech model. Check the connection and retry'}
            parser.error(message.get(str(error), 'Transcription failed'))
        except (ValueError, OSError) as error:
            parser.error(str(error))
        return
    if args.command == 'search':
        names = {v['id']: v['name'] for v in library.videos()}
        offset = 0
        while True:
            items, more = library.search(args.query or '', offset=offset, source=args.source, direction=args.direction)
            for item in items:
                name = names[item['video_id']]
                if args.source == 'changes':
                    print(f"{name}\t{item['previous_ms'] / 1000:.3f}s -> {item['ms'] / 1000:.3f}s")
                    for line in item['preview']:
                        if args.direction == 'any' or line['matched']:
                            print(('- ' if line['type'] == 'removed' else '+ ') + line['text'])
                else:
                    text = item['snippet'].replace('\n', ' ')
                    print(f"{name}\t{item['ms'] / 1000:.3f}s\t{item['source']}\t{text}")
            if not more:
                return
            offset += len(items)
    if args.command == 'demo':
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'nginx-demo.mp4'
            make_demo(path)
            args.interval_ms = 1000
            with path.open('rb') as source:
                video_id, added = library.add(source, path.name)
            if not library.track(video_id):
                library.set_subtitles(video_id, subtitles.parse(DEMO_SUBTITLES))
    else:
        try:
            track = args.path if args.command == 'subtitles' else args.subtitles
            cues = None
            if track:
                with track.open('rb') as source:
                    cues = subtitles.parse(source.read(subtitles.MAX_BYTES + 1))
            if args.command == 'subtitles':
                library.set_subtitles(args.video_id, cues, replace=args.replace)
                print(f'Imported {len(cues)} cues for video {args.video_id}')
                return
            with args.path.open('rb') as source:
                video_id, added = library.add(source, args.path.name, args.interval_ms, cues=cues)
        except (ValueError, OSError) as error:
            parser.error(str(error))
    if not added:
        library.retry(video_id, args.interval_ms)
    library.process(video_id, ScreenReader())
    print(next(v for v in library.videos() if v['id'] == video_id))


if __name__ == '__main__':
    main()
