"""Source reuse and worker launch for temporary Michaels batches."""
import os
import threading
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import pymupdf as fitz
from fastapi import HTTPException

from labelkit import michaels_weekly as weekly
from labelkit.file_operations import save_upload_file, unique_upload_destination
from labelkit.jobs import MAX_ACTIVE_JOBS, RESULT_JOBS, RESULT_JOBS_LOCK, run_michaels_generation_job
from labelkit.michaels_sessions import ExecutionState, NUMBERING_STYLE, file_digest

async def save_source(upload, folder, reserved, suffix):
    if not (upload.filename or "").lower().endswith(suffix):
        raise HTTPException(400, f"Expected a {suffix} upload.")
    path = unique_upload_destination(folder, upload.filename, reserved)
    await save_upload_file(upload, path)
    with path.open("rb+") as source:
        os.fsync(source.fileno())
    return path, file_digest(path)


def launch(store, run, lock):
    with RESULT_JOBS_LOCK:
        if sum(job.get("status") == "processing" for job in RESULT_JOBS.values()) >= MAX_ACTIVE_JOBS:
            run.update(status="error", detail="Two document jobs are already running. Wait for one to finish, then continue this batch.")
            store.save_run(run)
            raise HTTPException(429, run["detail"])
        RESULT_JOBS[run["result_id"]] = {**run, "durable_save": store.save_run,
                                      "progress_save": getattr(store, 'save_progress', store.save_run)}
    def execute():
        try:
            for path, expected_hash in run["input_hashes"].items():
                if file_digest(Path(path)) != expected_hash:
                    raise ValueError("A saved source file changed or is missing. Execution stopped before reusing checkpoints.")
            state = ExecutionState(store, run)
            run_michaels_generation_job(run["result_id"], run["xml_paths"], run["pdf_paths"],
                                       run["group_by_pdf"], run["pdf_display_names"], execution_state=state)
        except Exception as exc:
            run.update(status="error", detail=str(exc))
            store.save_run(run)
            with RESULT_JOBS_LOCK:
                RESULT_JOBS.pop(run["result_id"], None)
        finally:
            lock.close()
            if hasattr(store, 'worker_finished'):
                store.worker_finished()
    if hasattr(store, 'worker_started'):
        store.worker_started()
    try:
        threading.Thread(target=execute, daemon=True).start()
    except BaseException:
        run.update(status="error", detail="Execution could not start. Keep this page open and try again.")
        store.save_run(run)
        with RESULT_JOBS_LOCK:
            RESULT_JOBS.pop(run["result_id"], None)
        lock.close()
        if hasattr(store, 'worker_finished'):
            store.worker_finished()
        raise


async def process_sources(store, owner, week_start, total, xml_files, pdf_files):
    session = weekly.configure_week(store,owner,week_start,total)
    lock = store.acquire(session['id'])
    handed_off = False
    try:
        session = store.get(session['id'],owner)
        if not session['is_current']:
            raise HTTPException(409, 'The active batch changed. Refresh before adding files.')
        inputs = weekly.source_inputs(store,session)
        known_hashes = set(inputs['input_hashes'].values())
        folder = store.directory(session['id']) / 'uploads' / uuid.uuid4().hex
        folder.mkdir(parents=True)
        reserved, added, reused = set(), 0, 0
        for uploads,suffix,field in [(xml_files or [],'.xml','xml_paths'),(pdf_files or [],'.pdf','pdf_paths')]:
            for upload in uploads:
                path, fingerprint = await save_source(upload,folder,reserved,suffix)
                if fingerprint in known_hashes:
                    path.unlink()  # Remove only this newly uploaded identical copy.
                    reused += 1
                    continue
                inputs[field].append(str(path))
                inputs['input_hashes'][str(path)] = fingerprint
                known_hashes.add(fingerprint)
                if suffix == '.pdf':
                    inputs['pdf_display_names'].append(Path(upload.filename.replace('\\','/')).name)
                added += 1
        if (not added and session['run'] and session['run']['status'] in {'complete','partial','needs_matching'}
                and session['run'].get('numbering_total') == total
                and session['run'].get('numbering_style') == NUMBERING_STYLE):
            return dict(result_id=session['run']['result_id'],detail='Known files are already included in this batch. Reusing saved results; no orders were reprocessed.',reused_files=reused,added_files=0,reused_result=True)
        if not inputs['xml_paths'] and not inputs['pdf_paths']:
            raise HTTPException(400,'Upload XML or shipping labels to start this batch.')
        try:
            weekly.inventory(inputs)
        except ValueError as exc:
            raise HTTPException(409,str(exc))
        except (ET.ParseError,fitz.FileDataError) as exc:
            raise HTTPException(400,'Could not read an uploaded XML or PDF. Previous batch progress is unchanged. '+str(exc))
        run = store.create_run(session,dict(**inputs,group_by_pdf=session['ordering']=='pdf',weekly=True,
                                numbering_total=total,numbering_style=NUMBERING_STYLE),continuation=True)
        if not inputs['pdf_paths']:
            run.update(status='needs_matching',detail=f"XML saved for {len(inputs['xml_inventory'])} orders. Add their shipping-label PDFs to continue.",
                       report={'summary':{'output_pages':0,'pending_pages':0},'rows':[]})
            store.save_run(run)
        else:
            launch(store,run,lock)
            handed_off = True
        return dict(result_id=run['result_id'],detail=run['detail'],reused_files=reused,added_files=added,reused_result=False)
    finally:
        if not handed_off:
            lock.close()
