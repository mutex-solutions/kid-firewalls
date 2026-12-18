"""Portable defaults. Listener addresses are loopback unless a container opts in."""
import json
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = json.loads((ROOT / 'config/defaults.json').read_text(encoding='utf-8'))
VERSION = DEFAULTS['version']
BUILD = DEFAULTS['build']
if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', VERSION) or type(BUILD) is not int or BUILD < 1:
    raise ValueError('invalid package metadata')


def port(name, environ=None):
    env = os.environ if environ is None else environ
    value = str(env.get('KIDFW_' + name.upper(), DEFAULTS[name]))
    if not re.fullmatch('[0-9]{1,5}', value) or not 0 <= int(value) <= 65535:
        raise ValueError('invalid ' + name)
    return int(value)


def db_path(environ=None):
    env = os.environ if environ is None else environ
    value = env.get('KIDFW_DB')
    if not value:
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError('KIDFW_DB must be absolute')
    return str(path)


def bind_host(environ=None):
    env = os.environ if environ is None else environ
    value = env.get('KIDFW_BIND_HOST', '127.0.0.1')
    if value not in ('127.0.0.1', '0.0.0.0'):
        raise ValueError('KIDFW_BIND_HOST must be 127.0.0.1 or 0.0.0.0')
    return value
