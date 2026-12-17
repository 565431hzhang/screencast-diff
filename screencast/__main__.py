"""Index or search a recording without starting a web server."""

import argparse
from pathlib import Path

from .demo import make_demo
from .library import Library
from .media import ScreenReader


def main():
    parser = argparse.ArgumentParser(prog='python -m screencast')
    parser.add_argument('--data', type=Path, default=Path('data'))
    commands = parser.add_subparsers(dest='command', required=True)
    add = commands.add_parser('index', help='Import and index a local recording')
    add.add_argument('path', type=Path)
    add.add_argument('--interval-ms', type=int, choices=[500, 1000, 2000, 5000], default=1000)
    commands.add_parser('demo', help='Create and index a short Nginx recording')
    search = commands.add_parser('search', help='Find screen text across recordings')
    search.add_argument('query')
    args = parser.parse_args()
    library = Library(args.data)
    if args.command == 'search':
        names = {v['id']: v['name'] for v in library.videos()}
        offset = 0
        while True:
            items, more = library.search(args.query, offset=offset)
            for item in items:
                print(f"{names[item['video_id']]}\t{item['ms'] / 1000:.3f}s\t{item['snippet']}")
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
    else:
        with args.path.open('rb') as source:
            video_id, added = library.add(source, args.path.name, args.interval_ms)
    if not added:
        library.retry(video_id, args.interval_ms)
    library.process(video_id, ScreenReader())
    print(next(v for v in library.videos() if v['id'] == video_id))


if __name__ == '__main__':
    main()
