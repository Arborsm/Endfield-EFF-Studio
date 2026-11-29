"""queue.* methods: session-level batch conversion queue.

The queue is intentionally memory-only (per the plan: conversions queues do
not persist across sessions). Items are conversion option objects identical
to ``efmi.convert`` params plus an id and display name. ``queue.start``
runs pending items sequentially, one conversion job at a time, emitting
``queue.changed`` notifications on every mutation.
"""
from __future__ import annotations

import itertools
import threading
import time
from pathlib import Path

from studio.server.context import ServerContext
from studio.server.methods.efmi import build_convert_command
from studio.server.rpc import invalid_params


class SessionQueue:
    def __init__(self, ctx: ServerContext) -> None:
        self.ctx = ctx
        self._items: list[dict] = []
        self._counter = itertools.count(1)
        self._lock = threading.Lock()
        self._running = False
        self._current_job = None
        self._thread: threading.Thread | None = None

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [dict(item) for item in self._items]

    def _changed(self) -> None:
        self.ctx.notify('queue.changed', {
            'items': self.snapshot(),
            'running': self._running,
            'currentJobId': self._current_job.id if self._current_job else None,
        })

    def add(self, entries: list[dict]) -> list[dict]:
        added = []
        with self._lock:
            for entry in entries:
                item = dict(entry)
                item['queueId'] = f'q{next(self._counter)}'
                item.setdefault('name', Path(str(item.get('modDir') or 'mod')).name)
                item['status'] = 'pending'
                item['addedAt'] = time.time()
                self._items.append(item)
                added.append(dict(item))
        self._changed()
        return added

    def remove(self, queue_id: str) -> bool:
        with self._lock:
            before = len(self._items)
            self._items = [i for i in self._items if i['queueId'] != queue_id or i['status'] == 'running']
        changed = len(self._items) != before
        if changed:
            self._changed()
        return changed

    def reorder(self, queue_ids: list[str]) -> None:
        with self._lock:
            order = {qid: idx for idx, qid in enumerate(queue_ids)}
            self._items.sort(key=lambda i: order.get(i['queueId'], len(order)))
        self._changed()

    def start(self) -> bool:
        with self._lock:
            if self._running:
                return False
            if not any(i['status'] == 'pending' for i in self._items):
                return False
            self._running = True
        self._thread = threading.Thread(target=self._run_loop, name='queue-runner', daemon=True)
        self._thread.start()
        self._changed()
        return True

    def cancel(self) -> None:
        with self._lock:
            self._running = False
            job = self._current_job
        if job is not None:
            self.ctx.jobs.cancel(job.id)
        self._changed()

    def _set_item(self, queue_id: str, **patch) -> None:
        with self._lock:
            for item in self._items:
                if item['queueId'] == queue_id:
                    item.update(patch)

    def _run_loop(self) -> None:
        while True:
            with self._lock:
                if not self._running:
                    break
                item = next((i for i in self._items if i['status'] == 'pending'), None)
            if item is None:
                break
            self._set_item(item['queueId'], status='running')
            self._changed()
            try:
                opts = {k: v for k, v in item.items() if k not in ('queueId', 'name', 'status', 'addedAt', 'jobId', 'error')}
                cmd = build_convert_command(self.ctx, opts)
                job = self.ctx.jobs.start('convert', cmd, cwd=self.ctx.resource_root, label=item['name'])
                self._current_job = job
                self._set_item(item['queueId'], jobId=job.id)
                # Wait for completion by polling the job object (jobs are
                # single-writer; the manager mutates status in place).
                while job.status == 'running':
                    if not self._running:
                        self.ctx.jobs.cancel(job.id)
                    time.sleep(0.2)
                status = 'done' if job.status == 'done' else ('cancelled' if job.status == 'cancelled' else 'error')
                self._set_item(item['queueId'], status=status, error=job.error or '')
            except Exception as exc:  # noqa: BLE001 - item isolation
                self._set_item(item['queueId'], status='error', error=str(exc))
            self._current_job = None
            self._changed()
        with self._lock:
            self._running = False
            self._current_job = None
        self._changed()


def queue_for(ctx: ServerContext) -> SessionQueue:
    existing = getattr(ctx, '_session_queue', None)
    if existing is None:
        existing = SessionQueue(ctx)
        ctx._session_queue = existing  # noqa: SLF001 - deliberate cross-module cache
    return existing


def register(registry: dict) -> None:

    def queue_list(ctx: ServerContext, params):
        q = queue_for(ctx)
        return {'items': q.snapshot(), 'running': q._running}

    def queue_add(ctx: ServerContext, params):
        if not isinstance(params, dict):
            raise invalid_params('queue.add expects an object')
        entries = params.get('items')
        if entries is None and params.get('modDir'):
            entries = [{k: v for k, v in params.items() if k != 'items'}]
        if not isinstance(entries, list) or not entries:
            raise invalid_params('queue.add requires a non-empty "items" list')
        for entry in entries:
            if not isinstance(entry, dict) or not entry.get('modDir'):
                raise invalid_params('every queue item requires "modDir"')
        return {'added': queue_for(ctx).add(entries)}

    def queue_remove(ctx: ServerContext, params):
        qid = str((params or {}).get('queueId') or '')
        if not qid:
            raise invalid_params('queue.remove requires "queueId"')
        return {'removed': queue_for(ctx).remove(qid)}

    def queue_reorder(ctx: ServerContext, params):
        ids = (params or {}).get('queueIds') if isinstance(params, dict) else None
        if not isinstance(ids, list):
            raise invalid_params('queue.reorder requires "queueIds" list')
        queue_for(ctx).reorder([str(x) for x in ids])
        return {'ok': True}

    def queue_start(ctx: ServerContext, params):
        return {'started': queue_for(ctx).start()}

    def queue_cancel(ctx: ServerContext, params):
        queue_for(ctx).cancel()
        return {'ok': True}

    registry['queue.list'] = queue_list
    registry['queue.add'] = queue_add
    registry['queue.remove'] = queue_remove
    registry['queue.reorder'] = queue_reorder
    registry['queue.start'] = queue_start
    registry['queue.cancel'] = queue_cancel
