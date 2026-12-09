import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import pymupdf as fitz
from fastapi import HTTPException

from labelkit.michaels_sessions import ExecutionState, SessionStore, digest
from pipelines.michaels import pipeline


def pdf(text="Shipping label"):
    with fitz.open() as doc:
        page = doc.new_page(width=288, height=432)
        page.insert_text((24, 48), text)
        return doc.tobytes()


def pack(number):
    return pipeline.Pack(sscc=f"{number:018d}", tracking=f"1Z{number:016d}", po="40000001", store="100",
                         items=[pipeline.Item(vendor_item="ITEM", michaels_sku="123456", description="Test product", qty=1)])


def run(store, session, source):
    value = store.create_run(session, dict(xml_paths=[], pdf_paths=[str(source)], pdf_display_names=[source.name],
                                          input_hashes={str(source): digest(source.read_bytes())}, group_by_pdf=True))
    return value, ExecutionState(store, value)


def render(state, source, packs, output, fail_ocr=False, ocr_tracking=None):
    indexes = pipeline.build_pack_indexes(packs)
    def images(path, **kwargs):
        return [mock.Mock() for _ in range(kwargs["first_page"], kwargs["last_page"] + 1)]
    with fitz.open(source) as document, mock.patch.object(pipeline, "convert_from_path", side_effect=images), \
         mock.patch.object(pipeline, "_ocr_image", side_effect=AssertionError("OCR repeated") if fail_ocr else ocr_tracking or [p.tracking for p in packs]), \
         mock.patch.object(pipeline, "_shipping_page_to_bytes", side_effect=lambda document, index: pdf(f"Ship {index}")):
        return pipeline._render_shipping_label_first(document, str(source), packs, *indexes, str(output), 72,
                                                      execution_state=state)


class MichaelsSessionsTests(unittest.TestCase):
    def test_cached_packing_list_refreshes_total_and_legacy_style_without_changing_shipping_pages(self):
        from labelkit import michaels_weekly
        from labelkit.michaels_sessions import atomic_bytes
        with TemporaryDirectory() as directory:
            root=Path(directory); store=SessionStore(root)
            session=michaels_weekly.configure_week(store,'owner','current',3)
            source=root/'source.pdf'; source.write_bytes(pdf())
            value,_=run(store,session,source); value['weekly']=True
            state=ExecutionState(store,value)
            output=Path(value['work_dir'])/'first.pdf'
            render(state,source,[pack(1)],output)
            state.complete(output)
            with fitz.open(output) as doc:
                self.assertIn('1 of 3',doc[2].get_text())
                originals=[digest(doc[index].get_pixmap().samples) for index in (0,1)]
                with fitz.open() as old:
                    old.insert_pdf(doc,from_page=0,to_page=1)
                    with fitz.open(stream=pdf('Order 1'),filetype='pdf') as legacy:
                        old.insert_pdf(legacy)
                    legacy_data=old.tobytes()
            atomic_bytes(state.bundle_path(pack(1)),legacy_data)
            with store.connect() as db:
                db.execute('UPDATE packing_lists SET bundle_hash=?,numbering_style=NULL,printed_total=NULL WHERE session_id=?', (digest(legacy_data),session['id']))
                db.execute('UPDATE sessions SET weekly_total=5 WHERE id=?',(session['id'],))
            updated=ExecutionState(store,value)
            output=Path(value['work_dir'])/'updated.pdf'
            render(updated,source,[pack(1)],output,fail_ocr=True)
            updated.complete(output)
            with fitz.open(output) as doc:
                self.assertIn('1 of 5',doc[2].get_text())
                self.assertNotIn('Order 1',doc[2].get_text())
                self.assertEqual(originals,[digest(doc[index].get_pixmap().samples) for index in (0,1)])
            self.assertEqual(1,updated.number(pack(1)))
            self.assertEqual(1,store.get(session['id'])['completed'])

    def test_partial_match_counts_only_saved_order_and_resume_resolves_pending_without_repeating_ocr(self):
        with TemporaryDirectory() as directory:
            root = Path(directory); store = SessionStore(root)
            session = store.create('owner', 'Partial shipment', 2, 'pdf')
            source = root / 'source.pdf'
            with fitz.open() as doc:
                for number in (1, 2): doc.new_page().insert_text((24, 48), f'Shipping {number}')
                doc.save(source)
            value, state = run(store, session, source)
            output = Path(value['work_dir']) / 'output.pdf'
            report = render(state, source, [pack(1)], output, ocr_tracking=[pack(1).tracking, pack(2).tracking])
            self.assertEqual(1, report['summary']['pending_pages'])
            state.complete(output)
            value.update(status='partial'); store.save_run(value)
            self.assertEqual((1, 1), (store.get(session['id'])['completed'], store.get(session['id'])['remaining']))
            state = ExecutionState(store, value)
            report = render(state, source, [pack(1), pack(2)], output, fail_ocr=True)
            self.assertEqual(0, report['summary']['pending_pages'])
            self.assertEqual(1, state.reused)
            self.assertEqual(1, report['summary']['reused_packing_lists'])
            self.assertEqual(1, report['summary']['new_packing_lists'])
            state.complete(output)
            self.assertEqual(2, store.get(session['id'])['completed'])
            with fitz.open(output) as doc:
                self.assertIn('1 of 2', doc[2].get_text())
                self.assertIn('2 of 2', doc[5].get_text())

    def test_zero_matches_stay_pending_without_assigning_numbers_or_creating_a_pdf(self):
        with TemporaryDirectory() as directory:
            root = Path(directory); store = SessionStore(root)
            session = store.create('owner', 'Unmatched shipment', 2, 'pdf')
            source = root / 'source.pdf'; source.write_bytes(pdf())
            value, state = run(store, session, source)
            output = Path(value['work_dir']) / 'output.pdf'
            report = render(state, source, [], output, ocr_tracking=[pack(2).tracking])
            self.assertEqual(1, report['summary']['pending_pages'])
            self.assertEqual(0, store.get(session['id'])['assigned'])
            self.assertFalse(output.exists())

    def test_hundred_then_hundred_and_duplicate_upload_preserve_numbers_and_remaining(self):
        with TemporaryDirectory() as directory:
            store = SessionStore(Path(directory))
            session = store.create("owner", "Shipment 500", 500, "pdf")
            source = Path(directory) / "labels.pdf"
            with fitz.open() as document:
                for _ in range(100):
                    document.new_page(width=72, height=72)
                document.save(source)
            with fitz.open() as bundle:
                for _ in range(3): bundle.new_page()
                data = bundle.tobytes()
            for first in (1, 101, 1):
                value, state = run(store, store.get(session["id"]), source)
                packs = [pack(index) for index in range(first, first + 100)]
                with fitz.open(source) as document:
                    state.plan(list(enumerate(packs)), document, {})
                self.assertEqual(list(range(first, first + 100)), [state.number(item) for item in packs])
                for item in packs: state.save_bundle(item, data)
                output = Path(value["work_dir"]) / "output.pdf"
                output.write_bytes(data)
                state.complete(output)
                value.update(status="complete", output_path=str(output))
                store.save_run(value)
            saved = store.get(session["id"])
            self.assertEqual((200, 200, 300), (saved["assigned"], saved["completed"], saved["remaining"]))
            self.assertEqual(200, SessionStore(Path(directory)).get(session["id"])["completed"])

    def test_real_packing_list_pdf_continues_and_unknown_total_is_not_invented(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            store = SessionStore(root)
            session = store.create("owner", "Shipment", 3, "pdf")
            for numbers in [(1,), (1, 2), (1,)]:
                source = root / ('source' + '-'.join(map(str, numbers)) + '.pdf')
                with fitz.open() as source_doc:
                    for number in numbers:
                        source_doc.new_page(width=288, height=432).insert_text((24, 48), f'Shipping {number}')
                    source_doc.save(source)
                value, state = run(store, store.get(session["id"]), source)
                output = Path(value["work_dir"]) / "output.pdf"
                render(state, source, [pack(number) for number in numbers], output)
                with fitz.open(output) as doc:
                    self.assertEqual(3 * len(numbers), doc.page_count)
                    for index, number in enumerate(numbers):
                        self.assertIn(f"{number} of 3", doc[index * 3 + 2].get_text())
                state.complete(output)
                value.update(status="complete")
                store.save_run(value)
            self.assertEqual(1, state.reused)
            self.assertEqual(2, store.get(session["id"])["completed"])
            with fitz.open(stream=pipeline.render_packing_list_pages(pack(9), 9, None), filetype="pdf") as doc:
                text = doc[0].get_text()
                self.assertRegex(text, r"(?m)^9$")
                self.assertNotIn("9 of", text)

    def test_conflicting_sources_and_expected_total_do_not_allocate_extra_numbers(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            store = SessionStore(root)
            session = store.create("owner", "Shipment", 1, "pdf")
            source = root / "source.pdf"; source.write_bytes(pdf())
            value, state = run(store, session, source)
            with fitz.open(source) as doc:
                state.plan([(0, pack(1))], doc, {})
                changed = pack(1); changed.items[0].qty = 99
                with self.assertRaisesRegex(ValueError, "changed XML"):
                    state.plan([(0, changed)], doc, {})
                with self.assertRaisesRegex(ValueError, "exceed"):
                    state.plan([(0, pack(2))], doc, {})
                with self.assertRaisesRegex(ValueError, "repeats"):
                    state.plan([(0, pack(1)), (0, pack(1))], doc, {})
            with self.assertRaisesRegex(ValueError, "conflicting"):
                state.validate_sources([pack(1), changed])
            self.assertEqual(1, store.get(session["id"])["assigned"])
            self.assertEqual(0, store.get(session["id"])["completed"])
            source.write_bytes(pdf("Changed visible shipping label"))
            with fitz.open(source) as doc, self.assertRaisesRegex(ValueError, "changed XML"):
                state.plan([(0, pack(1))], doc, {})

    def test_source_identity_and_ordinal_allocation_are_process_coordinated(self):
        with TemporaryDirectory() as directory:
            store = SessionStore(Path(directory))
            session = store.create("owner", "Shipment", None, "pdf")
            lock = store.acquire(session["id"])
            try:
                code = "from pathlib import Path; from labelkit.michaels_sessions import SessionStore; from fastapi import HTTPException; import sys\ns=SessionStore(Path(sys.argv[1]))\ntry: s.acquire(sys.argv[2])\nexcept HTTPException as e: sys.exit(0 if e.status_code==409 else 9)\nsys.exit(8)"
                child = subprocess.run([sys.executable, "-c", code, directory, session["id"]], capture_output=True)
                self.assertEqual(0, child.returncode, child.stderr.decode(errors="replace"))
            finally: lock.close()
            recovered = store.acquire(session["id"]); recovered.close()
            with self.assertRaises(HTTPException): store.get(session["id"], "different-owner")

    def test_xml_sequence_cannot_silently_insert_before_an_existing_number(self):
        with TemporaryDirectory() as directory:
            root = Path(directory); store = SessionStore(root)
            session = store.create('owner', 'XML ordered shipment', 3, 'xml')
            source = root / 'source.pdf'; source.write_bytes(pdf())
            _, state = run(store, session, source)
            first, new = pack(1), pack(2)
            with fitz.open(source) as doc:
                state.plan([(0, first)], doc, {state.key(first): 0})
                with self.assertRaisesRegex(ValueError, 'XML order would move'):
                    state.plan([(0, new), (0, first)], doc, {state.key(new): 0, state.key(first): 1})
            self.assertEqual(1, store.get(session['id'])['assigned'])

    def test_process_exit_retains_ocr_and_bundle_then_resume_does_not_repeat_ocr(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            store = SessionStore(root)
            session = store.create("owner", "Interrupted shipment", 2, "pdf")
            source = root / "labels.pdf"
            with fitz.open() as doc:
                for number in (1, 2):
                    doc.new_page(width=288, height=432).insert_text((24, 48), f"Shipping {number}")
                doc.save(source)
            value, state = run(store, session, source)
            code = '''
import os, sys
from pathlib import Path
from labelkit.michaels_sessions import SessionStore, ExecutionState
from test_michaels_sessions import render, pack
root=Path(sys.argv[1]); store=SessionStore(root); value=store.load_run(sys.argv[2]); lock=store.acquire(value['session_id'])
state=ExecutionState(store,value)
original=state.save_bundle
def crash(pack, data):
    original(pack,data)
    os._exit(19)
state.save_bundle=crash
render(state, Path(value['pdf_paths'][0]), [pack(1),pack(2)], Path(value['work_dir'])/'output.pdf')
'''
            env = dict(os.environ, PYTHONPATH=str(Path(__file__).parent) + os.pathsep + str(Path(__file__).resolve().parents[1]))
            child = subprocess.run([sys.executable, "-c", code, directory, value["result_id"]], env=env, capture_output=True)
            self.assertEqual(19, child.returncode, child.stderr.decode(errors="replace"))
            recovered = SessionStore(root)
            self.assertEqual("interrupted", recovered.get(session["id"])["run"]["status"])
            self.assertEqual(0, recovered.get(session["id"])["completed"])
            lock = recovered.acquire(session["id"])
            try:
                state = ExecutionState(recovered, recovered.load_run(value["result_id"]))
                output = Path(value["work_dir"]) / "output.pdf"
                render(state, source, [pack(1), pack(2)], output, fail_ocr=True)
                self.assertEqual(1, state.reused)
                state.complete(output)
                with fitz.open(output) as document:
                    self.assertEqual(6, document.page_count)
                    self.assertIn("1 of 2", document[2].get_text())
                    self.assertIn("2 of 2", document[5].get_text())
            finally: lock.close()
            self.assertEqual(2, recovered.get(session["id"])["completed"])

    def test_saved_bundle_integrity_failure_is_explicit(self):
        with TemporaryDirectory() as directory:
            root = Path(directory); store = SessionStore(root)
            session = store.create("owner", "Shipment", 1, "pdf")
            source = root / "source.pdf"; source.write_bytes(pdf())
            _, state = run(store, session, source)
            with fitz.open(source) as doc: state.plan([(0, pack(1))], doc, {})
            with fitz.open() as doc:
                for _ in range(3): doc.new_page()
                state.save_bundle(pack(1), doc.tobytes())
            # Reload state as a fresh worker would.
            state.plans = {}
            with fitz.open(source) as doc: state.plan([(0, pack(1))], doc, {})
            state.bundle_path(pack(1)).write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "integrity"):
                state.bundle(pack(1))

    def test_workers_preserve_existing_process_capacity(self):
        from labelkit.michaels_processing import launch
        with TemporaryDirectory() as directory:
            root = Path(directory); store = SessionStore(root)
            session = store.create('owner', 'Queued shipment', 1, 'pdf')
            source = root / 'source.pdf'; source.write_bytes(pdf())
            value, _ = run(store, session, source)
            with mock.patch('labelkit.michaels_processing.RESULT_JOBS', {'a': {'status': 'processing'}, 'b': {'status': 'processing'}}):
                with self.assertRaises(HTTPException) as caught:
                    launch(store, value, mock.Mock())
            self.assertEqual(429, caught.exception.status_code)
            saved = store.load_run(value['result_id'])
            self.assertEqual('error', saved['status'])
            self.assertIn('continue this batch', saved['detail'])


if __name__ == "__main__": unittest.main()
