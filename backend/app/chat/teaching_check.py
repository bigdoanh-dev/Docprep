"""A complete, indexed contract for teaching verification, independent of verdicts.

The first line is a server-created envelope. The rest remains numbered claims
for readability and compatibility with other providers. No source text controls
the decoder's list of required IDs. Invalid shape is never a negative verdict.
"""
import json

PREFIX = 'Teaching check contract: '
VERSION = 'teaching-check-v2'
VERDICTS = {'yes', 'partial', 'no'}


class CheckFormatError(Exception):
    def __init__(self, reason):
        self.reason = reason
        super().__init__('checker_format: ' + reason)


def envelope(count):
    return PREFIX + json.dumps({'version': VERSION, 'count': count}) + '\n\n'


def count(user):
    if not isinstance(user, str) or not user.startswith(PREFIX):
        return None
    try:
        meta = json.loads(user.split('\n', 1)[0][len(PREFIX):])
    except (ValueError, TypeError):
        return None
    if not isinstance(meta, dict):
        return None
    n = meta.get('count')
    return n if (meta.get('version') == VERSION and type(n) is int and n > 0) else None


def schema(user):
    n = count(user)
    if n is None:
        return None
    fields = {str(i): {'type': 'string', 'enum': ['yes', 'partial', 'no']} for i in range(n)}
    values = {'type': 'object', 'properties': fields, 'required': list(fields), 'additionalProperties': False}
    return {'type': 'object', 'properties': {'verdicts': values}, 'required': ['verdicts'], 'additionalProperties': False}


def decode(data, expected):
    if not isinstance(data, dict) or set(data) != {'verdicts'}:
        raise CheckFormatError('root')
    raw = data['verdicts']
    if isinstance(raw, dict):
        if set(raw) != {str(i) for i in range(expected)}:
            raise CheckFormatError('indices')
        verdicts = [raw[str(i)] for i in range(expected)]
    elif isinstance(raw, list):  # Other providers may follow the documented indexed-array form.
        if len(raw) != expected:
            raise CheckFormatError('count')
        mapped = {}
        for item in raw:
            if not isinstance(item, dict) or set(item) != {'i', 'verdict'} or type(item['i']) is not int:
                raise CheckFormatError('item')
            index = item['i']
            if index in mapped or not 0 <= index < expected:
                raise CheckFormatError('indices')
            mapped[index] = item['verdict']
        verdicts = [mapped[i] for i in range(expected)]
    else:
        raise CheckFormatError('verdicts')
    if any(not isinstance(v, str) or v not in VERDICTS for v in verdicts):
        raise CheckFormatError('value')
    return verdicts
