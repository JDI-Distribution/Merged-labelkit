"""Shared adapter contract tests. These do not establish authenticated Catalyst compatibility."""
import io
import json
import sqlite3
import threading
import time
import uuid
from unittest.mock import patch

import pymupdf as fitz
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from labelkit.michaels_cloud import CloudRepository, SharedSessionStore, LeaseLost, cleanup_expired, remote_result
from labelkit import michaels_cloud_http
from labelkit.routes import michaels_temporary as temporary
from michaels_fixtures import xml_fixture, shipping
from server import app


class Stream(io.BytesIO):
    def raise_for_status(self): pass
    def iter_content(self, size):
        while data := self.read(size): yield data


class Folder:
    def __init__(self, parent, key): self.parent, self.key, self.files = parent, key, {}
    def to_dict(self): return {'id':self.key}
    def upload_file(self, name, stream):
        key=uuid.uuid4().hex; self.files[key]=stream.read(); return {'id':key}
    def download_file(self, key): return self.files[key]
    def get_file_stream(self, key): return Stream(self.files[key])
    def delete_file(self, key): self.files.pop(key,None)
    def delete(self): self.files.clear(); self.parent.folders.pop(self.key,None)


class FakePlatform:
    def __init__(self):
        self.db=sqlite3.connect(':memory:',check_same_thread=False); self.db.row_factory=sqlite3.Row
        self.db.execute('CREATE TABLE MichaelsTemporaryBatches (ROWID INTEGER PRIMARY KEY, BatchID TEXT UNIQUE, ParentID TEXT, Owner TEXT, Revision TEXT, Payload TEXT)')
        self.lock=threading.RLock(); self.folders={}
    def datastore(self): return self
    def table(self,name): return self
    def zcql(self): return self
    def stratus(self): return self
    def bucket(self,name): return self
    def put_object(self,key,stream):
        prefix,part=key.split('/')
        self.folders.setdefault(prefix,Folder(self,prefix)).files[key]=stream.read();return True
    def get_object(self,key): return self.folders[key.split('/')[0]].files[key]
    def delete_object(self,key):
        folder=self.folders.get(key.split('/')[0])
        if folder:folder.files.pop(key,None)
    def delete_path(self,prefix):self.folders.pop(prefix.rstrip('/'),None)
    def list_paged_objects(self, prefix=None,max_keys=None):
        folder=self.folders.get(prefix.rstrip('/'));return {'contents':list(folder.files) if folder else []}
    def execute_query(self,query):
        with self.lock:
            rows=self.db.execute(query+(' RETURNING *' if query.startswith('UPDATE ') else '')).fetchall(); self.db.commit()
            return [{'MichaelsTemporaryBatches':dict(row)} for row in rows]
    def insert_row(self,row):
        with self.lock:
            self.db.execute('INSERT INTO MichaelsTemporaryBatches (BatchID,ParentID,Owner,Revision,Payload) VALUES (?,?,?,?,?)',tuple(row[k] for k in ('BatchID','ParentID','Owner','Revision','Payload'))); self.db.commit()
    def delete_rows(self,ids):
        with self.lock:
            self.db.executemany('DELETE FROM MichaelsTemporaryBatches WHERE ROWID=?',[(key,) for key in ids]); self.db.commit()
    def create_folder(self,name):
        key=uuid.uuid4().hex; self.folders[key]=Folder(self,key); return self.folders[key]
    def folder(self,key): return self.folders[key]


def test_claims_fence_replaced_worker_and_preserve_new_owner(tmp_path):
    repo=CloudRepository(FakePlatform()); key=repo.create('owner')
    token,head=repo.claim(key,'owner')
    with pytest.raises(HTTPException) as busy: repo.claim(key,'owner')
    assert busy.value.status_code==409
    repo.mutate(key,'owner',lambda h:dict(h,lease=dict(token=token,until=0)))
    newer,_=repo.claim(key,'owner')
    with pytest.raises(LeaseLost):repo.renew(key,'owner',token)
    repo.release(key,'owner',token)
    assert repo.read(key,'owner')[1]['lease']['token']==newer
    with pytest.raises(HTTPException):repo.read(key,'other-owner')


def test_progress_publishes_metadata_without_file_checkpoints_and_fences_old_worker(tmp_path):
    from labelkit.michaels_weekly import configure_week, source_inputs
    platform=FakePlatform(); repo=CloudRepository(platform); key=repo.create('owner')
    token,head=repo.claim(key,'owner')
    store=SharedSessionStore(repo,key,'owner',tmp_path/'worker',head,token)
    try:
        session=configure_week(store,'owner','current',100)
        store.pending_result_id=uuid.uuid4().hex
        repo.insert(store.pending_result_id,'owner',dict(kind='result',visit=key),parent=key)
        run=store.create_run(session,dict(**source_inputs(store,None),group_by_pdf=True,weekly=True),continuation=True)
        snapshot=repo.read(key,'owner')[1]['snapshot']
        with patch.object(store,'checkpoint',wraps=store.checkpoint) as checkpoint, patch.object(platform,'put_object',wraps=platform.put_object) as upload, patch('labelkit.michaels_cloud.time.monotonic',side_effect=[0,1,2,4]):
            for detail in ('Checking saved orders','Skipped intermediate update','93 saved orders reused; 7 newly generated'):
                store.save_progress(dict(run,detail=detail))
            assert checkpoint.call_count==0 and upload.call_count==0
            assert repo.read(key,'owner')[1]['snapshot']==snapshot
            job=remote_result(repo,run['result_id'],'owner',tmp_path/'downloads')
            assert job['detail']=='93 saved orders reused; 7 newly generated'
            repo.mutate(key,'owner',lambda h:dict(h,lease=dict(token=token,until=0)))
            newer,_=repo.claim(key,'owner')
            with pytest.raises(LeaseLost):store.save_progress(dict(run,detail='stale progress'))
            assert repo.read(key,'owner')[1]['lease']['token']==newer
    finally:
        store.finish()


def test_inactive_cleanup_removes_only_expired_batches():
    platform=FakePlatform(); repo=CloudRepository(platform)
    expired,active=repo.create('owner'),repo.create('owner')
    row,head=repo.read(expired,'owner')
    head['last_seen']=time.time()-3601
    platform.db.execute('UPDATE MichaelsTemporaryBatches SET Payload=? WHERE ROWID=?',(json.dumps(head),row['ROWID']));platform.db.commit()
    child=uuid.uuid4().hex;repo.insert(child,'owner',dict(kind='result',visit=expired),parent=expired)
    cleanup_expired(repo)
    assert repo.read(expired,'owner',closed=True)[1]['closed'] is True
    assert repo.row(active) is not None and not platform.folders
    repo.mutate(expired,'owner',lambda h:dict(h,closed_at=time.time()-121),closed=True)
    cleanup_expired(repo)
    assert repo.row(expired) is None and repo.row(child) is None


def test_interrupted_checkpoint_survives_lost_workspace(tmp_path):
    import shutil
    from labelkit.michaels_weekly import configure_week, source_inputs, inventory
    from labelkit.michaels_sessions import ExecutionState, file_digest
    platform=FakePlatform(); repo=CloudRepository(platform); key=repo.create('owner')
    token,head=repo.claim(key,'owner')
    original=SharedSessionStore(repo,key,'owner',tmp_path/'first-instance',head,token)
    session=configure_week(original,'owner','current',750)
    xml,pdf=original.root/'orders.xml',original.root/'labels.pdf'
    xml.write_bytes(xml_fixture((1,)));pdf.write_bytes(shipping(1))
    inputs=source_inputs(original,None)
    inputs.update(xml_paths=[str(xml)],pdf_paths=[str(pdf)],pdf_display_names=['labels.pdf'],
                  input_hashes={str(xml):file_digest(xml),str(pdf):file_digest(pdf)})
    inventory(inputs)
    run=original.create_run(session,dict(**inputs,group_by_pdf=True,weekly=True),continuation=True)
    state=ExecutionState(original,run)
    state.save_ocr((0,'1Z999AA10123456781','40000001','100'))
    original.stop.set()  # Simulate an instance dying without releasing its lease.
    shutil.rmtree(original.root)
    repo.mutate(key,'owner',lambda h:dict(h,lease=dict(token=token,until=0)))
    token,head=repo.claim(key,'owner')
    recovered=SharedSessionStore(repo,key,'owner',tmp_path/'second-instance',head,token)
    assert recovered.get(session['id'],'owner')['weekly_total']==750
    assert recovered.get(session['id'],'owner')['owner']=='owner'
    restored=recovered.get(session['id'],'owner')
    assert restored['run']['status']=='interrupted'
    assert len(source_inputs(recovered,restored)['xml_paths'])==1
    assert ExecutionState(recovered,restored['run']).cached_ocr(0)==(0,'1Z999AA10123456781','40000001','100')
    recovered.finish()


def test_simultaneous_claims_allow_only_one_worker():
    from concurrent.futures import ThreadPoolExecutor
    repo=CloudRepository(FakePlatform()); key=repo.create('owner')
    def claim():
        try:return repo.claim(key,'owner')[0]
        except HTTPException as exc:assert exc.status_code==409
    with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(lambda _:claim(),range(4)))
    assert sum(result is not None for result in results)==1


def test_retry_after_lost_receipt_rejoins_existing_execution(tmp_path):
    repo=CloudRepository(FakePlatform());key=repo.create('Local user');token,head=repo.claim(key,'Local user')
    result_id=uuid.uuid4().hex
    repo.insert(result_id,'Local user',dict(kind='result',visit=key),parent=key)
    repo.mutate(key,'Local user',lambda h:dict(h,active_result=result_id))
    with patch.object(temporary,'cloud_enabled',return_value=True), patch.object(temporary,'process_root',return_value=tmp_path), patch.object(michaels_cloud_http,'repository',return_value=repo), TestClient(app) as client:
        # Local identity in this test uses name because no user_id/email exists.
        reply=client.post('/michaels/temporary/'+key,data={'total':'750'})
        assert reply.status_code==200,reply.text
        assert reply.json()['result_id']==result_id
        assert repo.read(key,'Local user')[1]['lease']['token']==token


def test_http_partial_continue_rehydrates_on_other_instance_and_closes(tmp_path):
    platform=FakePlatform(); repo=CloudRepository(platform)
    with patch.object(temporary,'cloud_enabled',return_value=True), patch.object(temporary,'process_root',return_value=tmp_path), patch.object(michaels_cloud_http,'repository',return_value=repo), TestClient(app) as client:
        visit=client.post('/michaels/temporary/start').json()['visit_id']; url='/michaels/temporary/'+visit
        def submit(files):
            reply=client.post(url,data={'total':'3'},files=files)
            assert reply.status_code==200,reply.text
            key=reply.json()['result_id']; deadline=time.monotonic()+60
            while True:
                response=client.get('/results/'+key+'/status');assert response.status_code==200,response.text
                state=response.json();assert state['status']!='error',state
                if state['status']!='processing':return key,state
                assert time.monotonic()<deadline,state
                time.sleep(.05)
        first,state=submit([('xml_files',('orders.xml',xml_fixture((1,2,3)),'application/xml')),('pdf_files',('Week_49_US.pdf',shipping(1),'application/pdf'))])
        assert state['status']=='complete'
        assert state['report']['summary']['new_packing_lists']==1
        assert state['report']['summary']['reused_packing_lists']==0
        assert client.get(url).json()['completed']==1
        with fitz.open(stream=client.get('/results/'+first+'/file').content,filetype='pdf') as doc:
            assert '1 of 3' in doc[2].get_text()
        # Every next cloud request reads the shared checkpoint instead of VISITS.
        temporary.VISITS.clear()
        second,state=submit([('pdf_files',('Week_49_CAN.pdf',shipping(2),'application/pdf'))])
        assert state['report']['summary']['new_packing_lists']==1
        assert state['report']['summary']['reused_packing_lists']==1
        import zipfile
        with zipfile.ZipFile(io.BytesIO(client.get('/results/'+second+'/file').content)) as archive:
            assert len(archive.namelist())==2
            for number,name in enumerate(archive.namelist(),1):
                with fitz.open(stream=archive.read(name),filetype='pdf') as doc:
                    assert f'{number} of 3' in doc[2].get_text()
        assert client.get(url).json()['completed']==2
        before=len(platform.folders)
        duplicate,state=submit([('pdf_files',('same.pdf',shipping(2),'application/pdf'))])
        assert state['report']['summary']['new_packing_lists']==0
        assert state['report']['summary']['reused_packing_lists']==2
        assert client.get(url).json()['completed']==2
        assert state['status']=='complete'
        assert len(platform.folders)==before
        assert client.post(url+'/close').status_code==400
        assert client.get(url).status_code==200
        assert client.post(url+'/close',data={'confirmed':'true'}).status_code==200
        assert client.get(url).status_code==410
        assert client.get('/results/'+second+'/status').status_code==404
        assert not platform.folders
