import argparse
from pathlib import Path

from waitress import serve

from screencast.web import MAX_UPLOAD, create_app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Screencast Diff')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=7921)
    parser.add_argument('--data', type=Path, default=Path(__file__).resolve().parent / 'data')
    args = parser.parse_args()
    app = create_app(args.data)
    print(f'Screencast Diff at http://{args.host}:{args.port}', flush=True)
    serve(app, host=args.host, port=args.port, threads=6, max_request_body_size=MAX_UPLOAD + 1024**2)
