# LabelKit navigation and table refinement

This refinement implements the user's December 14 frontend review. It uses the
Website Design page-design and design-review guidance with Apple's principles of
[consistent hierarchy](https://developer.apple.com/design/human-interface-guidelines/design-principles)
and [alignment, grouping and adaptable layout](https://developer.apple.com/design/human-interface-guidelines/layout).
It retains the existing vanilla HTML, CSS and JavaScript stack.

## What changed

- The original JDI image remains unchanged and links to Home. Home sits above
  Workflows; Saved Work has its own section. Product Master and Customer Directory
  remain at the top for existing Admin users.
- A 64px desktop header replaces the 82px header. Account details and Sign Out are
  in an account menu. The sidebar collapses to an icon rail on desktop and a menu
  on smaller screens. Editors, previews and reference pages leave navigation
  reachable. The header slides away during user scrolling and can be revealed
  from the navigation rail. Automatic editor focus does not hide it.
- Browser Back/Forward applies each hash route once. Navigation warns before
  clearing unsaved order work; calculation and transfer dispatch remain guarded.
  Saved-list filters remain when returning. Read-only transfer history does not
  trap navigation while fetching.
- Order Documents uses three compact entry modes. Duplicate introductory sections
  and its oversized empty panel are hidden. Home provides existing manual-label,
  manual-packing-list and saved-list actions, with an accurate 100-order description.
- Saved packing lists use compact rows, one visible Open action, and a keyboard
  accessible overflow menu for Copy, Save to WorkDrive, Move to WorkDrive and
  Delete. Permission checks, confirmations and handlers remain in place. Existing
  filters, filtered Select All and bulk Save/Move remain. Name/date sorting uses
  only the loaded list. Singular counts and long names/addresses are handled.
- WorkDrive Transfers opens as a page with a compact table, actual-state filter,
  local date/time display, destination and existing preview/open/resume controls.
  Routine checking uses a neutral button. Save/Move review and conflict dialogs
  remain focused decisions.
- Application data tables share spacing, headings, controls, borders and keyboard
  focus. Printable document tables are explicitly excluded. Product Master shows
  configuration and packaging-row counts separately; its existing issue messages
  and packaging details expand beneath each configuration.
- Manual-label setup removes repeated headings and generic schematic thumbnails.
  Template names, customers, sizes, filters, selection and editing queue remain.
  Missing configurations produce a clear recovery message instead of prompting
  for a product that is unavailable.
- Packing-list template and supplier controls are compact and consistent outside
  the printable sheet. Customer-specific templates remain selectable. Only one
  approval action is displayed. Existing approval handlers and draft state remain.
- Michaels shows nonblocking inline setup when the existing batch list is empty.
  Starting a batch still uses the existing explicit action. Existing-batch resume,
  destructive-clear acknowledgement and retention behavior are preserved.

## Protection boundaries

No backend, API contract, authentication, authorization, WorkDrive transfer logic,
matching, calculations, processing or document renderer was changed. The existing
JDI asset and workflow colors remain: Michaels #e8442a / #c93820, KeHE #138a82 /
#176d85, Order Documents #17324a and administration #49685c / #375247.

Shared presentation styles target application table classes, toolbars and
template-picker controls. They do not target `.pdf-sheet`, `.b2b-label-sheet`,
their fields or their document tables. The separate document editor and Ti-Hi
renderer source files are unchanged. Existing generated filenames, PDF contents
and WorkDrive folder naming/duplicate behavior remain in their original handlers.

## Modified source

- `frontend/dist/index.html`: shell, entry-mode presentation and saved-list headings.
- `frontend/dist/assets/css/workspace.css`: replaces the previous shell stylesheet
  with scoped UI tokens, navigation, table, toolbar and responsive components.
- `frontend/dist/assets/css/operations.css`: removes the obsolete rule forcing
  the duplicate top approval button to stay visible.
- `frontend/dist/assets/js/workspace.js`: shell interactions, menu keyboard/focus
  behavior, navigation presentation and scroll-driven header behavior.
- `frontend/dist/assets/js/app.js`: route guards, single Back/Forward handling,
  saved-list presentation/sorting and protection against late list responses.
- `frontend/dist/assets/js/workdrive.js`: history-page rendering and presentation
  hooks; requests, transfer execution and duplicate choices remain unchanged.
- `frontend/dist/assets/js/reference-data.js`: compact issue disclosure and
  template-option descriptions.
- `frontend/dist/assets/js/b2b-workspace.js`: clearer setup/empty-state text and
  template cards; no label rendering changes.
- `frontend/dist/assets/js/michaels-sessions.js`: empty-batch setup presentation.
- `frontend/dist/assets/js/workflow-enhancements.js`: summary wording and shared
  classes for the existing label-summary/version-comparison tables.
- Tests: new `tests/workspace.spec.cjs`; updated Michaels report navigation and
  temporary-batch expectations to use the revised interface. The packing-list
  render-race assertion now checks the visible footer approval action.

Paths above are relative to `frankenstein_project/`.

## Review evidence

Before/after screenshots and verification logs are retained locally in
`tmp/ui-refinement/`. They are test evidence, not a new mockup or application
dependency. The prior review mockups remain subject to their recorded cleanup
blocker; this refinement creates no new preview server.

| Screen | Before | After |
| --- | --- | --- |
| Home | [Before](../tmp/ui-refinement/before/home.png) | [After](../tmp/ui-refinement/after/home.png) |
| Order Documents | [Before](../tmp/ui-refinement/before/orders.png) | [After](../tmp/ui-refinement/after/orders.png) |
| Saved Work | [Before](../tmp/ui-refinement/before/saved.png) | [After](../tmp/ui-refinement/after/saved.png) |
| Product Master | [Before](../tmp/ui-refinement/before/products.png) | [After](../tmp/ui-refinement/after/products.png) |
| Customer Directory | [Before](../tmp/ui-refinement/before/directory.png) | [After](../tmp/ui-refinement/after/directory.png) |
| WorkDrive Transfers | [Before](../tmp/ui-refinement/before/transfers.png) | [After](../tmp/ui-refinement/after/transfers.png) |
| Packing-list editor | [Before](../tmp/ui-refinement/before/packing-editor.png) | [After](../tmp/ui-refinement/after/packing-editor.png) |

Local renderer checks passed: 77 tests and 105 subtests. JavaScript model checks
passed: 48 tests. Original-versus-revised manual-label generation produced the
same page dimensions, text and rendered pixels. Packing-list document input and
table styles were compared separately; the backend renderers remain unchanged.
This does not claim a visual PDF comparison of every customer template.

Browser verification includes order batches, invalid/duplicate order entry,
labels, missing configurations, previews/approval, packing lists, Ti-Hi, Undo/Redo,
save races, directory errors, WorkDrive choices and navigation. Screens are
checked at 1280×720, 1366×768, 1440×900, 1536×864, 1920×1080, 768×1024 and 390×844.
Final packaged-image browser results and Development release identity are kept
with the local verification evidence and the current `WORK_STATUS.md` record.

## Deliberate limits

The application still uses the existing document editor and required review
dialogs. It does not fabricate recent activity, new document lifecycle states,
readiness calculations, or unavailable retry actions. Server-side filters and a
unified cross-document activity feed would need a separately agreed API scope;
none was introduced. No production data or real external transfers are used by
this refinement's tests.
