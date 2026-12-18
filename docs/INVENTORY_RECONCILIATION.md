# V0.6.2 inventory reconciliation

Reviewed local copies of `UpThink_Asset_Status.xlsx` and `UpThink_Asset_Status_Final_27_Phones.xlsx` on Windows. The source files were opened read-only. A masked derivative preserved sheet layout, code collisions, serial cell types, missing values and quantities for the isolated previews. Counts in this report describe those workbook versions.

## Worksheet disposition

| Worksheet | Source record count | Distinct codes or identifiers | Proposed use |
| --- | ---: | ---: | --- |
| Fixed_Assets_Final_23-Feb-26, original | 406 inventory rows | 404 normalized asset codes | Candidate register. Hold conflicting codes, numeric serials and the quantity row for review. |
| Fixed_Assets_Final_23-Feb-26, phone variant | 406 inventory rows | Same 404 normalized codes | Comparison copy. Shared business columns agree by code across versions. Review the added audit columns as enrichment. |
| Assets_7thFloor, both versions | 95 nonblank rows after the header | No asset code column | Location and quantity evidence. Identify overlaps with the register before creating any stock. |
| Depreciation calc_2027, both versions | 437 nonblank rows after the header | 398 code entries, 396 distinct, 378 shared with the register | Accounting history. Exclude from inventory creation. |
| Shashwat_Data, both versions, hidden | 681 nonblank rows after the header | 679 entries, 678 distinct in its labeled code column | Accounting and matching evidence. Keep outside the import selection. |
| Spine_Data, both versions, hidden | 2,572 nonblank rows after the header | 2,033 entries, 810 distinct in its labeled code column | Historical reference. Keep outside the import selection. |
| Monitor_tally and Sheet6, both versions, hidden | 11 and 37 populated rows including any labels | Unverified | Hold as working notes or references until their purpose is confirmed. |
| Mobile Audit, phone variant | 32 nonblank rows below the header, including notes | 27 populated code cells, 24 distinct, one exact normalized-code overlap with the register | Verify audit links using evidence. There are 23 distinct numeric master-row pointers in register range. A pointer alone cannot establish identity. |

Counts use the asset-code cells below row 2, trimmed and lowercased. Row 1 has title text in column B and row 2 has the code label. Neither is a business record. The verified 406 rows and 404 codes differ from the earlier reported 407 and 405. The reviewed files have one register each. Their common columns agree across the two versions, but that agreement also repeats both conflicts within each register. The number of physical assets remains unverified.

## Conflicts and holds

- Each register has two duplicate-code groups and no exact duplicate business records **within** that register. Rows **195 and 196**, and **373 and 375**, disagree on asset name, serial, purchase date, invoice, cost, vendor and holder. The second group also disagrees on location. Resolve each group against primary records before selecting a row or issuing another code.
- Each register has 97 blank serial cells and 79 serial cells stored as numbers without a supported zero-padding format. The numeric cells require authoritative text or an explicit decision to leave an identifier absent. A value displayed in Excel may have lost leading zeros. A vendor is not automatically the manufacturer needed for scoped serial matching.
- There are 405 single-unit rows and one ten-unit row at row **408**. Keep that row out of the individual asset mapping. Review whether it represents interchangeable stock, ten individually tracked units or a summary. The floor worksheet has 88 numeric quantities, 61 above one, and seven rows with missing or nonnumeric quantities. Its counts may overlap the main register.
- The two category columns have 35 and three distinct values respectively. Use the more specific category as a crosswalk input and retain the broader label where useful. Approve category consolidation and tracking mode by source group.
- The register has 402 populated location cells spanning 22 normalized labels and 167 populated holder cells spanning 105. Match locations and people against an authorized reference list and review ambiguous matches. Holder text alone is insufficient to create dated custody. The source currency, price semantics and authoritative lifecycle rules also require review. Warranty expiry is blank in all counted rows.
- The phone variant adds 23 rows with populated phone IMEI and serial fields and 23 with a condition value. Box identifiers, free-text findings, notes and check dates need explicit treatment. Use audit evidence to link phones before considering an update. Keep purchaser and holder information out of lifecycle labels and keep findings outside the ordinary inventory import until their handling is approved.

## Draft mapping

| Source | Proposed destination or decision |
| --- | --- |
| Asset code, name, purchase date, warranty expiry | Existing typed asset fields. Preserve source text for codes. Leave blanks blank. |
| Asset Seriel Number and phone identifiers | Existing serial and IMEI slots after text, format, checksum and identity review. Keep box identifiers separate. |
| Asset Category and Category | Approved category crosswalk. The preview used a synthetic category and a `source_type` text field. Review whether a broader grouping field is needed. |
| Ownership, invoice and vendor | Suggested optional text fields `source_ownership`, `invoice_number` and `purchase_vendor` if approved. Preserve invoice formatting. |
| Qty, Purchase Cost (Excl. GST) | Leave quantity-held rows for tracking review. Map cost only with verified currency and cost meaning. No default currency was inferred. |
| Location and With Person | Existing Location and People references after match review. Change custody only with a verified assignment date. |
| Asset Curret Status, Condition and audit notes | Review lifecycle and physical condition separately. Retain source evidence in the restricted workbook and approve any new field before mapping. |

## Isolated preview results

The synthetic presets saved and matched are **V062 sanitized Register 9925100** and **V062 sanitized Comparison 9925100** in the isolated `nexus-dev-v06` project. They retain column positions and exclusions for their respective layouts. Their category UUID and review settings are local to this test, and their layouts omit mappings that require a business decision.

| Sanitized preview | Rows | Proposed creates | Proposed updates | Conflicts | Invalid |
| --- | ---: | ---: | ---: | ---: | ---: |
| Register and comparison | 812 | 0 | 0 | 654 | 158 |
| Register alone against an unmatched fixture | 406 | 325 | 0 | 2 | 79 |
| Register alone with one synthetic matching asset | 406 | 324 | 1 | 2 | 79 |
| Repeated preview with the same match | 406 | 324 | 1 | 2 | 79 |

Upload took 497 ms, the two-sheet preview took 953 ms, and the single-sheet previews took 267–302 ms on the local isolated stack. These are elapsed request timings from one sequence. The shape-only preview excluded quantity and relationship columns, so its create counts include the row held for quantity review. They are not proposed company changes. The two conflict outcomes in the single-sheet preview are rows that reached matching. Validation can classify a colliding row as invalid first, so the source conflict counts above govern reconciliation. The staged preview was discarded without confirmation.

Four existing PostgreSQL-backed workbook tests passed on a separate synthetic project in 13.08 s. They cover duplicate review and preset reuse, confirmed stock quantities and replay, location and custody assignment, formula cache approval, strict rollback and XLSX/CSV round trips. Company stock totals and relationships were left for source review.

Company creates, updates, stock balances and custody changes remain unapproved. The company reconciliation needs an authoritative inventory baseline, approved crosswalks and decisions for the held rows. The historical sheets and duplicated register must remain outside company inventory creation.

## Final review

### Proposed source of record

Use the original workbook's `Fixed_Assets_Final_23-Feb-26` as the provisional base register. Columns B–P agree row for row across all 406 records. Both local files lack embedded core document properties, so an authoring time or official revision could not be established. The phone variant has a later December 10, 2026 file timestamp and a later worksheet archive-entry timestamp. Its added audit columns contain 23 checks dated December 10, 2026. Use the later workbook as comparison and for approved phone enrichment. Its newer timestamp records a distinct file version and provides no evidence of a wider inventory revision. The inventory owner still needs to approve this priority.

### Separate previews and final counts

Two independent jobs selected one sheet each. Both used the same mappings and existing synthetic asset. Rows 195, 196, 373, 375 and 408 were then explicitly held in each job. Neither job was confirmed.

| Scope | Create | Update | Unchanged | Conflict | Invalid | Excluded |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier combined 812-row preview | 0 | 0 | 0 | 654 | 158 | 0 |
| Original alone, as mapped | 324 | 1 | 0 | 2 | 79 | 0 |
| Phone variant alone, as mapped | 324 | 1 | 0 | 2 | 79 | 0 |
| Original alone, measured preview with all five holds | 323 | 1 | 0 | 0 | 77 | 5 |
| Phone variant alone, measured preview with all five holds | 323 | 1 | 0 | 0 | 77 | 5 |
| Proposed disposition of the 406 primary rows, using sandbox match counts | 323 | 1 | 0 | 4 | 77 | 1 |
| Secondary register disposition for inventory creation | 0 | 0 | 0 | 0 | 0 | 406 |

The combined conflicts include 650 cross-register repeat rows outside the two genuine conflict groups and four eligible rows from those groups. Two more rows per source belong to those same groups but failed serial validation first. The final disposition gives the genuine conflicts priority, so all four primary conflict rows appear exactly once. The single update is a synthetic match. The remaining 324 candidate rows need a comparison with an authorized destination inventory snapshot before any company create, update or unchanged totals can be approved. Single-sheet previews took 278–378 ms.

### Repeated code decisions

| Source locator in both registers | Fields that differ | Approval needed |
| --- | --- | --- |
| Rows 195 and 196, same code in column B | Asset name, purchase date, invoice, serial, purchase cost, vendor and holder | Inspect the physical tag and purchase or custody evidence. Choose the correct row if they describe one item, or identify the second item's approved code if they describe two. |
| Rows 373 and 375, same code in column B | Asset name, purchase date, invoice, serial, purchase cost, vendor, location and holder | Verify both location records and physical identifiers before choosing a row or assigning a separate code. |

The private approval workbook lists both full asset codes and the two source values for each of the 15 differing fields.

### Numeric identifiers and the ten-unit entry

The 158 validation outcomes represent the same 79 numeric cells in the two registers. The raw worksheet XML stores each as a nonnegative exact integer of at most 15 digits, with Excel's General format. Each can be transcribed as the exact stored decimal digits. That transcription cannot establish which characters were on the original label before Excel stored it as a number.

| Unique numeric cells | Source evidence | Proposed treatment |
| ---: | --- | --- |
| 23 | The stored digits exactly equal the text in the later phone audit's IMEI 1 column, pass the IMEI checksum, and differ from the separately recorded phone serial. | Confirm the physical asset link. Then map the corroborated digits to IMEI 1 and consider the audit serial as separate enrichment. |
| 53 | Exactly 15 digits and a valid IMEI checksum, with no corresponding audit confirmation in the register. | Keep the stored digits as evidence. Verify the identifier type and the device before mapping. |
| 3 | Exact stored integers of 8, 13 and 14 digits, with no independent confirmation of original identifier text. | Verify the source label or leave the identifier unresolved. Never add zeroes. |

All 79 rows retain their measured invalid outcome when the numeric cells are mapped directly to serial. The proposed typed corrections are review decisions, so no importer change is needed.

Row 408 describes ten HDMI-to-VGA adapter converters on one line with one location and absent individual serials and custody. **Provisional choice: one location-scoped quantity record for ten interchangeable units**, subject to a physical count, matching the location, checking for individual tags and ruling out overlap with the floor sheet. There was no direct VGA name match in the floor sheet. If inspection finds individual tags or different custody, inventory each unit by its verified identity. Keep row 408 excluded pending that decision.

### Location and employee approval

The private approval workbook contains a **Locations** table with 22 unresolved labels covering 402 populated cells, and an **Employee references** table with 105 labels covering 167 populated cells. Each lists its original label, frequency, source row numbers, proposed target, decision and reviewer note. Proposed targets are blank until reviewers match against an authorized destination list. Four location cells and 239 holder cells are blank. Once a holder maps to an approved person, a verified assignment date is still required before creating custody.
