import argparse
from contextlib import closing
from dataclasses import asdict
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from json import loads
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from operations.bootstrap import initialize_event_database, initialize_review_database
from operations.close import get_closure
from operations.contract import Problem, pack, require_text
from operations.cutoff import get_cutoff, seal_observations
from operations.handover import build_handover
from operations.start import get_timing_window, open_timing
from operations.storage import open_database, read_transaction
from publication.results import publish_results, read_published_results
from review.decisions import (
    Decision, get_decision_result, get_review_amendment_result, list_formal_decisions,
    settle_amendment, submit_decision,
)
from review.evidence import assemble_review_evidence
from review.worksets import build_review_sheet, ensure_workset, get_workset
from roster.entries import add_entry
from roster.freeze import get_frozen_roster, seal_roster
from roster.groups import get_group
from timing.amendments import AmendmentRequest, get_amendment_result, submit_amendment
from timing.observations import get_observation, list_observations, record_observation


class PeerUnavailable(Exception):
    pass


def call_json(base_url, method, path, *, body=None, query=None):
    url = base_url + path
    if query:
        url += '?' + urlencode(query)
    data = None if body is None else pack(body).encode('utf-8')
    request = Request(url, data=data, method=method, headers={'Content-Type': 'application/json'})
    opener = build_opener(ProxyHandler({}))
    try:
        try:
            response = opener.open(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            status = response.code
            result = loads(response.read())
    except (URLError, OSError, HTTPException, ValueError) as error:
        raise PeerUnavailable() from error
    if not isinstance(result, dict):
        raise PeerUnavailable()
    return status, result


def require_peer_success(status, result):
    if status == 200:
        return result
    if status not in (400, 404, 409):
        raise PeerUnavailable()
    details = {key: value for key, value in result.items() if key not in ('status', 'code')}
    raise Problem(status, result['code'], state=result['status'], **details)


def _outcome_response(outcome):
    return {'accepted': 200, 'pending': 202, 'conflict': 409}[outcome['status']], outcome


def _text(fields, key):
    return require_text(fields.get(key), key)


def _known_group(database, group_id):
    group = get_group(database, group_id)
    if group is None:
        raise Problem(404, 'group_unknown')
    return group


def _group_state(database, group_id):
    with read_transaction(database):
        group = _known_group(database, group_id)
        closure = get_closure(database, group_id)
        if closure is not None:
            return {'group_id': group_id, 'phase': 'closed', 'publication_id': closure['publication_id']}
        if get_cutoff(database, group_id) is not None:
            phase = 'review'
        elif get_timing_window(database, group_id) is not None:
            phase = 'timing'
        else:
            phase = 'sealed' if group.sealed else 'draft'
        return {'group_id': group_id, 'phase': phase}


class EventAPI:
    def __init__(self, review_url):
        self.review_url = review_url

    def exchange_amendment(self, method, request):
        try:
            if method == 'POST':
                status, result = call_json(self.review_url, method, '/internal/amendments',
                                           body=request.parameters())
            else:
                status, result = call_json(self.review_url, method, '/internal/amendments',
                                           query={'request_id': request.request_id})
        except PeerUnavailable:
            return None
        parameters = request.parameters()
        if any(result.get(key) != value for key, value in parameters.items()):
            return None
        if status == 200 and result.get('status') == 'accepted' and result.get('receipt') == request.request_id:
            return result
        if status == 409 and result.get('status') == 'conflict' and result.get('code') == 'no_complete_assignment':
            return result
        return None

    def read_sheet(self, group_id):
        try:
            status, sheet = call_json(self.review_url, 'GET', '/sheets', query={'group_id': group_id})
            return require_peer_success(status, sheet)
        except PeerUnavailable:
            return {'status': 'unavailable'}
        except Problem as error:
            if error.body['status'] == 'not_ready':
                return {'status': 'not_ready'}
            raise

    def load_decisions(self, group_id):
        status, payload = call_json(self.review_url, 'GET', '/internal/decisions',
                                    query={'group_id': group_id})
        result = require_peer_success(status, payload)
        return tuple(Decision(**item) for item in result['decisions'])

    def post(self, database, path, fields):
        if path == '/amendments':
            request = AmendmentRequest.from_payload(fields)
            return _outcome_response(submit_amendment(database, request, self.exchange_amendment))
        if path not in ('/entries', '/rosters', '/timing', '/cutoffs', '/observations', '/publications'):
            raise Problem(404, 'route_unknown')
        group_id = _text(fields, 'group_id')
        if path == '/entries':
            entry = add_entry(database, group_id, fields.get('runner_id'), fields.get('display_number'))
            return 200, {'group_id': group_id, **asdict(entry)}
        if path == '/rosters':
            return 200, asdict(seal_roster(database, group_id))
        if path == '/timing':
            return 200, asdict(open_timing(database, group_id))
        if path == '/cutoffs':
            return 200, asdict(seal_observations(database, group_id))
        if path == '/observations':
            observation = record_observation(database, group_id, _text(fields, 'observation_id'),
                                             fields.get('seconds'), fields.get('candidates'))
            return 200, asdict(observation)
        publication_id = _text(fields, 'publication_id')
        return 200, publish_results(database, group_id, publication_id, self.load_decisions)

    def get(self, database, path, fields):
        if path == '/amendments':
            outcome = get_amendment_result(database, _text(fields, 'request_id'), self.exchange_amendment)
            return _outcome_response(outcome)
        if path == '/publications':
            return 200, read_published_results(database, _text(fields, 'publication_id'))
        if path not in ('/rosters', '/state', '/cutoffs', '/observations', '/handover', '/internal/evidence'):
            raise Problem(404, 'route_unknown')
        group_id = _text(fields, 'group_id')
        if path == '/rosters':
            roster = get_frozen_roster(database, group_id)
            if roster is None:
                raise Problem(404, 'frozen_roster_unknown')
            return 200, asdict(roster)
        if path == '/state':
            return 200, _group_state(database, group_id)
        if path == '/cutoffs':
            cutoff = get_cutoff(database, group_id)
            if cutoff is None:
                raise Problem(404, 'cutoff_unknown')
            return 200, asdict(cutoff)
        if path == '/observations':
            _known_group(database, group_id)
            if 'observation_id' in fields:
                item = get_observation(database, group_id, _text(fields, 'observation_id'))
                if item is None:
                    raise Problem(404, 'observation_unknown')
                return 200, asdict(item)
            return 200, {'observations': [asdict(item) for item in list_observations(database, group_id)]}
        if path == '/handover':
            return 200, asdict(build_handover(database, group_id, self.read_sheet))
        with read_transaction(database):
            evidence = assemble_review_evidence(database, group_id)
            return 200, evidence.original_payload()


class ReviewAPI:
    def __init__(self, event_url):
        self.event_url = event_url

    def fetch_evidence(self, group_id):
        status, result = call_json(self.event_url, 'GET', '/internal/evidence', query={'group_id': group_id})
        return require_peer_success(status, result)

    def post(self, database, path, fields):
        if path == '/decisions':
            decision = Decision.from_payload(fields)
            return _outcome_response(submit_decision(database, decision, self.fetch_evidence))
        if path == '/internal/amendments':
            request = AmendmentRequest.from_payload(fields)
            return _outcome_response(settle_amendment(database, request, self.fetch_evidence))
        raise Problem(404, 'route_unknown')

    def get(self, database, path, fields):
        if path == '/decisions':
            return _outcome_response(get_decision_result(database, _text(fields, 'request_id')))
        if path == '/internal/amendments':
            return _outcome_response(get_review_amendment_result(database, _text(fields, 'request_id')))
        if path not in ('/sheets', '/internal/decisions'):
            raise Problem(404, 'route_unknown')
        group_id = _text(fields, 'group_id')
        ensure_workset(database, group_id, self.fetch_evidence)
        with read_transaction(database):
            decisions = list_formal_decisions(database, group_id)
            if path == '/internal/decisions':
                return 200, {'decisions': [asdict(item) for item in decisions]}
            return 200, build_review_sheet(get_workset(database, group_id), decisions)


def send_json(handler, status, data):
    body = pack(data).encode('utf-8')
    handler.send_response(status)
    handler.send_header('Content-Type', 'application/json; charset=utf-8')
    handler.send_header('Content-Length', str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class RelayRequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def log_message(self, format, *args):
        pass

    def _fields(self, target):
        if self.command == 'GET':
            raw = parse_qs(target.query, keep_blank_values=True)
            if any(len(values) != 1 for values in raw.values()):
                raise Problem(400, 'duplicate_query_parameter')
            return {key: values[0] for key, values in raw.items()}
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size <= 0:
                raise ValueError('missing JSON body')
            fields = loads(self.rfile.read(size))
        except ValueError as error:
            raise Problem(400, 'invalid_json') from error
        if not isinstance(fields, dict):
            raise Problem(400, 'json_object_required')
        return fields

    def dispatch(self):
        try:
            target = urlsplit(self.path)
            fields = self._fields(target)
            with closing(open_database(self.server.database)) as database:
                dispatch = self.server.api.post if self.command == 'POST' else self.server.api.get
                status, result = dispatch(database, target.path, fields)
        except Problem as error:
            status, result = error.http_status, error.body
        except PeerUnavailable:
            error = Problem(503, 'peer_unavailable')
            status, result = error.http_status, error.body
        try:
            send_json(self, status, result)
        except (BrokenPipeError, ConnectionResetError):
            pass


class RelayServer(ThreadingHTTPServer):
    def __init__(self, port, database, api):
        self.database = database
        self.api = api
        super().__init__(('127.0.0.1', port), RelayRequestHandler)


def serve_event_api(database, review_url, port=0):
    initialize_event_database(database)
    return RelayServer(port, database, EventAPI(review_url))


def serve_review_api(database, event_url, port=0):
    initialize_review_database(database)
    return RelayServer(port, database, ReviewAPI(event_url))


def main():
    parser = argparse.ArgumentParser(description='Run one local relay finish service.')
    parser.add_argument('role', choices=('event', 'review'))
    parser.add_argument('--database', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--peer-port', type=int, required=True)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535 or not 1 <= args.peer_port <= 65535:
        parser.error('port is out of range')
    serve = serve_event_api if args.role == 'event' else serve_review_api
    with serve(args.database, f'http://127.0.0.1:{args.peer_port}', args.port) as server:
        print(f'{args.role} listening on 127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
