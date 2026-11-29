"""Entry point for the studio JSON-RPC backend sidecar.

Usage (development)::

    python -m studio.server --resource-root <repo> --data-root <dir>

The process speaks newline-delimited JSON-RPC 2.0 on stdin/stdout. stderr is
free-form diagnostics. Nothing but protocol frames may reach stdout.
"""
from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path

from studio.server import rpc
from studio.version import APP_VERSION


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog='studio.server')
    parser.add_argument('--resource-root', required=True, help='read-only program resource root')
    parser.add_argument('--data-root', required=True, help='writable user data root')
    parser.add_argument('--lang', default=None, help='override UI/report language')
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    resource_root = Path(args.resource_root).resolve()
    data_root = Path(args.data_root).resolve()

    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer

    shutdown = threading.Event()

    roots = [
        {'id': 'resource', 'path': str(resource_root)},
        {'id': 'data', 'path': str(data_root)},
    ]

    def handle_ping(params):
        return {
            'echo': params,
            'server': 'studio.server',
            'version': APP_VERSION,
            'resourceRoot': str(resource_root),
            'dataRoot': str(data_root),
        }

    def handle_shutdown(params):
        shutdown.set()
        return {'ok': True}

    def handle_fs_roots(params):
        return {'roots': roots}

    methods = {
        'app.ping': handle_ping,
        'app.shutdown': handle_shutdown,
        'fs.roots': handle_fs_roots,
    }

    # Announce the initial filesystem roots before answering anything else.
    rpc.write_notification(stdout, 'fs.roots', {'roots': roots})

    for message in rpc.read_messages(stdin):
        response = rpc.dispatch(methods, message)
        if response is not None:
            rpc.write_message(stdout, response)
        if shutdown.is_set():
            break
    return 0


if __name__ == '__main__':
    sys.exit(main())
