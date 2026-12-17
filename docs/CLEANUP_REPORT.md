# LabelKit consolidated cleanup report

2026-12-16. Local working tree `codex/ui-order-workdrive`, based on `3fab03b`.
This report records the local review before publication. See the release tag and Development health endpoint for release status.

## Outcome

Confirmed first-party unused-code cleanup and its local validation are complete. The final test-consolidation finding is resolved: one redundant declaration assertion removed;77 distinct assertions retained. The three identified obsolete mockup/cache folders are deleted. The accidental duplicate audit-metadata file was also manually deleted by the user and its absence verified. Per-file dispositions below distinguish cleaned files, required retained files, retired files and the retained coverage. This is scoped cleanup acceptance, not a universal dead-code-free certification.

Local preview: **http://127.0.0.1:9005/#home**. Container `labelkit-lean-local`, image `merged-labelkit:lean-local`, current rebuilt image ID `sha256:c60f5a7ba325f3894db521cb99e58ba980cb2abcab41d6b4252f47bec40e9d9b` (current acceptance details below). The final local preview was recreated with its saved data and the 13 updated runtime files were verified. The earlier124-file cleanup parity remains historical evidence. It uses disposable copies of local sample data plus synthetic order fixtures; WorkDrive is simulated. Source catalog/draft files remain preserved.

Recovery directory: `C:/Users/JDI Employee/Downloads/labelkit-recovery-20261216-085220`. `workspace-before-cleanup.zip` contains 2,658 files; ZIP integrity was verified. `source-manifest.json` records original hashes and `working-tree.patch` preserves pre-resume edits. Old containers' `.local` and data directories were copied there before removing their containers/images. It excludes reinstallable `.venv`/`node_modules` and Git internals; the existing Git checkout/history remains intact.

## Audit accounting

Counts below are **finding groups**, not individual tokens, selectors or every imported alias. The persistent [audit ledger](cleanup-audit.json) retains original paths/line references, classifications and final dispositions.

| Category | Count |
|---|---:|
| Original project files reviewed | 188 |
| Original source/test/template files | 158 |
| Previously audited source files | 149 |
| Remaining source files completed | 9 |
| Additional config/data/asset/doc files reviewed | 30 |
| Original safe-removal groups | 48 |
| Additional manual groups resolved as safe | 9 |
| Duplicate-logic groups identified | 28 |
| Duplicate groups consolidated | 13 |
| Duplicate groups retained/partially consolidated | 15 |
| Original manual groups investigated | 23 |
| Manual groups resolved | 23 |
| Unresolved source findings | 0 |
| Original compatibility groups retained | 12 |
| Additional manual groups retained for compatibility | 12 |
| Original files removed through mergers | 9 |
| Historical documentation/log files removed afterward | 7 |
| Redundant intermediate audit files removed afterward | 4 |
| Python test files consolidated into existing files | 3 |
| Application function definitions removed/replaced this phase | 17 |
| Earlier Python helpers removed | 9 |
| Earlier orphan JS helper removed | 1 |
| Direct runtime dependencies removed | 0 |
| Old LabelKit images removed this phase | 2 |
| Stopped test/preview containers removed | 5 |

Bundled PDF.js files were verified as required dependencies; their minified internals were not individually certified as dead-code-free. Newly added fixture/build helpers received focused validation, not a repeated audit of all completed files.

## Removed and combined

All paths below are relative to `frankenstein_project`.

| Removed files | Destination and reason |
|---|---|
| `frontend/dist/assets/css/tokens.css`, `base.css`, `components.css` | Combined into `frontend/dist/assets/css/shell.css`, in the same order. |
| `frontend/dist/assets/js/modules/api-client.js`, `permissions.js`, `preview-manager.js` | Combined into `browser-services.js`; existing globals remain available. |
| `tests/test_pallet_overrides.py` | Classes and six cases moved into `tests/test_document_rules.py`. |
| `tests/test_customer_workflows.py` | Classes and two cases moved into `tests/test_b2b_labels.py`. |
| `tests/test_address_delimiters.py` | Classes and five cases moved into `tests/test_cross_runtime_rules.py`. |

Removed the uncalled Label Job Summary action/modal and its exclusive styles; this had no opening action in the app. Removed unused browser geometry helpers, unused imports/locals/constants, ignored internal parameters with their matching arguments, redundant guards and no-op assignments. Four reference-cache readers share one implementation. Shared renderer dispatch, PDF response creation, cloud cleanup, customer-text normalization, schema-marker filtering and unmatched-pack collection replaced duplicated implementations.

This phase removed **86 dead CSS selector branches** (44 earlier plus 42 in the final ancestry check), **five unread custom properties**, empty media blocks and two invalid selector fragments. Grouped rules retain their live selectors. Earlier cleanup removed **336 entire CSS rules**; these are different units and must not be added together as a rule count. All required branding, supported layouts and new UI remain.

Seven Python function definitions were replaced/removed this phase:

- `labelkit/b2b_orders.py`: `_canonical_b2b_customer_text`.
- `labelkit/michaels_cloud_http.py`: `sweep` (two nested copies).
- `labelkit/runtime.py`: `_load_labelkit_config`.
- `labelkit/runtime.py`: `_resolve_labelkit_profile`.
- `pipelines/kehe/mpl_renderer.py`: `_mpl_date_short`.
- `pipelines/kehe/mpl_renderer.py`: `_mpl_exp_short`.

Compatibility names for date/text formatting remain as aliases. Ten JS named/assigned function definitions were removed:

`seedKeheProductMasterFromItems`, `renderDutchBrosMplSheet`, `openLabelJobSummary`, `closeLabelJobSummary`, `errorMessage`, `colorForIndex`, `intersectionArea`, `topZ`, `normalizedPermissions`, `download`.

The earlier nine Python helpers were `_env_bool`, `_is_catalyst_runtime`, `_role_from_role_id`, `_role_from_name`, `_role_from_catalyst`, `_request_user_from_headers`, `_fit_lines`, `_draw_wrapped`, `_draw_value_row`. Earlier removal of obsolete label locals also made the one-line JS `runValue` helper unused. These are implementation removals, not 27 removed product features.

All ten direct Python runtime dependencies have consumers. Poppler, Tesseract, Catalyst SDK, PDF.js and its license remain. The Docker runtime installs wheels through a build-stage mount rather than copying then deleting them in a later layer. Non-root execution, pinned Python image, lockfile and Catalyst listen-port handling remain.

## Structure

```text
Before                                      After
frontend/dist/assets/css/                   frontend/dist/assets/css/
  tokens.css + base.css + components.css       shell.css
frontend/dist/assets/js/modules/            frontend/dist/assets/js/modules/
  api-client.js + permissions.js               browser-services.js
  + preview-manager.js
21 Python test discovery files              18 Python test discovery files
                                            tests/local_order_fixtures.py
                                            scripts/check_frontend.cjs
```

Customer-specific pipelines remain separate from shared stores and routes. Larger JS/Python modules were not combined merely to reduce file counts. `frontend/dist` is the actual tracked static source; no separate source/build tree was deleted. `npm run build` validates 43 asset links, 27 application scripts and 388 unique HTML IDs. Docker packages that source directly.

## Measured before/after

The historical audit used a 188-file review inventory. The complete retained snapshot actually contains 195 paths; the older count used a different or incomplete counting scope. The reconciled table below uses 195 original paths and 184 currently present project paths; 204 disposition rows also include retired intermediate records and replacements. Earlier 188/180 project-file accounting is superseded. Code-line baselines remain the previously retained measurements, not a reconstruction of the app before the UI redesign. Code-line counts include whitespace and exclude bundled PDF.js. Folder/file counts cover maintained project files and new audit evidence; they exclude installed dependencies, `.local`, ignored temporary outputs and Git internals. Negative reduction means growth. Historical documentation and intermediate notes were subsequently removed using explicit PowerShell file deletions. The consolidated report and JSON audit ledger remain.

| Metric | Before | After | Difference | Reduction |
|---|---:|---:|---:|---:|
| Application/source lines | 48,419 | 46,775 | -1,644 | 3.40% |
| Test lines | 9,630 | 9,723 | +93 | -0.97% |
| Total maintained code lines | 58,049 | 56,498 | -1,551 | 2.67% |
| Project paths in complete saved snapshot | 195 | 184 | -11 | 5.64% |
| Project folders | 22 | 22 | +0 | 0.00% |
| Python files | 93 | 91 | -2 | 2.15% |
| JS/CJS files | 48 | 47 | -1 | 2.08% |
| CSS files | 16 | 14 | -2 | 12.50% |
| Test files | 37 | 34 | -3 | 8.11% |
| Python discovered cases | 284 | 283 | -1 | 0.35% |
| Browser cases | 100 | 100 | +0 | 0.00% |
| Node unit cases | 48 | 48 | +0 | 0.00% |
| Markdown documentation files, including instructions/checkpoint | 9 | 4 | -5 | 55.56% |
| Configuration/manifest files | 17 | 17 | +0 | 0.00% |
| Runtime source/data bytes | 4,411,624 | 4,351,191 | -60,433 | 1.37% |
| Frontend bytes, including PDF.js | 3,440,410 | 3,381,951 | -58,459 | 1.70% |
| Direct runtime dependencies | 10 | 10 | +0 | 0.00% |
| Docker reported content bytes | 168,269,432 | 128,971,988 | -39,297,444 | 23.35% |

The earlier phase reduced 1,350 lines. This phase reduced a further **226 net maintained-code lines**, for **1,576 total at cleanup completion**, followed by25 net lines for the UI corrections (current reduction1,551). Test lines increased because realistic fixtures were added and meaningful coverage retained. Runtime/source bytes and frontend bytes are distinct from the entire workspace size. Docker's displayed local disk size also changed from approximately 568 MB to 485 MB; the byte table uses the same `docker image inspect .Size` field for both images.

A comparable clean-build-time, startup-time, memory or instrumented coverage baseline was not captured. Current Docker build/startup succeeded; an after-test memory observation was 214.1 MiB, which is not an idle benchmark. No CPU, latency, startup or coverage-percentage improvement is claimed. Full Python tests took 58.40 s, Node units 2.68 s; browser full run took 3.5 min and the failed-case recheck 11.8 s. Different environments/runs cannot establish a speed gain.

## Verification and regressions

| Check | Result |
|---|---|
| Python regression suite | 283 passed, 186 subtests passed; one third-party pytest deprecation warning. |
| Final cloud module change | Seven targeted tests passed after the last unused-binding change. |
| JavaScript unit suite | 48 passed. |
| Browser suite | 99 passed in full run; the one failed case passed separately after fixture correction: 100 distinct cases passed, no remaining failed case. |
| Five previously blocked fixture cases | All five completed locally, using real local endpoints and proper fixture data. |
| PDF comparison | 52 files /130 pages: identical text, page dimensions and rendered pixel hashes. |
| Approved-order ZIP | Archived PDF bytes exactly equal approved PDF; order folders/report/inputs present. |
| Static frontend build | 43 links, 27 scripts, 388 unique IDs valid. |
| CSS browser parsing | 2,340 to 2,334 leaf rules; live grouped alternatives preserved. Earlier 18-state computed-style evidence retained, not rerun. Final additional 42 selector removals checked in 15 isolated Product Master/Directory table/editor states at 1366/768/390 px: zero computed-style differences and zero removed-selector matches. |
| Fresh Docker build/runtime | Successful; local container healthy. 124 packaged file hashes match the workspace. |
| Whitespace validation | `git diff --check` passed before final documentation-only changes. |

Python case count changed from 284 to283 because one redundant Each-configuration case was already covered by the retained three-level/reimport loop. Python subtests changed from188 to186 because three stylesheet assertions became one combined-shell assertion. The 13 cases moved between files remain discovered. Browser and Node case counts remain100 and48.

The first incomplete browser run was stopped rather than treated as acceptance. Fixes were to test setup: stale button locators, one test-file encoding conversion error, missing existing sample orders/customer choices and colliding fixture GTINs. The final ZIP failure was the renderer correctly rejecting a Standard B2B fixture that reused a Dutch Bros GTIN. Synthetic products now have unique valid GTINs. No app business rule or UI text was weakened to make these tests pass. Passed suites were not repeated during the final completion turn.

Browser coverage includes Home/navigation/Back, Product Master/Directory editing, matching report/filter/export, labels, packing-list editing/downloads, pallet calculations, approval invalidation, draft identity/Undo/Redo, WorkDrive save/move/duplicate UI and responsive tables. The native print dialog was previously observed by the user; it was not newly inspected in this headless run.

## Retained items and environment status

Retained compatibility includes generic draft endpoints and delete alias, accepted mode/week arguments, cloud adapter signatures, numbering/PO-index interfaces, KeHE facades/singular-header parser, retained-session operations, migration/seed utilities and exported models. Small SQL/ZIP/pallet-summary duplicates remain where key formats, stream handling, error boundaries or storage sequencing differ; the ledger explains each disposition. Published endpoints were not retired merely because the current UI lacks callers.

A015 is resolved: all78 assertion statements in `tests/test_order_lookup.py` were checked. The `persistB2BActiveRunFields()` declaration-presence assertion was removed because the already passed browser case `operations.spec.cjs:1144` invokes it at1187 and validates its payload, PDF and unchanged catalog. The other77 assertions are retained active structural/wiring contracts; no identical Python assertion was found, and overlapping runtime coverage does not prove their exact markup/source/default-signature checks redundant. No testcase removed. External `deletion-recheck/assertion-review.json` records every assertion and its disposition. AST comparison confirms precisely one assertion removed and all other test code unchanged; no passed test was rerun. A004 is retained active/compatibility code: `selectKit(kit)` consumes the B2B configuration and the health request performs a network operation. A018/A031 are resolved by removing unreachable descendant/wrong-ancestor selectors and passing the final targeted browser comparison. Local drafts under `.local` and warehouse-training deliverables remain because they may be user work, not obsolete output.

| Environment | Readiness |
|---|---|
| Local | Built, started and functionally tested; prepared for user acceptance. |
| Catalyst Development | Docker/config/startup/dependency and compatibility code inspected. No new deployment or authenticated end-to-end acceptance. |
| Catalyst Production | Same cloud runtime contracts retained and inspected; not deployed or live-tested. |

Local authentication and mocked cloud adapter contracts passed their existing tests. Authenticated Catalyst identity, live Analytics/WorkDrive credentials and remote folder lifecycle were not tested against Zoho. Local simulation and mocks do not prove those platform operations. Development/Production release remains on hold pending explicit approval.

## Folder cleanup status

The user manually removed the final three obsolete generated directories; absence verified locally:

- `outputs/labelkit-full-review-2026-12-14` —87 obsolete mockup files.
- `outputs/workdrive-design-review-2026-12-14` —3 obsolete mockup files.
- `frankenstein_project/.pytest_cache` —5 disposable cache files.

These95 files total10,808,223 bytes. Historical paths are retained under `archived_generated_file_dispositions` in the ledger. Root `tmp`, `.pytest_cache`, `.ruff_cache`, both `test-results` folders and retired UI documents are also absent.

The duplicate audit-metadata file `catalyst-debug.log` was manually deleted by the user after the correct ledger was recovered. Local absence was verified. The earlier deletion block is resolved by manual action. No confirmed unnecessary source or generated artifact remains from this audit.

Intentionally retain `.venv`/`node_modules` for development, `.local` user/draft state, Git history, canonical `frontend/dist`, catalogs/branding, PDF.js and its license, and `outputs/warehouse-training-2026-11-13` deliverables. These are not confirmed obsolete. Two obsolete LabelKit images and five stopped test containers were removed earlier after preserving data; the active preview remains intact.

Local container `labelkit-lean-local` is running and healthy at http://127.0.0.1:9005/#home. Current `/health` and `/` availability requests both returned HTTP200. These are availability checks, not repeated regression tests. No push or deployment.

## Local use and acceptance checklist

Open http://127.0.0.1:9005/#home. Restart the prepared service with `docker start labelkit-lean-local` if stopped. It uses disposable local test copies and simulated WorkDrive; existing source data is preserved. For a separate native local demo, from the repository root run:

```powershell
.\.venv\Scripts\python.exe .\frankenstein_project\scripts\run_local_demo.py --port 9000
```

For a fresh Docker image, build locally with `docker build -t merged-labelkit:lean-local .`; no push is required. See README for installation, tests and fixture-server flags. `requirements.lock` preserves runtime versions; `npm ci` restores browser-test tooling.

1. Use the JDI logo, sidebar and browser Back from Home, saved work and both admin tables.
2. Load an order; edit PO/address/packing, switch orders, generate labels/MPL/pallet PDFs and download/print.
3. Edit pallet length/width and optional measured height, then restore calculated height.
4. Save/reopen a draft and use Undo/Redo/version history.
5. Review Michaels matched/missing rows and filtered Excel export; check KeHE document previews.
6. Exercise simulated WorkDrive order folders, duplicate overwrite/keep-both and Move review. Live Zoho acceptance remains separate.

Full logs, manifests, PDF comparisons, ZIP byte verification and recovery files are in the external recovery directory. No additional agent delegation was used after the user's instruction to stop agents.

## File-by-file cleanup disposition

This list reuses the completed audit rather than repeating it. Ordered by original file size (new files use current size). **Cleaned** means confirmed changes were applied; **Reviewed / retained** means no further safe removal was established. There are no unresolved first-party source findings; intentionally retained coverage and compatibility code are documented. Third-party libraries remain required and are not internally certified. Removed paths include their replacement or archive reason. Hashes, byte/line counts, finding IDs and detailed retained-code reasons are in `file_dispositions` in the existing JSON ledger. Size, line and hash snapshots for this report/ledger/checkpoint are omitted to avoid self-referential or immediately stale records.

| Status | Files |
|---|---:|
| Required third-party file | 3 |
| Reviewed / retained | 108 |
| Cleaned | 68 |
| Reviewed / added | 5 |
| Removed / archived | 11 |
| Removed / merged | 9 |

| File | Disposition | Cleanup / remaining work |
|---|---|---|
| `frankenstein_project/frontend/dist/assets/vendor/pdfjs-3.11.174/pdf.worker.min.js` | Required third-party file | PDF.js preview dependency or upstream license; retained unchanged. Findings: A001. |
| `frankenstein_project/frontend/dist/assets/img/mpl-brands/brew_glitter.png` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `frankenstein_project/frontend/dist/assets/vendor/pdfjs-3.11.174/pdf.min.js` | Required third-party file | PDF.js preview dependency or upstream license; retained unchanged. Findings: A002. |
| `frankenstein_project/frontend/dist/assets/js/app.js` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A003, A004. |
| `frankenstein_project/frontend/dist/assets/img/mpl-brands/jdi_distribution.png` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `frankenstein_project/frontend/dist/assets/img/mpl-brands/bakell.png` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `frankenstein_project/frontend/dist/assets/js/b2b-workspace.js` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A005, A006. |
| `frankenstein_project/frontend/dist/assets/js/reference-data.js` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A007, A008. |
| `frankenstein_project/frontend/dist/index.html` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `frankenstein_project/data/mpl_product_master.json` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `frankenstein_project/frontend/dist/assets/js/document-editor.js` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A009, A010. |
| `frankenstein_project/tests/operations.spec.cjs` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A011, A012. |
| `frankenstein_project/frontend/dist/assets/css/operations.css` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A013, A014. |
| `frankenstein_project/data/KeHE_Michaels_Storefront_Test_Data.csv` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `frankenstein_project/frontend/dist/assets/js/operations-workspace.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_order_lookup.py` | Cleaned | A015 resolved: one redundant declaration assertion removed;77 active structural/wiring assertions retained. No testcase removed. |
| `frankenstein_project/frontend/dist/assets/css/b2b.css` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A016, A017, A018. |
| `frankenstein_project/frontend/dist/assets/css/document-editor.css` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/js/mpl-tihi.js` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A019, A020. |
| `frankenstein_project/pipelines/kehe/mpl_renderer.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A021, A022. |
| `frankenstein_project/pipelines/kehe/tihi_layout.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A023. |
| `frankenstein_project/frontend/dist/assets/js/workflow-enhancements.js` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A024, A025, A026. |
| `frankenstein_project/pipelines/b2b_labels/renderer.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A027, A028. |
| `frankenstein_project/frontend/dist/assets/css/workspace.css` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A029. |
| `frankenstein_project/frontend/dist/assets/css/master-data.css` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A030, A031. |
| `docs/cleanup-audit.json` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `README.md` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `frankenstein_project/pipelines/kehe/common.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A032, A033. |
| `frankenstein_project/labelkit/order_intake.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A034. |
| `frankenstein_project/pipelines/kehe/asn_parser.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_mpl_templates.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A035. |
| `frankenstein_project/tests/test_b2b_labels.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `frankenstein_project/labelkit/reference_data.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A036, A037. |
| `frankenstein_project/labelkit/michaels_cloud.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A038, A039. |
| `frankenstein_project/frontend/dist/assets/js/workdrive.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/michaels-progress.spec.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/pipelines/michaels/pipeline.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A040. |
| `frankenstein_project/frontend/dist/assets/js/operations-packing.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/js/order-context.js` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `frankenstein_project/tests/test_michaels_temporary.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A041. |
| `frankenstein_project/tests/test_michaels_output_order.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A042. |
| `frankenstein_project/labelkit/workdrive.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A043. |
| `frankenstein_project/tests/test_workdrive.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A044. |
| `frankenstein_project/frontend/dist/assets/js/operations-orders.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A045. |
| `frankenstein_project/data/mpl_directory.json` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `frankenstein_project/labelkit/routes/generation.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A046, A047. |
| `frankenstein_project/tests/test_save_races.cjs` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `frankenstein_project/labelkit/michaels_sessions.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/pipelines/kehe/pack_labels.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/pipelines/kehe/tihi.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A048. |
| `frankenstein_project/pipelines/michaels/renderers.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A049, A050. |
| `frankenstein_project/labelkit/reference_import.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A051. |
| `frankenstein_project/tests/test_product_master_migration.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A052. |
| `frankenstein_project/pipelines/kehe/pallet_labels.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_michaels_sessions.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A053, A054. |
| `docs/CLEANUP_REPORT.md` | Reviewed / added | Consolidated replacement, validated fixture/build helper, or current instruction/evidence record. |
| `frankenstein_project/pipelines/kehe/document_headers.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A055, A056. |
| `frankenstein_project/labelkit/document_rules.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A057. |
| `frankenstein_project/pipelines/kehe/product_master.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/routes/drafts.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A058. |
| `frankenstein_project/labelkit/runtime.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A059. |
| `frankenstein_project/labelkit/analytics.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/scripts/migrate_product_master_and_seed_b2b.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A060. |
| `frankenstein_project/labelkit/routes/workdrive.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/pipelines/kehe/mpl.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A061. |
| `frankenstein_project/tests/michaels-product-master.spec.cjs` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `frankenstein_project/labelkit/product_quality.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/js/document-model.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/js/michaels-sessions.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/js/modules/master-data-model.js` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A062. |
| `frankenstein_project/labelkit/file_operations.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A063. |
| `frankenstein_project/tests/test_michaels_cloud.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A064. |
| `frankenstein_project/frontend/dist/assets/js/generation-progress.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_audit_regressions.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A065. |
| `frankenstein_project/labelkit/draft_store.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A066. |
| `frankenstein_project/tests/workdrive.spec.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/css/responsive.css` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A067. |
| `frankenstein_project/tests/test_michaels_product_configurations.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A068. |
| `frankenstein_project/frontend/dist/assets/js/ui-completion.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/jobs.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A069. |
| `frankenstein_project/tests/test_kehe_documents.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/css/workflow-enhancements.css` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A070, A071. |
| `frankenstein_project/data/b2b_label_templates.json` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `frankenstein_project/pipelines/kehe/gs1_labels.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A072, A073. |
| `frankenstein_project/labelkit/b2b_orders.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A074. |
| `frankenstein_project/labelkit/routes/orders.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_document_rules.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `frankenstein_project/labelkit/audit_log.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A075. |
| `frankenstein_project/labelkit/routes/michaels_temporary.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `docs/UI_COMPLETION.md` | Removed / archived | Obsolete audit/UI documentation or log; archived externally before deletion. |
| `frankenstein_project/frontend/dist/assets/vendor/pdfjs-3.11.174/LICENSE` | Required third-party file | PDF.js preview dependency or upstream license; retained unchanged. |
| `frankenstein_project/labelkit/routes/reference.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A076, A077. |
| `frankenstein_project/frontend/dist/assets/js/operations-products.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/data/seeds/b2b_product_master_seed.csv` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `frankenstein_project/labelkit/michaels_weekly.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A078, A079. |
| `frankenstein_project/pipelines/michaels/asn_parser.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A080, A081. |
| `frankenstein_project/tests/test_michaels_weekly.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A082. |
| `frankenstein_project/frontend/dist/assets/js/modules/b2b-label-model.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/order_storage.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/css/app.css` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A083. |
| `frankenstein_project/frontend/dist/assets/js/modules/document-editor-model.js` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A084. |
| `frankenstein_project/frontend/dist/assets/css/preview.css` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A085. |
| `docs/UI_COMPLETION_CHECKLIST.md` | Removed / archived | Obsolete audit/UI documentation or log; archived externally before deletion. |
| `docs/UI_REFINEMENT.md` | Removed / archived | Obsolete audit/UI documentation or log; archived externally before deletion. |
| `frankenstein_project/frontend/dist/assets/css/module-system.css` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A086. |
| `frankenstein_project/frontend/dist/assets/css/generation-progress.css` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/routes/order_archive.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A087, A088. |
| `frankenstein_project/tests/local_order_fixtures.py` | Reviewed / added | Consolidated replacement, validated fixture/build helper, or current instruction/evidence record. |
| `frankenstein_project/frontend/dist/assets/js/workspace.js` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `frankenstein_project/labelkit/routes/b2b.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A089. |
| `frankenstein_project/tests/test_operations_readiness.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_b2b_order_jobs.cjs` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A090. |
| `frankenstein_project/tests/michaels-report.spec.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/workspace.spec.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/michaels-temporary.spec.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/ui-completion.spec.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/product_store.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A091. |
| `frankenstein_project/scripts/migrate_reference_schema_v2.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A092. |
| `frankenstein_project/frontend/dist/assets/img/mpl-brands/pfg.png` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `frankenstein_project/labelkit/directory_store.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A093. |
| `frankenstein_project/labelkit/michaels_processing.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/michaels_cloud_http.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A094. |
| `frankenstein_project/pipelines/michaels/matcher.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A095, A096, A097. |
| `frankenstein_project/tests/test_pallet_overrides.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_order_archive.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `docs/WORKDRIVE_PLAN.md` | Removed / archived | Obsolete audit/UI documentation or log; archived externally before deletion. |
| `catalyst-debug.log` | Removed / archived | Duplicate audit metadata removed manually; correct ledger retained and file absence verified. |
| `frankenstein_project/pipelines/michaels/common.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A098. |
| `frankenstein_project/labelkit/auth.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/css/shell.css` | Reviewed / added | Consolidated replacement, validated fixture/build helper, or current instruction/evidence record. |
| `frankenstein_project/labelkit/routes/system.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A099. |
| `frankenstein_project/labelkit/draft_storage.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A100. |
| `frankenstein_project/tests/test_label_preview_layout.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_generation_progress.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/catalyst.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_pallet_overrides.py` | Removed / merged | Combined into frankenstein_project/tests/test_document_rules.py; retained tests verify callers/contracts. |
| `frankenstein_project/tests/test_request_responsiveness.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_product_quality.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `docs/UI_QUICK_ACTION_FIXES.md` | Removed / archived | Obsolete audit/UI documentation or log; archived externally before deletion. |
| `frankenstein_project/frontend/dist/assets/css/components.css` | Removed / merged | Combined into frankenstein_project/frontend/dist/assets/css/shell.css; retained tests verify callers/contracts. Findings: A101. |
| `frankenstein_project/tests/test_address_delimiters.py` | Removed / merged | Combined into frankenstein_project/tests/test_cross_runtime_rules.py; retained tests verify callers/contracts. |
| `frankenstein_project/frontend/dist/assets/js/modules/order-documents-model.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/workdrive_local.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/js/modules/browser-services.js` | Reviewed / added | Consolidated replacement, validated fixture/build helper, or current instruction/evidence record. |
| `frankenstein_project/tests/test_cross_runtime_rules.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A102. |
| `frankenstein_project/labelkit/reference_models.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A103. |
| `WORK_STATUS.md` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `frankenstein_project/frontend/dist/assets/js/modules/document-pipeline.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/pipelines/michaels/ocr.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/app_config.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/customer_workflows.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A104. |
| `frankenstein_project/labelkit_config.json` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/js/modules/packing-model.js` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A105. |
| `frankenstein_project/server.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/css/michaels-batch-choice.css` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/scripts/validate_deployment.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/js/modules/api-client.js` | Removed / merged | Combined into frankenstein_project/frontend/dist/assets/js/modules/browser-services.js; retained tests verify callers/contracts. Findings: A106. |
| `frankenstein_project/tests/test_order_packing.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `Dockerfile` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `docs/UI_WORKSPACE.md` | Removed / archived | Obsolete audit/UI documentation or log; archived externally before deletion. |
| `frankenstein_project/scripts/run_local_demo.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/js/modules/mpl-draft-sync.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/js/modules/order-packing-model.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/routes/documents.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. Findings: A107. |
| `frankenstein_project/frontend/dist/assets/js/modules/router.js` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/spreadsheets.py` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. Findings: A108. |
| `frankenstein_project/package-lock.json` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/pipelines/kehe_pipeline.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_address_delimiters.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/pipelines/kehe/__init__.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/michaels_fixtures.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/pipelines/address_text.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/scripts/check_frontend.cjs` | Reviewed / added | Consolidated replacement, validated fixture/build helper, or current instruction/evidence record. |
| `.dockerignore` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `.gitignore` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/tests/test_customer_workflows.py` | Removed / merged | Combined into frankenstein_project/tests/test_b2b_labels.py; retained tests verify callers/contracts. |
| `frankenstein_project/frontend/dist/assets/css/mpl-draft-sync.css` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/js/modules/preview-manager.js` | Removed / merged | Combined into frankenstein_project/frontend/dist/assets/js/modules/browser-services.js; retained tests verify callers/contracts. Findings: A109. |
| `frankenstein_project/frontend/dist/assets/js/modules/permissions.js` | Removed / merged | Combined into frankenstein_project/frontend/dist/assets/js/modules/browser-services.js; retained tests verify callers/contracts. Findings: A110. |
| `frankenstein_project/data/customer_workflows.json` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `frankenstein_project/labelkit/security.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/data/seeds/b2b_directory_seed.csv` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `frankenstein_project/data/kehe_audit_log.json` | Reviewed / retained | Required branding, runtime catalog/configuration, or local seed/fixture data; no confirmed safe removal. |
| `.catalystrc` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/.catalystrc` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/pipelines/michaels_label_pipeline.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/frontend/dist/assets/css/base.css` | Removed / merged | Combined into frankenstein_project/frontend/dist/assets/css/shell.css; retained tests verify callers/contracts. |
| `frankenstein_project/frontend/dist/assets/css/tokens.css` | Removed / merged | Combined into frankenstein_project/frontend/dist/assets/css/shell.css; retained tests verify callers/contracts. Findings: A111. |
| `frankenstein_project/requirements.lock` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `.gitattributes` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `AGENTS.md` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/playwright.config.cjs` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/pipelines/b2b_labels/__init__.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/catalyst.json` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/requirements.txt` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/package.json` | Cleaned | Confirmed removals/consolidation applied; retained regression results reused. |
| `frankenstein_project/pipelines/michaels/__init__.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/requirements-dev.txt` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/__init__.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `frankenstein_project/labelkit/routes/__init__.py` | Reviewed / retained | Completed audit identified no further confirmed safe deletion; existing responsibilities retained. |
| `docs/backend-cleanup.md` | Removed / archived | Obsolete audit/UI documentation or log; archived externally before deletion. |
| `docs/cleanup-baseline.json` | Removed / archived | Obsolete audit/UI documentation or log; archived externally before deletion. |
| `docs/css-docker-cleanup.md` | Removed / archived | Obsolete audit/UI documentation or log; archived externally before deletion. |
| `docs/test-cleanup.md` | Removed / archived | Obsolete audit/UI documentation or log; archived externally before deletion. |

## Post-cleanup UI corrections — completed locally

All five findings are implemented and verified through targeted browser interactions. Seven frontend files changed; no backend handler, storage contract or generated-PDF template changed. Existing input handlers/buttons remain bound, except the intentionally removed Home-only sales-order form. Its unused helper and styles were removed too. Home quick actions now precede the workflow cards.

| Finding | Correction and observed result |
|---|---|
| UI001 Product Master clipping | Removed conflicting short-height320px minimum; bounded table scrolling above footer. Final row/editor accessible on desktop and mobile. |
| UI002 Table space | Compact actions, collapsible data-quality/shared-origin details and secondary filters. At1267×632, Product Master table259px (previously122px visible); Directory records163px (previously40px). Mobile controls remain usable with body scrolling as fallback. |
| UI003 Duplicate Home form | Removed Home form/unused handler/styles; canonical Sales Order Numbers and Load Orders remain in Order Documents. Home label/packing quick actions both open existing workflows. |
| UI004 Narrow retailer reports | Michaels and KeHE reports now span content width:988px desktop,343.2px mobile. Upload/generation controls retained; red/teal themes unchanged. |
| UI005 Wrong header | Route-derived header/browser titles match Product Master, Directory, Saved Packing Lists, WorkDrive Transfers and Change History; browser Back restores the prior title. |

User checks covered search/advanced filters/active indicator/reset; keyboard Enter toggling; last-row editor access; shared-origin edit access; five successful template/export/missing-info downloads; history/Back; saved-list search, row menu and bulk-action enablement; header reveal; both Home quick actions and retained order entry. Phone390×844 and tablet768×1024 checked alongside1267×632 desktop. No page-level horizontal overflow in checked views. No console errors captured. Original user tab/data preserved; temporary viewport override reset. Updated Home review tab retained.

JS syntax and static frontend validation passed:43 asset links,27 scripts,386 unique IDs. Removed IDs are only the two Home-form IDs. HTML event-handler comparison confirms all remaining control bindings retained. Fresh local Docker build succeeded; all seven changed frontend files match workspace bytes in both running preview and rebuilt image. Local image ID `sha256:213c935422623c11b30715a40fc994fddaec15dc8b08c7888fcf72ed5cd4ad69`.

Existing283 Python cases/186subtests,48 Node cases,100 browser cases,52PDF/130-page comparisons, native print observation and simulated WorkDrive tests were reused rather than rerun. No new PDF render, upload, WorkDrive transfer or authenticated Zoho acceptance was attempted. This is targeted UI acceptance, not a new universal app certification. No push or deployment.

UI changes add25 net maintained-code lines after cleanup. The cleanup-only phase reduced1576 lines; current cumulative reduction including UI fixes is1551 lines. Recovery/source backups, control comparison, browser checks and packaging evidence are external under `labelkit-recovery-20261216-085220/ui-fixes`; no new test/mockup folder added to project.


## Full local user-flow and visual acceptance — current result

This section supersedes the prior targeted UI-only checkpoint. Broader actual browser journeys used isolated synthetic copies; the resulting corrections are now in the9005local preview. No push or deployment. Existing full suites were reused, not repeated.

| Confirmed issue | Correction verified locally |
|---|---|
| Saved custom name reverted during editor rerender | Saved name takes priority over generated cache; branding/save/reopen preserve it. |
| Version History hidden beneath editor | Shared focused-popup layer and complete action grid; comparison and real version restoration exercised. |
| Imports redirected before confirmation; import/audit columns obscured | Current workflow route retained; full-page sidebar offset corrected; product+directory imports committed and edited records survived reload. |
| Directory shortcut lacked manual mode; KeHE address viewer covered label | Initialize manual labels without resetting existing mode; KeHE opens pallet preview and closes viewer. |
| PFG editor logo misaligned / thumbnail spilled | Logo centered in content box;48x28thumbnail constrains image. PDF logo was already centered and asset/renderer preserved. |
| Ti-Hi settings hidden behind navigation / tiny phone inputs | Content starts below header/right of sidebar; phone inputs151.6x40px in two columns, no horizontal overflow. |
| Readiness banner collapsed / overlapped next row | Intrinsic editor grid rows retain banner height and button receives click. |
| Customer label preview text became microscopic | Disable transitions inside live label sheet so fitting measures current type sizes synchronously; long text fits without overflow. |
| Corrected expiration still warned in editor and PDF footer | One shared current-warning filter rechecks original missing-field warnings; unrelated warnings retained. Live banner refreshes on edit, stale responses ignored; final rendered PDF retains date without obsolete warning. |
| Downloadable KeHE GS1 still marked Not generated | Summary refreshes after preview URL becomes ready. |
| Mobile menu announced wrong expanded state | Aria label/state synchronized with actual navigation class. |

Actual journeys verified: multi-order deduplication/review/skip/switch and retained approvals; manual barcode labels; pallet dimensions/calculated-height/manual override; saved MPL copy/name/status/history/compare/restore; product/address import/edit/reload/history; label/MPL/pallet output download and ZIP; simulated WorkDrive same-order files and duplicate Keep Both; native Michaels partial/resume/OCR; KeHE pack/MPL/pallet/GS1 outputs. Focused popups for record viewing/editing, history/compare, imports, readiness, progress, print summary and WorkDrive were inspected during these journeys. Prior table/search/filter/export/Home checks were reused.

Michaels partial test produced printed **1 of 2**, then **2 of 2** after uploading the missing shipping PDF. It reported1saved order reused/1new, then2reused/0new on another Continue. Original first order's3page texts and pixel hashes were identical; the final PDF wrapper was rebuilt, so whole-file bytes were not identical. Filtered CSV contained the one pending tracking row. Minimal synthetic fixture omitted addresses; blank address fields are a fixture limitation.

Downloaded approved-order ZIP held3PDFs/6pages plus processing/input JSON. Each PDF matched its individually downloaded bytes. Local WorkDrive simulation stored all3PDFs in`BG_70804_Standard_B2B` with fetched bytes matching downloads; duplicate70801MPL Keep Both created`_1`. No actual Zoho files were uploaded.

Final-PDF text extraction and Poppler image inspection covered long customer-label description, pack description/lot, long pallet address, PFG packing list, KeHE GS1/MPL and Michaels packing page. Full END MARKER text remained inside the tested labels. Customer live-preview text/captions are editable and mirrored across dual panels; KeHE pack/pallet fields are editable. GS1 output remains its existing read-only generated-PDF preview; no arbitrary GS1 PDF-text editor was added.

Three new targeted Node regression cases reproduced failures then passed; one new Python case with3subtests verifies corrected source warnings, unrelated-warning preservation, immutable input and warning restoration for cleared fields. Whole passed suites were not rerun. Changed JS syntax and static frontend validation passed43asset links/27scripts/386uniqueIDs. No browser console errors in reviewed tabs. No new native print-dialog inspection: prior user confirmation retained. No new irreversible Move/Delete/overwrite committed. No authenticated Zoho/Catalyst execution, barcode scanner/hardware print or exhaustive all-input certification claimed.

Fresh local Docker image`sha256:c60f5a7ba325f3894db521cb99e58ba980cb2abcab41d6b4252f47bec40e9d9b` contains all corrections. Main local preview uses the same profile/data:7state files byte-identical after recreation, prior.local copied,13changed runtime hashes match workspace/image. Existing user tabs were not reloaded. New application changes add38netlines and meaningful regressions62lines; cleanup-only reduction remains1576, cumulative maintained-code reduction now**1451lines**. Historical metric tables above describe their completed phases; JSON metrics carry the current totals. No new project mockup/output folders were introduced.

Current evidence/recovery:`C:/Users/JDI Employee/Downloads/labelkit-recovery-20261216-085220/user-flow-acceptance`; current operating record:`WORK_STATUS.md`. Review at **http://127.0.0.1:9005/#home**. No deployment authorized or performed.
