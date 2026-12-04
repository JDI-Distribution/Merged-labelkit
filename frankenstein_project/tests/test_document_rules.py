import copy
import unittest
from unittest.mock import patch

from labelkit.document_rules import document_readiness, pallet_plan
from labelkit.product_quality import analyze_product_master_rows
from labelkit.routes.generation import _refresh_mpl_render_product_master


class DocumentRulesTests(unittest.TestCase):
    def test_label_readiness_uses_print_overrides_including_cleared_values(self):
        import json
        template = dict(template_id="T", required_product_fields=["description"], required_run_fields=[])
        job = dict(template_id="T", product=dict(sku="SKU", description="Catalog description"),
                   run=dict(preview_edits=json.dumps({"description": ""})))
        issues = document_readiness("labels", {"jobs": [job]}, [template])["issues"]
        self.assertTrue(any("description is missing" in issue["message"] for issue in issues))
        job["product"]["description"] = ""
        job["run"]["preview_edits"] = json.dumps({"description": "Print-only description"})
        self.assertTrue(document_readiness("labels", {"jobs": [job]}, [template])["ready"])

    def test_auto_fills_remaining_layer_with_next_sku_before_opening_another_pallet(self):
        products = [dict(sku=sku, packaging_level='Case', case_qty='1', length_in='12', width_in='10',
                         height_in='5', gross_weight_lbs=weight, in_packing_list=True)
                    for sku, weight in [('HEAVY', '2'), ('LIGHT', '1')]]
        items = [dict(sku=sku, qty_on_pallet=str(qty), total_ordered=str(qty), total_shipped=str(qty), location_on_pallet='1')
                 for sku, qty in [('HEAVY', 3), ('LIGHT', 10)]]
        result = pallet_plan(dict(items=items, _tihi_constraints=dict(cases_per_layer=4, max_layers=2)), products, 'auto')
        light = {row['location_on_pallet']: int(row['qty_on_pallet']) for row in result['mpl']['items'] if row['sku'] == 'LIGHT'}
        self.assertEqual(light, {'1': 5, '2': 5})
        first = result['entries'][0]['placements']
        self.assertEqual([row['label'] for row in first], ['HEAVY']*3+['LIGHT']*5)
        self.assertEqual({row['label'] for row in first if row['layer_index'] == 0}, {'HEAVY', 'LIGHT'})
        self.assertTrue(all(entry['overflow_cases'] == 0 for entry in result['entries']))

    def test_next_sku_does_not_preempt_first_sku_even_when_heavier(self):
        products = [dict(sku=sku, packaging_level='Case', case_qty='1', length_in='12', width_in='10',
                         height_in='5', gross_weight_lbs=weight, in_packing_list=True)
                    for sku, weight in [('FIRST', '1'), ('SECOND', '2')]]
        items = [dict(sku=sku, qty_on_pallet=str(qty), total_ordered=str(qty), total_shipped=str(qty))
                 for sku, qty in [('FIRST', 3), ('SECOND', 1)]]
        result = pallet_plan(dict(items=items, _tihi_constraints=dict(cases_per_layer=4, max_layers=1)), products, 'auto')
        self.assertEqual(result['mpl']['total_pallets'], '1')
        self.assertEqual([p['label'] for p in result['entries'][0]['placements']], ['FIRST']*3+['SECOND'])

    def test_first_sku_continues_on_next_pallet_before_second_sku_fills_its_space(self):
        products = [dict(sku=sku, packaging_level='Case', case_qty='1', length_in='12', width_in='10',
                         height_in='5', gross_weight_lbs='1', in_packing_list=True) for sku in ['FIRST','SECOND']]
        items = [dict(sku=sku, qty_on_pallet=str(qty), total_ordered=str(qty), total_shipped=str(qty))
                 for sku, qty in [('FIRST', 10), ('SECOND', 2)]]
        result = pallet_plan(dict(items=items, _tihi_constraints=dict(cases_per_layer=4, max_layers=2)), products, 'auto')
        self.assertEqual(result['mpl']['total_pallets'], '2')
        self.assertEqual([p['label'] for p in result['entries'][0]['placements']], ['FIRST']*8)
        self.assertEqual([p['label'] for p in result['entries'][1]['placements']], ['FIRST']*2+['SECOND']*2)

    def test_auto_finishes_first_sku_before_later_sku_even_if_later_boxes_are_heavier(self):
        products = [dict(sku=sku, packaging_level='Case', case_qty='1', length_in='12', width_in='10',
                         height_in='5', gross_weight_lbs=weight, in_packing_list=True)
                    for sku, weight in [('FIRST', '1'), ('SECOND', '2')]]
        items = [dict(sku=sku, qty_on_pallet=str(qty), total_ordered=str(qty), total_shipped=str(qty))
                 for sku, qty in [('FIRST', 3), ('SECOND', 2), ('FIRST', 4)]]
        result = pallet_plan(dict(items=items, _tihi_constraints=dict(cases_per_layer=4, max_layers=2)), products, 'auto')
        rows = result['mpl']['items']
        self.assertEqual({row['location_on_pallet'] for row in rows if row['sku'] == 'FIRST'}, {'1'})
        self.assertEqual({row['location_on_pallet'] for row in rows if row['sku'] == 'SECOND'}, {'2'})
        self.assertEqual(sum(int(row['qty_on_pallet']) for row in rows), 9)

    def test_order_only_boxes_keep_custom_dimensions_weights_and_partial_demand(self):
        products = [dict(sku='CMB109-1LB', packaging_level='Case', case_qty='1', length_in='3',
                         width_in='3', height_in='3', gross_weight_lbs='1', in_packing_list=True)]
        before = copy.deepcopy(products)
        items = []
        for group, count, units in [('0', 21, 30), ('1', 1, 20)]:
            product = dict(products[0], config_id='ORDER-' + group, length_in='20', width_in='16', height_in='10',
                           case_qty=str(units), gross_weight_lbs=str(units + 1))
            items.append(dict(sku='CMB109-1LB', qty_on_pallet=str(count), total_ordered=str(count), total_shipped=str(count),
                              review_line_index=0, order_packing_group=group, location_on_pallet='1',
                              quantity_per_case=str(units), order_packaging=dict(product=product)))
        result = pallet_plan(dict(items=items), products, 'auto')
        packed = result['mpl']['items']
        self.assertEqual(sum(int(row['qty_on_pallet']) for row in packed), 22)
        self.assertEqual(sum(int(row['qty_on_pallet']) * float(row['quantity_per_case']) for row in packed), 650)
        self.assertEqual(sum(int(row['qty_on_pallet']) * float(row['unit_weight_lbs']) for row in packed), 672)
        self.assertEqual({row['length_in'] for row in packed}, {'20'})
        self.assertEqual({row['height_in'] for row in packed}, {'10'})
        self.assertTrue(all(entry['overflow_cases'] == 0 for entry in result['entries']))
        self.assertEqual(products, before)

    def setUp(self):
        self.products = [dict(sku='CASE', gtin='10850079841588', description='Crown', packaging_level='Case',
                              storefront='Dutch Bros', config_id='A', case_qty='12', length_in='8', width_in='5',
                              height_in='5', gross_weight_lbs='10', in_packing_list=True, is_active=True)]
        self.mpl = dict(items=[dict(sku='CASE', case_upc='10850079841588', description='Reviewed description',
                                   qty_on_pallet='200', total_ordered='200', total_shipped='200', location_on_pallet='1')],
                        _tihi_constraints=dict(cases_per_layer=36, max_layers=2))

    def test_auto_plan_preserves_demand_respects_limits_and_includes_base_height(self):
        original = copy.deepcopy(self.mpl)
        plan = pallet_plan(self.mpl, self.products, 'auto')
        self.assertEqual(self.mpl, original)
        self.assertEqual(sum(int(row['total_ordered']) for row in plan['mpl']['items']), 200)
        self.assertEqual(sum(int(row['qty_on_pallet']) for row in plan['mpl']['items']), 200)
        self.assertGreater(len(plan['entries']), 1)
        for entry in plan['entries']:
            self.assertEqual(entry['ti'], 36)
            self.assertLessEqual(entry['hi'], 2)
            self.assertEqual(entry['overflow_cases'], 0)
            self.assertLessEqual(entry['gross_weight_lbs'], 2000)
            self.assertEqual(entry['loaded_height'], entry['used_height'] + 6)

    def test_missing_measurements_stay_unassigned_and_manual_weight_is_preserved(self):
        products = [dict(self.products[0], height_in='')]
        plan = pallet_plan(self.mpl, products, 'auto')
        self.assertEqual(plan['mpl']['_pallet_ids'], [])
        self.assertEqual(plan['mpl']['items'][0]['location_on_pallet'], '')
        self.assertTrue(plan['mpl']['warnings'])
        fixed = copy.deepcopy(plan['mpl'])
        fixed['items'][0].update(length_in='8', width_in='5', height_in='5', unit_weight_lbs='10')
        recalculated = pallet_plan(fixed, self.products, 'auto')
        self.assertFalse(any('missing checked Case' in warning for warning in recalculated['mpl']['warnings']))
        mpl = dict(self.mpl, _pallet_weights={'1': '2200 lbs'})
        self.assertEqual(pallet_plan(mpl, self.products)['mpl']['_pallet_weights']['1'], '2200 lbs')

    def test_backend_rechecks_saved_geometry_and_uses_reviewed_master_snapshot(self):
        draft = dict(reviewed_product_master=self.products, packing_lists=[dict(self.mpl, _tihi_snapshot={
            'source_signature': 'obsolete', 'entries': [{'pallet_label': '1', 'image_data_url': 'untrusted image', 'ti': 999}]} )])
        with patch('labelkit.routes.generation._datastore_load_product_master', side_effect=AssertionError('Should use reviewed data')):
            rendered = _refresh_mpl_render_product_master(None, draft)
        entry = rendered['packing_lists'][0]['_tihi_snapshot']['entries'][0]
        self.assertEqual(entry['ti'], 36)
        self.assertEqual(entry['image_data_url'], '')
        self.assertEqual(draft['packing_lists'][0]['_tihi_snapshot']['entries'][0]['ti'], 999)

    def test_one_backend_validator_serves_quality_and_document_readiness(self):
        result = analyze_product_master_rows([dict(self.products[0], gtin='10850079841589')])
        self.assertIn('invalid_gtin', [issue['code'] for issue in result['rows'][0]['issues']])
        self.assertIn('product_weight', result['groups'][0]['criteria'])
        self.assertIn('tihi', result['groups'][0]['capabilities'])
        result = document_readiness('packLabels', {'pack_labels': [{'gtin': '10850079841589', 'case_qty': '12', 'gross_weight_lbs': '10'}]})
        self.assertFalse(result['ready'])
        self.assertEqual(result['issues'][0]['category'], 'barcode')
        result = document_readiness('labels', {'jobs': [{'template_id': 'A', 'product': {'sku': 'CASE'}, 'run': {}}]},
                                    [{'template_id': 'A', 'required_run_fields': ['po_number']}])
        self.assertFalse(result['ready'])
        self.assertIn('po number', result['issues'][0]['message'])


if __name__ == '__main__':
    unittest.main()
