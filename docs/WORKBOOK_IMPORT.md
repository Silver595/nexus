# Asset workbook workflow

The company register review covers the two local workbook versions, worksheet disposition, draft mappings and the isolated masked previews. [V0.6.2 inventory reconciliation](INVENTORY_RECONCILIATION.md)

## Upload and select worksheets

Open **Assets → Import** and upload an XLSX workbook or UTF-8 CSV. Select only sheets that represent physical inventory. Keep duplicate registers selected together when comparing them. Exclude depreciation, prior snapshots, software licenses, credential records, audits and help desk sheets. Scope must be reconciled and approved before loading company data.

## Configure mappings

Use **Read columns** on each selected worksheet. Correct the suggested header row if it points to a title or summary. Review the suggested mappings and explicitly choose **Ignore** for unrelated columns. Multiple worksheets can use different column orders, headers and categories. Blank rows are omitted and repeated headers are recorded as skipped. The existing bounds apply, including 12 worksheets, 10,000 selected rows, 48 columns, 500,000 cells, and the configured upload limit.

Saved presets match the ordered normalized column labels. Use a matching preset as a starting point and review any structural changes. Presets retain configuration and a revision, and the completed job retains its own configuration snapshot. Existing categories and fields can be selected directly. Propose a category or optional typed field in the mapping screen and approve its creation before using it. Definitions created through those controls are saved separately from the workbook transaction and can be reused.

Use distinct stock item keys, an existing location and whole quantities. Choose **Initial balance** for new records, **Set absolute balance** to replace an existing balance, or **Add quantity** for a separately identified receipt. Additions to existing stock require one stable reference per receipt and stock record. A changed quantity on a used reference is rejected. Existing individual assets keep their identifiers and custody. A location describes where an asset is recorded. An employee and an explicit assignment date are required to make a custody change, and the worksheet option must be enabled. Unknown or ambiguous employee and location values require an explicit mapping or exclusion.

Keep identifiers and codes as text. Enter exact decimal fields as decimal text, especially when Excel's numeric precision is insufficient. Use ISO dates or XLSX date cells. Saved formula results are opt-in for each XLSX worksheet and can be stale. Missing caches and spreadsheet errors require correction. The importer never runs formulas or macros.

## Review and confirm

Validate the selected worksheets together. Filter the results by worksheet or outcome. Rows that share a code, identifier or stock identity are compared before any write. When the preview flags a collision, review the differences, correct the source or skip the reviewed duplicate. Keep at most one accepted row per asset or stock identity in a single workbook execution. Use a separate job for another movement on the same stock record.

Approve the shown changes to existing inventory. **Strict import** commits all accepted changes together or rolls them back if any unskipped row fails. **Import valid rows** applies eligible rows and reports the rest. A row's asset changes, stock movement or custody change commit together. The confirmed preview is stale if its category or asset versions change. If the browser disconnects, reopen the same job and check its outcome before retrying. The confirmation token is safe to replay. Completed jobs retain worksheet and row outcomes, and the source file and detailed comparison are released.

## Export and round trip

The **Inventory report** is a current snapshot. The **Import-compatible workbook** exports supported common fields, identifiers, current custom values, tracking mode, stock balance, location and current holder with the assignment date where present. Match the destination's existing categories, field definitions, people and locations. Set the stock operation to **Set absolute balance** if the reviewed intent is to reproduce the exported balance. Archived records require separate review and restoration. Retired custom values are preserved in reports and cannot be written through active field mappings. The workbook does not restore prior movements, custody and activity, credential fields, archive history, or system state. Use paired PostgreSQL and OpenBao backups for complete recovery.

For the synthetic demonstration, the browser journey uploads a register and a comparison sheet with different column orders, excludes a historical sheet, maps a leading-zero serial and an exact decimal field, saves a preset, compares a conflicting asset code, skips the disputed row, and applies two assets. The integration tests also exercise stock initialization, a replayed receipt, an explicit employee assignment, XLSX round trips and rollback. [Browser journey](../frontend/e2e/workbook-import.spec.ts) · [Integration tests](../backend/tests/test_workbook_imports.py)

The locally generated synthetic demonstration workbook is `.nexus-dev/workbook-demo.xlsx`. Use categories `V06 demo laptops` (individual) and `V06 demo supplies` (quantity), the decimal field `rated_power` labeled `Rated power` in the laptop category, and an existing location named `Demo receiving`. Select **Register**, **Comparison**, and **Stock**. Ignore **Accounting note**, set **Stock** to initial balance, and review the conflict for `V06-DEMO-01`. Skip the disputed **Comparison** row. Confirm the two individual records and one quantity record with 12 units. The sample contains no company data.
