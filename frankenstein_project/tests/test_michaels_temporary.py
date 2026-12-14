"""Temporary batch lifecycle and actual native OCR through HTTP."""
import io
import json
import os
import socket
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
import pymupdf as fitz
from pipelines.michaels.common import _resolve_tesseract_cmd, _resolve_poppler_bin_dir
from pathlib import Path
import time
import hashlib
import uuid
from contextlib import contextmanager

import pytest
import threading
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from server import app
from labelkit.routes import michaels_temporary as temporary
from labelkit.jobs import RESULT_JOBS
from michaels_fixtures import xml_fixture, shipping


@contextmanager
def http_visit(client, headers=None):
    reply = client.post('/michaels/temporary/start', headers=headers)
    assert reply.status_code == 200, reply.text
    value = reply.json()
    try:
        yield value
    finally:
        client.post('/michaels/temporary/' + value['visit_id'] + '/close', data={'confirmed': 'true'})


def test_atomic_checkpoints_support_concurrent_readers_and_writers():
    from labelkit.michaels_sessions import atomic_bytes, canonical, read_checkpoint
    with TemporaryDirectory() as directory:
        path = Path(directory) / 'run.json'
        atomic_bytes(path, canonical({'page': 0}))
        def writer():
            for number in range(1, 301):
                atomic_bytes(path, canonical({'page': number}))
        def reader():
            for _ in range(600):
                assert isinstance(read_checkpoint(path)['page'], int)
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(writer)] + [pool.submit(reader) for _ in range(4)]
            for future in futures:
                future.result()
        assert read_checkpoint(path)['page'] == 300
        assert not list(Path(directory).glob('*.tmp'))


@pytest.mark.skipif(not __import__('pipelines.michaels.common', fromlist=['_resolve_tesseract_cmd'])._resolve_tesseract_cmd(), reason='Requires native OCR')
@pytest.mark.parametrize('target', (1, 2))
def test_partial_output_survives_concurrent_progress_polling(target):
    import pymupdf as fitz
    with TemporaryDirectory() as directory, patch.object(temporary, 'process_root', return_value=Path(directory)):
        with TestClient(app) as client, http_visit(client) as visit:
            visit_id = visit['visit_id']
            url = '/michaels/temporary/' + visit_id
            with fitz.open() as pdf:
                with fitz.open(stream=shipping(1), filetype='pdf') as source:
                    pdf.insert_pdf(source)
                pdf.new_page(width=288,height=432).insert_text((20,60),'1Z999AA10123456782',fontname='hebo',fontsize=16)
                data = pdf.tobytes()
            stop = threading.Event()
            def poll():
                count = 0
                while not stop.is_set():
                    response = client.get(url)
                    assert response.status_code == 200, response.text
                    count += 1
                return count
            with ThreadPoolExecutor(max_workers=4) as pool:
                readers = [pool.submit(poll) for _ in range(4)]
                try:
                    response = client.post(url, data={'total': str(target)}, files=[
                        ('xml_files', ('one.xml', xml_fixture((1,)), 'application/xml')),
                        ('pdf_files', ('two.pdf', data, 'application/pdf'))])
                    assert response.status_code == 200, response.text
                    result_id = response.json()['result_id']
                    deadline = time.monotonic() + 30
                    while True:
                        job = client.get('/results/' + result_id + '/status').json()
                        assert job['status'] != 'error', job
                        if job['status'] != 'processing':
                            break
                        assert time.monotonic() < deadline
                        time.sleep(.05)
                    assert job['status'] == 'partial'
                    assert job['report']['summary']['pending_pages'] == 1
                    response = client.get('/results/' + result_id + '/file')
                    assert response.status_code == 200
                    with fitz.open(stream=response.content, filetype='pdf') as pdf:
                        assert pdf.page_count == 3
                    overview = client.get(url).json()
                    assert overview['completed'] == 1
                    assert overview['report']['summary']['xml_needed'] == max(0,target-1)
                    assert sum(row['status']=='XML match needed' for row in overview['report']['rows']) == 1
                finally:
                    stop.set()
                assert all(reader.result() > 0 for reader in readers)
            # Supplying the missing XML resolves the warning and preserves the
            # existing order even when processing exceeds the entered goal.
            response = client.post(url, data={'total': str(target)}, files={
                'xml_files': ('second.xml', xml_fixture((2,)), 'application/xml')})
            assert response.status_code == 200, response.text
            result_id = response.json()['result_id']
            deadline = time.monotonic() + 30
            while True:
                job = client.get('/results/' + result_id + '/status').json()
                assert job['status'] != 'error', job
                if job['status'] != 'processing':
                    break
                assert time.monotonic() < deadline
                time.sleep(.05)
            assert job['status'] == 'complete'
            overview = client.get(url).json()
            assert overview['completed'] == 2
            assert overview['report']['summary']['xml_needed'] == 0


@pytest.mark.skipif(not __import__('pipelines.michaels.common', fromlist=['_resolve_tesseract_cmd'])._resolve_tesseract_cmd(), reason='Requires native OCR')
def test_visit_lifecycle_and_native_output():
    with TemporaryDirectory() as directory, patch.object(temporary, 'process_root', return_value=Path(directory)):
        with TestClient(app) as client:
            with http_visit(client) as visit:
                visit_id = visit['visit_id']
                visit = temporary.VISITS[visit_id]
                url = '/michaels/temporary/' + visit_id
                assert client.get(url).json()['completed'] == 0
                response = client.post(url, data={'total':'3'}, files=[
                    ('xml_files',('orders.xml',xml_fixture(),'application/xml')),
                    ('pdf_files',('one.pdf',shipping(1),'application/pdf'))])
                assert response.status_code == 200, response.text
                result_id = response.json()['result_id']
                deadline = time.monotonic() + 30
                while True:
                    status = client.get('/results/'+result_id+'/status').json()
                    assert status['status'] != 'error', status
                    if status['status'] != 'processing': break
                    assert time.monotonic() < deadline
                    time.sleep(.05)
                assert client.get(url).json()['completed'] == 1
                output = client.get('/results/'+result_id+'/file')
                assert output.status_code == 200 and output.content.startswith(b'%PDF')
                repeated = client.post(url, data={'total':'3'}, files=[
                    ('pdf_files',('renamed.pdf',shipping(1),'application/pdf'))])
                # PDF creation metadata may differ; byte-identical repeat is tested below.
                assert repeated.status_code == 200, repeated.text
                assert visit.root.is_relative_to(Path(directory))
            deadline = time.monotonic()+30
            while visit.root.exists():
                assert time.monotonic()<deadline
                time.sleep(.05)
            assert client.get(url).status_code == 410
            assert client.get('/results/'+result_id+'/status').status_code == 404
            assert client.get('/results/'+result_id+'/report').status_code == 404
            assert client.get('/results/'+result_id+'/file').status_code == 404
            assert result_id not in RESULT_JOBS
            assert result_id not in temporary.RESULT_VISITS
            with http_visit(client) as visit:
                fresh = visit['visit_id']
                state = client.get('/michaels/temporary/'+fresh).json()
                assert fresh != visit_id
                assert (state['completed'],state['total'],state['has_pdf']) == (0,None,False)


def test_beacon_cleanup_waits_for_worker_and_download_references():
    with TemporaryDirectory() as directory, patch.object(temporary, 'process_root', return_value=Path(directory)):
        visit = temporary.Visit('owner')
        visit.store.worker_started()
        visit.retain()  # An in-flight download.
        visit.close()
        assert visit.id not in temporary.VISITS
        assert visit.root.exists()
        visit.store.worker_finished()
        assert visit.root.exists()
        visit.release()
        assert not visit.root.exists()
        visit.close()  # Repeated close after beacon is harmless.


def test_existing_batch_requires_confirmed_cleanup_before_fresh_start():
    with TemporaryDirectory() as directory, patch.object(temporary,'process_root',return_value=Path(directory)), TestClient(app) as client:
        a=client.post('/michaels/temporary/start').json()['visit_id']
        url='/michaels/temporary/'+a
        assert client.post('/michaels/temporary/start').status_code==409
        assert client.get('/michaels/temporary').json()['batches'][0]['visit_id']==a
        response=client.post(url,data={'total':'2'},files={'xml_files':('orders.xml',xml_fixture(),'application/xml')})
        assert response.status_code==200
        run=response.json()['result_id']
        repeated=client.post(url,data={'total':'2'},files={'xml_files':('same.xml',xml_fixture(),'application/xml')})
        assert repeated.json()['result_id']==run
        assert client.post(url+'/close').status_code==400
        with patch.object(temporary,'actor',return_value='someone else'):
            assert client.post(url+'/close',data={'confirmed':'true'}).status_code==410
            assert client.get('/michaels/temporary').json()['batches']==[]
        assert client.get(url).json()['has_xml']
        assert client.post(url+'/close',data={'confirmed':'true'}).status_code==200
        assert client.get('/michaels/temporary').json()['batches']==[]
        fresh=client.post('/michaels/temporary/start').json()['visit_id']
        assert fresh!=a
        client.post('/michaels/temporary/'+fresh+'/close',data={'confirmed':'true'})


def test_http_rejects_cross_origin_browser():
    with TestClient(app) as client:
        import pytest
        assert client.post('/michaels/temporary/start',headers={'origin':'https://elsewhere.example'}).status_code==403


def test_process_recovery_deletes_only_abandoned_generated_scratch():
    with TemporaryDirectory() as directory, patch.object(temporary.tempfile,'gettempdir',return_value=directory), patch.object(temporary,'_process_root',None), patch.object(temporary,'_process_lock',None):
        key=hashlib.sha256(str(temporary.BASE_DIR.resolve()).encode()).hexdigest()[:16]
        parent=Path(directory)/('labelkit-michaels-visits-'+key)
        parent.mkdir()
        abandoned=parent/uuid.uuid4().hex; abandoned.mkdir()
        (abandoned/'orders.xml').write_text('old scratch')
        live=parent/uuid.uuid4().hex; live.mkdir()
        other_lock=temporary.SessionLock(live/'process.lock')
        unrelated=parent/'keep-this'; unrelated.mkdir()
        try:
            current=temporary.process_root()
            assert current.exists()
            assert not abandoned.exists()
            assert live.exists()
            assert unrelated.exists()
        finally:
            other_lock.close()
            if temporary._process_lock: temporary._process_lock.close()


@pytest.mark.skipif(not __import__('pipelines.michaels.common',fromlist=['_resolve_tesseract_cmd'])._resolve_tesseract_cmd(),reason='Requires native OCR')
def test_full_batch_printed_counters_continue_and_keep_separate_outputs_and_break_pages():
    import io,zipfile
    import pymupdf as fitz
    from labelkit.michaels_sessions import digest
    with TemporaryDirectory() as directory, patch.object(temporary,'process_root',return_value=Path(directory)):
        with TestClient(app) as client, http_visit(client) as visit:
            url='/michaels/temporary/'+visit['visit_id']
            xml=xml_fixture((1,2,3)); first_shipping=shipping(1)
            def submit(total,files):
                response=client.post(url,data={'total':str(total)},files=files)
                assert response.status_code==200,response.text
                receipt=response.json(); deadline=time.monotonic()+30
                while True:
                    job=client.get('/results/'+receipt['result_id']+'/status').json()
                    assert job['status']!='error',job
                    if job['status']!='processing': break
                    assert time.monotonic()<deadline
                    time.sleep(.05)
                return receipt,job
            first,_=submit(3,[('xml_files',('all.xml',xml,'application/xml')),('pdf_files',('First upload.pdf',first_shipping,'application/pdf'))])
            with fitz.open(stream=client.get('/results/'+first['result_id']+'/file').content,filetype='pdf') as pdf:
                assert '1 of 3' in pdf[2].get_text()
                assert 'Order 1' not in pdf[2].get_text()
                original_pixels=[digest(pdf[i].get_pixmap().samples) for i in (0,1)]
            second,_=submit(3,[('pdf_files',('Second upload.pdf',shipping(2),'application/pdf'))])
            with zipfile.ZipFile(io.BytesIO(client.get('/results/'+second['result_id']+'/file').content)) as archive:
                assert len(archive.namelist())==2
                for number,name in enumerate(archive.namelist(),1):
                    with fitz.open(stream=archive.read(name),filetype='pdf') as pdf:
                        assert pdf.page_count==3
                        assert f'{number} of 3' in pdf[2].get_text()
            third,job=submit(3,[('pdf_files',('First upload again.pdf',first_shipping,'application/pdf')),('pdf_files',('Third upload.pdf',shipping(3),'application/pdf'))])
            assert job['status']=='complete'
            assert client.get(url).json()['completed']==3
            with zipfile.ZipFile(io.BytesIO(client.get('/results/'+third['result_id']+'/file').content)) as archive:
                assert len(archive.namelist())==3
                for number,name in enumerate(archive.namelist(),1):
                    with fitz.open(stream=archive.read(name),filetype='pdf') as pdf:
                        assert pdf.page_count==3
                        text=pdf[2].get_text()
                        assert f'{number} of 3' in text
                        assert 'Order '+str(number) not in text
            with fitz.open(stream=client.get('/results/'+third['result_id']+'/preview').content,filetype='pdf') as preview:
                assert preview.page_count==11
                assert 'PDF "First upload.pdf" END' in preview[3].get_text()
                assert 'PDF "Second upload.pdf" START' in preview[3].get_text()
                assert 'PDF "Second upload.pdf" END' in preview[7].get_text()
                assert 'PDF "Third upload.pdf" START' in preview[7].get_text()
            changed,_=submit(5,[('xml_files',('all again.xml',xml,'application/xml'))])
            assert changed['result_id']!=third['result_id']
            assert changed['reused_result'] is False
            with zipfile.ZipFile(io.BytesIO(client.get('/results/'+changed['result_id']+'/file').content)) as archive:
                for number,name in enumerate(archive.namelist(),1):
                    with fitz.open(stream=archive.read(name),filetype='pdf') as pdf:
                        assert f'{number} of 5' in pdf[2].get_text()
                        if number==1: assert original_pixels==[digest(pdf[i].get_pixmap().samples) for i in (0,1)]
            repeated,_=submit(5,[('xml_files',('same.xml',xml,'application/xml'))])
            assert repeated['result_id']==changed['result_id']
            assert repeated['reused_result'] is True


def test_cloud_feature_switch_keeps_permission_check_first():
    from fastapi import HTTPException
    with TestClient(app) as client, patch.dict('os.environ',{'MICHAELS_TEMPORARY_BATCHES':'1'}), patch.object(temporary,'LABELKIT_CONFIG_PROFILE','catalyst'), patch.object(temporary,'_require_permission',side_effect=HTTPException(401,'Sign in required')):
        assert client.get('/michaels/temporary/not-a-visit').status_code==401


def test_same_host_https_origin_works_behind_tls_proxy(tmp_path):
    with patch.object(temporary,'process_root',return_value=tmp_path), TestClient(app) as client:
        with http_visit(client,headers={'origin':'https://testserver'}) as visit:
            visit=visit['visit_id']
            assert client.get('/michaels/temporary/'+visit).status_code==200


def test_catalyst_origin_ignores_container_port_only():
    from types import SimpleNamespace
    request = SimpleNamespace(headers={'host': 'mergedlabelkit.development.catalystappsail.com:9000'})
    with patch.object(temporary, 'cloud_enabled', return_value=True):
        assert temporary.same_origin('https://mergedlabelkit.development.catalystappsail.com', request)
        assert temporary.same_origin('https://mergedlabelkit.development.catalystappsail.com:443', request)
        assert not temporary.same_origin('https://elsewhere.example', request)
        assert not temporary.same_origin('https://mergedlabelkit.development.catalystappsail.com:9000', request)
        assert not temporary.same_origin('http://mergedlabelkit.development.catalystappsail.com', request)
    with patch.object(temporary, 'cloud_enabled', return_value=False):
        assert not temporary.same_origin('https://mergedlabelkit.development.catalystappsail.com', request)
        assert temporary.same_origin('http://mergedlabelkit.development.catalystappsail.com:9000', request)


@pytest.mark.skipif(not (_resolve_tesseract_cmd() and _resolve_poppler_bin_dir()),reason='Requires native OCR')
def test_native_http_continuation_and_disconnect(tmp_path):
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0)); port=listener.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    log=(tmp_path/'server.log').open('wb')
    process=subprocess.Popen([sys.executable,'-m','uvicorn','server:app','--host','127.0.0.1','--port',str(port)],env=dict(os.environ,LABELKIT_PROFILE='local',MICHAELS_TEMPORARY_BATCHES='1'),stdout=log,stderr=log)
    def request(path,data=None,content_type='application/json'):
        value=urllib.request.Request(base+path,data=data,headers={'Content-Type':content_type})
        with urllib.request.urlopen(value,timeout=15) as response:return response.read()
    def json_get(path):return json.loads(request(path))
    @contextmanager
    def live_visit():
        value=json.loads(request('/michaels/temporary/start',b''))
        try:yield value
        finally:request('/michaels/temporary/'+value['visit_id']+'/close',b'confirmed=true','application/x-www-form-urlencoded')
    def submit(visit,pdf,name,xml=None):
        boundary='TemporaryNativeQA';chunks=[f'--{boundary}\r\nContent-Disposition: form-data; name="total"\r\n\r\n3\r\n'.encode()]
        files=[('pdf_files',name,'application/pdf',pdf)]
        if xml is not None:files.append(('xml_files','orders.xml','application/xml',xml))
        for field,filename,kind,data in files:
            chunks.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{filename}"\r\nContent-Type: {kind}\r\n\r\n'.encode(),data,b'\r\n'])
        chunks.append(f'--{boundary}--\r\n'.encode())
        receipt=json.loads(request('/michaels/temporary/'+visit,b''.join(chunks),'multipart/form-data; boundary='+boundary))
        deadline=time.monotonic()+30
        while True:
            state=json_get('/results/'+receipt['result_id']+'/status')
            assert state['status']!='error',state
            if state['status']!='processing':return receipt['result_id']
            assert time.monotonic()<deadline
            time.sleep(.05)
    try:
        deadline=time.monotonic()+20
        while True:
            try:json_get('/health');break
            except OSError:
                assert time.monotonic()<deadline,'QA server did not start'
                time.sleep(.1)
        with live_visit() as live:
            visit=live['visit_id']
            first=submit(visit,shipping(1),'US.pdf',xml_fixture((1,2,3)))
            second=submit(visit,shipping(2),'CAN.pdf')
            assert json_get('/michaels/temporary/'+visit)['completed']==2
            with zipfile.ZipFile(io.BytesIO(request('/results/'+second+'/file'))) as archive:
                assert len(archive.namelist())==2
                for number,name in enumerate(archive.namelist(),1):
                    with fitz.open(stream=archive.read(name),filetype='pdf') as pdf:
                        assert f'{number} of 3' in pdf[2].get_text()
            with fitz.open(stream=request('/results/'+second+'/preview'),filetype='pdf') as pdf:
                assert pdf.page_count==7
                assert 'US.pdf' in pdf[3].get_text() and 'CAN.pdf' in pdf[3].get_text()
        deadline=time.monotonic()+5
        while True:
            try:request('/michaels/temporary/'+visit)
            except urllib.error.HTTPError as exc:
                assert exc.code==410;break
            assert time.monotonic()<deadline
            time.sleep(.05)
        for result in (first,second):
            with pytest.raises(urllib.error.HTTPError) as caught:request('/results/'+result+'/status')
            assert caught.value.code==404
    finally:
        if os.name=='nt':subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True)
        else:process.terminate()
        process.wait(timeout=10);log.close()
