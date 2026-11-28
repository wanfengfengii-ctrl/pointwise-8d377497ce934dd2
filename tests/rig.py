from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from json import loads
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.parse import urlsplit

from operations.http import PeerUnavailable, call_json, send_json, serve_event_api, serve_review_api


class GateHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.forward()

    def do_POST(self):
        self.forward()

    def log_message(self, format, *args):
        pass

    def forward(self):
        rule = self.server.rules.get((self.command, urlsplit(self.path).path))
        if rule == 'before':
            self.close_connection = True
            return
        body = None
        if self.command == 'POST':
            body = loads(self.rfile.read(int(self.headers['Content-Length'])))
        try:
            code, response = call_json(self.server.target, self.command, self.path, body=body)
        except PeerUnavailable:
            self.close_connection = True
            return
        if rule == 'after':
            self.close_connection = True
            return
        send_json(self, code, response)


class Gate(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(('127.0.0.1', 0), GateHandler)
        self.rules = {}
        self.target = None


def local_url(server):
    return f'http://127.0.0.1:{server.server_port}'


class ServerThread:
    def __init__(self, server):
        self.server = server
        self.thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        self.thread.start()

    @property
    def url(self):
        return local_url(self.server)

    def close(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()


class Rig:
    def __enter__(self):
        self.directory = TemporaryDirectory()
        self.event = self.review = self.gateway = None
        self.root = Path(self.directory.name)
        try:
            self.gate = Gate()
            self.gateway = ServerThread(self.gate)
            self._start_event()
            self._start_review()
        except BaseException:
            self.close()
            raise
        return self

    def _start_event(self, port=0):
        self.event = ServerThread(serve_event_api(self.root / 'event.sqlite3', self.gateway.url, port))

    def _start_review(self, port=0):
        server = serve_review_api(self.root / 'review.sqlite3', self.event.url, port)
        self.gate.target = local_url(server)
        self.review = ServerThread(server)

    def restart(self, *roles):
        for role in roles:
            running = getattr(self, role)
            port = running.server.server_port
            running.close()
            setattr(self, role, None)
            if role == 'event':
                self._start_event(port)
            else:
                self._start_review(port)

    def close(self):
        for running in (self.review, self.event, self.gateway):
            if running is not None:
                running.close()
        self.directory.cleanup()

    def __exit__(self, *exc):
        self.close()

    def request(self, role, method, path, **fields):
        url = getattr(self, role).url
        if method == 'POST':
            return call_json(url, method, path, body=fields)
        return call_json(url, method, path, query=fields)


class RelayCase(unittest.TestCase):
    def setUp(self):
        self.rig = self.enterContext(Rig())

    def expect(self, role, method, path, expected, **fields):
        status, result = self.rig.request(role, method, path, **fields)
        self.assertEqual(status, expected, result)
        return result

    def event(self, method, path, expected=200, **fields):
        return self.expect('event', method, path, expected, **fields)

    def review(self, method, path, expected=200, **fields):
        return self.expect('review', method, path, expected, **fields)

    def open_group(self, group='G', runners=('P', 'Q')):
        for index, runner in enumerate(runners, 1):
            self.event('POST', '/entries', group_id=group, runner_id=runner, display_number=f'0{index}')
        self.event('POST', '/rosters', group_id=group)
        self.event('POST', '/timing', group_id=group)

    def observe(self, oid, seconds, candidates, group='G', expected=200):
        return self.event('POST', '/observations', expected, group_id=group,
                          observation_id=oid, seconds=seconds, candidates=candidates)

    def ready_group(self, group='G', candidates=(('P', 'Q'), ('P', 'Q')), seconds=(10, 12)):
        self.open_group(group)
        self.observe('A12', seconds[1], candidates[1], group)
        self.observe('A10', seconds[0], candidates[0], group)
        self.event('POST', '/cutoffs', group_id=group)

    def amend(self, request_id='E1', candidates=('P',), expected=200, group='G', oid='A12'):
        return self.event('POST', '/amendments', expected, request_id=request_id,
                          group_id=group, observation_id=oid, candidates=candidates)

    def decide(self, request_id, oid, runner, expected=200, group='G'):
        return self.review('POST', '/decisions', expected, request_id=request_id,
                           group_id=group, observation_id=oid, runner_id=runner)
