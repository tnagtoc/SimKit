import os
import time
import traceback

from simkit_core import paths

_MAX_BYTES = 524288


def _write(level, msg):
    try:
        path = paths.log_path()
        if os.path.exists(path) and os.path.getsize(path) > _MAX_BYTES:
            os.replace(path, path + '.old')
        with open(path, 'a', encoding='utf-8') as f:
            f.write('{} [{}] {}\n'.format(time.strftime('%Y-%m-%d %H:%M:%S'), level, msg))
    except Exception:
        pass


def info(msg):
    _write('INFO', msg)


def error(msg, exc=True):
    if exc:
        msg = msg + '\n' + traceback.format_exc()
    _write('ERROR', msg)
