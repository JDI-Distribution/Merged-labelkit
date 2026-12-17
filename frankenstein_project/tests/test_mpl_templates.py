import base64
import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz

from pipelines.kehe.common import _MPL_BRAND_LOGO_PATHS, _mpl_template_id, render_kehe_master_packing_list_pdf
from pipelines.kehe.mpl_renderer import _MPL_INNER_W, _MPL_MARGIN
from pipelines.kehe.product_master import sync_mpl_pallet_total_weight


class MplTemplateTests(unittest.TestCase):
    def test_measured_height_prints_without_changing_the_pallet_plan(self):
        from labelkit.document_rules import pallet_plan
        from labelkit.draft_storage import encode_draft_row, decode_draft_row
        for template in ('decopac', 'dutch_bros', 'fancy'):
            with self.subTest(template=template):
                draft = self._draft(template)
                mpl = draft['packing_lists'][0]
                automatic = pallet_plan(mpl, draft['product_master'])
                mpl['_pallet_height_overrides'] = {'1': 77.25}
                measured = pallet_plan(mpl, draft['product_master'])
                self.assertEqual(automatic['entries'], measured['entries'])
                self.assertEqual(automatic['signature'], measured['signature'])
                self.assertEqual(measured['mpl']['_pallet_dimensions']['1'], '48 x 40 x 77.25 in')
                self.assertIn('48 x 40 x 77.25 in', self._render_first_page_text(draft))
                stored = encode_draft_row({'draft': draft}, '2026-12-15T00:00:00Z')
                self.assertEqual(decode_draft_row(stored)['draft']['packing_lists'][0]['_pallet_height_overrides'], {'1': 77.25})
                del mpl['_pallet_height_overrides']
                self.assertEqual(pallet_plan(mpl, draft['product_master'])['mpl']['_pallet_dimensions'], automatic['mpl']['_pallet_dimensions'])

    def test_measured_height_validation_and_auto_palletize_reset(self):
        from labelkit.document_rules import pallet_plan
        draft = self._draft('decopac')
        mpl = draft['packing_lists'][0]
        for value in (-1, 0, 'invalid', float('inf')):
            with self.subTest(value=value):
                mpl['_pallet_height_overrides'] = {'1': value}
                with self.assertRaises(ValueError):
                    pallet_plan(mpl, draft['product_master'])
        mpl['_pallet_height_overrides'] = {'1': 77.25}
        rebuilt = pallet_plan(mpl, draft['product_master'], action='auto')
        self.assertNotIn('_pallet_height_overrides', rebuilt['mpl'])

    _ONE_PIXEL_PNG = "data:image/png;base64," + base64.b64encode(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDAT\x08\xd7c\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
    ).decode("ascii")

    def _draft(self, template_id: str, *, standalone: bool = True, brand_id: str = "jdi_distribution"):
        titles = {
            "decopac": "Pallet Breakdown",
            "dutch_bros": "Pallet Breakdown",
            "fancy": "Pallet Breakdown",
            "standard": "MASTER PACKING LIST",
        }
        suppliers = {
            "brew_glitter": "BREW GLITTER",
            "bakell": "BAKELL LLC",
            "pfg": "PFG",
            "jdi_distribution": "JDI DISTRIBUTION",
        }
        return {
            "document_type": "kehe_master_packing_list",
            "standalone_mpl": standalone,
            "template_id": template_id,
            "brand_id": brand_id,
            "product_master": [
                {
                    "storefront": "Test",
                    "packaging_level": "Each",
                    "gtin": "00850068684784",
                    "sku": "TEST-SKU",
                    "description": "Test Product",
                    "in_packing_list": True,
                },
                {
                    "storefront": "Test",
                    "packaging_level": "Case",
                    "gtin": "10850068684781",
                    "sku": "TEST-SKU",
                    "description": "Test Product",
                    "dimensions_in": "12 x 10 x 8",
                    "weight_lbs": "10",
                    "each_net_weight_g": "25",
                    "case_qty": "48",
                    "in_packing_list": True,
                },
            ],
            "packing_lists": [
                {
                    "id": "MPL-TEST",
                    "title": titles.get(template_id, "MASTER PACKING LIST"),
                    "standard_heading": "Packing List",
                    "standard_subheading": "Shipment and Pallet Detail",
                    "template_id": template_id,
                    "brand_id": brand_id,
                    "status": "Ready",
                    "customer_po_number": "PO-100",
                    "ship_to": "TEST CUSTOMER\n123 MAIN ST\nREDLANDS, CA 92373",
                    "supplier_info": f"{suppliers[brand_id]}\n1967 ESSEX CT\nREDLANDS, CA 92373",
                    "bill_to": "TEST CUSTOMER\n123 MAIN ST\nREDLANDS, CA 92373",
                    "total_pallets": "1",
                    "pallet_heading": "PALLET 1",
                    "delivery_from_name": suppliers[brand_id],
                    "phone_number": "909-555-0100",
                    "_pallet_ids": ["1"],
                    "_pallet_weights": {"1": "120 LBS"},
                    "_pallet_dimensions": {"1": "48 x 40 in"},
                    "_pallet_tihi": {"1": "5 x 4"},
                    "items": [
                        {
                            "line": 1,
                            "location_on_pallet": "1",
                            "sku": "TEST-SKU",
                            "description": "Test Product",
                            "invoice_po_number": "INV-100",
                            "lot": "LOT-42",
                            "color": "Gold",
                            "balance_owed": "0",
                            "qty_on_pallet": "12",
                            "total_ordered": "12",
                            "total_shipped": "12",
                            "uom": "CASES",
                        }
                    ],
                }
            ],
        }

    def _render_first_page_text(self, draft) -> str:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "mpl.pdf"
            render_kehe_master_packing_list_pdf(draft, str(output_path))
            with fitz.open(output_path) as document:
                return document[0].get_text()

    def test_approval_acknowledges_review_banner_and_revocation_restores_it(self):
        draft = self._draft("kehe")
        mpl = draft["packing_lists"][0]
        mpl["status"] = "Needs Review"
        mpl["warnings"] = ["Verify the destination address before printing."]
        mpl["review_status"] = "APPROVED"
        text = self._render_first_page_text(draft)
        self.assertIn("APPROVED", text)
        self.assertNotIn("NEEDS REVIEW", text)
        self.assertNotIn("Verify the destination address", text)
        self.assertIn("123 MAIN ST", text)
        mpl["review_status"] = "DRAFT"
        text = self._render_first_page_text(draft)
        self.assertIn("NEEDS REVIEW", text)
        self.assertNotIn("Unknown KeHE DC", text)

    def test_approval_does_not_hide_missing_address_or_po(self):
        for field, warning in (("ship_to", "Ship To address"), ("customer_po_number", "customer PO number")):
            with self.subTest(field=field):
                draft = self._draft("kehe")
                draft["review_status"] = "APPROVED"
                draft["packing_lists"][0][field] = ""
                text = self._render_first_page_text(draft)
                self.assertIn("NEEDS REVIEW", text)
                self.assertIn(warning, text)

    def _render_first_page_size(self, draft):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "mpl.pdf"
            render_kehe_master_packing_list_pdf(draft, str(output_path))
            with fitz.open(output_path) as document:
                return document[0].rect.width, document[0].rect.height

    def _render_first_page_image_count(self, draft) -> int:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "mpl.pdf"
            render_kehe_master_packing_list_pdf(draft, str(output_path))
            with fitz.open(output_path) as document:
                return len(document[0].get_images(full=True))

    def _render_page_texts(self, draft):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "mpl.pdf"
            render_kehe_master_packing_list_pdf(draft, str(output_path))
            with fitz.open(output_path) as document:
                return [page.get_text() for page in document]

    def _add_second_pallet_and_snapshots(self, draft):
        mpl = draft["packing_lists"][0]
        second_item = dict(mpl["items"][0])
        second_item.update({"line": 2, "location_on_pallet": "2", "item_number": "TEST-SKU-2"})
        mpl["items"].append(second_item)
        mpl["_pallet_ids"] = ["1", "2"]
        mpl["_pallet_weights"]["2"] = "130 LBS"
        mpl["_pallet_dimensions"]["2"] = "48 x 40 in"
        mpl["_pallet_tihi"]["2"] = "4 x 3"
        mpl["total_pallets"] = "2"
        mpl["_tihi_snapshot"] = {
            "constraints": {},
            "warnings": [],
            "entries": [
                {"pallet": "1", "pallet_label": "1", "image_data_url": self._ONE_PIXEL_PNG},
                {"pallet": "2", "pallet_label": "2", "image_data_url": self._ONE_PIXEL_PNG},
            ],
        }
        return draft

    def test_unmatched_order_sku_still_generates_a_needs_review_pdf(self):
        draft = self._draft("standard")
        draft["product_master"] = []
        mpl = draft["packing_lists"][0]
        mpl["status"] = "Needs Review"
        mpl["warnings"] = [
            "SKU UNKNOWN-SKU was not found as an enabled Case row in Product Master."
        ]
        mpl["items"] = [{
            "line": 1,
            "location_on_pallet": "",
            "item_number": "",
            "sku": "UNKNOWN-SKU",
            "description": "",
            "qty_on_pallet": "7",
            "total_ordered": "7",
            "total_shipped": "7",
            "uom": "EACHES",
        }]

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "unmatched-order.pdf"
            report = render_kehe_master_packing_list_pdf(draft, str(output_path))

            self.assertTrue(output_path.exists())
            self.assertGreater(output_path.stat().st_size, 0)
            self.assertEqual(1, report["summary"]["needs_review"])
            self.assertEqual(1, report["summary"]["pages"])
            with fitz.open(output_path) as document:
                self.assertEqual(1, len(document))
                text = "\n".join(page.get_text() for page in document)

        self.assertIn("UNKNOWN-SKU", text)
        self.assertIn("EACHES", text)
        self.assertNotIn("TI-HI LAYOUT", text)

    def test_kehe_draft_is_locked_to_kehe_template(self):
        mpl = {"template_id": "compact"}

        template_id = _mpl_template_id({"standalone_mpl": False}, mpl)

        self.assertEqual("kehe", template_id)
        self.assertEqual("kehe", mpl["template_id"])

    def test_standalone_standard_template_renders_standard_title(self):
        text = self._render_first_page_text(self._draft("standard"))

        self.assertIn("MASTER PACKING LIST", text)
        self.assertIn("Packing List", text)
        self.assertIn("SHIPMENT AND PALLET DETAIL", text)
        self.assertNotIn("COMPACT PACKING LIST", text)

    def test_address_blocks_preserve_lines_without_inserting_separators(self):
        for template in ("standard", "kehe"):
            with self.subTest(template=template), tempfile.TemporaryDirectory() as temp_dir:
                draft = self._draft(template, standalone=template != "kehe")
                addresses = {
                    "supplier_info": ["BAKELL LLC", "1967 ESSEX CT", "REDLANDS, CA 92373", "USA"],
                    "bill_to": ["BILLING CUSTOMER", "4500 INDUSTRY PARK DR", "SAN ANTONIO, TX 78218", "US"],
                    "ship_to": ["RECEIVING CUSTOMER", "RECEIVING DEPARTMENT", "123 MAIN ST", "BUILDING B", "REDLANDS, CA 92373", "USA"],
                }
                draft["packing_lists"][0].update({key: "\r\n".join(lines) for key, lines in addresses.items()})
                output_path = Path(temp_dir) / "addresses.pdf"
                render_kehe_master_packing_list_pdf(draft, str(output_path))
                with fitz.open(output_path) as document:
                    page = document[0]
                    self.assertNotIn(" | ", page.get_text())
                    for heading, field in (("SUPPLIER INFO:", "supplier_info"), ("BILL TO:", "bill_to"), ("SHIP TO:", "ship_to")):
                        header = page.search_for(heading)[0]
                        column = fitz.Rect(header.x0 - 80, header.y1, header.x1 + 80, header.y1 + 60)
                        address_text = page.get_text(clip=column)
                        rendered_lines = [
                            ("".join(span["text"] for span in line["spans"]), line["bbox"][1])
                            for block in page.get_text("dict", clip=column)["blocks"]
                            for line in block.get("lines", [])
                        ]
                        previous_y = header.y1
                        for line in addresses[field]:
                            self.assertIn(line, address_text)
                            matches = [top for text, top in rendered_lines if text == line]
                            self.assertTrue(matches, line)
                            self.assertGreater(matches[0], previous_y)
                            previous_y = matches[0]

    def test_pdf_total_matches_one_or_multiple_pallet_weights(self):
        for weights, expected in (({"1": "2200 lbs"}, "2200 lbs"), ({"1": "2,200 lbs", "2": "1,100.5 LBS"}, "3300.5 lbs")):
            with self.subTest(weights=weights):
                draft = self._draft("standard")
                mpl = draft["packing_lists"][0]
                mpl["total_weight"] = "2040 lbs"
                mpl["_pallet_ids"] = list(weights)
                mpl["_pallet_weights"] = {**weights, "deleted-pallet": "999 lbs"}
                first = mpl["items"][0]
                mpl["items"] = [dict(first, location_on_pallet=pallet, pallet_weight="10 lbs") for pallet in weights]
                text = self._render_first_page_text(draft)
                self.assertEqual(expected, mpl["total_weight"])
                self.assertIn(expected, text)
                self.assertNotIn("2040 lbs", text)
                for item in mpl["items"]:
                    self.assertEqual(weights[item["location_on_pallet"]], item["pallet_weight"])

    def test_total_does_not_publish_a_partial_sum_when_a_pallet_weight_is_missing(self):
        mpl = {"_pallet_ids": ["1", "2"], "_pallet_weights": {"1": "2200 lbs"}, "total_weight": "2040 lbs", "items": []}
        sync_mpl_pallet_total_weight(mpl)
        self.assertEqual("", mpl["total_weight"])

    def test_standard_letterhead_text_is_editable_and_reaches_pdf(self):
        draft = self._draft("standard")
        mpl = draft["packing_lists"][0]
        mpl["standard_heading"] = "Outbound Shipping Manifest"
        mpl["standard_subheading"] = "Warehouse Release and Pallet Detail"

        text = self._render_first_page_text(draft)

        self.assertIn("Outbound Shipping Manifest", text)
        self.assertIn("WAREHOUSE RELEASE AND PALLET DETAIL", text)
        self.assertNotIn("Editable supplier-branded shipping document", text)

    def test_standalone_decopac_template_renders_decopac_title_and_details(self):
        draft = self._draft("decopac", brand_id="bakell")
        text = self._render_first_page_text(draft)
        width, height = self._render_first_page_size(draft)

        self.assertIn("Pallet Breakdown", text)
        self.assertIn("BAKELL", text)
        self.assertIn("DELIVERY FROM", text)
        self.assertIn("Units on this Pallet", text)
        self.assertIn("PALLET SUMMARY", text)
        self.assertIn("LOT-42", text)
        self.assertIn("12 x 1", text)
        self.assertIn("48 x 40 x 14 in", text)
        self.assertIn("Balance Owed", " ".join(text.split()))
        self.assertNotIn("BALANCE OWED (CASES, ENTIRE ORDER)", text)
        self.assertGreater(width, height)

    def test_standalone_dutch_bros_template_renders_customer_title(self):
        draft = self._draft("dutch_bros", brand_id="pfg")
        text = self._render_first_page_text(draft)
        width, height = self._render_first_page_size(draft)

        self.assertIn("DUTCH BROS", text)
        self.assertIn("Pallet Breakdown", text)
        self.assertIn("PFG", text)
        self.assertIn("PALLET SUMMARY", text)
        self.assertIn("Units on this Pallet", text)
        self.assertGreater(width, height)

    def test_partner_ship_to_preserves_supplied_lines_and_order(self):
        draft = self._draft("dutch_bros", brand_id="bakell")
        address = "Shanna Stephens\nMcDonalds Wholesale\n7531 Metro Air Pkwy\nSuite 200\nSacramento CA 95837\nUnited States"
        draft["packing_lists"][0]["ship_to"] = address
        text = self._render_first_page_text(draft)
        self.assertIn(address, text)
        self.assertNotIn("COMPANY / WAREHOUSE", text)

    def test_partner_balance_column_and_total_weight_footer_for_two_pallets(self):
        draft = self._draft("dutch_bros", brand_id="bakell")
        mpl = draft["packing_lists"][0]
        mpl["items"].append(dict(mpl["items"][0], line=2, location_on_pallet="2"))
        mpl["_pallet_ids"] = ["1", "2"]
        mpl["_pallet_weights"] = {"1": "120 lbs", "2": "80 lbs"}
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "packing.pdf"
            render_kehe_master_packing_list_pdf(draft, str(output))
            with fitz.open(output) as pdf:
                page = pdf[0]
                text = page.get_text()
                self.assertIn("Balance Owed", " ".join(text.split()))
                self.assertEqual(text.count("TOTAL WEIGHT"), 1)
                self.assertGreater(page.search_for("TOTAL WEIGHT")[0].y0, page.search_for("Pallet #2")[0].y1)
                self.assertIn("200 lbs", text)
                owed_header = page.search_for("Owed")[0]
                summary_y = page.search_for("PALLET SUMMARY")[0].y0
                balance_values = [word[4] for word in page.get_text("words")
                                  if word[0] >= owed_header.x0 - 5 and owed_header.y1 < word[1] < summary_y]
                self.assertEqual(balance_values, ["0"])

    def test_partner_summary_keeps_all_pallets_and_continues_when_needed(self):
        draft = self._draft("dutch_bros", brand_id="bakell")
        mpl = draft["packing_lists"][0]
        source = mpl["items"][0]
        mpl["items"] = [dict(source, line=i, location_on_pallet=str(i), qty_on_pallet="1", total_ordered="1", total_shipped="1") for i in range(1, 31)]
        mpl["_pallet_ids"] = [str(i) for i in range(1, 31)]
        mpl["_pallet_weights"] = {str(i): "100 lbs" for i in range(1, 31)}
        pages = self._render_page_texts(draft)
        text = "\n".join(pages)
        self.assertIn("Pallet #30", text)
        self.assertIn("PALLET SUMMARY (CONTINUED)", text)
        self.assertEqual(text.count("TOTAL WEIGHT"), 1)
        self.assertIn("3000 lbs", text)

    def test_standalone_fancy_template_reuses_pallet_breakdown_with_customer_title(self):
        draft = self._draft("fancy", brand_id="bakell")
        text = self._render_first_page_text(draft)
        width, height = self._render_first_page_size(draft)

        self.assertIn("FANCY SPRINKLES", text)
        self.assertIn("Pallet Breakdown", text)
        self.assertIn("PALLET SUMMARY", text)
        self.assertGreater(width, height)

    def test_customer_family_templates_default_to_bakell_when_brand_is_missing(self):
        for template_id in ("decopac", "dutch_bros", "fancy"):
            with self.subTest(template=template_id):
                draft = self._draft(template_id, brand_id="jdi_distribution")
                draft.pop("brand_id", None)
                mpl = draft["packing_lists"][0]
                mpl.pop("brand_id", None)
                mpl["supplier_info"] = "JDI DISTRIBUTION\n1967 ESSEX CT\nREDLANDS, CA 92373"
                image_count = self._render_first_page_image_count(draft)
                self.assertEqual("bakell", mpl["brand_id"])
                self.assertGreaterEqual(image_count, 1)

    def test_removed_compact_standalone_option_migrates_to_standard(self):
        draft = self._draft("compact")
        text = self._render_first_page_text(draft)
        self.assertEqual("standard", draft["packing_lists"][0]["template_id"])
        self.assertIn("MASTER PACKING LIST", text)
        self.assertNotIn("COMPACT PACKING LIST", text)

    def test_standalone_kehe_template_remains_available(self):
        draft = self._draft("kehe")
        text = self._render_first_page_text(draft)
        self.assertEqual("kehe", draft["packing_lists"][0]["template_id"])
        self.assertIn("MASTER PACKING LIST", text)
        self.assertIn("Customer PO Number", text)

    def test_kehe_omits_secondary_line_item_metadata(self):
        draft = self._draft("kehe")
        item = draft["packing_lists"][0]["items"][0]
        item["quantity_per_case"] = "1"
        item["product_size"] = "1 LB"

        text = self._render_first_page_text(draft)

        self.assertNotIn("PO: INV-100", text)
        self.assertNotIn("LOT: LOT-42", text)
        self.assertNotIn("QTY/CASE: 1", text)
        self.assertNotIn("SIZE: 1 LB", text)

    def test_standard_omits_secondary_line_item_metadata(self):
        draft = self._draft("standard")
        item = draft["packing_lists"][0]["items"][0]
        item["quantity_per_case"] = "1"
        item["product_size"] = "1 LB"

        text = self._render_first_page_text(draft)

        self.assertNotIn("PO: INV-100", text)
        self.assertNotIn("LOT: LOT-42", text)
        self.assertNotIn("QTY/CASE: 1", text)
        self.assertNotIn("SIZE: 1 LB", text)

    def test_standard_pdf_uses_saved_visible_and_custom_columns(self):
        draft = self._draft("standard")
        mpl = draft["packing_lists"][0]
        mpl["items"][0]["custom_warehouse_notes"] = "KEEP UPRIGHT"
        mpl["column_config"] = [
            {"key": "item_number", "label": "Product Code", "visible": True},
            {"key": "description", "label": "Product", "visible": True},
            {"key": "total_shipped", "label": "Total Shipped", "visible": False},
            {"key": "custom_warehouse_notes", "label": "Warehouse Notes", "visible": True, "custom": True},
        ]

        text = self._render_first_page_text(draft)

        self.assertIn("Product Code", text)
        self.assertIn("Warehouse Notes", text)
        self.assertIn("KEEP UPRIGHT", text)
        self.assertNotIn("Total Shipped", text)

    def test_standard_pdf_preserves_reordered_columns_and_pallet_metadata_alignment(self):
        draft = self._draft("standard")
        mpl = draft["packing_lists"][0]
        mpl["items"][0]["custom_warehouse_notes"] = "KEEP UPRIGHT"
        mpl["column_config"] = [
            {"key": "total_shipped", "label": "Shipped", "visible": True, "width": 0.12},
            {"key": "item_number", "label": "Product Code", "visible": True, "width": 0.17},
            {"key": "description", "label": "Product", "visible": True, "width": 0.39},
            {"key": "total_ordered", "label": "Ordered", "visible": False, "width": 0.11},
            {"key": "custom_warehouse_notes", "label": "Warehouse Notes", "visible": True, "custom": True, "width": 0.09},
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "reordered-mpl.pdf"
            render_kehe_master_packing_list_pdf(draft, str(output_path))
            with fitz.open(output_path) as document:
                page = document[0]
                text = " ".join(page.get_text().split())
                words = page.get_text("words")

        headers = ["Shipped", "Product Code", "Product", "Warehouse Notes"]
        positions = [text.index(header) for header in headers]
        self.assertEqual(sorted(positions), positions)
        self.assertNotIn("Ordered", text)
        self.assertIn("KEEP UPRIGHT", text)

        total_width = 0.12 + 0.17 + 0.39 + 0.09
        product_code_left = _MPL_MARGIN + _MPL_INNER_W * (0.12 / total_width)
        product_code_right = product_code_left + _MPL_INNER_W * (0.17 / total_width)
        pallet_word = next(word for word in words if word[4] == "Pallet:")
        self.assertGreaterEqual(pallet_word[0], product_code_left)
        self.assertLess(pallet_word[0], product_code_right)

    def test_kehe_pdf_keeps_fixed_columns_when_column_config_is_present(self):
        draft = self._draft("kehe")
        draft["packing_lists"][0]["column_config"] = [
            {"key": "item_number", "label": "Changed Name", "visible": False},
        ]

        text = self._render_first_page_text(draft)

        self.assertIn("Item Number", text)
        self.assertNotIn("Changed Name", text)

    def test_all_four_supplier_brands_render_in_standard_template(self):
        expected = {
            "brew_glitter": "BREW GLITTER",
            "bakell": "BAKELL",
            "pfg": "PFG",
            "jdi_distribution": "JDI DISTRIBUTION",
        }
        for brand_id, brand_text in expected.items():
            with self.subTest(brand=brand_id):
                text = self._render_first_page_text(self._draft("standard", brand_id=brand_id))
                self.assertIn(brand_text, text)

    def test_all_four_supplier_brands_use_png_artwork_in_pdf(self):
        for brand_id, logo_path in _MPL_BRAND_LOGO_PATHS.items():
            with self.subTest(brand=brand_id):
                self.assertEqual(".png", logo_path.suffix.lower())
                self.assertTrue(logo_path.is_file())
                with tempfile.TemporaryDirectory() as temp_dir:
                    output_path = Path(temp_dir) / f"{brand_id}.pdf"
                    render_kehe_master_packing_list_pdf(
                        self._draft("standard", brand_id=brand_id),
                        str(output_path),
                    )
                    with fitz.open(output_path) as document:
                        self.assertGreaterEqual(len(document[0].get_images(full=True)), 1)

    def test_kehe_render_ignores_standalone_template_request(self):
        text = self._render_first_page_text(self._draft("dutch_bros", standalone=False))

        self.assertIn("MASTER PACKING LIST", text)
        self.assertNotIn("COMPACT PACKING LIST", text)

    def test_long_packing_list_values_are_preserved(self):
        draft = self._draft("standard")
        mpl = draft["packing_lists"][0]
        long_description = "LONGPRODUCTDESCRIPTION" * 8
        long_po = "PO" * 24
        mpl["customer_po_number"] = long_po
        mpl["items"][0]["description"] = long_description
        mpl["items"][0]["item_number"] = "ITEM" * 15

        text = self._render_first_page_text(draft).replace(" ", "").replace("\n", "")

        self.assertIn(long_description, text)
        self.assertIn(long_po, text)

    def test_standard_pdf_places_all_tihi_previews_after_pallet_details(self):
        texts = self._render_page_texts(self._add_second_pallet_and_snapshots(self._draft("standard")))

        self.assertIn("MASTER PACKING LIST", texts[0])
        self.assertNotIn("TI-HI LAYOUT PREVIEW", texts[0])
        self.assertIn("PALLET 1 TI-HI LAYOUT PREVIEW", texts[-2])
        self.assertIn("PALLET 2 TI-HI LAYOUT PREVIEW", texts[-1])

    def test_decopac_pdf_places_summary_before_all_tihi_previews(self):
        draft = self._add_second_pallet_and_snapshots(self._draft("decopac", brand_id="bakell"))
        texts = self._render_page_texts(draft)

        self.assertIn("PALLET SUMMARY", texts[0])
        self.assertNotIn("TI-HI LAYOUT PREVIEW", texts[0])
        self.assertIn("PALLET 1 TI-HI LAYOUT PREVIEW", texts[-2])
        self.assertIn("PALLET 2 TI-HI LAYOUT PREVIEW", texts[-1])


if __name__ == "__main__":
    unittest.main()
