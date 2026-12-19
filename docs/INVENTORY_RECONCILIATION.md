# V0.6.2 inventory reconciliation

Reviewed local copies of `UpThink_Asset_Status.xlsx` and `UpThink_Asset_Status_Final_27_Phones.xlsx` on Windows. The source files were opened read-only. A masked derivative preserved sheet layout, code collisions, serial cell types, missing values and quantities for the isolated previews. Counts in this report describe those workbook versions.

## Worksheet disposition

| Worksheet                                       |                                Source record count |                                                             Distinct codes or identifiers | Proposed use                                                                                                                                       |
| ----------------------------------------------- | -------------------------------------------------: | ----------------------------------------------------------------------------------------: | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| Fixed_Assets_Final_23-Feb-26, original          |                                 406 inventory rows |                                                                404 normalized asset codes | Candidate register. Hold conflicting codes, numeric serials and the quantity row for review.                                                       |
| Fixed_Assets_Final_23-Feb-26, phone variant     |                                 406 inventory rows |                                                                 Same 404 normalized codes | Comparison copy. Shared business columns agree by code across versions. Review the added audit columns as enrichment.                              |
| Assets_7thFloor, both versions                  |                  95 nonblank rows after the header |                                                                      No asset code column | Location and quantity evidence. Identify overlaps with the register before creating any stock.                                                     |
| Depreciation calc_2027, both versions           |                 437 nonblank rows after the header |                              398 code entries, 396 distinct, 378 shared with the register | Accounting history. Exclude from inventory creation.                                                                                               |
| Shashwat_Data, both versions, hidden            |                 681 nonblank rows after the header |                                      679 entries, 678 distinct in its labeled code column | Accounting and matching evidence. Keep outside the import selection.                                                                               |
| Spine_Data, both versions, hidden               |               2,572 nonblank rows after the header |                                    2,033 entries, 810 distinct in its labeled code column | Historical reference. Keep outside the import selection.                                                                                           |
| Monitor_tally and Sheet6, both versions, hidden |      11 and 37 populated rows including any labels |                                                                                Unverified | Hold as working notes or references until their purpose is confirmed.                                                                              |
| Mobile Audit, phone variant                     | 32 nonblank rows below the header, including notes | 27 populated code cells, 24 distinct, one exact normalized-code overlap with the register | Verify audit links using evidence. There are 23 distinct numeric master-row pointers in register range. A pointer alone cannot establish identity. |

Counts use the asset-code cells below row 2, trimmed and lowercased. Row 1 has title text in column B and row 2 has the code label. Neither is a business record. The verified 406 rows and 404 codes differ from the earlier reported 407 and 405. The reviewed files have one register each. Their common columns agree across the two versions, but that agreement also repeats both conflicts within each register. The number of physical assets remains unverified.

## Conflicts and holds

- Each register has two duplicate-code groups and no exact duplicate business records **within** that register. Rows **195 and 196**, and **373 and 375**, disagree on asset name, serial, purchase date, invoice, cost, vendor and holder. The second group also disagrees on location. Resolve each group against primary records before selecting a row or issuing another code.
- Each register has 97 blank serial cells and 79 serial cells stored as numbers without a supported zero-padding format. The numeric cells require authoritative text or an explicit decision to leave an identifier absent. A value displayed in Excel may have lost leading zeros. A vendor is not automatically the manufacturer needed for scoped serial matching.
- There are 405 single-unit rows and one ten-unit row at row **408**. Keep that row out of the individual asset mapping. Review whether it represents interchangeable stock, ten individually tracked units or a summary. The floor worksheet has 88 numeric quantities, 61 above one, and seven rows with missing or nonnumeric quantities. Its counts may overlap the main register.
- The two category columns have 35 and three distinct values respectively. Use the more specific category as a crosswalk input and retain the broader label where useful. Approve category consolidation and tracking mode by source group.
- The register has 402 populated location cells spanning 22 normalized labels and 167 populated holder cells spanning 105. Match locations and people against an authorized reference list and review ambiguous matches. Holder text alone is insufficient to create dated custody. The source currency, price semantics and authoritative lifecycle rules also require review. Warranty expiry is blank in all counted rows.
- The phone variant adds 23 rows with populated phone IMEI and serial fields and 23 with a condition value. Box identifiers, free-text findings, notes and check dates need explicit treatment. Use audit evidence to link phones before considering an update. Keep purchaser and holder information out of lifecycle labels and keep findings outside the ordinary inventory import until their handling is approved.

## Draft mapping

| Source                                           | Proposed destination or decision                                                                                                                      |
| ------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| Asset code, name, purchase date, warranty expiry | Existing typed asset fields. Preserve source text for codes. Leave blanks blank.                                                                      |
| Asset Seriel Number and phone identifiers        | Existing serial and IMEI slots after text, format, checksum and identity review. Keep box identifiers separate.                                       |
| Asset Category and Category                      | Approved category crosswalk. The preview used a synthetic category and a `source_type` text field. Review whether a broader grouping field is needed. |
| Ownership, invoice and vendor                    | Suggested optional text fields `source_ownership`, `invoice_number` and `purchase_vendor` if approved. Preserve invoice formatting.                   |
| Qty, Purchase Cost (Excl. GST)                   | Leave quantity-held rows for tracking review. Map cost only with verified currency and cost meaning. No default currency was inferred.                |
| Location and With Person                         | Existing Location and People references after match review. Change custody only with a verified assignment date.                                      |
| Asset Curret Status, Condition and audit notes   | Review lifecycle and physical condition separately. Retain source evidence in the restricted workbook and approve any new field before mapping.       |

## Isolated preview results

The synthetic presets saved and matched are **V062 sanitized Register 9925100** and **V062 sanitized Comparison 9925100** in the isolated `nexus-dev-v06` project. They retain column positions and exclusions for their respective layouts. Their category UUID and review settings are local to this test, and their layouts omit mappings that require a business decision.

| Sanitized preview                                | Rows | Proposed creates | Proposed updates | Conflicts | Invalid |
| ------------------------------------------------ | ---: | ---------------: | ---------------: | --------: | ------: |
| Register and comparison                          |  812 |                0 |                0 |       654 |     158 |
| Register alone against an unmatched fixture      |  406 |              325 |                0 |         2 |      79 |
| Register alone with one synthetic matching asset |  406 |              324 |                1 |         2 |      79 |
| Repeated preview with the same match             |  406 |              324 |                1 |         2 |      79 |

Upload took 497 ms, the two-sheet preview took 953 ms, and the single-sheet previews took 267–302 ms on the local isolated stack. These are elapsed request timings from one sequence. The shape-only preview excluded quantity and relationship columns, so its create counts include the row held for quantity review. They are not proposed company changes. The two conflict outcomes in the single-sheet preview are rows that reached matching. Validation can classify a colliding row as invalid first, so the source conflict counts above govern reconciliation. The staged preview was discarded without confirmation.

Four existing PostgreSQL-backed workbook tests passed on a separate synthetic project in 13.08 s. They cover duplicate review and preset reuse, confirmed stock quantities and replay, location and custody assignment, formula cache approval, strict rollback and XLSX/CSV round trips. Company stock totals and relationships were left for source review.

Company creates, updates, stock balances and custody changes remain unapproved. The company reconciliation needs an authoritative inventory baseline, approved crosswalks and decisions for the held rows. The historical sheets and duplicated register must remain outside company inventory creation.

## Final review

### Proposed source of record

Use the original workbook's `Fixed_Assets_Final_23-Feb-26` as the provisional base register. Columns B–P agree row for row across all 406 records. Both local files lack embedded core document properties, so an authoring time or official revision could not be established. The phone variant has a later December 10, 2026 file timestamp and a later worksheet archive-entry timestamp. Its added audit columns contain 23 checks dated December 10, 2026. Use the later workbook as comparison and for approved phone enrichment. Its newer timestamp records a distinct file version and provides no evidence of a wider inventory revision. The inventory owner still needs to approve this priority.

### Separate previews and final counts

Two independent jobs selected one sheet each. Both used the same mappings and existing synthetic asset. Rows 195, 196, 373, 375 and 408 were then explicitly held in each job. Neither job was confirmed.

| Scope                                                                    | Create | Update | Unchanged | Conflict | Invalid | Excluded |
| ------------------------------------------------------------------------ | -----: | -----: | --------: | -------: | ------: | -------: |
| Earlier combined 812-row preview                                         |      0 |      0 |         0 |      654 |     158 |        0 |
| Original alone, as mapped                                                |    324 |      1 |         0 |        2 |      79 |        0 |
| Phone variant alone, as mapped                                           |    324 |      1 |         0 |        2 |      79 |        0 |
| Original alone, measured preview with all five holds                     |    323 |      1 |         0 |        0 |      77 |        5 |
| Phone variant alone, measured preview with all five holds                |    323 |      1 |         0 |        0 |      77 |        5 |
| Proposed disposition of the 406 primary rows, using sandbox match counts |    323 |      1 |         0 |        4 |      77 |        1 |
| Secondary register disposition for inventory creation                    |      0 |      0 |         0 |        0 |       0 |      406 |

The combined conflicts include 650 cross-register repeat rows outside the two genuine conflict groups and four eligible rows from those groups. Two more rows per source belong to those same groups but failed serial validation first. The final disposition gives the genuine conflicts priority, so all four primary conflict rows appear exactly once. The single update is a synthetic match. The remaining 324 candidate rows need a comparison with an authorized destination inventory snapshot before any company create, update or unchanged totals can be approved. Single-sheet previews took 278–378 ms.

### Repeated code decisions

| Source locator in both registers        | Fields that differ                                                                     | Approval needed                                                                                                                                                                |
| --------------------------------------- | -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Rows 195 and 196, same code in column B | Asset name, purchase date, invoice, serial, purchase cost, vendor and holder           | Inspect the physical tag and purchase or custody evidence. Choose the correct row if they describe one item, or identify the second item's approved code if they describe two. |
| Rows 373 and 375, same code in column B | Asset name, purchase date, invoice, serial, purchase cost, vendor, location and holder | Verify both location records and physical identifiers before choosing a row or assigning a separate code.                                                                      |

The private approval workbook lists both full asset codes and the two source values for each of the 15 differing fields.

### Numeric identifiers and the ten-unit entry

The 158 validation outcomes represent the same 79 numeric cells in the two registers. The raw worksheet XML stores each as a nonnegative exact integer of at most 15 digits, with Excel's General format. Each can be transcribed as the exact stored decimal digits. That transcription cannot establish which characters were on the original label before Excel stored it as a number.

| Unique numeric cells | Source evidence                                                                                                                                                  | Proposed treatment                                                                                                                |
| -------------------: | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
|                   23 | The stored digits exactly equal the text in the later phone audit's IMEI 1 column, pass the IMEI checksum, and differ from the separately recorded phone serial. | Confirm the physical asset link. Then map the corroborated digits to IMEI 1 and consider the audit serial as separate enrichment. |
|                   53 | Exactly 15 digits and a valid IMEI checksum, with no corresponding audit confirmation in the register.                                                           | Keep the stored digits as evidence. Verify the identifier type and the device before mapping.                                     |
|                    3 | Exact stored integers of 8, 13 and 14 digits, with no independent confirmation of original identifier text.                                                      | Verify the source label or leave the identifier unresolved. Never add zeroes.                                                     |

All 79 rows retain their measured invalid outcome when the numeric cells are mapped directly to serial. The proposed typed corrections are review decisions, so no importer change is needed.

Row 408 describes ten HDMI-to-VGA adapter converters on one line with one location and absent individual serials and custody. **Provisional choice: one location-scoped quantity record for ten interchangeable units**, subject to a physical count, matching the location, checking for individual tags and ruling out overlap with the floor sheet. There was no direct VGA name match in the floor sheet. If inspection finds individual tags or different custody, inventory each unit by its verified identity. Keep row 408 excluded pending that decision.

### Location and employee approval

The private approval workbook contains a **Locations** table with 22 unresolved labels covering 402 populated cells, and an **Employee references** table with 105 labels covering 167 populated cells. Each lists its original label, frequency, source row numbers, proposed target, decision and reviewer note. Proposed targets are blank until reviewers match against an authorized destination list. Four location cells and 239 holder cells are blank. Once a holder maps to an approved person, a verified assignment date is still required before creating custody.

## Dry-run and source reconciliation (2026-12-18)

Reconciled all located source workbooks read-only (`UpThink_Asset_Status.xlsx`, `UpThink_Asset_Status_Final_27_Phones.xlsx`, `UpThink_Mobile_Verification_Phone25.xlsx`, `Employee Master Data_14Dec-26.xlsx`, `Inactive_Teramind_Employees.xlsx`, and `IT_Infra_Setup_7thFloor_Formatted.xlsx` / `IT_Infra_Setup_Login_Credentials_7thFloor.xlsx`) without modifying original files and wrote all row-level review tables strictly outside Git under `.nexus-dev/reconciliation/reconciliation_report.xlsx`.

### Existing `nexus-dev-win` provenance & paired backup

- Provenance check on `nexus-dev-win` found 24 synthetic test assets, 12 synthetic employees, and 3 synthetic vault credentials (`Baseline synthetic 1905679d44`, `Workshop account 472367`, `Workshop account 758755`), plus manual company-like test records: asset `UT-EL-CPU-001` (`CPU - Dell OptiPlex 3060`, serial `BG5B9R2`) and person code `212` (`Vedant Navale`, whose official HR employee ID in `Employee Master Data_14Dec-26.xlsx` is `E212`, `English` / `Associate - English`).
- Paired PostgreSQL (`pre-migration.pgdump`) and OpenBao storage + AppRole backups (`pre-migration-vault.tar.gz`, `pre-migration-approle.tar.gz`) were saved outside Git under `.nexus-dev/nexus-dev-win/backups/` and verified by full restoration into isolated `nexus-dev-check` (`restored_assets=25`, `restored_people=13`, `restored_creds=3`, `UT-EL-CPU-001` preserved, Vault unsealed `available`, `/health/ready` returning `{"status":"ok"}`).

### Isolated migration dry run (`nexus-dev-check`, revision `0014`)

Executed the V0.7.2 API migration sequence against a clean isolated database:

| Dataset / Scope                                           |                                       Created / Valid |                                                         Held / Deferred | Notes                                                                                                                                                                                                                                                 |
| --------------------------------------------------------- | ----------------------------------------------------: | ----------------------------------------------------------------------: | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Employee directory (`Employee Master Data_14Dec-26.xlsx`) |                      171 people (19 depts, 62 desigs) |                                                                       0 | Preserves official `New Emp Id` values (`E1..`); zero generated `EMP-*` codes.                                                                                                                                                                        |
| Broad & child categories                                  |                              3 broad + 35 asset types |                                                                       0 | Exact source hierarchy preserved (`Electronic Devices`, `Furniture`, `Metal Utilities`).                                                                                                                                                              |
| Locations, models, vendors & procurements                 | 22 locations, 92 models, 44 vendors, 120 procurements |                                                                       0 | All 120 `(vendor, invoice)` records passed with zero invoice-date conflicts; trailing `.0` stripped from integer invoices.                                                                                                                            |
| Safe individual assets (`Fixed_Assets_Final_23-Feb-26`)   |                       401 assets (`assets_failed=[]`) |                                                                  5 rows | Holds 4 duplicate-code rows (`UT-EL-MOB-060`, `UT-ET-USBADP-007`) and 1 `Qty = 10` row (`row 408`); 82 `"Price Covered in CPU Price"` rows keep `purchase_cost=None`.                                                                                 |
| Serial & IMEI identifiers                                 |                             222 verified text serials |                          77 numeric + 4 text collision groups (11 rows) | Numeric cells (`79` total across 406 rows, all Excel `General` format): `23` corroborated in `Phone25`, `53` unverified 15-digit candidates, `3` short integers (`8`/`13`/`14` digits); 3 Monitor pairs & 5 USB Adapters share repeated text strings. |
| Custody allocations                                       |                                      0 auto-committed | 88 exact HR matches + 72 unmatched + 4 Teramind inactive + 3 org labels | `allocations.assigned_at` is `NOT NULL` (`0008`); no assignment dates fabricated.                                                                                                                                                                     |
| `Assets_7thFloor` (95 rows)                               |                                      0 auto-committed |                                                           95 classified | `30` potential overlaps, `45` disposal/mixed, `12` quantity stock candidates, `4` missing-code single items, `4` unresolved.                                                                                                                          |
| `Login_Credentials` (41 data rows in Sec A/B/D)           |                                      0 auto-committed |                     20 vault + 6 licenses + 4 contracts + 9 IP + 2 info | Holds real credentials pending HTTPS/target approval; software license renewals (`MS Office - 365`, `Searce - Gsuite`, `Kaspersky`, `Articulate 360`, `Teramind`, `7` email accounts) need verified seat counts.                                      |

- Idempotency, roundtrip export (`401` exported rows), and read latency on the dry-run dataset passed (`assets` list p95 `38.45 ms`, `people` `21.16 ms`, `categories` `15.75 ms`, `asset-models` search `15.00 ms`, `procurements` `15.35 ms`).
- **Schema resolution:** Implemented **Option A** as Alembic revision `0015` ([0015_historical_custody_dates.py](file:///C:/Applications/nexus/backend/migrations/versions/0015_historical_custody_dates.py)) rather than fabricating assignment dates.

### Applied safe company batch (`nexus-dev-win`, revision `0015`)

After passing isolated `0015` verification in `nexus-dev-check` (`0014 -> 0015` upgrade + 69 Pytest tests in `94.26 s`, fresh `0001 -> 0015` initialization + PostgreSQL backup/restore of `401` assets / `171` employees / `80` undated custody allocations, 7-test Edge regression in `1.5 m`, Ruff check/format on 62 files, `tsc`, ESLint, Prettier, Vite build, and 10 Vitest unit tests), the approved reset and safe company batch import were applied to `nexus-dev-win` (`http://127.0.0.1:8081`):

- **Environment & reset boundary:** `nexus-dev-win` synthetic assets (`25`), people (`13`, including test code `212` replaced by `E212`), locations, references, test credentials (`3`), and audit rows were cleared while preserving admin `silver595` and emptying OpenBao (`available`). Original `nexus` remained untouched. `nexus-dev-win` is now a company-data acceptance environment; run all synthetic or destructive tests in isolated environments (`nexus-dev-check`).
- **Imported counts (`Apply` + idempotent replay `*_created=0` + post-restart direct SQL Pass 2 verification):**
  - **Organization & People:** `19` departments, `62` designations, `171` HR employees (`Employee Master Data_14Dec-26.xlsx`, official IDs including `E212`; `Inactive_Teramind_Employees.xlsx` kept external).
  - **Catalog & Locations:** `22` locations, `3` broad categories, `35` specific child asset types, `92` reusable models, `44` vendors, `120` procurements.
  - **Assets & Identifiers:** `401` safe individually tracked assets (`assets_failed=[]`; `UT-EL-CPU-001` reconciled cleanly; `82` `"Price Covered in CPU Price"` rows preserve `purchase_cost=None` with original cost-treatment note), `287` verified/corroborated identifiers (`218` unique non-colliding text serials + `23` Phone25-corroborated phones × 3 identifiers: `23` `IMEI 1`, `23` `IMEI 2`, `23` phone serials = `241` `serial` + `46` `imei` DB rows).
  - **Historical Custody (`0015` Option A):** `80` active undated custody allocations (`assigned_at=NULL`, `assigned_at_precision='unknown'`), split into `30` with `observed_at='2026-11-13'` and `50` with `observed_at=NULL`. Ordinary `POST /api/v1/allocations`, `/transfer`, and `/return` endpoints remain date-mandatory (`exact`).
  - **Vault & Licenses:** `0` credentials in OpenBao and PostgreSQL metadata, `0` software licenses.
  - **Performance & Roundtrip (`nexus-dev-win`):** Roundtrip export returned `401` active rows; read latency p95 measured `33.75–38.64 ms` (`assets`), `15.36–16.29 ms` (`people`), `15.13–16.78 ms` (`categories`), `14.15–14.64 ms` (`asset-models`), and `13.88–14.78 ms` (`procurements`).
- **Held & reconciled differences (not auto-imported):**
  - `4` duplicate asset-code rows (`UT-EL-MOB-060` × 2, `UT-ET-USBADP-007` × 2) and `1` `Qty = 10` adapter row (`row 408`).
  - Safe-batch identifier breakdown across `401` assets: `95` blank serial cells + `218` verified text + `11` held colliding text rows (4 collision groups) + `23` Phone25-corroborated IMEIs + `54` held numeric serials (`51` unverified 15-digit + `3` short numeric). Including `2` numeric IMEIs inside held `UT-EL-MOB-060`, whole-register numeric cells equal `79` (`23` promoted + `54` safe held + `2` duplicate-asset held).
  - Held custody: `6` exact HR matches contradicting status/`TBC` (held as pending evidence), `72` unmatched holder labels, `4` Teramind-inactive matches, and `3` organizational custody labels (`IT Custody`).
  - Held secondary/infra data: `95` `Assets_7thFloor` rows, secondary sheets (`Depreciation calc_2027`, `Shashwat_Data`, `Spine_Data`, `Monitor_tally`, `Sheet6`), `20` Sec A credentials (held until HTTPS/Vault custody), `6` Sec D software subscriptions (pending verified seat/date entitlements), `4` ISP/AMC contracts, `9` Sec B IPs, and non-asset infrastructure sheets.
- **Protected backups & recovery paths (outside Git):**
  - Pre-migration synthetic baseline: `.nexus-dev/nexus-dev-win/backups/pre-migration.pgdump`, `pre-migration-vault.tar.gz`, `pre-migration-approle.tar.gz` (restore-verified in `nexus-dev-check`).
  - Post-company-import acceptance baseline: `.nexus-dev/nexus-dev-win/backups/post-company-import.pgdump`, `post-company-import-vault.tar.gz`, `post-company-import-approle.tar.gz`.
  - Recovery steps: restore PostgreSQL custom dump via `pg_restore --clean --if-exists -U postgres -d nexus` into a stopped/clean target DB volume, restore OpenBao `/vault/file` (`-vault.tar.gz`) and `/vault/approle` (`-approle.tar.gz`) volumes before unsealing Vault, then run `alembic upgrade head` and verify `/health/ready` returns `{"status":"ok"}`.
