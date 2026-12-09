"""Actual HTTP acceptance for temporary Michaels visits."""
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

import pymupdf as fitz
import pytest
from contextlib import contextmanager

from pipelines.michaels.common import _resolve_tesseract_cmd, _resolve_poppler_bin_dir
from michaels_fixtures import xml_fixture, shipping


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
