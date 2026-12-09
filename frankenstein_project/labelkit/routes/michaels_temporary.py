"""HTTP visit control with local scratch files or shared Catalyst checkpoints.

HTTP start/close requests own the visit. Expired batches are swept on activity.
Local uploads, workers and downloads hold references until deletion is safe.
"""
from contextlib import contextmanager
from pathlib import Path
import re
import shutil
import tempfile
import threading
import uuid
import hashlib
import time

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from labelkit.michaels_sessions import SessionLock, SessionStore
from labelkit.jobs import RESULT_JOBS, RESULT_REPORTS, RESULT_JOBS_LOCK
from labelkit.runtime import BASE_DIR, LOGGER, LABELKIT_CONFIG_PROFILE, _require_permission, _request_actor
from labelkit.app_config import env_bool, is_catalyst_runtime
from labelkit import michaels_weekly as batches
from labelkit.michaels_processing import process_sources

router = APIRouter(prefix='/michaels/temporary', tags=['Michaels temporary batches'])
VISITS = {}
RESULT_VISITS = {}
MUTEX = threading.RLock()
_process_root = None
_process_lock = None


def remove_scratch(path, parent):
    # Only delete generated UUID children of this application's scratch directory.
    path, parent = path.resolve(), parent.resolve()
    if path.parent != parent or not re.fullmatch(r'[a-f0-9]{32}', path.name):
        raise ValueError('Invalid Michaels scratch directory.')
    shutil.rmtree(path)


def process_root():
    global _process_root, _process_lock
    with MUTEX:
        if _process_root is not None:
            return _process_root
        key = hashlib.sha256(str(BASE_DIR.resolve()).encode()).hexdigest()[:16]
        parent = Path(tempfile.gettempdir()) / ('labelkit-michaels-visits-' + key)
        parent.mkdir(exist_ok=True)
        sweep_lock = SessionLock(parent / "processes.lock")
        try:
            # Recover only abandoned scratch folders; another server's OS lock protects
            # its live data. No guessed retention period or idle-session timeout.
            for child in parent.iterdir():
                if not child.is_dir() or not re.fullmatch(r'[a-f0-9]{32}', child.name):
                    continue
                try:
                    lock = SessionLock(child / 'process.lock')
                except HTTPException:
                    continue
                lock.close()
                remove_scratch(child, parent)
            _process_root = parent / uuid.uuid4().hex
            _process_root.mkdir()
            _process_lock = SessionLock(_process_root / 'process.lock')
        finally:
            sweep_lock.close()
        return _process_root


class VisitStore(SessionStore):
    def __init__(self, visit, root):
        self.visit = visit
        super().__init__(root)

    def create_run(self, *args, **kwargs):
        value = super().create_run(*args, **kwargs)
        with MUTEX:
            RESULT_VISITS[value['result_id']] = self.visit
        return self.visit.attach(value)

    def worker_started(self):
        self.visit.retain(allow_closed=True)

    def worker_finished(self):
        self.visit.release()


class Visit:
    def __init__(self, owner):
        self.id, self.owner = uuid.uuid4().hex, owner
        self.closed, self.references = False, 0
        self.last_seen = time.time()
        self.created = self.last_seen
        self.root = process_root() / self.id
        self.store = VisitStore(self, self.root)
        with MUTEX:
            VISITS[self.id] = self

    def attach(self, value):
        return dict(value, download_acquire=self.retain, download_release=self.release, visit_active=lambda: not self.closed)

    def retain(self, allow_closed=False):
        with MUTEX:
            if self.closed and not allow_closed:
                raise HTTPException(410, 'This temporary batch ended. Enter Michaels to start fresh.')
            self.references += 1

    def release(self):
        with MUTEX:
            self.references -= 1
            self._cleanup()

    @contextmanager
    def hold(self):
        self.retain()
        try:
            yield self
        finally:
            self.release()

    def close(self):
        with MUTEX:
            self.closed = True
            VISITS.pop(self.id, None)
            self._cleanup()

    def _cleanup(self):
        if not self.closed or self.references:
            return
        ids = [key for key, value in RESULT_VISITS.items() if value is self]
        with RESULT_JOBS_LOCK:
            for key in ids:
                RESULT_JOBS.pop(key, None)
                RESULT_REPORTS.pop(key, None)
                RESULT_VISITS.pop(key, None)
        if self.root.exists():
            try:
                remove_scratch(self.root, self.root.parent)
            except OSError:
                LOGGER.exception('Could not remove temporary Michaels scratch folder; startup recovery will retry.')


def temporary_result(result_id, request=None):
    if request is not None and cloud_enabled():
        from labelkit import michaels_cloud_http as cloud
        return cloud.result(request, result_id, actor(request), process_root())
    with MUTEX:
        visit = RESULT_VISITS.get(result_id)
        if visit is None or visit.closed:
            return None
        value = visit.store.load_run(result_id)
        return visit.attach(value) if value else None


def actor(connection, permission='view'):
    _require_permission(connection, permission)
    if isinstance(connection, Request) and connection.method == 'POST':
        origin = connection.headers.get('origin')
        if origin and not same_origin(origin, connection):
            raise HTTPException(403, 'Batch requests must come from this application.')
    local = LABELKIT_CONFIG_PROFILE == 'local' and not is_catalyst_runtime()
    if not env_bool('MICHAELS_TEMPORARY_BATCHES', local):
        raise HTTPException(503, 'Temporary Michaels batches are disabled for this service.')
    user = _request_actor(connection)
    return str(user.get('user_id') or user.get('email') or user.get('name') or 'local')


def visit_for(request, visit_id, permission='view'):
    owner = actor(request, permission)
    with MUTEX:
        visit = VISITS.get(visit_id)
        if visit is None or visit.owner != owner:
            raise HTTPException(410, 'This temporary batch ended. Enter Michaels to start fresh.')
        if time.time() - visit.last_seen >= 3600:
            visit.close()
            raise HTTPException(410, 'This inactive batch expired. Start a new batch.')
        visit.last_seen = time.time()
        return visit


def cloud_enabled():
    return LABELKIT_CONFIG_PROFILE == 'catalyst' or is_catalyst_runtime()


@router.post('/start')
def start(request: Request):
    owner = actor(request, 'generate')
    if cloud_enabled():
        from labelkit import michaels_cloud_http as cloud
        return cloud.start(request, owner)
    with MUTEX:
        for old in list(VISITS.values()):
            if time.time() - old.last_seen >= 3600:
                old.close()
        if any(visit.owner == owner for visit in VISITS.values()):
            raise HTTPException(409,'Continue your existing batch, or confirm clearing it before starting fresh.')
        return {'visit_id': Visit(owner).id}


@router.get('')
def choices(request: Request):
    owner = actor(request)
    if cloud_enabled():
        from labelkit import michaels_cloud_http as cloud
        return cloud.choices(request,owner)
    result = []
    with MUTEX:
        for visit in list(VISITS.values()):
            if time.time()-visit.last_seen >= 3600:
                visit.close()
            elif visit.owner == owner:
                state = batches.overview(visit.store,owner,'current')
                result.append(dict(visit_id=visit.id,created=visit.created,
                                   **{key:state.get(key) for key in ('total','completed','has_xml','has_pdf','saved_result_id')}))
    return {'batches':sorted(result,key=lambda item:item['created'],reverse=True)}


def same_origin(origin, connection):
    from urllib.parse import urlsplit
    value = urlsplit(origin)
    host = connection.headers.get('host', '')
    if cloud_enabled():
        # AppSail's documented Host includes the container port. Browser origins
        # use the public HTTPS endpoint, so discard only that internal port.
        forwarded = urlsplit('//' + host)
        try:
            return (value.scheme == 'https' and value.port in (None, 443)
                    and bool(value.hostname) and value.hostname == forwarded.hostname)
        except ValueError:
            return False
    return value.scheme in {'http','https'} and value.netloc.lower() == host.lower()


@router.get('/{visit_id}')
def overview(request: Request, visit_id: str):
    if cloud_enabled():
        from labelkit import michaels_cloud_http as cloud
        return cloud.overview(request, visit_id, actor(request))
    with visit_for(request, visit_id).hold() as visit:
        return batches.overview(visit.store, visit.owner, 'current')


@router.post('/{visit_id}')
async def process(request: Request, visit_id: str, total: int = Form(...),
                  xml_files: list[UploadFile] | None = File(None),
                  pdf_files: list[UploadFile] | None = File(None)):
    if cloud_enabled():
        from labelkit import michaels_cloud_http as cloud
        return await cloud.submit(request, visit_id, actor(request, 'generate'), total, xml_files, pdf_files, process_root())
    with visit_for(request, visit_id, 'generate').hold() as visit:
        return await process_sources(visit.store, visit.owner, 'current', total, xml_files, pdf_files)


@router.post('/{visit_id}/close')
def close(request: Request, visit_id: str, confirmed: bool = Form(False)):
    owner = actor(request,'generate')
    if not confirmed:
        raise HTTPException(400,'Confirm that you have downloaded what you need and want to permanently clear this batch.')
    if cloud_enabled():
        from labelkit import michaels_cloud_http as cloud
        cloud.repository(request).close(visit_id, owner)
        return {'closed': True}
    visit_for(request, visit_id).close()
    return {'closed': True}
