import json


class Problem(Exception):
    def __init__(self, http_status, code, *, state=None, **details):
        super().__init__(code)
        self.http_status = http_status
        default = {
            400: 'invalid', 404: 'not_found', 409: 'conflict',
            503: 'unavailable',
        }
        self.body = {'status': state or default[http_status], 'code': code, **details}


def require_text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise Problem(400, 'invalid_text', field=field)
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise Problem(400, 'invalid_text', field=field) from exc
    return value


def require_integer(value, field):
    if type(value) is not int:
        raise Problem(400, 'invalid_integer', field=field)
    return value


def pack(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'))
