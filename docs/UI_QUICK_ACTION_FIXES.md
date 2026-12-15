# Home quick actions and parity fixes

The Home Create Label and Create Packing List buttons previously called editor
handlers before initializing Order Documents. Their route write uses the existing
History API, which does not fire a hash-change event to initialize the workspace.
The shared quick-action adapter now awaits the normal guarded navigation and
reference-data initialization, then opens the original editor. It suppresses
duplicate clicks while opening and stops if navigation was cancelled or changed.
The Home buttons use matching icon/text cards and stack on smaller screens.

Directory's shared Ship From summary and Edit shared origin button are restored
in a compact visible section outside the hidden introductory copy. The original
address editor, permissions, shared-origin rules and persistence remain unchanged.

WorkDrive history reads no longer use the transfer execution lock. Each history
read is associated with its current view; a late success or failure cannot replace
an active Save/Move review. Route completion also ignores a late result after the
user has navigated elsewhere. Actual preparation/save/move execution retains its
lock, review, duplicate-file decisions and removal confirmation. No backend,
endpoint, payload, storage, naming, rendering or calculation source was changed.

Modified application files:

- `frontend/dist/index.html`: quick-action presentation and restored origin section.
- `frontend/dist/assets/css/workspace.css`: scoped quick-action and origin styles.
- `frontend/dist/assets/js/ui-completion.js`: guarded quick-action entry adapter.
- `frontend/dist/assets/js/workdrive.js`: independent history loading and stale-read
  protection; actual transfer requests and execution remain unchanged.
- `frontend/dist/assets/js/app.js`: stale asynchronous route completion guard.

Paths above are relative to `frankenstein_project/`. Regression coverage reuses
`tests/ui-completion.spec.cjs` and `tests/workdrive.spec.cjs` rather than creating
another test suite. New cases cover both Home entry points, the origin shortcut,
Save/Move while a history read is pending, stale successful/failed history
responses, and navigation protection during an actual transfer request. Transfer
requests in these UI timing tests are intercepted; they do not establish live
WorkDrive compatibility or upload any files.

Before/after visual evidence is retained in `tmp/ui-completion/quick-before.png`,
`quick-after.png`, `quick-after-mobile.png` and `shared-origin-after.png`. Final
packaged-image and Development acceptance is recorded in
`tmp/ui-completion/QUICK_ACTION_ACCEPTANCE.md`.

The earlier five unavailable order-fixture cases and browser-zoom limitation
remain explicit in [UI_COMPLETION.md](UI_COMPLETION.md). The existing controlled
52-PDF/130-page output comparison remains applicable to unchanged renderers;
this change does not claim a new full output matrix run.

## Follow-up cleanup

Removed 33 unreferenced application CSS rules: 29 in `assets/css/b2b.css` and
four in `assets/css/app.css`, relative to `frontend/dist/`. These styled the
removed schematic template thumbnails and the replaced inline Directory editor
(`b2b-template-gallery-preview*`, `directory-card-body`,
`directory-card-editor-heading`, `directory-card-editor-actions` and obsolete
edit/hide toggles). A search of tracked HTML, JavaScript, Python, JSON and tests
found zero references before removal. Current popup-editor and document-sheet
rules remain. No JavaScript functions, templates, migration tools or live assets
were deleted. Nineteen focused UI/layout checks passed after the removal.

Automatic approval review blocked the attempted deletion of two obsolete scratch
scripts (`tmp/ui-completion/focus-debug.cjs`, `report-layout.cjs`) and generated
cache/test-result directories. The command was rejected before execution with
only 'blocked by policy'; those files remain. The earlier blocked mockup folders
and preview shutdown were not retried through another mechanism.
