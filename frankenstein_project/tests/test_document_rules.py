import copy
import unittest
from unittest.mock import patch
from labelkit.document_rules import document_readiness, pallet_plan
from labelkit.product_quality import analyze_product_master_rows
from labelkit.routes.generation import _refresh_mpl_render_product_master
from pipelines.kehe import tihi_layout
from pipelines.kehe.tihi_layout import _mpl_build_tihi_entries, _mpl_tihi_constraints
from pipelines.kehe.mpl_renderer import _mpl_order_balance_cases, _mpl_prepare_items

class DocumentRulesTests(unittest.TestCase):
    def test_corrected_xml_fields_clear_only_their_original_missing_warnings(self):
        item = dict(line=1, item_number='QA-UPC', description='QA', qty_on_pallet='12',
                    total_ordered='12', total_shipped='12', expiration_date='12/31/2028')
        messages = ['Line 1: missing item UPC', 'Line 1: missing quantity', 'Line 1: missing expiration date']
        mpl = dict(items=[item], warnings=messages + ['Original shipment needs review'])
        before = copy.deepcopy(mpl)
        result = document_readiness('masterPackingList', dict(packing_lists=[mpl]))
        self.assertEqual([issue['message'] for issue in result['issues']], ['Original shipment needs review'])
        self.assertEqual(mpl, before)
        from pipelines.kehe.common import current_mpl_warnings
        self.assertEqual(list(current_mpl_warnings(mpl)), ['Original shipment needs review'])
        for field, warning in zip(('item_number', 'qty_on_pallet', 'expiration_date'), messages):
            with self.subTest(field=field):
                changed = copy.deepcopy(mpl); changed['items'][0][field] = ''
                result = document_readiness('masterPackingList', dict(packing_lists=[changed]))
                self.assertIn(warning, [issue['message'] for issue in result['issues']])
        mpl['warnings'] = ['Line 9: missing expiration date']
        self.assertFalse(document_readiness('masterPackingList', dict(packing_lists=[mpl]))['ready'])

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







class PalletOverrideTests(unittest.TestCase):
    def test_optimal_floor_fit_stops_searching_after_full_support(self):
        constraints = _mpl_tihi_constraints()
        surfaces = tihi_layout._mpl_tihi_support_surfaces([], 0, constraints)
        with patch.object(tihi_layout, '_mpl_tihi_support_ratio', wraps=tihi_layout._mpl_tihi_support_ratio) as support:
            best = tihi_layout._mpl_pick_best_layer_placement([], surfaces, (8, 5, 5), constraints)
        self.assertEqual((best['placement']['x'], best['placement']['y']), (0, 0))
        self.assertEqual(best['support_ratio'], 1)
        self.assertEqual(support.call_count, 1)

    def test_mixed_stack_preserves_case_count_support_and_collision_rules(self):
        items = [dict(self.item(40), sku='HEAVY', length_in='8', width_in='5', unit_weight_lbs='2'),
                 dict(self.item(40), sku='LIGHT', length_in='10', width_in='6', height_in='4')]
        entries, warnings = _mpl_build_tihi_entries({}, items)
        self.assertEqual(warnings, [])
        placements = entries[0]['placements']
        self.assertEqual(len(placements), 80)
        constraints = _mpl_tihi_constraints()
        for index, placed in enumerate(placements):
            for other in placements[index + 1:]:
                if tihi_layout._mpl_tihi_z_overlaps(other, placed['z'], placed['case_height']):
                    self.assertFalse(tihi_layout._mpl_tihi_rects_overlap(placed, other))
            supports = tihi_layout._mpl_tihi_support_surfaces(placements, placed['z'], constraints)
            self.assertGreaterEqual(tihi_layout._mpl_tihi_support_ratio(placed, supports, placed['unit_weight']), 0.8)
            self.assertFalse(tihi_layout._mpl_tihi_has_lighter_support_overlap(placed, supports, placed['unit_weight']))

    def item(self, quantity=9):
        return dict(line=1, location_on_pallet="1", sku="CASE", qty_on_pallet=str(quantity),
                    total_ordered=str(quantity), total_shipped=str(quantity),
                    length_in="12", width_in="10", height_in="5", unit_weight_lbs="1")

    def test_override_changes_layout_and_loaded_height(self):
        mpl = {"_tihi_constraints": {"cases_per_layer": 4}}
        entries, warnings = _mpl_build_tihi_entries(mpl, [self.item()])
        entry = entries[0]
        self.assertEqual(warnings, [])
        self.assertEqual((entry["ti"], entry["hi"]), (4, 3))
        self.assertEqual(entry["loaded_height"], 21)
        self.assertEqual(entry["shown_cases"], 9)
        self.assertLessEqual(max(sum(p["layer_index"] == i for p in entry["placements"]) for i in range(3)), 4)

    def test_optional_hi_limit_reports_overflow(self):
        mpl = {"_tihi_constraints": {"cases_per_layer": 4, "max_layers": 2}}
        entries, warnings = _mpl_build_tihi_entries(mpl, [self.item()])
        self.assertEqual(entries[0]["overflow_cases"], 1)
        self.assertEqual(entries[0]["hi"], 2)
        self.assertTrue(warnings)

    def test_defaults_remain_automatic_and_override_is_per_pallet(self):
        self.assertEqual(_mpl_tihi_constraints()["cases_per_layer"], 0)
        entries, _ = _mpl_build_tihi_entries({}, [self.item()])
        self.assertEqual(entries[0]["hi"], 1)
        mpl = {"_tihi_constraints": {"cases_per_layer": 4},
               "_tihi_pallet_constraints": {"2": {"cases_per_layer": 3}}}
        self.assertEqual(_mpl_tihi_constraints(mpl, "1")["cases_per_layer"], 4)
        self.assertEqual(_mpl_tihi_constraints(mpl, "2")["cases_per_layer"], 3)

    def test_order_balance_aggregates_split_sku_without_offsetting_other_skus(self):
        items = [dict(sku="A", total_ordered="10", total_shipped="6"),
                 dict(sku="A", total_ordered="0", total_shipped="3"),
                 dict(sku="B", total_ordered="1", total_shipped="2")]
        self.assertEqual(_mpl_order_balance_cases(items), 1)
        self.assertEqual(_mpl_order_balance_cases([self.item()]), 0)
        mpl = {"items": [dict(self.item(), total_shipped=0)]}
        self.assertEqual(_mpl_order_balance_cases(_mpl_prepare_items(mpl)), 9)




if __name__ == "__main__":
    unittest.main()
