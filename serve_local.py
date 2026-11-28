import argparse
from pathlib import Path
import signal
from tempfile import TemporaryDirectory
from threading import Thread

from operations.http import RelayRequestHandler, send_json, serve_event_api, serve_review_api


class LocalRequestHandler(RelayRequestHandler):
    def do_GET(self):
        if self.path == '/ready':
            send_json(self, 200, {'status': 'ready'})
        else:
            super().do_GET()


def local_url(server):
    return f'http://127.0.0.1:{server.server_port}'


def stop_service(signum, frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description='Run a local pair of relay services.')
    parser.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1')
    parser.add_argument('--port', type=int, required=True)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('port is out of range')
    signal.signal(signal.SIGTERM, stop_service)

    with TemporaryDirectory(prefix='relay-service-') as directory:
        root = Path(directory)
        with serve_review_api(root / 'review.sqlite3', '', 0) as review:
            with serve_event_api(root / 'event.sqlite3', local_url(review), args.port) as event:
                review.api.event_url = local_url(event)
                event.RequestHandlerClass = LocalRequestHandler
                worker = Thread(target=review.serve_forever)
                worker.start()
                try:
                    print(f'event {local_url(event)} review {local_url(review)}', flush=True)
                    event.serve_forever()
                except KeyboardInterrupt:
                    pass
                finally:
                    review.shutdown()
                    worker.join()


if __name__ == '__main__':
    main()
