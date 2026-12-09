"""Shared, fenced Michaels checkpoints; SQLite remains the local working ledger.

The table contains only batch/result pointers. Immutable file chunks and a
manifest live under a private Stratus prefix per visit. Publishing a manifest
uses a conditional ZCQL update, so a replaced worker cannot publish stale work.
"""
from __future__ import annotations

from contextlib import closing
import copy
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import uuid
import hashlib

from fastapi import HTTPException

from labelkit.michaels_sessions import SessionStore, atomic_bytes, canonical, digest, file_digest, checkpoint_lock

TABLE = 'MichaelsTemporaryBatches'
BUCKET = 'jdi-labelkit-michaels-temporary'
# Recovery lease, not an execution deadline. Renewed independently of OCR work.
HEARTBEAT_SECONDS = 10
LEASE_SECONDS = 120
# Small transport chunks bound memory use independently of PDF size.
CHUNK_BYTES = 16 * 1024 * 1024


class StratusObjects:
    def __init__(self, repository, head):
        self.repository, self.head = repository, head
        self.prefix = valid_id(head['folder']) + '/'
        self.bucket = repository.app.stratus().bucket(BUCKET)

    def check_key(self, key):
        if not key.startswith(self.prefix) or '/' in key[len(self.prefix):]:
            raise ValueError('Object is outside this temporary batch.')
        return key

    def upload_file(self, name, stream):
        self.repository.read(self.head['folder'])
        key = self.prefix + uuid.uuid4().hex
        if not self.bucket.put_object(key, stream):
            raise RuntimeError('Stratus did not confirm the checkpoint upload.')
        try:
            self.repository.read(self.head['folder'])
        except BaseException:
            self.bucket.delete_object(key)
            raise
        return {'id':key}

    def download_file(self, key):
        return self.bucket.get_object(self.check_key(key))

    def delete_file(self, key):
        self.bucket.delete_object(self.check_key(key))

    def delete(self):
        self.bucket.delete_path(self.prefix)

    def empty(self):
        return not self.bucket.list_paged_objects(prefix=self.prefix, max_keys=1)['contents']


def sql(value):
    return "'" + str(value).replace('\\', '\\\\').replace("'", "''") + "'"


def valid_id(value):
    if not re.fullmatch('[a-f0-9]{32}', str(value)):
        raise HTTPException(404, 'Batch not found.')
    return value


class LeaseLost(RuntimeError):
    pass


class CloudRepository:
    def __init__(self, app):
        if app is None:
            raise HTTPException(503, 'Catalyst batch storage is unavailable.')
        self.app = app

    @property
    def table(self):
        return self.app.datastore().table(TABLE)

    def row(self, key):
        valid_id(key)
        rows = self.app.zcql().execute_query(f'SELECT * FROM {TABLE} WHERE BatchID={sql(key)}')
        return next((item.get(TABLE, item) for item in rows), None)

    def read(self, key, owner=None, *, closed=False):
        row = self.row(key)
        if row is None or (owner is not None and row['Owner'] != owner):
            raise HTTPException(410, 'This temporary batch ended. Enter Michaels to start fresh.')
        value = json.loads(row['Payload'])
        if value.get('closed') and not closed:
            raise HTTPException(410, 'This temporary batch ended. Enter Michaels to start fresh.')
        if not closed and value.get('kind') == 'batch' and time.time()-value['last_seen'] >= 3600:
            raise HTTPException(410, 'This inactive batch expired. Start a new batch.')
        return row, value

    def insert(self, key, owner, value, parent=None):
        return self.table.insert_row(dict(BatchID=valid_id(key), Owner=owner,
                                          ParentID=parent or key, Revision=uuid.uuid4().hex, Payload=canonical(value).decode()))

    def mutate(self, key, owner, change, *, closed=False):
        # Conflicts are retried from the current row; never overwrite a newer head.
        for _ in range(8):
            row, value = self.read(key, owner, closed=closed)
            next_value = change(copy.deepcopy(value))
            revision = uuid.uuid4().hex
            updated = self.app.zcql().execute_query(
                f'UPDATE {TABLE} SET Revision={sql(revision)}, Payload={sql(canonical(next_value).decode())} '
                f'WHERE ROWID={sql(row["ROWID"])} AND Revision={sql(row["Revision"])}')
            # Verified against Development: conditional UPDATE returns the changed
            # row, or [] when another writer already changed Revision.
            if any(item.get(TABLE,item).get('Revision') == revision for item in updated):
                return next_value
        raise HTTPException(409, 'Batch progress changed. Refresh and try again.')

    def create(self, owner):
        key = uuid.uuid4().hex
        self.insert(key, owner, dict(kind='batch', folder=key, snapshot=None,
                                    root=None, lease=None, last_seen=time.time(), created=time.time(), closed=False))
        return key

    def owned(self, owner):
        result = []
        cursor = '0'
        while True:
            rows = self.app.zcql().execute_query(
                f'SELECT * FROM {TABLE} WHERE Owner={sql(owner)} AND ROWID>{sql(cursor)} ORDER BY ROWID ASC LIMIT 200')
            if not rows:
                break
            for item in rows:
                row = item.get(TABLE,item)
                cursor = str(row['ROWID'])
                head = json.loads(row['Payload'])
                if head.get('kind') != 'batch' or head.get('closed') or time.time()-head['last_seen'] >= 3600:
                    continue
                result.append(dict(visit_id=row['BatchID'],created=head.get('created',head['last_seen']),
                                   **head.get('summary',{})))
        return sorted(result,key=lambda item:item['created'],reverse=True)

    def create_exclusive(self, owner):
        # A short-lived owner lock prevents two tabs from creating separate fresh
        # batches at the same time. It contains no order data and is removed.
        key = hashlib.sha256(('michaels-start:'+owner).encode()).hexdigest()[:32]
        if self.row(key) is None:
            try:
                self.insert(key,owner,dict(kind='start_lock',lease=None,last_seen=time.time()))
            except Exception:
                row = self.row(key)
                if not row or row['Owner'] != owner or json.loads(row['Payload']).get('kind') != 'start_lock':
                    raise
        token, _ = self.claim(key,owner)
        try:
            if self.owned(owner):
                raise HTTPException(409,'Continue your existing batch, or confirm clearing it before starting fresh.')
            return self.create(owner)
        finally:
            row = self.row(key)
            if row and (json.loads(row['Payload']).get('lease') or {}).get('token') == token:
                self.app.zcql().execute_query(f'DELETE FROM {TABLE} WHERE ROWID={sql(row["ROWID"])} AND Revision={sql(row["Revision"])}')

    def folder(self, head):
        return StratusObjects(self, head)

    def touch(self, key, owner):
        return self.mutate(key, owner, lambda h: dict(h, last_seen=time.time()))

    def claim(self, key, owner):
        token = uuid.uuid4().hex
        def take(head):
            lease = head.get('lease')
            if lease and lease['until'] > time.time():
                raise HTTPException(409, 'This batch is processing. Its progress is shown below.')
            return dict(head, lease=dict(token=token, until=time.time()+LEASE_SECONDS), last_seen=time.time())
        return token, self.mutate(key, owner, take)

    def renew(self, key, owner, token):
        def change(head):
            if (head.get('lease') or {}).get('token') != token:
                raise LeaseLost('This execution was replaced. Its newer checkpoints were preserved.')
            return dict(head, lease=dict(token=token, until=time.time()+LEASE_SECONDS))
        return self.mutate(key, owner, change)

    def release(self, key, owner, token):
        def change(head):
            if (head.get('lease') or {}).get('token') == token:
                head['lease'] = None
            return head
        return self.mutate(key, owner, change)

    def close(self, key, owner):
        def revoke(head):
            if head.get('kind') != 'batch':
                raise HTTPException(404,'Batch not found.')
            return dict(head,closed=True,lease=None,closed_at=head.get('closed_at',time.time()))
        head = self.mutate(key, owner, revoke, closed=True)
        # Revocation is committed before deleting any files. Retain the closed row
        # if cleanup fails so a later cleanup can finish instead of orphaning data.
        self.folder(head).delete()
        # Prefix deletion is asynchronous. Keep the revoked pointer until a later
        # activity confirms deletion, also catching late in-flight uploads.
        if not self.folder(head).empty() or time.time()-head['closed_at'] < LEASE_SECONDS:
            return
        while True:
            rows = self.app.zcql().execute_query(f'SELECT ROWID FROM {TABLE} WHERE ParentID={sql(key)} LIMIT 200')
            if not rows:
                break
            self.table.delete_rows([item.get(TABLE, item)['ROWID'] for item in rows])


def relocate(value, old, new):
    if isinstance(value, str):
        normalized = value.replace('\\', '/')
        old = old.replace('\\', '/') if old else old
        return new + normalized[len(old):] if old and (normalized == old or normalized.startswith(old + '/')) else value
    if isinstance(value, list):
        return [relocate(item, old, new) for item in value]
    if isinstance(value, dict):
        return {relocate(k, old, new): relocate(v, old, new) for k, v in value.items()}
    return value


class SharedSessionStore(SessionStore):
    def __init__(self, repository, visit_id, owner, root, head, token=None):
        self.repository, self.visit_id, self.owner = repository, visit_id, owner
        self.head, self.token = head, token
        self.guard = threading.RLock()
        self.manifest = {}
        self.cold_entries = {}
        self.stop = threading.Event()
        self.failure = None
        self.running = False
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        if token:
            threading.Thread(target=self._heartbeat, daemon=True).start()
        try:
            if head.get('snapshot'):
                folder = repository.folder(head)
                self.manifest = json.loads(folder.download_file(head['snapshot']))
                for relative, entry in self.manifest.items():
                    if relative.startswith('runs/') and not relative.endswith('/run.json'):
                        # Prior downloadable PDFs/ZIPs stay in object storage;
                        # processing only needs sources, bundles and the ledger.
                        self.cold_entries[relative] = entry
                        continue
                    path = self.safe_path(relative)
                    self.fetch(path, entry)
                previous_root = head['root']
                for path in root.rglob('*.json'):
                    value = json.loads(path.read_text(encoding='utf-8'))
                    atomic_bytes(path, canonical(relocate(value, previous_root, root.as_posix())))
            super().__init__(root)
        except BaseException:
            self.stop.set()
            raise

    def safe_path(self, relative):
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise ValueError('Invalid shared checkpoint path.')
        return path

    def fetch(self, path, entry):
        folder = self.repository.folder(self.head)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + '.download')
        try:
            with temporary.open('wb') as output:
                for file_id in entry['chunks']:
                    output.write(folder.download_file(file_id))
            if file_digest(temporary) != entry['digest']:
                raise ValueError('Shared checkpoint failed its integrity check.')
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def _heartbeat(self):
        while not self.stop.wait(HEARTBEAT_SECONDS):
            try:
                with self.guard:
                    self.repository.renew(self.visit_id, self.owner, self.token)
            except Exception as exc:
                self.failure = exc
                return

    def has_worker(self, session_id):
        # This workspace is held by the cloud lease, not another instance's OS lock.
        return bool(self.token and self.running)

    def capture(self, path, previous, folder):
        with checkpoint_lock(path):
            checksum = file_digest(path)
            if previous and previous['digest'] == checksum:
                return previous
            chunks = []
            with path.open('rb') as source:
                while data := source.read(CHUNK_BYTES):
                    part = self.root / (uuid.uuid4().hex + '.tmp')
                    try:
                        part.write_bytes(data)
                        with part.open('rb') as stream:
                            chunks.append(str(folder.upload_file(uuid.uuid4().hex, stream)['id']))
                    finally:
                        part.unlink(missing_ok=True)
            return dict(digest=checksum, chunks=chunks)

    def save_run(self, value):
        super().save_run(value)
        self.checkpoint(terminal_run=value)

    def save_progress(self, value):
        # Progress is metadata, not new recoverable work. Keep the local run
        # current and publish at the browser's two-second polling cadence;
        # OCR, bundle, ledger and terminal saves still checkpoint immediately.
        super().save_run(value)
        with self.guard:
            if self.failure:
                raise self.failure
            now = time.monotonic()
            if now - getattr(self, '_progress_saved_at', float('-inf')) < 2:
                return
            def publish(head):
                if (head.get('lease') or {}).get('token') != self.token:
                    raise LeaseLost('Execution ownership changed; the newer checkpoint was preserved.')
                return dict(head, progress=dict(result_id=value['result_id'], detail=value['detail']))
            self.head = self.repository.mutate(self.visit_id, self.owner, publish)
            self._progress_saved_at = now

    def checkpoint(self, terminal_run=None):
        if not self.token:
            return
        with self.guard:
            if self.failure:
                raise self.failure
            self.repository.renew(self.visit_id, self.owner, self.token)
            folder = self.repository.folder(self.head)
            old = self.manifest
            manifest = dict(self.cold_entries)
            from labelkit.michaels_weekly import overview
            public = overview(self, self.owner, 'current')
            atomic_bytes(self.root / 'cloud-overview.json', canonical(public))
            # sqlite backup gives a transactionally consistent ledger; copying an
            # open SQLite file can otherwise omit its journal/WAL contents.
            snapshot = self.root / 'ledger-checkpoint.sqlite3'
            with closing(sqlite3.connect(self.database)) as source, closing(sqlite3.connect(snapshot)) as target:
                source.backup(target)
            paths = [path for path in self.root.rglob('*') if path.is_file()
                     and path.name not in {'sessions.sqlite3', 'worker.lock'}
                     and not path.name.endswith(('.tmp', '.download', '-journal', '-wal', '-shm'))]
            for path in paths:
                relative = 'sessions.sqlite3' if path == snapshot else path.relative_to(self.root).as_posix()
                manifest[relative] = self.capture(path, old.get(relative), folder)
            manifest_path = self.root / (uuid.uuid4().hex + '.tmp')
            try:
                manifest_path.write_bytes(canonical(manifest))
                with manifest_path.open('rb') as stream:
                    file_id = str(folder.upload_file('checkpoint-' + uuid.uuid4().hex, stream)['id'])
            finally:
                manifest_path.unlink(missing_ok=True)
            def publish(head):
                if (head.get('lease') or {}).get('token') != self.token:
                    raise LeaseLost('Execution ownership changed; the newer checkpoint was preserved.')
                terminal = bool(terminal_run and terminal_run['result_id'] == (public.get('run') or {}).get('result_id')
                                and terminal_run['status'] in {'complete','partial','needs_matching','error'})
                return dict(head, snapshot=file_id, root=self.root.as_posix(),
                            summary={key:public.get(key) for key in ('total','completed','has_xml','has_pdf','saved_result_id')},
                            progress=None if terminal else head.get('progress'),
                            lease=None if terminal else dict(token=self.token, until=time.time()+LEASE_SECONDS))
            previous_snapshot = self.head.get('snapshot')
            self.head = self.repository.mutate(self.visit_id, self.owner, publish)
            self.manifest = manifest
            # Old versions are no longer referenced after the head is committed.
            keep = {item for entry in manifest.values() for item in entry['chunks']}
            obsolete = {item for entry in old.values() for item in entry['chunks']} - keep
            if previous_snapshot:
                obsolete.add(previous_snapshot)
            for item in obsolete:
                try:
                    folder.delete_file(item)
                except Exception:
                    # The visit folder still owns failed deletions and close retries.
                    pass

    def create_run(self, *args, **kwargs):
        if getattr(self, 'pending_result_id', None):
            kwargs['run_id'] = self.pending_result_id
        value = super().create_run(*args, **kwargs)
        value['cloud_batch'] = self.visit_id
        self.save_run(value)
        self.checkpoint()
        return value

    def worker_started(self):
        self.running = True

    def worker_finished(self):
        self.running = False
        self.finish()

    def finish(self):
        self.stop.set()
        if self.token:
            try:
                self.repository.release(self.visit_id, self.owner, self.token)
            except HTTPException as exc:
                if exc.status_code != 410:
                    raise
            finally:
                self.token = None
        import shutil
        shutil.rmtree(self.root, ignore_errors=True)

def remote_json(repository, head, manifest, relative):
    entry = manifest.get(relative)
    if entry is None:
        return None
    data = b''.join(repository.folder(head).download_file(item) for item in entry['chunks'])
    if digest(data) != entry['digest']:
        raise ValueError('Shared checkpoint failed its integrity check.')
    return json.loads(data)


def read_remote(repository, key, owner, relative):
    # A publisher can retire an old manifest while an HTTP reader is starting.
    # Retry only when the published snapshot actually changed, not on bad data.
    while True:
        _, head = repository.read(key, owner)
        try:
            if not head.get('snapshot'):
                return head, {}, None
            manifest = json.loads(repository.folder(head).download_file(head['snapshot']))
            return head, manifest, remote_json(repository, head, manifest, relative)
        except Exception:
            _, current = repository.read(key, owner)
            if current.get('snapshot') == head.get('snapshot'):
                raise


def remote_overview(repository, key, owner):
    head = repository.touch(key, owner)
    if not head.get('snapshot'):
        from labelkit.michaels_weekly import weekly_report
        result = dict(batch_id=None, total=None, completed=0, remaining=None, missing=[],
                      unrepresented=None, has_xml=False, has_pdf=False, xml_orders=0,
                      run=None, saved_result_id=None)
        result['report'] = weekly_report(result, [], {})
    else:
        head, manifest, result = read_remote(repository, key, owner, 'cloud-overview.json')
    if lease_active(head) and head.get('active_result') and head['active_result'] != (result.get('run') or {}).get('result_id'):
        result['run'] = dict(result_id=head['active_result'], status='processing', output_path=None,
                             detail='Restoring saved progress and checking new files…')
    if result and result.get('run') and result['run']['status'] == 'processing' and not lease_active(head):
        result['run'].update(status='interrupted', detail='Execution stopped. Continue batch will reuse saved progress.')
    return result


def lease_active(head):
    return bool(head.get('lease') and head['lease']['until'] > time.time())


def remote_result(repository, result_id, owner, cache_root):
    try:
        _, index = repository.read(result_id, owner)
        if index.get('kind') != 'result':
            return None
        if index.get('alias'):
            result = remote_result(repository, index['alias'], owner, cache_root)
            if result and index.get('detail'):
                result['detail'] = index['detail']
            if result and result.get('report'):
                result['report'] = copy.deepcopy(result['report'])
                summary = result['report'].setdefault('summary', {})
                summary.update(reused_packing_lists=summary.get('matched_pages', 0), new_packing_lists=0)
            return result
        _, head = repository.read(index['visit'], owner)
    except HTTPException as exc:
        if exc.status_code == 410:
            return None
        raise
    job = None
    manifest = {}
    if head.get('snapshot'):
        head, manifest, job = read_remote(repository, index['visit'], owner, f'runs/{result_id}/run.json')
    job = job or dict(result_id=result_id, owner=owner, kit='michaels', status=index.get('status','processing'),
                      detail=index.get('detail','Saving uploaded files and restoring batch checkpoints…'))
    if index.get('status') == 'error':
        job.update(status='error', detail=index['detail'])
    progress = head.get('progress') or {}
    if job['status'] == 'processing' and progress.get('result_id') == result_id:
        job['detail'] = progress['detail']
    if job['status'] == 'processing' and not lease_active(head):
        job.update(status='interrupted', detail='Execution stopped. Continue batch will reuse saved progress; completed orders keep their numbers.')
    target = cache_root / uuid.uuid4().hex
    job = relocate(job, head.get('root'), target.as_posix())
    def prepare(path):
        path = Path(path)
        relative = path.relative_to(target).as_posix()
        entry = manifest.get(relative)
        if entry is None:
            raise HTTPException(404, 'This file has not been checkpointed yet. Refresh the batch.')
        # Use the streaming reader without constructing/replaying the full ledger.
        reader = object.__new__(SharedSessionStore)
        reader.repository, reader.head = repository, head
        reader.fetch(path, entry)
    job['prepare_file'] = prepare
    job['file_cleanup'] = lambda: __import__('shutil').rmtree(target, ignore_errors=True)
    return job


def cleanup_expired(repository, now=None):
    """Run on subsequent Michaels activity; no scheduled job or order history."""
    now = time.time() if now is None else now
    # Iterate immutable ROWID order; deletes do not shift the next page's cursor.
    cursor = '0'
    while True:
        rows = repository.app.zcql().execute_query(
            f'SELECT * FROM {TABLE} WHERE ROWID>{sql(cursor)} ORDER BY ROWID ASC LIMIT 200')
        if not rows:
            return
        for item in rows:
            row = item.get(TABLE, item)
            cursor = str(row['ROWID'])
            head = json.loads(row['Payload'])
            if head.get('kind') == 'start_lock' and not lease_active(head) and now-head['last_seen'] >= LEASE_SECONDS:
                repository.app.zcql().execute_query(f'DELETE FROM {TABLE} WHERE ROWID={sql(row["ROWID"])} AND Revision={sql(row["Revision"])}')
                continue
            if head.get('kind') != 'batch':
                continue
            if head.get('closed') or now-head['last_seen'] >= 3600:
                def expire(current):
                    if not current.get('closed') and now-current['last_seen'] < 3600:
                        raise HTTPException(409, 'This batch is still active.')
                    return dict(current, closed=True, lease=None)
                try:
                    repository.mutate(row['BatchID'], row['Owner'], expire, closed=True)
                    repository.close(row['BatchID'], row['Owner'])
                except HTTPException as exc:
                    if exc.status_code not in {409,410}:
                        raise
