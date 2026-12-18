# Product

NEXUS is a self-hosted engineering and operations workspace. The first release provides asset inventory with categories, identifiers, history, and recoverable archival. A single administrator operates the workspace. Consult the Sprint 01 backlog for implementation and verification status.

The signed-in workspace opens on Assets. Administrators can manage categories, register and edit equipment, track identifiers and specifications, search and filter the inventory, and review changes. Archiving removes an asset from the default view and keeps its identifiers and history available for restoration.

V0.2 adds XLSX and CSV transfers to the same inventory workspace. Administrators can validate a worksheet, review and approve changes, download errors, and export all active, filtered, selected or archived records.

V0.3 adds credential metadata, vault-backed versioned secret fields, password-confirmed access, activity, and asset associations.

V0.4 adds the People directory, reference data, asset custody and transfer history, people spreadsheets, and allocation and handover reports. Directory entries are asset holders. The workspace still uses its existing administrator account.

V0.5 adds administrator-configured asset fields and location-scoped whole-unit stock with movement history. V0.6 adds multi-worksheet imports, mapping presets, reconciliation and workbook integration for asset values, stock and custody.

V0.7 adds the software catalog and subscription or perpetual entitlements. Administrators can search and filter licenses, assign them to people or individual assets, review revocations and renewals, link vault credentials, and transfer license metadata through spreadsheets.

V0.7.1 consolidates connected allocation workflows: individual assets can be registered with an optional physical location and initial employee custody in one step, unassigned `in_use` equipment (shared or unlinked) can be assigned directly or kept without a named holder, both asset and employee views support direct assignment, transfer, and return through a unified searchable asset selector, and asset/employee pages display connected location, custodian, and software license metadata without duplicating records. Employee onboarding and offboarding are later milestones.

V0.7.2 adds hierarchical classification (broad categories and nested asset types without altering legacy categories), a reusable product/model catalog with automatic form population and independent per-unit overrides, structured vendor/invoice procurement records shared across multi-unit purchases, distinct organizational ownership and GST tax-basis fields, inline reference creation during asset registration, and compatible spreadsheet import/export layouts (`roundtrip`, `inventory`, and `legacy`).
