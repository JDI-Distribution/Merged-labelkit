import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf as fitz
from fastapi import HTTPException

from labelkit.michaels_sessions import ExecutionState, SessionStore, digest
from labelkit import michaels_weekly as weekly
from test_michaels_sessions import pack, pdf, run
from michaels_fixtures import xml_fixture


class WeeklyTests(unittest.TestCase):
    def test_xml_match_warnings_stay_visible_independently_of_the_batch_gap(self):
        missing = [dict(need='xml', source='shipping.pdf', page=2, tracking='TRACK-2'),
                   dict(need='shipping_label', source='extra.xml', sscc='3')]
        for completed, remaining in ((0, 1), (1, 0), (2, 0)):
            with self.subTest(completed=completed):
                report = weekly.weekly_report(dict(total=1, completed=completed,
                    remaining=remaining, missing=missing, unrepresented=0), [], {})
                self.assertEqual(1, report['summary']['xml_needed'])
                self.assertEqual(1, sum(row['status']=='XML match needed' for row in report['rows']))
                self.assertEqual(int(remaining>0), report['summary']['shipping_needed'])

    def test_xml_present_without_shipping_labels_does_not_count_as_missing_xml(self):
        report = weekly.weekly_report(dict(total=2, completed=0, remaining=2,
            missing=[dict(need='shipping_label',source='orders.xml',sscc='1')],
            unrepresented=1,xml_orders=1), [], {})
        self.assertEqual(1, report['summary']['xml_needed'])
        self.assertEqual(1, report['summary']['shipping_needed'])

    def test_week_carries_numbered_work_without_rewriting_totals_or_resetting_count(self):
        with TemporaryDirectory() as directory:
            store = SessionStore(Path(directory))
            old = store.create('owner','Existing work',None,'pdf')
            with store.connect() as db:
                db.execute("UPDATE sessions SET created='2026-12-08 00:15:38' WHERE id=?",(old['id'],))
                for number in range(1,101):
                    db.execute('INSERT INTO packing_lists(session_id,identity,ordinal,fingerprint,status,first_run) VALUES(?,?,?,?,?,?)',
                               (old['id'],str(number),number,'test','ready','old-run'))
            self.assertEqual(old['id'],weekly.find_week(store,'owner','2026-12-07')['id'])
            self.assertIsNone(store.get(old['id'])['week_start'])  # Read is not a migration.
            saved = weekly.configure_week(store,'owner','2026-12-07',738)
            self.assertEqual(old['id'],saved['id'])
            self.assertIsNone(saved['expected'])
            overview = weekly.overview(store,'owner','2026-12-07')
            self.assertEqual((100,638),(overview['completed'],overview['remaining']))
            weekly.configure_week(store,'owner','2026-12-07',800)
            self.assertEqual(700,weekly.overview(store,'owner','2026-12-07')['remaining'])
            self.assertEqual(old['id'],weekly.find_week(store,'owner','2027-01-18')['id'])
            empty=weekly.new_batch(store,'owner')
            self.assertEqual((0,None),(empty['completed'],empty['total']))
            self.assertEqual(100,store.get(old['id'])['completed'])
            self.assertNotEqual(old['id'],empty['batch_id'])
            self.assertEqual(empty['batch_id'],weekly.find_week(store,'owner','2028-06-05')['id'])

    def test_multiple_independent_numbered_batches_are_not_silently_merged(self):
        with TemporaryDirectory() as directory:
            store=SessionStore(Path(directory))
            for name in ('a','b'):
                saved=store.create('owner',name,None,'pdf')
                with store.connect() as db:
                    db.execute("UPDATE sessions SET created='2026-12-08 00:15:38' WHERE id=?",(saved['id'],))
                    db.execute('INSERT INTO packing_lists(session_id,identity,ordinal,fingerprint,status,first_run) VALUES(?,?,?,?,?,?)',(saved['id'],name,1,'test','ready','run'))
            with self.assertRaises(HTTPException): weekly.find_week(store,'owner','2026-12-07')

    def test_xml_inventory_identifies_missing_shipping_labels_and_unknown_order_gap(self):
        with TemporaryDirectory() as directory:
            root=Path(directory); store=SessionStore(root)
            session=weekly.configure_week(store,'owner','2026-12-07',3)
            source=root/'expected-orders.xml'; source.write_bytes(xml_fixture())
            inputs=dict(xml_paths=[str(source)],pdf_paths=[],pdf_display_names=[],input_hashes={str(source):digest(source.read_bytes())},xml_inventory=[],pdf_pages={})
            weekly.inventory(inputs)
            value=store.create_run(session,dict(**inputs,weekly=True,group_by_pdf=True),continuation=True)
            value.update(status='needs_matching',report={'rows':[]}); store.save_run(value)
            result=weekly.overview(store,'owner','2026-12-07')
            self.assertEqual(2,len(result['missing']))
            self.assertEqual('shipping_label',result['missing'][0]['need'])
            self.assertEqual('000000000000000001',result['missing'][0]['sscc'])
            self.assertEqual('expected-orders.xml',result['missing'][0]['source'])
            self.assertEqual(1,result['unrepresented'])
            self.assertTrue(result['report']['weekly'])
            self.assertEqual(2,sum(row['status']=='Shipping label needed' for row in result['report']['rows']))
            self.assertEqual(1,sum(row.get('xml_total_gap',False) for row in result['report']['rows']))

    def test_identical_overlapping_pdf_pages_get_one_number_in_weekly_mode(self):
        with TemporaryDirectory() as directory:
            root=Path(directory); store=SessionStore(root)
            session=weekly.configure_week(store,'owner','2026-12-07',2)
            source=root/'overlap.pdf'
            with fitz.open() as doc:
                for _ in (1,2): doc.new_page().insert_text((24,48),'Same shipping label')
                doc.save(source)
            value,_=run(store,session,source); value['weekly']=True
            state=ExecutionState(store,value)
            with fitz.open(source) as doc: state.plan([(0,pack(1)),(1,pack(1))],doc,{})
            self.assertEqual({1},state.duplicate_pages)
            self.assertEqual(1,store.get(session['id'])['assigned'])

    def test_week_creation_is_atomic_and_owner_scoped(self):
        with TemporaryDirectory() as directory:
            store=SessionStore(Path(directory))
            with ThreadPoolExecutor(max_workers=2) as executor:
                values=list(executor.map(lambda _:weekly.configure_week(store,'owner','2026-12-07',100),(1,2)))
            self.assertEqual(values[0]['id'],values[1]['id'])
            other=weekly.configure_week(store,'other','2026-12-07',100)
            self.assertNotEqual(values[0]['id'],other['id'])

    def test_new_batch_cannot_detach_running_worker(self):
        with TemporaryDirectory() as directory:
            store=SessionStore(Path(directory))
            saved=weekly.configure_week(store,'owner','current',3)
            lock=store.acquire(saved['id'])
            try:
                with self.assertRaises(HTTPException): weekly.new_batch(store,'owner')
                self.assertEqual(saved['id'],weekly.find_week(store,'owner')['id'])
            finally: lock.close()

    def test_total_750_with_738_unique_xml_orders_needs_12(self):
        with TemporaryDirectory() as directory:
            root=Path(directory); store=SessionStore(root)
            session=weekly.configure_week(store,'owner','current',750)
            import re
            def large_xml(numbers):
                return re.sub(rb'1Z999AA1012345678(\d+)',lambda match: f'1Z999AA1{int(match[1]):010d}'.encode(),xml_fixture(numbers))
            first=root/'orders.xml'; first.write_bytes(large_xml(range(1,739)))
            repeated=root/'renamed-copy.xml'; repeated.write_bytes(first.read_bytes())
            inputs=dict(xml_paths=[str(first),str(repeated)],pdf_paths=[],pdf_display_names=[],input_hashes={},xml_inventory=[],pdf_pages={})
            weekly.inventory(inputs)
            value=store.create_run(session,dict(**inputs,weekly=True,group_by_pdf=True),continuation=True)
            value.update(status='needs_matching',report={'rows':[]}); store.save_run(value)
            report=weekly.overview(store,'owner','current')['report']
            self.assertEqual((738,12),(report['summary']['xml_orders'],report['summary']['xml_needed']))
            gaps=[row for row in report['rows'] if row.get('xml_total_gap')]
            self.assertEqual(1,len(gaps)); self.assertEqual('12 orders',gaps[0]['details'])
            added=root/'remaining.xml'; added.write_bytes(large_xml(range(739,751)))
            inputs['xml_paths'].append(str(added)); weekly.inventory(inputs)
            value=store.create_run(store.get(session['id']),dict(**inputs,weekly=True,group_by_pdf=True),continuation=True)
            value.update(status='needs_matching',report={'rows':[]}); store.save_run(value)
            report=weekly.overview(store,'owner','current')['report']
            self.assertEqual((750,0),(report['summary']['xml_orders'],report['summary']['xml_needed']))
            self.assertFalse(any(row.get('xml_total_gap') for row in report['rows']))
