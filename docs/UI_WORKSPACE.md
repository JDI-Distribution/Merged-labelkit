# LabelKit workspace

The application uses a compact white JDI header, collapsible workflow navigation,
Michaels red and KeHE teal. The header uses the existing JDI Distribution image
unchanged. Workflow pages, reference tables, document editors and focused dialogs
share spacing, controls, readable table rows and keyboard focus styling.

Product Master and Customer Directory appear in the top header for Admin users.
Their former duplicate home/sidebar entries are absent. Existing backend Editor
and Admin editing permissions remain unchanged, including contextual editing;
the navigation arrangement does not introduce new authorization or revoke a role.
Home sits above Workflows. Saved Packing Lists and WorkDrive transfers have a
dedicated Saved Work section; transfer history is a navigable table page.

Order preparation keeps one persistent Continue/Approve action at the bottom.
The existing hidden state-source controls still drive the pipeline; they are not
replaced with a second implementation. Generation, packing, templates, editable
previews, product/address imports, history, save, download and print retain their
existing handlers. Navigation guards generation and transfer dispatch and asks
before clearing unsaved order work. Shared data tables open below the header as pages; focused edits and
decisions remain dialogs. Mobile retains scrollable data surfaces and touch-sized
navigation instead of removing fields or functions.

See [UI_REFINEMENT.md](UI_REFINEMENT.md) for the December 14 review changes,
protection boundaries, source list and before/after screenshots.

Order-folder WorkDrive behavior and local testing use the existing configuration
and transfer storage; see [WORKDRIVE_PLAN.md](WORKDRIVE_PLAN.md).

The separate review gallery and its static server are temporary artifacts, not
application dependencies. Remove those mockup files after Development verification;
retain application assets, business data, backups, and release verification records.
