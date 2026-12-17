import pipelines.kehe_pipeline as kehe_compat
import json
import subprocess
import unittest
from pathlib import Path
from labelkit.product_quality import gtin_check_digit_valid
from pipelines.kehe.tihi_layout import _mpl_build_tihi_entries
import io
import tempfile
import pymupdf
from reportlab.pdfgen import canvas
from pipelines.address_text import normalize_address_fields, normalize_address_text
from pipelines.kehe.common import _draw_value_lines
from pipelines.kehe.pallet_labels import render_kehe_pallet_label_pdf
from pipelines.b2b_labels.renderer import _job_value
from pipelines.michaels.renderers import wrap_address_parts
from labelkit.reference_data import normalize_dc_directory_row
from labelkit.draft_store import _mpl_draft_for_storage, _hydrate_saved_mpl_record

"""Shared examples must produce the same rules in the browser and PDF backend."""


PROJECT = Path(__file__).resolve().parents[1]


class CrossRuntimeRules(unittest.TestCase):
    def test_backend_gtin_rules_and_browser_pallet_result_adapter(self):
        gtins = ['', 'ABC10850079841588', '10850079841588', '00850079841581',
                 '10850079841589', '1085-0079841588', '10850079841588!']
        item = dict(line=1, location_on_pallet='1', sku='A', qty_on_pallet='9',
                    length_in='12', width_in='10', height_in='5', unit_weight_lbs='1')
        scenarios = [dict(items=[item], _tihi_constraints=constraints) for constraints in
                     ({}, {'cases_per_layer': 4}, {'cases_per_layer': 4, 'max_layers': 2},
                      {'max_height_in': 5, 'cases_per_layer': 4}, {'max_gross_lbs': 55})]
        scenarios.append(dict(items=[item, dict(item, sku='B', line=2, qty_on_pallet='3',
                                               length_in='16', height_in='8', unit_weight_lbs='3')]))
        plans = [_mpl_build_tihi_entries(mpl, mpl['items'])[0] for mpl in scenarios]
        source = r'''
const fs = require('fs'), vm = require('vm');
const ctx = vm.createContext({}); ctx.window = ctx;
vm.runInContext(fs.readFileSync('frontend/dist/assets/js/mpl-tihi.js', 'utf8'), ctx);
const plans = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify(plans.map(entries => entries.map(raw => {
  const entry = ctx.palletPlanView(raw);
  return [entry.ti, entry.hi, entry.shownCases, entry.overflowCases, entry.usedHeight, entry.grossWeightLbs];
}))));
'''
        result = subprocess.run(['node', '-e', source], input=json.dumps(plans),
                                cwd=PROJECT, text=True, capture_output=True, check=True)
        browser = json.loads(result.stdout)
        self.assertEqual([gtin_check_digit_valid(value) for value in gtins], [False, False, True, True, False, True, False])
        fields = ('ti', 'hi', 'shown_cases', 'overflow_cases', 'used_height', 'gross_weight_lbs')
        for index, mpl in enumerate(scenarios):
            with self.subTest(scenario=index):
                entries = plans[index]
                self.assertEqual(browser[index], [[entry[field] for field in fields] for entry in entries])


class PublicApiCompatibilityTests(unittest.TestCase):
    def test_kehe_compatibility_wrapper_preserves_useful_public_api(self):
        expected_names = (
            "Address",
            "Item",
            "Order",
            "Pack",
            "build_document_shipments",
            "format_sscc_groups",
            "normalize_sscc",
            "parse_asn",
            "parse_kehe_document_header",
            "parse_kehe_document_headers",
            "wrap_text",
        )
        for name in expected_names:
            self.assertIn(name, kehe_compat.__all__)
            self.assertTrue(hasattr(kehe_compat, name), name)





class AddressDelimiterTests(unittest.TestCase):
    def test_only_address_fields_are_normalized_and_existing_order_is_preserved(self):
        data = {'ship_to': 'Contact | Warehouse\n123 Street | Suite 200',
                'product': {'description': 'Sugar | Purple', 'sku': 'A|B'},
                'order_details': {'shipping_street1': '123 Street|Suite 200', 'ship_to_name': 'Contact | Warehouse'}}
        normalize_address_fields(data)
        self.assertEqual(data['ship_to'], 'Contact\nWarehouse\n123 Street\nSuite 200')
        self.assertEqual(data['order_details']['shipping_street1'], '123 Street\nSuite 200')
        self.assertEqual(data['order_details']['ship_to_name'], 'Contact\nWarehouse')
        self.assertEqual(data['product'], {'description': 'Sugar | Purple', 'sku': 'A|B'})
        self.assertEqual(normalize_address_text('A\nB'), 'A\nB')

    def test_directory_and_saved_drafts_remove_legacy_pipes(self):
        source = {'record_type': 'SHIP_TO', 'address': 'Warehouse | 123 Main | CA 92373'}
        row = normalize_dc_directory_row(source)
        self.assertEqual(row['address'], 'Warehouse\n123 Main\nCA 92373')
        self.assertEqual(source['address'], 'Warehouse | 123 Main | CA 92373')
        legacy = normalize_dc_directory_row({'Ship From': 'Supplier | Street', 'record_type': ''})
        self.assertEqual(legacy['ship_from'], 'Supplier\nStreet')
        draft = {'packing_lists': [{'ship_to': source['address'], 'items': []}]}
        self.assertNotIn('|', _mpl_draft_for_storage(draft)['packing_lists'][0]['ship_to'])
        hydrated = _hydrate_saved_mpl_record({'draft': draft}, [])
        self.assertNotIn('|', hydrated['draft']['packing_lists'][0]['ship_to'])

    def test_gs1_address_drawing_never_inserts_pipe_delimiters(self):
        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer)
        _draw_value_lines(pdf, ['Warehouse | Dock A', '123 Street', 'City CA 92373'], 30, 750, 250, max_lines=6)
        pdf.save()
        with pymupdf.open(stream=buffer.getvalue(), filetype='pdf') as document:
            text = document[0].get_text()
            self.assertIn('Warehouse\nDock A\n123 Street\nCity CA 92373', text)
            self.assertNotIn('|', text)

    def test_pallet_placard_addresses_do_not_contain_pipes(self):
        draft = {'pallets': [{'ship_from': 'Supplier | 123 Road | Redlands CA 92373',
                               'ship_to': 'Warehouse | 456 Road | City TX 75001', 'copies': 1}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'pallet.pdf'
            render_kehe_pallet_label_pdf(draft, str(path))
            with pymupdf.open(path) as pdf:
                text = pdf[0].get_text()
                self.assertNotIn('|', text)
                self.assertIn('Warehouse', text)
                self.assertIn('456 Road', text)

    def test_b2b_and_michaels_use_address_only_cleanup(self):
        job = {'run': {'ship_from': 'Supplier | Street'}, 'product': {'description': 'Sugar | Purple'}}
        self.assertEqual(_job_value(job, 'ship_from'), 'Supplier\nStreet')
        self.assertEqual(_job_value(job, 'description'), 'Sugar | Purple')
        self.assertEqual(wrap_address_parts(['Warehouse | Dock A', 'Street'], 'Helvetica', 8, 300), ['Warehouse', 'Dock A', 'Street'])




if __name__ == "__main__":
    unittest.main()
