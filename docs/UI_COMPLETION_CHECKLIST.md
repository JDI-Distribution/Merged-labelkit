# Full UI brief: completion checklist

Baseline: working integration reference 0189247 and deployed UI 7963f91. These
are retained source identities; neither is asserted to be an independently
identified 'yesterday' snapshot. Preserve the existing local/cloud configuration,
backend contracts, calculation and matching rules, approvals, document bytes and
templates, role permissions and WorkDrive execution. Development is the only
authorized deployment target for this work. Production compatibility must be
maintained and checked without deploying to Production.

## Already implemented or already available — retain

- Original clickable JDI logo, Home above Workflows, Admin-only top reference
  navigation, compact account menu, collapsible navigation and scroll-aware header.
- Scoped table styles, compact saved rows, row menus, sorting, filters, selected
  count, filtered Select All, bulk Save/Move and separate WorkDrive history page.
- Workflow colors, existing input fields, document modes, order batches, template
  queue, label editing, product identity and packaging levels, address roles,
  directory Same as Ship To, Undo/Redo, pallet allocation, Ti-Hi, draft/version
  handling, printing/downloading and all generation/approval handlers.
- Existing inline Michaels processing, batch counts, continuation, clear
  acknowledgement and one-hour retention behavior.

## Missing or partial implementation — work through these

### Global shell and common controls (brief 3, 4, 16–19)

- [x] Audit remaining repeated titles, legacy small text, gradients and nested cards.
- [x] Replace mixed navigation glyphs with the existing consistent SVG approach.
- [x] Audit every application table and dialog, including editor/import/history
  tables, long names, filenames, email addresses and action visibility.
- [x] Check contextual Back labels, filter/scroll retention and unsaved-change
  protection on each affected route. Preserve existing active-execution guards.
- [x] Check keyboard focus, menu dismissal, dialog return focus, targets and
  contrast; reduced-motion behavior must remain available.
- [x] Audit loading/empty/error/success states and disabled-primary explanations;
  do not invent progress, readiness or success.

### Home and order entry (brief 5, 6)

- [x] Add the suggested Home order-entry shortcut using the existing loader.
- [x] Show recent saved drafts using the existing authorized drafts endpoint,
  with loading/empty/error feedback; no new activity API is needed for drafts.
- [x] Add removable order tokens and duplicate/invalid input feedback using the
  existing order parsing/validation rules, retaining keyboard submission.
- [x] Improve the loaded-order overview with existing customer, product and
  readiness information; retain the original switching and batch handlers.
- [x] Verify mode-specific input focus, loading, duplicate-submit prevention,
  failed-input preservation and individual order recovery.

### Manual labels (brief 7)

- [x] Present Select Template → Configure Label → Preview & Generate clearly.
- [x] Minimize the gallery after selection with an obvious Change Template path.
- [x] Correct all missing-configuration prompts, not just the summary: the status
  must not request a product when none is configured. Provide recovery controls,
  exposing Product Master only to authorized users.
- [x] Distinguish selected/active/configured/incomplete/ready templates using
  existing data. Verify availability before displaying an unavailable state.
- [x] Audit customer/template search, readable display names, dimensions and level
  labels. Accurate thumbnails are conditional on existing rendering support;
  generic schematic thumbnails must not masquerade as real previews.
- [x] Verify split-view controls, selected-template queue, total labels, missing
  values, carton range/copies and retained input without changing the label sheet.

### Packing-list editor and readiness (brief 8, 9)

- [x] Add clear application-level section navigation for Details, Products &
  Pallets, Ti-Hi and Preview without replacing or restyling the printable sheet.
- [x] Collapse infrequent application settings where appropriate; retain compact
  supplier/template controls and every customer-specific option.
- [x] Audit selected/incomplete/manual shipping and billing addresses, nearby
  warnings, destination search and shared-directory versus document-only edits.
- [x] Improve discoverability of product/pallet actions, editable versus calculated
  values, units, keyboard entry and the existing alternative to drag-and-drop.
- [x] Present existing pallet/case/weight/review totals together where available.
- [x] Explain missing Ti-Hi data from existing validation and provide a relevant
  recovery action. Do not introduce calculations or change its diagrams.
- [x] Keep draft versus actual edits truthful, Save/Undo/Redo/Review reachable,
  one primary approval action and fields clear of persistent toolbars.
- [x] Consolidate document readiness presentation separately from WorkDrive
  status. Map actionable issues to existing fields; audit error/warning/info
  distinctions and reasons for disabled actions without changing lifecycle rules.

### Saved work and administration (brief 10–12)

- [x] Add useful customer/date quick filtering and New/empty-state entry paths
  where supported, retaining existing filters, menus and transfer confirmations.
- [x] Verify six visible normal rows where practical, sticky headings, sorting,
  returning from documents and accessible full text for truncated values.
- [x] Review Product Master field organization, required/optional/read-only and
  calculated indicators, optional sections and Fix Next focus. Existing sections
  must be reused, not rebuilt.
- [x] Review Directory address comparison, customer/DC/city/postal visibility,
  incomplete states, address previews, role clarity and shared-origin messaging.
  Do not merge or change records.

### Michaels, KeHE and WorkDrive (brief 13–15)

- [x] Clarify Michaels Batch Details → Upload → Validate → Preview/Download using
  the existing steps; simplify repeated instructions, US/CAN separation, filenames,
  accepted types and PDF/ZIP/combined-preview explanations.
- [x] Retain resume context and retention messaging; add expiry warnings only if
  authoritative timing is already available.
- [x] Clarify KeHE Upload XML → Review Shipment → Prepare Documents → Generate/
  Preview. Reduce empty report space and explain unavailable controls.
- [x] Make KeHE/PFG naming, same-shipment multi-PO guidance, shipment identifiers,
  preview/export grouping and processing feedback clear without exposing backend
  implementation details or changing document actions.
- [x] Audit WorkDrive pending/failed indicators, full destination names, timestamps,
  long filenames, Open/Resume actions, duplicate choices and Save versus Move
  explanations. Keep current transfer requests and recovery semantics intact.

## Verification and delivery
 (brief 20–23)

- [ ] Capture before/after evidence for the remaining changed screens and states.
- [ ] Test actual browser zoom, keyboard/focus paths and contrast, in addition to
  the previously tested desktop/tablet/phone sizes.
- [x] Expand controlled before/after output comparisons across Michaels, KeHE,
  packing lists, pallet/customer labels and exports where fixtures exist. Existing
  renderer tests alone are not a full output-equivalence comparison.
- [x] Resolve or explicitly report the five previously skipped fixture cases:
  original multi-order ZIP bytes, cross-order state, failed/ambiguous lookup
  recovery, label approval ownership, and inline SKU creation/retry/rematching.
- [ ] Verify local and cloud profile behavior, authentication boundaries and
  identical UI assets; keep local test transfers local and preserve live WorkDrive.
- [ ] Build Docker before Git push/deployment; verify the tested image identity,
  deploy Development only and perform authenticated read-only acceptance.
- [ ] Deliver exact file/function changes, reusable components, screenshots,
  functional/output/accessibility results and remaining issues. Backend-dependent
  recommendations must be documented and left unimplemented.

Prior mockup deletion/preview shutdown remains blocked by automatic approval
review ('blocked by policy', no specific reason). Do not retry through another
method. Verification artifacts are distinct from those obsolete mockups.

Detailed audit outcomes, exact changes, evidence and limitations: [UI_COMPLETION.md](UI_COMPLETION.md). Checked audit items include deliberate retention of existing controls; backend-dependent enhancements and actual browser zoom are explicitly limited in that report.
