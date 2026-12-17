import asyncio
import copy
import io
import json
import unittest
import zipfile
from pathlib import Path
import pymupdf as fitz
from pipelines.b2b_labels import render_b2b_label_pdf, validate_b2b_job
from labelkit.b2b_orders import _render_b2b_batch_pdf, _render_b2b_batch_zip
from labelkit.routes.b2b import render_b2b_label_batch, render_b2b_label_batch_archive
from labelkit.customer_workflows import detect_customer_id, load_customer_workflows

APP_DIR = Path(__file__).resolve().parents[1]


class B2BLabelRendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        registry = json.loads(
            (APP_DIR / "data" / "b2b_label_templates.json").read_text(encoding="utf-8")
        )
        cls.templates = registry["templates"]

    def _job(self, template):
        return {
            "template_id": template["template_id"],
            "product": {
                "storefront": template.get("customer") or "Test Customer",
                "sku": "TEST-SKU-001",
                "customer_item_number": "62924",
                "description": "Brew Glitter Red 4g Pump Case",
                "gtin": "607772629240",
                "barcode_type": "UPC_A",
                "case_qty": "96",
                "each_net_weight_g": "4",
                "package_net_weight_g": "384",
                "gross_weight_lbs": "8.5",
                "length_in": "11",
                "width_in": "8",
                "height_in": "12",
            },
            "directory": {
                "name": template.get("customer") or "Test Customer",
                "delivery_address": "ANOKA, MN USA",
                "manufacturer_name": "BAKELL LLC",
                "manufacturer_address": "1967 ESSEX CT\nREDLANDS, CA 92373\nUSA",
                "receiving_email": "receiving@example.com",
                "docking_instructions": "Receiving by appointment Monday through Friday.",
            },
            "run": {
                "po_number": "PO-1001",
                "order_number": "SO-2002",
                "invoice_number": "INV-3003",
                "lot_number": "LOT-4004",
                "best_before": "2027-08-10",
                "ship_date": "2026-08-01",
                "quantity_label": "288 units",
                "expected_delivery_date": "2026-08-10",
                "project_name": "Bulk Brew Glitter",
                "allergens": "None",
                "required_statement": "Further processing and labeling required for retail sale.",
                "carton_total": "3",
                "carton_start": "2",
                "carton_end": "3",
                "copies": str(template.get("default_copies") or 1),
            },
        }

    def test_long_fields_stay_inside_panels_without_text_collisions(self):
        for template in self.templates:
            for barcode in (False, True):
                with self.subTest(template=template["template_id"], barcode=barcode):
                    job = self._job(template)
                    job["product"].update(
                        description="Silver Tinker Dust Glitter Spray Pump by the Case | Private Label - 25g (48 per case) / 1-10 cases",
                        sku="EJD106-25GUPMP-PL-48CT",
                        customer_item_number="EJD106-25GUPMP-PL-48CT",
                    )
                    job["run"].update(print_barcode=barcode, carton_start="1", carton_end="1", copies="1")
                    result = render_b2b_label_pdf(job, template)
                    with fitz.open(stream=result["pdf_bytes"], filetype="pdf") as document:
                        page = document[0]
                        # Default font metric boxes overlap on normally spaced lines.
                        # Em-height bounds check placement without that false positive.
                        fitz.TOOLS.set_small_glyph_heights(True)
                        try:
                            spans = [span for block in page.get_text("dict")["blocks"]
                                     for line in block.get("lines", []) for span in line["spans"]]
                        finally:
                            fitz.TOOLS.set_small_glyph_heights(False)
                        for index, span in enumerate(spans):
                            bounds = fitz.Rect(span["bbox"])
                            self.assertTrue(page.rect.contains(bounds), span["text"])
                            for other in spans[index + 1:]:
                                overlap = bounds & fitz.Rect(other["bbox"])
                                self.assertLessEqual(overlap.get_area(), 1,
                                                     (span["text"], other["text"]))

    def test_preview_overrides_reach_every_renderer_without_changing_sources(self):
        for template in self.templates:
            with self.subTest(template=template["template_id"]):
                job = self._job(template)
                job["run"].update(carton_start="2", carton_end="3", copies="1")
                job["run"]["preview_edits"] = json.dumps({
                    "description": "Changed description", "sku": "Changed-SKU",
                    "label_header": "My custom header", "caption:of": "out of",
                    "caption:PO #": "Reference", "caption:PO #:": "Reference:",
                    "caption:PO:": "Reference:", "pack_text": "Edited pack details",
                    "manufacturer_text": "New manufacturer", "weight_text": "25 oz",
                })
                before = copy.deepcopy(job)
                result = render_b2b_label_pdf(job, template)
                self.assertEqual(job, before)
                with fitz.open(stream=result["pdf_bytes"], filetype="pdf") as document:
                    text = " ".join(document[0].get_text().split())
                    self.assertIn("Changed description", text)
                    self.assertIn("out of 3", text)
                    self.assertIn("2", text)
                    self.assertIn("3 out of 3", " ".join(document[1].get_text().split()))
                    if template["renderer_key"] not in {"generic_1_4x6", "generic_2barcode_4x6", "standard_case_4x6", "standard_case_vertical_4x6"}:
                        self.assertIn("My custom header", text)

    def test_clearing_preview_text_does_not_restore_catalog_defaults(self):
        template = next(t for t in self.templates if t["renderer_key"] == "mixed_case_3x1_5")
        job = self._job(template)
        job["run"].update(carton_start="1", carton_end="1", copies="1",
                          preview_edits=json.dumps({"label_header": "", "description": "", "sku": "", "caption:SKU:": ""}))
        result = render_b2b_label_pdf(job, template)
        with fitz.open(stream=result["pdf_bytes"], filetype="pdf") as document:
            text = document[0].get_text()
            self.assertNotIn(job["product"]["description"], text)
            self.assertNotIn(job["product"]["sku"], text)
            self.assertNotIn("SKU:", text)
            self.assertNotIn(job["product"]["storefront"].upper(), text)

    def test_dutch_bros_barcodes_use_panel_width_and_height(self):
        for template in self.templates:
            if not template['template_id'].startswith('DUTCH_'):
                continue
            for kind, gtin in [('UPC_A', '607772629240'), ('GTIN_14', '10850068684781')]:
                with self.subTest(template=template['template_id'], barcode=kind):
                    job = self._job(template)
                    job['product'].update(gtin=gtin, barcode_type=kind)
                    job['run'].update(print_barcode=True, carton_start='1', carton_end='1', copies='1')
                    result = render_b2b_label_pdf(job, template)
                    with fitz.open(stream=result['pdf_bytes'], filetype='pdf') as document:
                        page = document[0]
                        for panel in range(2):
                            bars = [d['rect'] for d in page.get_drawings()
                                    if d['fill'] == (0, 0, 0) and d['rect'].height > 40
                                    and d['rect'].width < 10
                                    and panel * 216 <= d['rect'].x0 < (panel + 1) * 216]
                            self.assertGreater(len(bars), 20)
                            self.assertGreater(max(r.x1 for r in bars) - min(r.x0 for r in bars), 160)
                            self.assertGreater(min(r.height for r in bars), 60)

    def test_custom_boxes_render_full_and_partial_ranges_with_one_shared_total(self):
        template = next(row for row in self.templates if row['template_id'] == 'FANCY_SRD_3X3')
        jobs = []
        for start, end, units in [(1, 21, 30), (22, 22, 20)]:
            job = self._job(template)
            job['product'].update(sku='CMB109-1LB', description='Candy Mini Bits - Bubblegum (1LB)',
                                  gtin='', barcode_type='NONE', case_qty=str(units))
            job['run'].update(carton_start=str(start), carton_end=str(end), carton_total='22', copies='1', print_barcode=False)
            jobs.append(job)
        pdf, pages, _ = _render_b2b_batch_pdf(jobs)
        self.assertEqual(pages, 22)
        with fitz.open(stream=pdf, filetype='pdf') as document:
            self.assertIn('Box 1 of 22', document[0].get_text())
            self.assertIn('Box 22 of 22', document[-1].get_text())
            self.assertIn('30', document[0].get_text())
            self.assertIn('20', document[-1].get_text())

    def test_registry_has_a_working_renderer_for_every_supported_label(self):
        self.assertEqual(13, len(self.templates))
        for template in self.templates:
            with self.subTest(template=template["template_id"]):
                job = self._job(template)
                result = render_b2b_label_pdf(job, template)
                expected_pages = 2 * int(template.get("default_copies") or 1)
                self.assertEqual(expected_pages, result["pages"])
                self.assertTrue(result["pdf_bytes"].startswith(b"%PDF"))

                document = fitz.open(stream=result["pdf_bytes"], filetype="pdf")
                self.assertEqual(expected_pages, document.page_count)
                page = document[0]
                self.assertAlmostEqual(float(template["physical_width_in"]) * 72, page.rect.width, delta=0.5)
                self.assertAlmostEqual(float(template["physical_height_in"]) * 72, page.rect.height, delta=0.5)
                text = "\n".join(item.get_text() for item in document)
                renderer = template.get("renderer_key")
                if renderer == "fancy_pallet_3x3":
                    self.assertIn("2", text)
                    self.assertIn("3", text)
                elif renderer == "decopac_case_4x6":
                    self.assertIn("Carton No. 2 of 3", text)
                elif renderer in {"generic_1_4x6", "generic_2barcode_4x6"}:
                    self.assertIn("2 of 3", text)
                else:
                    self.assertIn("Box 2 of 3", text)

    def test_registry_contains_only_current_templates_and_compact_layout_is_shared(self):
        template_ids = {template["template_id"] for template in self.templates}
        self.assertEqual(
            {
                "DECOPAC_CASE_4X6",
                "DISNEY_CASE_3X3",
                "FANCY_SRD_3X3",
                "FANCY_MASTER_PACK_3X3",
                "FANCY_PALLET_3X3",
                "DUTCH_PFG_3X3",
                "DUTCH_OTHER_3X3",
                "MIXED_CASE_3X1_5",
                "STANDARD_CASE_PACK_4X6",
                "STANDARD_CASE_PACK_VERTICAL_4X6",
                "BULK_FURTHER_PROCESSING_4X6",
                "PURPLE_PEARL_CASE_4X6",
                "CROWN_SPRINKS_CASE_4X6",
            },
            template_ids,
        )
        compact_ids = {
            template["template_id"]
            for template in self.templates
            if template.get("renderer_key") == "compact_case_3x3"
        }
        self.assertEqual(
            {"FANCY_SRD_3X3", "FANCY_MASTER_PACK_3X3", "DUTCH_PFG_3X3", "DUTCH_OTHER_3X3"},
            compact_ids,
        )

    def test_every_template_has_at_least_one_enabled_configuration(self):
        product_document = json.loads(
            (APP_DIR / "data" / "mpl_product_master.json").read_text(encoding="utf-8")
        )
        enabled_templates = {
            str(row.get("label_template_id") or "")
            for row in product_document.get("rows", [])
            if row.get("label_enabled") and row.get("is_active")
        }
        for template in self.templates:
            self.assertIn(template["template_id"], enabled_templates)

    def test_missing_business_values_are_warnings_not_renderer_blocks(self):
        template = self.templates[0]
        job = self._job(template)
        job["product"]["customer_item_number"] = ""
        warnings = validate_b2b_job(job, template)
        self.assertTrue(any("customer_item_number" in warning for warning in warnings))
        result = render_b2b_label_pdf(job, template)
        self.assertGreater(len(result["pdf_bytes"]), 1000)

    def test_impossible_carton_range_is_rejected(self):
        template = self.templates[0]
        job = self._job(template)
        job["run"].update({"carton_start": "4", "carton_end": "3", "carton_total": "3"})
        with self.assertRaisesRegex(ValueError, "Carton range"):
            render_b2b_label_pdf(job, template)

    def test_render_rejects_page_counts_over_the_limit_before_rendering(self):
        template = self.templates[0]
        job = self._job(template)
        job["run"].update({"carton_start": "1", "carton_end": "1001", "carton_total": "1001", "copies": "1"})

        with self.assertRaisesRegex(ValueError, "cannot exceed 1000 pages"):
            render_b2b_label_pdf(job, template)

        job["run"].update({"carton_end": "1", "carton_total": "1", "copies": "1e999"})
        with self.assertRaisesRegex(ValueError, "Copies must be a finite positive whole number"):
            render_b2b_label_pdf(job, template)

    def test_batch_enforces_one_aggregate_page_limit(self):
        template = self.templates[0]
        job = self._job(template)
        job["run"].update({"carton_start": "1", "carton_end": "501", "carton_total": "501", "copies": "1"})

        with self.assertRaisesRegex(ValueError, "cannot exceed 499 pages"):
            _render_b2b_batch_pdf([job, job])

    def test_large_batch_archive_splits_into_numbered_pdfs_at_page_limit(self):
        template = self.templates[0]
        job = self._job(template)
        job["run"].update({"carton_start": "1", "carton_end": "1001", "carton_total": "1001", "copies": "1"})

        archive_bytes, pages, parts, _warnings = _render_b2b_batch_zip([job], "SO-100_case_labels")

        self.assertEqual(1001, pages)
        self.assertEqual(2, parts)
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            self.assertEqual(["SO-100_case_labels_part_001.pdf", "SO-100_case_labels_part_002.pdf"], archive.namelist())
            with fitz.open(stream=archive.read(archive.namelist()[0]), filetype="pdf") as first:
                self.assertEqual(1000, first.page_count)
            with fitz.open(stream=archive.read(archive.namelist()[1]), filetype="pdf") as second:
                self.assertEqual(1, second.page_count)

    def test_archive_endpoint_refuses_runs_that_fit_one_pdf(self):
        template = self.templates[0]
        job = self._job(template)
        job["run"].update({"carton_start": "1", "carton_end": "1", "carton_total": "1", "copies": "1"})

        from fastapi import HTTPException
        from unittest.mock import patch

        with patch("labelkit.routes.b2b._require_permission"):
            with self.assertRaisesRegex(HTTPException, "fits in one PDF"):
                asyncio.run(render_b2b_label_batch_archive(object(), {"jobs": [job], "order_number": "SO-1"}))

    def test_archive_endpoint_returns_zip_and_split_metadata(self):
        template = self.templates[0]
        job = self._job(template)
        job["run"].update({"carton_start": "1", "carton_end": "1001", "carton_total": "1001", "copies": "1"})

        from unittest.mock import patch

        with patch("labelkit.routes.b2b._require_permission"):
            response = asyncio.run(render_b2b_label_batch_archive(object(), {"jobs": [job], "order_number": "SO-1"}))

        self.assertEqual("application/zip", response.media_type)
        self.assertEqual("1001", response.headers["X-B2B-Page-Count"])
        self.assertEqual("2", response.headers["X-B2B-Part-Count"])
        with zipfile.ZipFile(io.BytesIO(response.body)) as archive:
            self.assertEqual(2, len(archive.namelist()))

    def test_quantity_uses_case_qty_text(self):
        template = next(t for t in self.templates if t["template_id"] == "DECOPAC_CASE_4X6")
        job = self._job(template)
        job["product"]["case_qty"] = "42"

        result = render_b2b_label_pdf(job, template)
        text = "\n".join(page.get_text() for page in fitz.open(stream=result["pdf_bytes"], filetype="pdf"))

        self.assertIn("Master Carton of 42", text)

    def test_every_label_can_optionally_render_or_hide_a_configured_barcode(self):
        for template in self.templates:
            with self.subTest(template=template["template_id"]):
                if template.get("barcode_policy") != "OPTIONAL" or "GTIN_14" not in template.get("allowed_barcode_types", []):
                    continue

                enabled_job = self._job(template)
                enabled_job["run"]["print_barcode"] = True
                enabled = render_b2b_label_pdf(enabled_job, template)
                enabled_text = "".join(
                    page.get_text() for page in fitz.open(stream=enabled["pdf_bytes"], filetype="pdf")
                ).replace(" ", "").replace("\n", "")
                self.assertIn("607772629240", enabled_text)

                disabled_job = self._job(template)
                disabled_job["run"]["print_barcode"] = False
                disabled = render_b2b_label_pdf(disabled_job, template)
                disabled_text = "".join(
                    page.get_text() for page in fitz.open(stream=disabled["pdf_bytes"], filetype="pdf")
                ).replace(" ", "").replace("\n", "")
                self.assertNotIn("607772629240", disabled_text)

    def test_long_label_text_is_preserved_in_final_pdf(self):
        long_description = "LONGDESCRIPTION" * 10
        long_sku = "SKU" * 14
        for template in self.templates:
            with self.subTest(template=template["template_id"]):
                if template.get("renderer_key") == "fancy_pallet_3x3":
                    continue
                job = self._job(template)
                job["product"]["description"] = long_description
                job["product"]["sku"] = long_sku
                job["run"]["print_barcode"] = True
                result = render_b2b_label_pdf(job, template)
                text = "".join(
                    page.get_text() for page in fitz.open(stream=result["pdf_bytes"], filetype="pdf")
                ).replace(" ", "").replace("\n", "")
                self.assertIn(long_description, text)

    def test_partner_batch_renders_all_selected_order_lines(self):
        decopac = next(template for template in self.templates if template["template_id"] == "DECOPAC_CASE_4X6")
        dutch = next(template for template in self.templates if template["template_id"] == "DUTCH_OTHER_3X3")
        first = self._job(decopac)
        first["run"].update({"carton_total": "2", "carton_start": "1", "carton_end": "2", "copies": "1"})
        second = self._job(dutch)
        second["product"]["sku"] = "DUTCH-SKU-002"
        second["run"].update({"carton_total": "1", "carton_start": "1", "carton_end": "1", "copies": "1"})
        fancy = next(template for template in self.templates if template["template_id"] == "FANCY_SRD_3X3")
        third = self._job(fancy)
        third["product"]["sku"] = "FANCY-SKU-003"
        third["run"].update({"carton_total": "1", "carton_start": "1", "carton_end": "1", "copies": "1"})

        pdf_bytes, pages, _warnings = _render_b2b_batch_pdf([first, second, third])

        self.assertEqual(4, pages)
        with fitz.open(stream=pdf_bytes, filetype="pdf") as document:
            self.assertEqual(4, document.page_count)
            self.assertAlmostEqual(6 * 72, document[0].rect.width, delta=0.5)
            self.assertAlmostEqual(6 * 72, document[-1].rect.width, delta=0.5)

    def test_b2b_batch_endpoint_renders_every_order_line_in_one_pdf(self):
        decopac = next(template for template in self.templates if template["template_id"] == "DECOPAC_CASE_4X6")
        dutch = next(template for template in self.templates if template["template_id"] == "DUTCH_OTHER_3X3")
        jobs = [self._job(decopac), self._job(dutch)]
        for index, job in enumerate(jobs, start=1):
            job["product"]["sku"] = f"ORDER-SKU-{index}"
            job["run"].update({"carton_total": "1", "carton_start": "1", "carton_end": "1", "copies": "1"})

        from unittest.mock import patch

        with patch("labelkit.routes.b2b._require_permission"):
            response = asyncio.run(render_b2b_label_batch(object(), {"jobs": jobs}))

        self.assertEqual("application/pdf", response.media_type)
        self.assertEqual("2", response.headers["X-B2B-Page-Count"])
        with fitz.open(stream=response.body, filetype="pdf") as document:
            self.assertEqual(2, document.page_count)

    def test_combined_panel_formats_stay_on_one_physical_page(self):
        expected_repeat_text = {
            "DECOPAC_CASE_4X6": "Brew Glitter Red 4g Pump Case",
            "DUTCH_OTHER_3X3": "Brew Glitter Red 4g Pump Case",
            "FANCY_SRD_3X3": "Brew Glitter Red 4g Pump Case",
            "STANDARD_CASE_PACK_4X6": "Box 1 of 1",
            "STANDARD_CASE_PACK_VERTICAL_4X6": "Box 1 of 1",
            "PURPLE_PEARL_CASE_4X6": "1 of 1",
            "CROWN_SPRINKS_CASE_4X6": "1 of 1",
        }
        for template_id, repeated_text in expected_repeat_text.items():
            template = next(item for item in self.templates if item["template_id"] == template_id)
            job = self._job(template)
            job["run"].update({"carton_total": "1", "carton_start": "1", "carton_end": "1", "copies": "1"})
            result = render_b2b_label_pdf(job, template)
            with fitz.open(stream=result["pdf_bytes"], filetype="pdf") as document:
                self.assertEqual(1, document.page_count)
                self.assertAlmostEqual(6 * 72, document[0].rect.width, delta=0.5)
                self.assertAlmostEqual(4 * 72, document[0].rect.height, delta=0.5)
                self.assertGreaterEqual(document[0].get_text().count(repeated_text), 2)

    def test_reference_labels_use_run_po_and_net_case_weight(self):
        template = next(t for t in self.templates if t["template_id"] == "PURPLE_PEARL_CASE_4X6")
        job = self._job(template)
        job["product"].update({"package_net_weight_g": "4535.9237", "gross_weight_lbs": "15"})
        job["run"].update({"po_number": "6191475", "carton_start": "199", "carton_end": "200", "carton_total": "200"})
        result = render_b2b_label_pdf(job, template)
        with fitz.open(stream=result["pdf_bytes"], filetype="pdf") as doc:
            self.assertEqual(doc.page_count, 2)
            for index, page in enumerate(doc):
                text = page.get_text()
                self.assertEqual(text.count(f"{199 + index} of 200"), 2)
                self.assertEqual(text.count("PO #6191475"), 2)
                self.assertEqual(text.count("x10 lbs per Case"), 2)
                self.assertNotIn("15 lbs", text)

    def test_crown_reference_uses_case_barcode_pack_and_per_order_total(self):
        template = next(t for t in self.templates if t["template_id"] == "CROWN_SPRINKS_CASE_4X6")
        job = self._job(template)
        job["product"].update({"sku": "BKS1033-PL-95G-12CT", "gtin": "10850079841588",
                               "barcode_type": "GTIN_14", "case_qty": "12", "each_net_weight_g": "95"})
        job["run"].update({"po_number": "26154046931", "carton_start": "183", "carton_end": "183",
                           "carton_total": "183", "print_barcode": False})
        result = render_b2b_label_pdf(job, template)
        with fitz.open(stream=result["pdf_bytes"], filetype="pdf") as doc:
            text = doc[0].get_text()
            for expected in ["183 of 183", "PO #26154046931", "(12 x 95g)",
                             "SKU: BKS1033-PL-95G-12CT", "10850079841588"]:
                self.assertEqual(text.count(expected), 2)

    def test_generic_templates_accept_unrelated_products_and_custom_pack_text(self):
        for template in self.templates:
            if template.get("renderer_key") not in {"generic_1_4x6", "generic_2barcode_4x6"}:
                continue
            self.assertEqual(template["customer"], "")
            job = self._job(template)
            job["product"].update({"description": "Vanilla Flavor Concentrate", "sku": "VANILLA-24CT",
                                   "case_qty": "24", "each_net_weight_g": "", "package_net_weight_g": ""})
            job["run"]["pack_text"] = "24 x 100 mL Bottles"
            result = render_b2b_label_pdf(job, template)
            with fitz.open(stream=result["pdf_bytes"], filetype="pdf") as doc:
                text = "".join(page.get_text() for page in doc)
                self.assertIn("Vanilla Flavor Concentrate", " ".join(text.split()))
                self.assertIn("24 x 100 mL Bottles", text)
                self.assertNotIn("Shaker", text)
                self.assertNotIn("Crown", text)
                self.assertNotIn("Purple", text)

    def test_generic_pack_falls_back_to_case_quantity_without_weights(self):
        for template in self.templates:
            if template.get("renderer_key") not in {"generic_1_4x6", "generic_2barcode_4x6"}:
                continue
            job = self._job(template)
            job["product"].update({"case_qty": "24", "each_net_weight_g": "", "package_net_weight_g": ""})
            result = render_b2b_label_pdf(job, template)
            with fitz.open(stream=result["pdf_bytes"], filetype="pdf") as doc:
                self.assertIn("24 units per Case", doc[0].get_text())

    def test_fancy_pallet_defaults_to_two_copies_per_pallet(self):
        template = next(item for item in self.templates if item["template_id"] == "FANCY_PALLET_3X3")
        job = self._job(template)
        job["run"].update({"carton_total": "2", "carton_start": "1", "carton_end": "2", "copies": "2"})
        result = render_b2b_label_pdf(job, template)
        self.assertEqual(4, result["pages"])
        text = "\n".join(page.get_text() for page in fitz.open(stream=result["pdf_bytes"], filetype="pdf"))
        for expected in ("DATE:", "NAME:", "QTY:", "LOT CODE:", "BB DATE:"):
            self.assertIn(expected, text)






class CustomerWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.workflows = load_customer_workflows(root / "data" / "customer_workflows.json")

    def test_registry_contains_supported_partner_customers(self):
        self.assertEqual(
            [workflow["id"] for workflow in self.workflows],
            ["decopac", "dutch_bros", "fancy"],
        )

    def test_customer_is_detected_from_email_text(self):
        cases = {
            "orders@decopac.com": "decopac",
            "shipping-dutchbrothers@example.com": "dutch_bros",
            "fancy.sprinkles+orders@example.com": "fancy",
            "unrelated@example.com": "",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(detect_customer_id(value, self.workflows), expected)




if __name__ == "__main__":
    unittest.main()
