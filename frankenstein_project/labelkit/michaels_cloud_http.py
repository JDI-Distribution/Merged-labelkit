"""Short HTTP control requests for shared Catalyst Michaels batches."""
import asyncio
from contextlib import ExitStack
import shutil
import threading
import uuid
from weakref import WeakValueDictionary

from fastapi import HTTPException, UploadFile

from labelkit.file_operations import save_upload_file
from labelkit.michaels_cloud import CloudRepository, SharedSessionStore, cleanup_expired, remote_overview, remote_result
from labelkit.runtime import _init_catalyst_app, _request_actor, LOGGER

_repositories = WeakValueDictionary()
_repository_guard = threading.Lock()


def repository(request):
    app = _init_catalyst_app(request)
    if app is None:
        raise HTTPException(503, 'Catalyst batch storage is unavailable.')
    user = _request_actor(request)
    owner = str(user.get('user_id') or user.get('email') or user.get('name'))
    with _repository_guard:
        repo = _repositories.get(owner)
        if repo is None:
            repo = CloudRepository(app)
            _repositories[owner] = repo
        else:
            # The SDK snapshots request credentials. Active browser polls supply
            # fresh credentials to this user's existing worker; none are saved.
            repo.app = app
        return repo


def start(request, owner):
    repo = repository(request)
    key = repo.create_exclusive(owner)
    # Cleanup is independent of creating the user's batch; errors are logged and
    # closed rows remain available for a later cleanup attempt.
    def sweep():
        try:
            cleanup_expired(repo)
        except Exception:
            LOGGER.exception('Temporary Michaels cleanup needs retrying.')
    threading.Thread(target=sweep, daemon=True).start()
    return {'visit_id': key}


def choices(request, owner):
    repo = repository(request)
    def sweep():
        try:
            cleanup_expired(repo)
        except Exception:
            LOGGER.exception('Temporary Michaels cleanup needs retrying.')
    threading.Thread(target=sweep,daemon=True).start()
    return {'batches':repo.owned(owner)}


def overview(request, key, owner):
    return remote_overview(repository(request), key, owner)


def result(request, key, owner, root):
    return remote_result(repository(request), key, owner, root)


async def submit(request, key, owner, total, xml_files, pdf_files, root):
    if type(total) is not int or not 1 <= total <= 9007199254740991:
        raise HTTPException(400, 'Enter a positive whole number for total orders in this batch.')
    repo = repository(request)
    try:
        token, head = repo.claim(key, owner)
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        _, current = repo.read(key, owner)
        if not current.get('active_result'):
            raise
        return dict(result_id=current['active_result'], reused_result=False,
                    detail='Rejoining the current execution. Any newly selected files can be added with Continue batch after it finishes.')
    result_id = uuid.uuid4().hex
    staging, workspace = root / uuid.uuid4().hex, root / uuid.uuid4().hex
    staging.mkdir()
    uploads = []
    try:
        for field, files, suffix in [('xml_files',xml_files or [],'.xml'),('pdf_files',pdf_files or [],'.pdf')]:
            for upload in files:
                if not (upload.filename or '').lower().endswith(suffix):
                    raise HTTPException(400, f'Expected a {suffix} upload.')
                path = staging / (uuid.uuid4().hex + suffix)
                name = upload.filename
                await save_upload_file(upload, path)
                uploads.append((field, name, path))
        repo.insert(result_id, owner, dict(kind='result', visit=key, status='processing'), parent=key)
        def active(current):
            if (current.get('lease') or {}).get('token') != token:
                raise HTTPException(409, 'Execution ownership changed. Refresh the batch.')
            return dict(current, active_result=result_id)
        head = repo.mutate(key, owner, active)
    except BaseException:
        repo.release(key, owner, token)
        shutil.rmtree(staging)
        raise

    def prepare():
        store = None
        started = False
        try:
            store = SharedSessionStore(repo, key, owner, workspace, head, token)
            store.pending_result_id = result_id
            from labelkit.michaels_processing import process_sources
            with ExitStack() as files:
                fields = dict(xml_files=[], pdf_files=[])
                for field, name, path in uploads:
                    fields[field].append(UploadFile(files.enter_context(path.open('rb')), filename=name))
                receipt = asyncio.run(process_sources(store, owner, 'current', total, **fields))
            if receipt['result_id'] != result_id:
                repo.mutate(result_id, owner, lambda row: dict(row, alias=receipt['result_id'],detail=receipt['detail']))
            started = store.has_worker('') and receipt['result_id'] == result_id
            # XML-only batches have no background worker.
            run = store.load_run(receipt['result_id'])
            if run and run['status'] != 'processing':
                started = False
        except Exception as exc:
            LOGGER.exception('Michaels batch preparation did not complete.')
            try:
                repo.mutate(result_id, owner, lambda row: dict(row, status='error', detail=str(exc)))
            except HTTPException as ended:
                if ended.status_code != 410:
                    raise
        finally:
            shutil.rmtree(staging, ignore_errors=True)
            if not started:
                if store:
                    store.finish()
                else:
                    repo.release(key, owner, token)

    threading.Thread(target=prepare, daemon=True).start()
    return dict(result_id=result_id, detail='Files received. Restoring saved progress and checking new files…',
                reused_result=False)
