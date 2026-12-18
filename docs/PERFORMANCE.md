# Performance

| Metric             | Budget      |
| ------------------ | ----------- |
| UI feedback        | 100 ms      |
| Read API p95       | 150 ms      |
| Warm navigation    | 200 ms      |
| Cold load          | 1.5 s       |
| Initial JavaScript | 200 KB gzip |
| Scrolling          | 60 FPS      |

Measure a production build against PostgreSQL with 100, 1,000, and 10,000 synthetic assets. Record hardware, browser, network and cache conditions, measured concurrency, and sample count. Measure list, search, filters, and sorting separately and use query plans to investigate slow operations. Use browser timings for startup and navigation and a scroll trace for frame measurements.

## Foundation baseline

On 2026-12-14–15, the application container served the same startup JavaScript as the Vite 7.3.8 production build from the lockfile. The bundle was 256,600 bytes uncompressed and 79,758 bytes (79.76 kB) with `gzip -n -c`. The gzip count measures the artifact, independently of whether the HTTP server compresses responses.

The host was an AMD Ryzen 7 5800H with 16 logical CPUs and 14 GiB of visible memory. Verification used Node 26.14, Docker Compose 5.8.1 on rootless Podman 6.2.1, PostgreSQL 18.7, and one worker on sandboxed Chromium 158.0.8127.18 with loopback HTTP. The startup smoke test used a fresh database with revision 0001 and no assets. It checked six same-origin requests. Runtime latency, scrolling, concurrent reads, and representative asset datasets remain unmeasured.

## Authentication baseline

On 2026-12-15, the Milestone B production image served 94,939 JavaScript bytes after `gzip -n` (94.94 kB), up from the 79,758-byte Milestone A baseline and below the 200 KB budget. The browser requested the local assets from the application origin.

On the same AMD Ryzen 7 5800H host, measure a warm, persistent HTTP connection to the loopback Compose stack with one sequential client and one synthetic administrator. Each login case used 10 samples after an initial warm-up. The disposable test's login rate counter was cleared between cases to admit the samples. The authenticated session read used 50 samples. Calculations use the median for p50 and nearest rank for p95. These figures include HTTP and database work.

| Operation             | Samples |       p50 |       p95 |
| --------------------- | ------: | --------: | --------: |
| Successful login      |      10 | 137.16 ms | 147.49 ms |
| Wrong password        |      10 | 134.94 ms | 136.31 ms |
| Unknown username      |      10 | 134.30 ms | 142.34 ms |
| Authenticated GET /me |      50 |   1.03 ms |   1.41 ms |

The login endpoints intentionally spend time on Argon2id. The similar ranges in this run are a regression baseline for these inputs, without a guarantee about timing distributions on other systems. Concurrent workloads and external network latency were unmeasured.

## Asset Management backend baseline

Measured on 2026-12-15 on an AMD Ryzen 7 5800H with 16 logical CPUs and 14 GiB of visible RAM. The production image ran Python 3.14 and Uvicorn with the existing SQLAlchemy pool on rootless Podman 6.2.1, Compose 5.8.1, and PostgreSQL 18.7. The benchmark used loopback HTTP, the runtime role, and a real administrator session. Reported latency includes session validation, database queries, and response transfer, through reading the last response byte.

For each dataset, a PostgreSQL seed transaction created four categories, varied manufacturer, model, status, and condition, archived every seventeenth asset, and added one serial, one item barcode, and one activity record per asset. Ran ANALYZE after seeding. Each authenticated query used limit 50, offset 0, one unmeasured warm-up, then 48 measured requests over four concurrent keep-alive clients. The selective name search returned one asset. The identifier search matched both identifier rows for the same asset and returned one item. Combined filters selected one category with available status and good condition. Sorting used ascending asset name. p95 uses nearest rank. All 720 timed requests completed with zero HTTP errors and zero timeouts.

| Assets | Query             | Samples | Concurrency | Median (ms) | p95 (ms) | Errors or timeouts |
| -----: | ----------------- | ------: | ----------: | ----------: | -------: | -----------------: |
|    100 | Active list       |      48 |           4 |        7.99 |    19.14 |                  0 |
|    100 | Name search       |      48 |           4 |        6.46 |     8.98 |                  0 |
|    100 | Identifier search |      48 |           4 |        6.28 |     8.28 |                  0 |
|    100 | Combined filters  |      48 |           4 |        6.85 |     9.53 |                  0 |
|    100 | Sort by name      |      48 |           4 |        8.46 |    11.88 |                  0 |
|  1,000 | Active list       |      48 |           4 |        8.44 |    12.04 |                  0 |
|  1,000 | Name search       |      48 |           4 |       10.10 |    13.04 |                  0 |
|  1,000 | Identifier search |      48 |           4 |        9.75 |    13.17 |                  0 |
|  1,000 | Combined filters  |      48 |           4 |        8.56 |    11.59 |                  0 |
|  1,000 | Sort by name      |      48 |           4 |        9.37 |    11.54 |                  0 |
| 10,000 | Active list       |      48 |           4 |       12.07 |    14.73 |                  0 |
| 10,000 | Name search       |      48 |           4 |       58.63 |    62.77 |                  0 |
| 10,000 | Identifier search |      48 |           4 |       54.69 |    57.30 |                  0 |
| 10,000 | Combined filters  |      48 |           4 |        9.65 |    12.65 |                  0 |
| 10,000 | Sort by name      |      48 |           4 |       16.65 |    19.47 |                  0 |

The slower 10,000-asset search count was inspected with EXPLAIN (ANALYZE, BUFFERS). The correlated identifier EXISTS form reached an estimated cost of about 112,820 and triggered JIT compilation. The equivalent non-correlated membership query's estimated cost was about 1,069. In a warm plan comparison, the count took 45.01 ms with EXISTS and 22.71 ms with IN. The 10,000-asset end-to-end p95 fell from 87.65 to 62.77 ms for name search and from 71.46 to 57.30 ms for identifier search. Both measurements used the same four-client methodology. Substring search still scans candidates and should be remeasured with larger or less selective workloads. No external search service or additional search index was needed for these workloads.

## Asset workspace delivery

On 2026-12-15, measured the final production build on the same Ryzen 7 5800H host and local PostgreSQL 18.7 stack described above. The isolated data set contained 100, 1,000, or 10,000 total assets. Synthetic equipment used varied lifecycle, condition, model and archival values and had a serial number and barcode per asset. PostgreSQL ran ANALYZE after each seed step. The authenticated HTTP measurement used four persistent loopback connections, a 50-row page, a warm-up per query, and 48 timed requests per query and dataset. All 720 timed requests completed successfully, with no errors or timeouts.

| Assets | Query             | Median (ms) | p95 (ms) |
| -----: | ----------------- | ----------: | -------: |
|    100 | Active list       |        9.61 |    12.04 |
|    100 | Name search       |        6.81 |     8.68 |
|    100 | Identifier search |        6.37 |     8.24 |
|    100 | Combined filters  |        8.70 |    12.83 |
|    100 | Sort by name      |        9.06 |    11.37 |
|  1,000 | Active list       |        8.90 |    11.21 |
|  1,000 | Name search       |        9.39 |    11.26 |
|  1,000 | Identifier search |       12.90 |    19.82 |
|  1,000 | Combined filters  |       10.72 |    13.32 |
|  1,000 | Sort by name      |       10.49 |    12.97 |
| 10,000 | Active list       |       13.23 |    17.63 |
| 10,000 | Name search       |       53.95 |    58.85 |
| 10,000 | Identifier search |       56.49 |    59.97 |
| 10,000 | Combined filters  |       12.73 |    16.43 |
| 10,000 | Sort by name      |       18.24 |    24.62 |

Browser timings used one sandboxed Chromium 158.0.8127.18 worker, a 1280×800 viewport, and the 10,000-asset database over loopback. Cold loads used a fresh browser context with an existing session and measured initial navigation through a rendered table and local fonts ready. Warm navigation used the asset-list link through the details activity heading. UI feedback used the Add identifier button through the first rendered input for the new row. Both UI measurements waited for two animation frames after the expected element became visible. Latencies include Playwright interaction overhead. Scrolling used a 120-frame animation-frame trace across the rendered 50-row table. The bundle size is the production JavaScript artifact with `gzip -nc`.

| Metric                  |    Samples |   Median | p95 or observed result |        Budget |
| ----------------------- | ---------: | -------: | ---------------------: | ------------: |
| Add identifier feedback |         10 |  60.9 ms |                61.8 ms |        100 ms |
| Warm asset navigation   |         10 | 104.1 ms |               113.8 ms |        200 ms |
| Cold authenticated load |          8 | 148.5 ms |               162.4 ms |      1,500 ms |
| Initial JavaScript gzip |          1 |        — |          101,868 bytes | 200,000 bytes |
| Scroll cadence          | 120 frames |        — |       60.0 FPS average |        60 FPS |

All measured targets passed on this host. Name and identifier substring search remained the most expensive reads. These timings cover warmed database reads over loopback, desktop Chromium, and one browser client. They do not predict wide-area deployments, lower-end clients, or larger inventories.

## V0.2 spreadsheet transfers

Measured on 2026-12-15 on the same 16-thread Ryzen 7 5800H host with about 14 GiB of visible RAM, the production Compose image, rootless Podman, Python 3.14, and PostgreSQL 18.7 over loopback. Each row below is one timed workflow using an XLSX input with real synthetic asset codes, Unicode-safe text columns, inventory fields and identifiers. The 48-column workbook exercised the maximum of 10,000 rows and 48 columns, with 12 identifiers per asset and unmapped columns filling the remaining places. The isolated database already held about 32,000 assets from earlier runs. Upload includes request transfer, ZIP safety checks, and header detection. Parse is a separate full selected-sheet read. Preview includes parsing, validation, batch lookups and durable results. Exports used a matching inventory search and were reopened to count data rows. API process RSS was sampled every 15 ms during each workflow.

|   Rows | Columns | XLSX input | Upload |  Parse | Preview | Create | XLSX export | CSV export | Peak API RSS |
| -----: | ------: | ---------: | -----: | -----: | ------: | -----: | ----------: | ---------: | -----------: |
|    100 |      15 |     12 KiB | 0.05 s | 0.02 s |  0.06 s | 0.03 s |      0.47 s |     0.36 s |      105 MiB |
|  1,000 |      15 |     68 KiB | 0.21 s | 0.22 s |  0.48 s | 0.18 s |      0.78 s |     0.44 s |      113 MiB |
| 10,000 |      15 |    629 KiB | 1.72 s | 2.14 s |  4.30 s | 1.93 s |      4.78 s |     0.84 s |      183 MiB |
| 10,000 |      48 |  1,933 KiB | 5.59 s | 6.99 s | 13.77 s | 5.26 s |      6.78 s |     1.10 s |      332 MiB |

A separate 10,000-row CSV of 12,580,035 bytes was accepted in 0.25 s, just below the default 12 MiB upload limit. The checksum matched, and the source was discarded afterward. The separate 10,000-row CSV update preview took 2.02 s, and committing 10,000 approved model changes took 16.24 s. Set-based inserts cut the earlier 10,000-row create from 18.15 s to 1.93 s on this host. Scoped serial lookup originally timed out on the dense file. The final form uses bounded indexed lookups. On an EXPLAIN ANALYZE sample of 1,000 scoped keys, PostgreSQL switched from a broad index scan to the scoped unique index, and execution fell from about 1.34 s to 10.43 ms. The global identifier plan used its existing unique index and ran in 6.32 ms for 1,000 keys.

One additional authenticated client repeatedly requested a 50-row active list over keep-alive during preview, execution, and exports, with a 25 ms pause between reads. These samples include concurrent spreadsheet work on a progressively larger database.

| Workbook rows | Columns | Read samples | Read median |  Read p95 |
| ------------: | ------: | -----------: | ----------: | --------: |
|           100 |      15 |           18 |    24.19 ms |  65.20 ms |
|         1,000 |      15 |           28 |    26.47 ms | 109.79 ms |
|        10,000 |      15 |          124 |    51.53 ms | 154.94 ms |
|        10,000 |      48 |          257 |    64.38 ms | 147.08 ms |

All measured reads returned successfully. The 15-column, 10,000-row concurrent run exceeded the 150 ms target by 4.94 ms. The database had more than 40,000 assets during that phase. With no import running and 54,305 active records, 30 sequential authenticated requests per query measured p95 of 45.46 ms for listing, 54.89 ms for combined filters, and 63.99 ms for sorting. Substring search took 331.06 ms at that size. EXPLAIN ANALYZE showed an asset-table scan and a parallel scan of identifier values, with 155.71 ms spent in the database count alone. A separate production-style test with 11,102 active records measured p95 of 11.56 ms for listing, 72.15 ms for substring search, 15.72 ms for combined filters, and 25.02 ms for sorting, using the same 30-request methodology. Substring search remains a larger-inventory bottleneck.

Sandboxed Chromium 158.0.8127.18 ran on the warmed local stack at 1280×800. Using the prior browser methodology, cold authenticated startup p95 was 190.9 ms across eight fresh contexts, warm detail navigation p95 was 115.4 ms across ten navigations, Add identifier feedback p95 was 68.0 ms across ten interactions, and scroll cadence averaged 60.0 FPS across 120 frames. One 10,000-row CSV browser run showed the validation status after 66.1 ms and displayed the first results after 865.9 ms. The job view fit the 390 px viewport without horizontal page overflow. The production JavaScript served at port 8080 measured 107,293 bytes with `gzip -nc`. The browser measurements met the local budgets.

## V0.3 credential and inventory checks

Measured on 2026-12-15 on the same Ryzen 7 5800H host with the rootless Podman production images, PostgreSQL 18.7 and OpenBao 2.7.3 over verified TLS. Credential metadata measurements used 40 warmed authenticated loopback requests per query and size, one client and a 50-record page. Synthetic rows exercised metadata only.

| Synthetic credentials | List p95 | Substring search p95 | Filter and expiry-sort p95 |
| --------------------: | -------: | -------------------: | -------------------------: |
|                   100 |  4.38 ms |              3.34 ms |                    4.71 ms |
|                 1,000 |  5.02 ms |              6.26 ms |                    4.92 ms |
|                10,000 |  9.96 ms |             29.05 ms |                    7.71 ms |

Password confirmation retained the existing Argon2id settings. Its five requests measured 139.04 ms median and 155.55 ms p95. Fifteen single-field retrievals, including TLS, authorization and the audit commit, measured 7.77 ms median and 15.40 ms p95.

At 54,305 active assets, the same synthetic substring changed from 331.06 ms p95 in the V0.2 run to 20.77 ms over 40 requests. The active list measured 33.52 ms p95. In EXPLAIN ANALYZE on that dataset, the count moved from 160.97 ms to 7.87 ms, with both trigram indexes used. The inventory text and identifier indexes occupied 5,728 KiB and 9,880 KiB. A warmed 2,000-asset write took 67.59 ms before and 110.39 ms after indexing. For 2,000 identifiers, the median of three warmed insert trials was 37.83 ms without the new identifier index and 62.66 ms with it. Write trials were isolated and rolled back.

During preview, apply and XLSX export of a new 10,000-row, 15-column workbook starting with 54,305 active assets, a concurrent client measured 146.78 ms list p95 across 104 requests without errors. The earlier V0.2 run measured 154.94 ms. This repeat met the budget under its documented conditions. The runs used different initial inventory sizes and do not isolate a causal improvement for unfiltered reads.

Sandboxed Chromium 158.0.8127.18 measured 166.6 ms cold authenticated load p95 across eight fresh contexts, 168.4 ms warm credential navigation p95 across ten interactions, and 63.1 ms edit feedback p95 across ten interactions. A 120-frame trace averaged 60.0 FPS. Production JavaScript measured 112,241 bytes with `gzip -nc`. Keyboard and automated accessibility checks passed, and the detail page fit a 390 px viewport.

## V0.4 people and allocation checks

Measured on the Ryzen 7 5800H host with 16 logical CPUs and 14.9 GiB RAM. The production images ran in rootless Podman with PostgreSQL 18.7 on loopback. The initial fixture contained 10,000 people, 50,000 assets, 100,000 closed allocations and 5,000 active allocations. Each timed read used an authenticated connection, 3 warm-ups and 40 samples at concurrency 1 with 50 records per page. No errors or timeouts occurred.

| Read                                     |    Median |       p95 |
| ---------------------------------------- | --------: | --------: |
| People directory                         |  16.48 ms |  18.38 ms |
| People substring search                  |   6.61 ms |   8.25 ms |
| Department and employment filters        |   6.18 ms |   7.30 ms |
| Inventory substring search               |  10.69 ms |  13.01 ms |
| Current holder by asset                  |   4.06 ms |   4.99 ms |
| History by person                        |   4.72 ms |   5.75 ms |
| Unfiltered allocation history, initial   | 100.02 ms | 103.67 ms |
| Unfiltered allocation history, optimized |  40.81 ms |  42.69 ms |
| Overdue returns                          |   7.40 ms |   8.63 ms |

For unfiltered history, EXPLAIN ANALYZE on the same dataset reduced the SQL fetch from 87.66 ms to 29.24 ms by paginating allocations before joining display data. This required no additional index. The optimized HTTP run included the additional 50 active allocations and 1,000 people created by the concurrent-write checks. Name and department conditions still apply before pagination when needed.

A 1,000-person CSV took 33.93 ms to upload and inspect, 72.01 ms to preview and 123.64 ms to apply. Nine concurrent directory reads overlapped that write with a 37.65 ms p95. A strict 50-asset bulk assignment took 208.96 ms. Eleven overlapping directory reads during that batch measured 20.10 ms p95. Each overlap used a separate reader and writer with no errors.

Sandboxed Chromium 158.0.8127.18 measured 205.1 ms p95 for cold authenticated directory load over eight fresh contexts, 99.6 ms p95 for warm person navigation over ten interactions and 94.3 ms p95 for allocation-form feedback over ten interactions. Timings include two animation frames after the target became visible. A 120-frame scroll trace averaged 60.01 FPS. The directory fit a 390 px viewport, and the browser loaded the two self-hosted IBM Plex Mono files. These are local synthetic measurements.

The final production JavaScript bundle was 119,414 bytes using `gzip -nc`.

## V0.5 Windows verification

Measured on Windows 11 build 26300 with an AMD Ryzen 5 3500U, eight logical CPUs and about 10.7 GB of host RAM. Docker Desktop's WSL2 Linux engine had eight CPUs and about 5.1 GB RAM available. The production image used PostgreSQL 18.7, local loopback HTTP and a synthetic administrator. The dedicated benchmark project held exactly 100, 1,000 and 10,000 synthetic records in sequence. It included 20% quantity records plus individual records with identifiers, archived states, built-in specifications and populated configurable fields. PostgreSQL ran `ANALYZE` after each seed step.

Each inventory query was warmed once on each of four persistent authenticated connections. The following p95 values use 48 timed samples per query and size, including response transfer. All 720 requests succeeded.

| Inventory query   | 100 assets | 1,000 assets | 10,000 assets |
| ----------------- | ---------: | -----------: | ------------: |
| Active list       |   59.14 ms |     54.39 ms |     142.33 ms |
| Name search       |   39.91 ms |     39.91 ms |      71.26 ms |
| Identifier search |   58.71 ms |     45.35 ms |      67.51 ms |
| Combined filters  |   53.39 ms |     53.98 ms |      77.62 ms |
| Sort by name      |   53.21 ms |     63.55 ms |      80.85 ms |

The initial JavaScript artifact measured 122,721 bytes using `gzip -nc`, below the 200 KB budget. The V0.4 figure above used the previous Linux host. The two hosts differ, so absolute latency changes across the milestones cannot isolate the effect of the code changes.

Browser runs used sandboxed Edge Chromium 159.0.4402.55, a 1280 × 800 viewport and the 10,000-asset database. Cold timings used eight fresh browser contexts with a saved session per run and waited for the inventory table and fonts. Warm timings used ten inventory-to-detail navigations. Feedback used ten Playwright Add identifier clicks and waited for the first input and two animation frames.

| Metric                              | First run |    Repeat |   Budget |
| ----------------------------------- | --------: | --------: | -------: |
| Cold authenticated load p95         |  779.0 ms |  702.0 ms | 1,500 ms |
| Warm detail navigation p95          |  118.7 ms |  119.2 ms |   200 ms |
| Playwright interaction feedback p95 |  112.1 ms |  148.8 ms |   100 ms |
| Scroll cadence, 120 frame intervals | 56.37 FPS | 59.94 FPS |   60 FPS |

The feedback harness exceeded budget on both runs. A separate in-browser timing started at click dispatch and waited for the input and the same two animation frames. Its p95 was 29.7 ms over 12 samples. That isolates the measured application response from browser automation overhead. The repeat scroll result was 59.94 FPS in three traces, with no frame interval over 25 ms. The first scroll miss and the slight repeat shortfall remain recorded. These measurements provide a Windows baseline under the stated local conditions.

## V0.6 Windows verification

The V0.5 repeat used the same 10,000-record benchmark stack and sandboxed Edge Chromium 159.0.4402.55. Cold load p95 was 1,033.7 ms, warm detail navigation was 140.1 ms, and Playwright interaction timing was 148.6 ms. Direct browser click-to-render p95 was 36.7 ms. Scroll traces measured 59.95, 59.94 and 59.94 FPS with no frame interval over 25 ms. The earlier V0.5 results above remain part of the measurement record.

The first V0.6 browser run used the same 1280 × 800 viewport and started with 10,000 assets. Parallel builds, integration tests and container restarts were active on the Windows host. Cold load p95 was 14,847.3 ms, warm navigation was 484.7 ms and Playwright interaction timing was 405.3 ms. Direct browser click-to-render p95 was 26.7 ms. The three scroll traces were 59.93, 59.94 and 59.84 FPS with no frame over 25 ms. The host reported about 0.9 GiB free RAM and several active containers each consuming more than one CPU core. The measured browser budgets missed under these contended conditions. Direct input latency and frame traces identify which parts of the measurement were affected.

The workbook workload used three selected synthetic XLSX worksheets per run with eight columns and an excluded informational worksheet. Upload includes bounded workbook validation and header detection. Mapping is the sum of reading the three worksheet headers and generating suggestions. A separate authenticated client requested the first 50 inventory rows during the measured phases. The initial inventory contained 10,000 records and accumulated each workload's additions.

| Selected rows | XLSX bytes | Upload and headers | Mapping | Preview |   Apply |   Concurrent read p95 |
| ------------: | ---------: | -----------------: | ------: | ------: | ------: | --------------------: |
|           100 |     10,806 |             1.29 s |  4.34 s |  0.81 s |  1.52 s | 3,753.7 ms (19 reads) |
|         1,000 |     42,487 |             4.98 s |  1.38 s | 12.90 s |  8.73 s |   609.4 ms (69 reads) |
|        10,000 |    357,045 |             9.24 s |  0.28 s | 65.09 s | 54.35 s |  495.9 ms (428 reads) |

All selected rows were created in these runs. A second 100-row request disconnected after transmitting confirmation. Its status was complete before replay, and replay returned the saved result with exactly 100 matching asset codes. The initial attempt to time imports failed when the harness reused an expired keep-alive socket after generating a fixture. The reported run opens a new connection before each upload. Other local verification jobs overlapped this run. Every measured concurrent read p95 exceeded the 150 ms budget under these conditions. The production JavaScript artifact measured 125,451 bytes using `gzip -nc`.

A quieter browser repeat stopped both test stacks and started with the now larger 21,200-asset benchmark database. Cold load p95 fell to 2,489.3 ms, warm navigation to 299.4 ms and Playwright feedback to 326.5 ms. All three still exceeded their budgets. Direct browser click-to-render p95 was 32.1 ms. All three scroll traces measured 59.94 FPS with no interval over 25 ms. The change in dataset size and host contention limits direct comparison with V0.5.

In a quieter 10,000-row workbook repeat, upload and header detection took 4.78 s, mapping took 0.33 s, preview took 26.29 s and apply took 29.76 s. Concurrent inventory reads measured 496.0 ms p95 across 231 requests, above the 150 ms budget.

After the import, with 31,200 assets and no overlapping workbook processing, 40 sequential authenticated reads measured 62.9 ms p95 over Windows loopback. Another 40 measured 56.2 ms p95 inside the Linux application container. PostgreSQL took 15.8 ms to count 30,612 active assets on cached pages. The largest measured read delay occurred during concurrent import processing. Attribution to a particular application or database stage is still open.

## V0.6.1 Windows stabilization

The comparable import runs started from the same 31,200-asset synthetic snapshot on Windows 11 and Docker Desktop WSL2, with eight logical CPUs and 4.78 GiB allotted to the Linux engine. The workload used the same three selected sheets, eight columns, 10,000 new assets and one excluded instructions sheet. One independent Windows loopback client requested the first 50 active assets throughout upload, mapping, preview and confirmation, waiting 25 ms between responses. Test workloads and browser timings were scheduled separately from the measured imports.

| Build                                          | Upload | Mapping | Preview | Strict apply | Reads | Read median | Read p95 | Read maximum |
| ---------------------------------------------- | -----: | ------: | ------: | -----------: | ----: | ----------: | -------: | -----------: |
| V0.6 reproduced                                | 2.52 s |  0.50 s | 11.33 s |      10.58 s |   134 |    133.7 ms | 267.1 ms |     461.2 ms |
| Intermediate, native sort and larger batches   | 2.85 s |  0.99 s | 12.20 s |       9.46 s |   166 |    112.4 ms | 240.6 ms |     627.8 ms |
| Intermediate, mapping work precomputed         | 2.81 s |  0.40 s | 11.36 s |       9.84 s |   163 |     85.6 ms | 248.8 ms |     537.6 ms |
| V0.6.1, one statement for page and exact total | 3.66 s |  0.57 s | 11.44 s |       9.19 s |   170 |     94.7 ms | 236.8 ms |     579.3 ms |

Against the reproduced baseline, execution improved 13%, concurrent median fell 29% and concurrent p95 fell 11%. Preview was effectively flat and the worst observed read increased. The historical 26.29 s preview, 29.76 s apply and 496 ms read p95 above remain part of the record. They are not the denominator for the comparable result. The final read p95 was 215.5 ms during preview and 241.2 ms during apply. Both exceed 150 ms. The preview summary was 2,536 bytes and confirmation was 2,573 bytes. The preview row API returns 30 rows by default, capped at 100 per request.

The query plan showed that `NULLS LAST` on the non-null `updated_at` caused a sequential scan and top-N sort before pagination. On the 41,200-asset diagnostic database the old page plan took 46.19 ms. A matching index probe without that null-order clause took 0.24 ms for the first 50 codes and IDs, excluding the serial lookup. The serial subquery used the slot index for 50 rows. Exact totals still scan qualifying records. The list now retrieves the exact total and rows in one statement. Nullable sort columns keep their existing null order.

Separate rollback-only profiling recorded 16 SQL calls totaling 0.36 s in 20.94 s of instrumented preview validation. XLSX row decoding accounted for 10.54 s and mapped-value unpacking for 1.55 s. Normalization, asset and identifier matches were already batched. Category definitions load by worksheet, and employee and location labels are matched in batches when supplied. The plain-device fixture measures neither stock receipt lookups nor custody writes. Reconciliation groups candidate identities with dictionaries and did not surface as a preview hot spot. Staging used 27 SQL calls totaling 0.70 s. The profile includes instrumentation overhead and is separate from the end-to-end timings.

Original confirmation issued 290 SQL calls on the profiled fixture, with 6.53 s in SQL calls and 10.68 s elapsed. The new strict path issued 41 calls. The second profile ran alongside regression verification and its wall time is not comparable to the first. The strict path reuses the locked category definitions, batches 1,000 ordinary creates at a time, and links successful row results as it clears staged values. Strict failures still roll back the whole transaction. Valid-row imports retain their savepoints and row-level fallbacks. Stock and custody still use their existing audited write services.

The browser ran sandboxed Edge 159.0.4402.55 at 1280 × 800. Each run used eight authenticated cold loads including fonts, ten warm asset navigations, ten Playwright form interactions, twelve in-browser click-to-render measurements, and three scroll traces of 120 frame intervals each. With these sample counts p95 equals the observed maximum for each latency measure. The baseline and first optimized run started with 31,200 assets. The final browser repeat ran after the workbook import with 41,200 assets.

| Browser measure                         | Baseline median / p95 | First optimized median / p95 | Final repeat median / p95 |   Target |
| --------------------------------------- | --------------------: | ---------------------------: | ------------------------: | -------: |
| Cold load including fonts               |      764.8 / 957.8 ms |             619.9 / 897.5 ms |          796.3 / 865.8 ms | 1,500 ms |
| Warm detail navigation                  |      144.0 / 174.6 ms |             141.9 / 163.7 ms |          134.8 / 144.8 ms |   200 ms |
| Playwright interaction                  |       81.9 / 117.1 ms |              93.5 / 240.1 ms |          104.5 / 139.9 ms |   100 ms |
| In-browser click through rendered input |        23.8 / 32.8 ms |               18.8 / 34.8 ms |            11.5 / 17.9 ms |   100 ms |

Scroll cadence was 59.99–60.00 FPS on the baseline and first optimized runs. The final traces were 59.50, 59.99 and 59.99 FPS, including one 33.4 ms frame. The browser trace showed the session request followed by parallel inventory and category requests. Spreadsheet code now loads with its routes. The initial bundle fell from 125,451 to 118,552 gzip bytes. Repeated detail visits used the existing short inventory cache duration for details and activity. Their 20 repeat requests fell to zero in the first optimized trace and one in the final trace. The custody and credential queries retained their own freshness behavior. Automation timing still misses the interaction target even though measured in-browser feedback is under budget.

In a separate diagnostic on the larger accumulated inventory, both Windows and a second client inside the Linux application container read during the same 10,000-row import. Windows measured 129.9 ms median, 246.3 ms p95 and 731.2 ms maximum over 165 reads. Linux measured 109.4 ms median, 254.3 ms p95 and 599.4 ms maximum over 178 reads. Half-second PostgreSQL samples showed up to four application connections, three active connections, no observed lock waits or blocked sessions, and a longest observed transaction of 13.04 s. The configured pool size was five with two overflow connections. One sample recorded the app using 100.54% of a core, PostgreSQL using 57.19% of a core and the app holding 130.9 MiB. The app cgroup reported no CPU quota or memory pressure. These observations show the read tail inside Linux as well as on Windows. They do not establish host resource contention or connection saturation as the cause.

The 100- and 1,000-row verification runs overlapped regression jobs on the accumulated inventory. Preview and apply took 1.15 s and 0.63 s for 100 rows, and 7.72 s and 2.94 s for 1,000 rows. Read median, p95 and maximum were 189.0, 300.7 and 300.7 ms over 13 reads at 100 rows, and 222.2, 342.5 and 571.2 ms over 50 reads at 1,000 rows. A separate 100-row confirmation disconnected after sending the request, completed before replay, and returned the saved result with exactly 100 matching asset codes.

### Final V0.6.1 investigation

The Windows benchmark used the same synthetic 31,200-asset PostgreSQL snapshot at the start of each arm, the same three selected sheets and eight columns, and one authenticated loopback reader. Each arm ran sizes in order and accumulated its own inserts. For each size, the reader fetched 50 active assets 32 times with no importer, then used the same endpoint during preview and confirmation, waiting 25 ms after each concurrent response. A request spanning a stage boundary was counted where it started. Upload and mapping completed before the measured concurrent preview and confirmation. Test jobs were kept outside the comparison window.

A separate instrumented run used CPython 3.14 with the GIL enabled, one Uvicorn process and the default 5 ms thread switch interval. The process had three or four threads at the sampled response boundaries. The table reports milliseconds and excludes time before ASGI entry.

| Workbook rows and stage | ASGI wall | Handler thread CPU | Whole-process CPU | XLSX decode wall / CPU | DB cursor wall | Response serialization | Process RSS |
| ----------------------- | --------: | -----------------: | ----------------: | ---------------------: | -------------: | ---------------------: | ----------: |
| 100 preview             |       489 |                401 |               471 |                66 / 66 |             64 |                    1.5 |     113 MiB |
| 100 apply               |       357 |                111 |               218 |                      — |            256 |                    2.5 |     113 MiB |
| 1,000 preview           |     1,187 |                909 |             1,067 |              440 / 413 |            184 |                    1.1 |     117 MiB |
| 1,000 apply             |       934 |                300 |               530 |                      — |            602 |                    8.6 |     121 MiB |
| 10,000 preview          |    13,700 |             11,316 |            13,224 |          6,357 / 5,679 |          1,461 |                    1.4 |     154 MiB |
| 10,000 apply            |    10,364 |              3,647 |             5,636 |                      — |          6,884 |                    1.6 |     154 MiB |

The 10,000-row baseline preview used about 97% of one CPU core across the application process. Most of that CPU time was on the request worker. The XLSX decoder accounted for half of that worker's CPU time. Header inspection samples at most 12 nonblank rows per selected sheet, while the main preview traverses each selected sheet to validate it. Cached formula mode remains opt-in and uses a second workbook stream so that formulas without cached values retain the existing error behavior. The measured fixture used the normal single-stream path. SQL matching was already batched. Confirmation used staged rows and did no XLSX decoding.

During the instrumented large preview, read p95 was 235.7 ms across 76 requests. Dispatch-to-worker p95 was 14.9 ms, database cursor wall p95 was 99.1 ms, ASGI wall p95 was 206.2 ms and the p95 outside ASGI through client completion was 44.2 ms. During apply, the corresponding numbers were 246.6, 7.0, 114.1, 225.8 and 49.2 ms across 85 requests. These component percentiles are independent. Cursor wall includes driver scheduling and response delivery as well as database execution. The import responses themselves serialized in about 1.5 ms. The app cgroup had no CPU quota, no throttling events, and no memory high-limit or OOM events.

The single-process scheduler experiment retained the same API, decoder, database pool, import concurrency limits and transaction boundaries. At 1 ms the two 10,000-row preview read p95s were 112.5 and 82.1 ms, and apply read p95s were 157.4 and 163.0 ms. The 0.5 ms trial measured 58.8 and 76.4 ms during preview, and 132.0 and 153.0 ms during apply. Returning to the 5 ms control gave 237.6 ms for preview and 160.3 ms for apply even though ordinary reads were 26.2 ms p95. This supports application thread competition during preview. It does not attribute confirmation latency exclusively to the GIL.

The container entry point now uses the verified 0.5 ms interval. The tables show the range across three default-interval controls and two repetitions of the shipped image. Latencies are milliseconds and throughput is completed reads per second. Small workbook phases completed too quickly to collect many reads, so their p95 is usually the observed maximum.

| Build and rows | Read phase | Samples per run |      Median |         p95 |       Maximum |   Reads/s |
| -------------- | ---------- | --------------: | ----------: | ----------: | ------------: | --------: |
| 5 ms, 100      | Ordinary   |              32 |   27.9–42.8 |   37.6–97.6 |    43.7–113.7 | 21.5–35.1 |
|                | Preview    |               3 |   56.1–87.6 |  91.7–303.8 |    91.7–303.8 |   6.1–9.2 |
|                | Apply      |             2–3 |   41.4–56.3 |   44.1–65.2 |     44.1–65.2 | 10.3–14.9 |
| 0.5 ms, 100    | Ordinary   |              32 |   22.2–26.7 |   25.2–31.9 |     44.1–45.6 | 36.2–43.7 |
|                | Preview    |             3–4 |   33.1–38.7 |  43.8–148.6 |    43.8–148.6 | 11.7–14.3 |
|                | Apply      |             1–2 |   25.3–39.6 |   25.3–46.9 |     25.3–46.9 | 10.1–21.2 |
| 5 ms, 1,000    | Ordinary   |              32 |   23.3–39.8 |   28.5–52.1 |     38.8–57.4 | 24.2–41.9 |
|                | Preview    |             7–9 |   83.9–96.1 | 136.0–169.3 |   136.0–169.3 |   7.9–8.6 |
|                | Apply      |             7–8 |   27.7–45.1 | 177.2–200.0 |   177.2–200.0 |  9.4–11.9 |
| 0.5 ms, 1,000  | Ordinary   |              32 |   22.5–26.0 |   25.2–35.7 |     28.5–41.5 | 36.8–44.2 |
|                | Preview    |           13–16 |   41.6–58.6 |   66.4–84.3 |     66.4–84.3 | 11.3–14.4 |
|                | Apply      |               7 |   29.0–29.9 |  54.4–142.7 |    54.4–142.7 | 12.8–14.0 |
| 5 ms, 10,000   | Ordinary   |              32 |   23.0–39.5 |   26.2–48.3 |     27.7–50.3 | 24.6–42.9 |
|                | Preview    |           51–74 | 121.6–139.7 | 206.8–237.6 |   243.8–596.5 |   5.8–6.9 |
|                | Apply      |           62–84 |   29.4–60.4 | 160.3–242.8 | 341.9–1,007.6 |  7.5–11.1 |
| 0.5 ms, 10,000 | Ordinary   |              32 |   23.1–28.4 |   26.7–51.1 |     28.2–55.8 | 32.0–43.0 |
|                | Preview    |          95–100 |   45.4–48.3 |   62.0–67.6 |   158.6–281.4 | 12.1–12.5 |
|                | Apply      |           60–69 |   29.4–35.8 | 150.7–155.2 |   234.2–253.1 | 11.6–11.7 |

| Workbook rows |      5 ms preview / apply | Shipped preview / apply |
| ------------- | ------------------------: | ----------------------: |
| 100           |   0.33–0.49 / 0.19–0.20 s | 0.21–0.34 / 0.09–0.10 s |
| 1,000         |   0.81–1.05 / 0.59–0.80 s | 0.90–1.41 / 0.50–0.55 s |
| 10,000        | 7.34–12.51 / 5.57–10.98 s | 7.87–8.01 / 5.16–5.90 s |

The shipped image sustained about 1,250–1,270 workbook rows/s in the large preview and 1,690–1,940 rows/s during confirmation. The counterbalanced control was faster at previewing one workbook, so the consistent benefit is read responsiveness during preview. Large confirmation still narrowly misses the 150 ms read target. The shipped benchmark cgroup recorded zero throttle events and 177 MiB peak memory, including the synthetic file generator.

The final sandboxed Edge run measured 622.7 ms cold-load p95 over eight runs and 116.6 ms warm-navigation p95 over ten. Direct click-to-render p95 was 31.9 ms over twelve samples. Playwright interaction p95 was 154.2 ms over ten samples. Each of three 120-interval scroll traces had 16.7 ms median, 16.8 ms p95 and 16.9 ms maximum, with no interval above 25 ms.

A separate instrumented 0.5 ms run recorded 7.67 s ASGI wall, 7.44 s process CPU and 151 MiB resident memory for preview. Decoding took 3.15 s wall and 2.74 s thread CPU. Apply took 5.64 s ASGI wall, 2.97 s process CPU and 156 MiB resident memory. Its cursor wall totaled 3.75 s. Read p95 was 54.9 ms in preview (98 reads) and 149.0 ms in apply (68 reads). During apply, read dispatch p95 was 2.2 ms, cursor wall p95 was 42.5 ms, ASGI p95 was 125.2 ms and outside-ASGI p95 was 50.7 ms. A standalone streaming decode of an equivalent 10,000-row workbook took 2.54 s CPU and grew resident memory from 28.4 to 29.1 MiB. The independent ZIP and XML safety pass took 1.22 s CPU. These are decoder-only measurements with no validation, database or HTTP work.

V0.6.1 was accepted with a narrow exception for 10,000-row concurrent confirmation reads. The shipped runs measured 150.7–155.2 ms p95 against the 150 ms target. The exception applies to the measured stress workload. V0.6.2 proceeds with inventory reconciliation.

## V0.7 software license management

The production image ran on Docker Desktop's Linux engine with PostgreSQL 18 on the isolated `nexus-dev-win` network. The Windows client used loopback HTTP to upload metadata-only synthetic CSVs. Workloads inserted 100, 1,000 and 10,000 entitlements in sequence. The disposable database already held 1,104 entitlements before the first batched run. Ordinary and filtered read p95s each use 32 sequential requests for the first 50 rows. During preview and confirmation, one additional client requested the first page with a 25 ms pause after each response. Small phases yielded one or two samples, so those values are indicative.

### Before SQL pagination

| New entitlements | Total after confirmation | Preview | Strict confirmation | Ordinary read p95 | Filtered read p95 | During preview p95 | During confirmation p95 |
| ---------------: | -----------------------: | ------: | ------------------: | ----------------: | ----------------: | -----------------: | ----------------------: |
|              100 |                    1,204 |   83 ms |               86 ms |          265.9 ms |           61.1 ms |  194.3 ms (1 read) |       143.3 ms (1 read) |
|            1,000 |                    2,204 |  406 ms |              271 ms |          469.3 ms |           49.6 ms | 341.1 ms (2 reads) |      207.9 ms (2 reads) |
|           10,000 |                   12,204 |  3.91 s |              2.49 s |        1,969.1 ms |          174.8 ms | 846.6 ms (7 reads) |      561.3 ms (6 reads) |

The first implementation applied entitlements and audit events row by row. The first 100 and 1,000 confirmations took 0.95 s and 8.64 s, and the 10,000-row confirmation returned HTTP 503. Batched confirmation retained the existing import replay and rollback semantics and completed the maximum-size file. A diagnostic `EXPLAIN ANALYZE` at 12,204 rows measured 0.91 ms for a page query with a SQL limit and 5.90 ms for the exact total. A probe from inside the app container then showed that the HTTP query omitted the SQL limit: it sent 6.56 MB for a request that specified 50 rows, at 6,462.2 ms p95. The catalog, entitlement, assignment and activity queries now apply the requested limits and offsets.

### With SQL pagination

The repeat added the same three workloads to a disposable database that already held 12,204 licenses.

| New entitlements | Total after confirmation | Preview | Strict confirmation | Ordinary read p95 | Filtered read p95 | During preview p95 | During confirmation p95 |
| ---------------: | -----------------------: | ------: | ------------------: | ----------------: | ----------------: | -----------------: | ----------------------: |
|              100 |                   12,304 |  123 ms |              129 ms |           27.3 ms |          161.7 ms |  113.4 ms (1 read) |       44.7 ms (2 reads) |
|            1,000 |                   13,304 |  323 ms |              246 ms |           54.1 ms |          159.5 ms |  51.4 ms (5 reads) |       28.2 ms (5 reads) |
|           10,000 |                   23,304 |  2.56 s |              2.48 s |           78.7 ms |          419.1 ms | 63.3 ms (33 reads) |      61.3 ms (35 reads) |

Sandboxed Edge 159.0.4402.55 on Windows at 1280 × 800 measured an authenticated, cache-disabled license list cold-load p95 of 1,595.9 ms over eight navigations, including font loading. That exceeded the 1,500 ms target. Playwright-inclusive warm detail and return navigation p95s were 111.2 and 112.2 ms over ten repetitions each. A 120-frame scroll trace measured 16.8 ms p95.

### Search follow-up

At 23,306 licenses, the old filtered count took 109.9 ms in PostgreSQL. Matching catalog text once per product reduced that count plan to 52.7 ms. The application also reused the filtered result to count and page matches in a single query. In a follow-up run with 32 sequential requests for each query, the unfiltered first page measured 32.0 ms p95, a reference substring matching 200 rows measured 69.5 ms, and a catalog search matching 23,300 rows measured 145.9 ms. Each response carried 50 rows in approximately 26–27 KB. All three reads met the 150 ms budget in this run.

The production build reports 119.27 KB gzip for the shared initial JavaScript and 1.55 KB for the lazy-loaded Licenses list. These are below the 200 KB initial JavaScript budget.

## V0.7.1 allocation and workflow consolidation

Measured on 2026-12-18 on the Windows Docker Desktop Linux engine (`nexus-dev-check`, PostgreSQL 18, revision `0013`) over loopback HTTP (`127.0.0.1:8083`) with four concurrent authenticated clients, 12 measured requests per client after one warm-up (48 samples per query and dataset). Synthetic data included individual workstations/peripherals with physical locations, active allocations, and 20% quantity stock records, with `ANALYZE` run after each seed step.

The initial run with connected `category_name`, `location_name`, and active `holder_*` joins evaluated the `inventory_filter` predicate twice (`count(*)` and `LEFT JOIN LATERAL`), producing 165.14 ms p95 on 10,000-asset `Name search`. Materializing matching `assets.id` rows once in a `filtered` CTE when `q` is supplied cut search evaluation to once per request:

| Assets | Query                        | Median (ms) | p95 (ms) |
| -----: | ---------------------------- | ----------: | -------: |
|    100 | Active list                  |       43.33 |    52.96 |
|    100 | Name search                  |       34.07 |    43.63 |
|    100 | Identifier search            |       34.57 |    45.19 |
|    100 | Selector search (`limit=25`) |       34.77 |    43.84 |
|    100 | Combined filter              |       37.62 |    47.82 |
|    100 | Sort by name                 |       59.99 |    91.33 |
|  1,000 | Active list                  |       42.87 |    55.25 |
|  1,000 | Name search                  |       33.89 |    50.95 |
|  1,000 | Identifier search            |       32.91 |    44.60 |
|  1,000 | Selector search (`limit=25`) |       34.44 |    40.95 |
|  1,000 | Combined filter              |       41.45 |    51.08 |
|  1,000 | Sort by name                 |       44.22 |    69.47 |
| 10,000 | Active list                  |       42.72 |    51.02 |
| 10,000 | Name search                  |       83.29 |   102.90 |
| 10,000 | Identifier search            |       66.95 |    84.88 |
| 10,000 | Selector search (`limit=25`) |       72.56 |   100.29 |
| 10,000 | Combined filter              |       46.49 |    62.97 |
| 10,000 | Sort by name                 |       62.17 |    84.90 |

All measured read queries met the 150 ms p95 budget. The initial JavaScript served by `nexus-dev-win` (`http://127.0.0.1:8081`) measured 122,292 bytes with `gzip -n`, below the 200 KB budget.

## V0.7.2 hierarchical classification, reusable models and procurement

Measured on 2026-12-18 on the Windows Docker Desktop Linux engine (`nexus-dev-check`, PostgreSQL 18, revision `0014`) over loopback HTTP (`127.0.0.1:8083`). Each tier seeded hierarchical categories (`Bench Electronics` -> `Bench Workstations`), a reusable catalog model (`OptiPlex 3060`), vendor/procurement records, and 100, 1,000, and 10,000 synthetic assets sequentially with `ANALYZE assets` after each step (25 sequential reads per endpoint and 5 registrations per tier). Initial served JavaScript measured `124.85 KB` with gzip compression (budget ≤ 200 KB).

| Assets | Assets list p95 | Parent subtree filter p95 | Categories load p95 | Model search p95 | Procurement search p95 | Asset register (`POST /assets`) p95 |
| -----: | --------------: | ------------------------: | ------------------: | ---------------: | ---------------------: | ----------------------------------: |
|    100 |        44.89 ms |                  61.25 ms |            16.59 ms |         16.30 ms |               15.69 ms |                            73.31 ms |
|  1,000 |        37.44 ms |                  44.00 ms |            13.07 ms |         11.87 ms |               12.68 ms |                            63.95 ms |
| 10,000 |        38.67 ms |                  39.50 ms |            13.28 ms |         12.40 ms |               12.96 ms |                            28.98 ms |
