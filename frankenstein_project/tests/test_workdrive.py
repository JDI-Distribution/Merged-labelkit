"""Transfer safety tests; the fake service does not establish live OAuth compatibility."""
import copy
from datetime import datetime
import io
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch
import zipfile
import pymupdf

from fastapi import HTTPException
from starlette.requests import Request

from labelkit import workdrive as wd
from labelkit.workdrive_local import LocalDrive
from labelkit.routes import workdrive as routes


class FakeDrive:
    def __init__(self):
        self.objects, self.uploads = {}, 0
        self.after_upload = None

    def info(self, key):
        if key in wd.FOLDERS.values():
            return dict(id=key, is_folder=True, parent_id=wd.ROOT_FOLDER)
        return self.objects[key]

    def find(self, value):
        return next((row for row in self.objects.values() if row['name'] == value['filename'] and row['parent_id'] == value['folder']), None)

    def upload(self, value, stream):
        self.uploads += 1
        self.objects[str(self.uploads)] = dict(id=str(self.uploads), name=value['filename'], parent_id=value['folder'], data=stream.read())
        if self.after_upload:
            self.after_upload()

    def verify(self, value, remote):
        item = self.objects[remote['id']]
        if item['parent_id'] != value['folder'] or wd.sha(item['data']) != value['sha256']:
            raise HTTPException(409, 'File verification failed; app copy retained.')
        return dict(file_id=item['id'], url='https://workdrive.zoho.com/file/' + item['id'], verified_at='test')


class WorkDriveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.repo = wd.Repository(root=self.temp.name)
        self.drive = FakeDrive()
        self.actor = dict(user_id='123', name='Warehouse User', email='warehouse@example.test')
        self.request = Request({'type': 'http', 'headers': []})

    def tearDown(self):
        self.temp.cleanup()

    def prepare(self, data=b'exact approved bytes', reference='000123', source=None, actor=None):
        return wd.prepare(self.repo, io.BytesIO(data), 'packinglist', reference, 'MPL', 'Customer', actor or self.actor, '.pdf', source)

    def save(self, value, **kwargs):
        return wd.transfer(self.repo, self.drive, value['id'], **kwargs)

    def test_exact_bytes_and_receipt_survive_repository_restart_without_rerender(self):
        value = self.prepare()
        self.assertNotIn('staging', value)
        saved = self.save(value)
        restarted = wd.Repository(root=self.temp.name)
        self.assertEqual(restarted.get(value['id'])[1]['file_id'], saved['file_id'])
        again = wd.transfer(restarted, self.drive, value['id'])
        self.assertEqual(again['url'], saved['url'])
        self.assertEqual(self.drive.uploads, 1)
        self.assertEqual(self.drive.objects['1']['data'], b'exact approved bytes')
        wd.clean_staging(self.repo, value['id'])
        self.assertTrue(self.repo.get(value['id'])[1]['staging_removed'])

    def test_uncertain_success_reconciles_without_second_upload(self):
        value = self.prepare()
        def disconnected():
            raise HTTPException(502, 'Connection interrupted after upload')
        self.drive.after_upload = disconnected
        with self.assertRaises(HTTPException):
            self.save(value)
        self.assertEqual(self.repo.get(value['id'])[1]['state'], 'uploading')
        self.drive.after_upload = None
        self.assertEqual(self.save(value)['state'], 'saved')
        self.assertEqual(self.drive.uploads, 1)

    def test_uncertain_missing_upload_never_reissues_and_keeps_staged_bytes(self):
        value = self.prepare()
        with patch.object(self.drive, 'upload', side_effect=OSError('disconnect before response')):
            with self.assertRaises(OSError):
                self.save(value)
        for _ in range(2):
            with self.assertRaises(HTTPException):
                self.save(value)
        self.assertEqual(self.drive.uploads, 0)
        with self.repo.file(self.repo.get(value['id'])[1]) as stream:
            self.assertEqual(stream.read(), b'exact approved bytes')

    def test_definite_rejection_can_retry_without_losing_staged_file(self):
        value = self.prepare()
        with patch.object(self.drive, 'upload', side_effect=wd.UploadRejected(507)):
            with self.assertRaises(wd.UploadRejected):
                self.save(value)
        self.assertEqual(self.repo.get(value['id'])[1]['state'], 'prepared')
        self.assertEqual(self.save(value)['state'], 'saved')

    def test_changed_output_warns_and_requires_explicit_revision(self):
        self.save(self.prepare())
        second = self.prepare(data=b'changed reviewed output')
        conflict = self.save(second)
        self.assertTrue(conflict['conflict'])
        self.assertEqual(conflict['previous'][0]['actor']['email'], self.actor['email'])
        self.assertEqual(self.drive.uploads, 1)
        saved = self.save(second, allow_revision=True)
        self.assertIn('_r', saved['filename'])
        self.assertEqual(self.drive.uploads, 2)

    def test_same_bytes_another_saved_record_reuses_verified_remote(self):
        first = self.prepare(source=dict(id='A', revision=1))
        self.save(first)
        second = self.prepare(source=dict(id='B', revision=2))
        saved = self.save(second)
        self.assertTrue(saved['reused'])
        self.assertEqual(saved['source']['id'], 'B')
        self.assertEqual(self.drive.uploads, 1)

    def test_changed_remote_file_is_detected_before_saved_receipt_is_reused(self):
        value = self.prepare()
        self.save(value)
        self.drive.objects['1']['data'] = b'externally replaced'
        with self.assertRaises(HTTPException):
            self.save(value)
        self.assertEqual(self.drive.uploads, 1)

    def test_concurrent_requests_dispatch_only_once_and_fence_other_variants(self):
        value = self.prepare()
        started, resume = threading.Event(), threading.Event()
        outcomes = []
        def hold():
            started.set()
            self.assertTrue(resume.wait(5))
        self.drive.after_upload = hold
        def worker():
            try:
                outcomes.append(self.save(value))
            except Exception as error:
                outcomes.append(error)
        thread = threading.Thread(target=worker)
        thread.start()
        self.assertTrue(started.wait(5))
        other = self.prepare(data=b'a different concurrent variant')
        with self.assertRaises(HTTPException):
            self.save(other, allow_revision=True)
        # Same-operation status checks may finish verification while the first
        # response is in flight, but may not dispatch another upload.
        self.save(value)
        resume.set()
        thread.join(5)
        self.assertEqual(self.drive.uploads, 1)
        self.assertEqual(self.repo.get(value['id'])[1]['state'], 'saved')

    def test_safe_filename_and_preserved_order_leading_zeros(self):
        name = wd.make_filename('labels', '000123/ABC', dict(name='A / User'), '.zip', datetime(2026, 12, 14))
        self.assertEqual(name, 'Labels_000123_ABC_A_User_2026-12-14.zip')
        self.assertNotEqual(wd.identity('labels', '1', 'case', 'A'), wd.identity('labels', '1', 'pallet', 'A'))
        self.assertEqual(wd.make_filename('michaels', 'Week50', self.actor, '.zip', datetime(2026, 12, 14)), 'Michaels_Week50_Warehouse_User_2026-12-14.zip')
        self.assertEqual(wd.FOLDERS['kehe'], 'wpar9d110ffe2e38f45c4a059d070b768ee6d')
        self.assertEqual(wd.FOLDERS['michaels'], 'wpar97459f993a1064cabb0f6a9bc51bbb17d')

    def test_actual_generated_pdf_and_zip_validation_preserves_input_bytes(self):
        with pymupdf.open() as document:
            document.new_page().insert_text((30, 30), 'Generated label with exact reviewed text')
            data = document.tobytes()
        stream = io.BytesIO(data)
        routes.validate_file(stream, '.pdf')
        self.assertEqual(stream.read(), data)
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as output:
            output.writestr('part_001.pdf', data)
        archive.seek(0)
        routes.validate_file(archive, '.zip')
        for bad, extension in [(io.BytesIO(b'not a pdf'), '.pdf'), (io.BytesIO(b'not a zip'), '.zip')]:
            with self.assertRaises(HTTPException):
                routes.validate_file(bad, extension)

    def test_local_mode_real_http_upload_preview_save_and_readback(self):
        from fastapi.testclient import TestClient
        from server import app
        with pymupdf.open() as document:
            document.new_page().insert_text((30, 30), 'Local WorkDrive test; no business data')
            data = document.tobytes()
        local = LocalDrive(root=self.repo.root / 'local-remote')
        with patch.object(routes, 'services', return_value=(self.repo, local)), \
             patch.object(routes.wd, 'Repository', return_value=self.repo), \
             patch.object(routes.workdrive_local, 'LocalDrive', return_value=local), TestClient(app) as client:
            status = client.get('/api/workdrive/status').json()
            self.assertTrue(status['local_test'])
            self.assertEqual(len(status['destinations']), 4)
            response = client.post('/api/workdrive/prepare', data=dict(kind='michaels', reference='Week50', variant='DTS'),
                                   files={'file':('labels.pdf', data, 'application/pdf')})
            self.assertEqual(response.status_code, 200, response.text)
            key = response.json()['id']
            self.assertEqual(client.get(f'/api/workdrive/transfers/{key}/preview').content, data)
            saved = client.post(f'/api/workdrive/transfers/{key}/save', json={})
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertTrue(saved.json()['simulated'])
            self.assertEqual(client.get(saved.json()['url']).content, data)
            self.assertTrue(self.repo.get(key)[1]['staging_removed'])

    def test_spooled_multipart_files_satisfy_actual_sdk_object_body_validation(self):
        from zcatalyst_sdk.stratus.bucket import Bucket
        app = MagicMock()
        captured = []
        def upload(key, stream):
            Bucket._validate_object_body(None, stream)
            captured.append(stream.read())
            return True
        app.stratus.return_value.bucket.return_value.put_object.side_effect = upload
        self.repo.cloud, self.repo.app = True, app
        for threshold in (1, 1024):
            with tempfile.SpooledTemporaryFile(max_size=threshold) as stream:
                stream.write(b'exact generated file')
                self.repo.stage(stream)
                self.assertFalse(stream.closed)
        self.assertEqual(captured, [b'exact generated file'] * 2)

    def test_user_can_generate_but_cannot_move_or_preview_another_users_pending_file(self):
        request = Request({'type':'http','headers':[(b'x-labelkit-user',b'Warehouse'),(b'x-labelkit-role',b'User')]})
        # Exercise the actual role checks, before any WorkDrive/network access.
        with self.assertRaises(HTTPException) as denied:
            routes.move(request, 'a'*64, {'confirm_remove_app_record':True})
        self.assertEqual(denied.exception.status_code, 403)
        value = self.prepare()
        with patch.object(routes.wd, 'Repository', return_value=self.repo):
            with self.assertRaises(HTTPException) as denied:
                routes.preview(request, value['id'])
            self.assertEqual(denied.exception.status_code, 404)

    def test_verification_failure_never_deletes_app_record(self):
        value = self.prepare(source=dict(id='A', revision=1, fingerprint='x'))
        def corrupt():
            self.drive.objects['1']['data'] = b'wrong bytes'
        self.drive.after_upload = corrupt
        with patch.object(routes, 'services', return_value=(self.repo, self.drive)), patch.object(routes, '_require_permission'), patch.object(routes, '_request_actor', return_value=self.actor), patch.object(routes, 'delete_verified_source') as delete:
            with self.assertRaises(HTTPException):
                routes.move(self.request, value['id'], dict(draft_id='A', confirm_remove_app_record=True))
            delete.assert_not_called()

    def test_cleanup_failure_is_resumable_without_reupload(self):
        value = self.prepare(source=dict(id='A', revision=1, fingerprint='x'))
        with patch.object(routes, 'services', return_value=(self.repo, self.drive)), patch.object(routes, '_require_permission'), patch.object(routes, '_request_actor', return_value=self.actor), patch.object(routes, '_audit_log_append'), patch.object(routes, 'delete_verified_source') as delete:
            delete.side_effect = HTTPException(503, 'cleanup unavailable')
            with self.assertRaises(HTTPException):
                routes.move(self.request, value['id'], dict(draft_id='A', confirm_remove_app_record=True))
            self.assertEqual(self.repo.get(value['id'])[1]['state'], 'cleanup_pending')
            delete.side_effect = None
            self.assertEqual(routes.move(self.request, value['id'], dict(draft_id='A', confirm_remove_app_record=True))['state'], 'moved')
            self.assertEqual(self.drive.uploads, 1)

    def test_stale_revision_preserves_app_record(self):
        source = dict(id='A', revision=1, fingerprint='old')
        with patch.object(routes, 'record', return_value=dict(id='A', revision=2)), patch.object(routes, '_mpl_drafts_write') as write:
            with self.assertRaises(HTTPException):
                routes.delete_verified_source(self.request, source)
            write.assert_not_called()

    def test_cleanup_retry_removes_only_selected_versions_after_base_row_already_gone(self):
        versions = [dict(id='v1', draft={'_version_parent_id':'A'}), dict(id='v2', draft={'_version_parent_id':'B'})]
        with patch.object(routes, 'record', side_effect=HTTPException(404, 'gone')), patch.object(routes, '_mpl_drafts_datastore_table', return_value=None), patch.object(routes, '_mpl_drafts_read', return_value=versions), patch.object(routes, '_mpl_drafts_write') as write:
            routes.delete_verified_source(self.request, dict(id='A'))
            self.assertEqual(write.call_args.args[0], [versions[1]])


if __name__ == '__main__':
    unittest.main()
