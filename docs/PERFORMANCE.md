# Performance

| Metric | Budget |
| --- | --- |
| UI feedback | 100 ms |
| Read API p95 | 150 ms |
| Warm navigation | 200 ms |
| Cold load | 1.5 s |
| Initial JavaScript | 200 KB gzip |
| Scrolling | 60 FPS |

Measure a production build against PostgreSQL with 100, 1,000, and 10,000 synthetic assets. Record hardware, browser, network and cache conditions, measured concurrency, and sample count. Measure list, search, filters, and sorting separately and use query plans to investigate slow operations. Use browser timings for startup and navigation and a scroll trace for frame measurements.

## Foundation baseline

On 2026-12-14–15, the application container served the same startup JavaScript as the Vite 7.3.8 production build from the lockfile. The bundle was 256,600 bytes uncompressed and 79,758 bytes (79.76 kB) with `gzip -n -c`. The gzip count measures the artifact, independently of whether the HTTP server compresses responses.

The host was an AMD Ryzen 7 5800H with 16 logical CPUs and 14 GiB of visible memory. Verification used Node 26.14, Docker Compose 5.8.1 on rootless Podman 6.2.1, PostgreSQL 18.7, and one worker on sandboxed Chromium 158.0.8127.18 with loopback HTTP. The startup smoke test used a fresh database with revision 0001 and no assets. It checked six same-origin requests. Runtime latency, scrolling, concurrent reads, and representative asset datasets remain unmeasured.

## Authentication baseline

On 2026-12-15, the Milestone B production image served 94,939 JavaScript bytes after `gzip -n` (94.94 kB), up from the 79,758-byte Milestone A baseline and below the 200 KB budget. The browser requested the local assets from the application origin.

On the same AMD Ryzen 7 5800H host, measure a warm, persistent HTTP connection to the loopback Compose stack with one sequential client and one synthetic administrator. Each login case used 10 samples after an initial warm-up. The disposable test's login rate counter was cleared between cases to admit the samples. The authenticated session read used 50 samples. Calculations use the median for p50 and nearest rank for p95. These figures include HTTP and database work.

| Operation | Samples | p50 | p95 |
| --- | ---: | ---: | ---: |
| Successful login | 10 | 137.16 ms | 147.49 ms |
| Wrong password | 10 | 134.94 ms | 136.31 ms |
| Unknown username | 10 | 134.30 ms | 142.34 ms |
| Authenticated GET /me | 50 | 1.03 ms | 1.41 ms |

The login endpoints intentionally spend time on Argon2id. The similar ranges in this run are a regression baseline for these inputs, without a guarantee about timing distributions on other systems. Concurrent workloads and external network latency were unmeasured.

## Asset Management backend baseline

Measured on 2026-12-15 on an AMD Ryzen 7 5800H with 16 logical CPUs and 14 GiB of visible RAM. The production image ran Python 3.14 and Uvicorn with the existing SQLAlchemy pool on rootless Podman 6.2.1, Compose 5.8.1, and PostgreSQL 18.7. The benchmark used loopback HTTP, the runtime role, and a real administrator session. Reported latency includes session validation, database queries, and response transfer, through reading the last response byte.

For each dataset, a PostgreSQL seed transaction created four categories, varied manufacturer, model, status, and condition, archived every seventeenth asset, and added one serial, one item barcode, and one activity record per asset. Ran ANALYZE after seeding. Each authenticated query used limit 50, offset 0, one unmeasured warm-up, then 48 measured requests over four concurrent keep-alive clients. The selective name search returned one asset. The identifier search matched both identifier rows for the same asset and returned one item. Combined filters selected one category with available status and good condition. Sorting used ascending asset name. p95 uses nearest rank. All 720 timed requests completed with zero HTTP errors and zero timeouts.

| Assets | Query | Samples | Concurrency | Median (ms) | p95 (ms) | Errors or timeouts |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 100 | Active list | 48 | 4 | 7.99 | 19.14 | 0 |
| 100 | Name search | 48 | 4 | 6.46 | 8.98 | 0 |
| 100 | Identifier search | 48 | 4 | 6.28 | 8.28 | 0 |
| 100 | Combined filters | 48 | 4 | 6.85 | 9.53 | 0 |
| 100 | Sort by name | 48 | 4 | 8.46 | 11.88 | 0 |
| 1,000 | Active list | 48 | 4 | 8.44 | 12.04 | 0 |
| 1,000 | Name search | 48 | 4 | 10.10 | 13.04 | 0 |
| 1,000 | Identifier search | 48 | 4 | 9.75 | 13.17 | 0 |
| 1,000 | Combined filters | 48 | 4 | 8.56 | 11.59 | 0 |
| 1,000 | Sort by name | 48 | 4 | 9.37 | 11.54 | 0 |
| 10,000 | Active list | 48 | 4 | 12.07 | 14.73 | 0 |
| 10,000 | Name search | 48 | 4 | 58.63 | 62.77 | 0 |
| 10,000 | Identifier search | 48 | 4 | 54.69 | 57.30 | 0 |
| 10,000 | Combined filters | 48 | 4 | 9.65 | 12.65 | 0 |
| 10,000 | Sort by name | 48 | 4 | 16.65 | 19.47 | 0 |

The slower 10,000-asset search count was inspected with EXPLAIN (ANALYZE, BUFFERS). The correlated identifier EXISTS form reached an estimated cost of about 112,820 and triggered JIT compilation. The equivalent non-correlated membership query's estimated cost was about 1,069. In a warm plan comparison, the count took 45.01 ms with EXISTS and 22.71 ms with IN. The 10,000-asset end-to-end p95 fell from 87.65 to 62.77 ms for name search and from 71.46 to 57.30 ms for identifier search. Both measurements used the same four-client methodology. Substring search still scans candidates and should be remeasured with larger or less selective workloads. No external search service or additional search index was needed for these workloads.


## Asset workspace delivery

On 2026-12-15, measured the final production build on the same Ryzen 7 5800H host and local PostgreSQL 18.7 stack described above. The isolated data set contained 100, 1,000, or 10,000 total assets. Synthetic equipment used varied lifecycle, condition, model and archival values and had a serial number and barcode per asset. PostgreSQL ran ANALYZE after each seed step. The authenticated HTTP measurement used four persistent loopback connections, a 50-row page, a warm-up per query, and 48 timed requests per query and dataset. All 720 timed requests completed successfully, with no errors or timeouts.

| Assets | Query | Median (ms) | p95 (ms) |
| ---: | --- | ---: | ---: |
| 100 | Active list | 9.61 | 12.04 |
| 100 | Name search | 6.81 | 8.68 |
| 100 | Identifier search | 6.37 | 8.24 |
| 100 | Combined filters | 8.70 | 12.83 |
| 100 | Sort by name | 9.06 | 11.37 |
| 1,000 | Active list | 8.90 | 11.21 |
| 1,000 | Name search | 9.39 | 11.26 |
| 1,000 | Identifier search | 12.90 | 19.82 |
| 1,000 | Combined filters | 10.72 | 13.32 |
| 1,000 | Sort by name | 10.49 | 12.97 |
| 10,000 | Active list | 13.23 | 17.63 |
| 10,000 | Name search | 53.95 | 58.85 |
| 10,000 | Identifier search | 56.49 | 59.97 |
| 10,000 | Combined filters | 12.73 | 16.43 |
| 10,000 | Sort by name | 18.24 | 24.62 |


Browser timings used one sandboxed Chromium 158.0.8127.18 worker, a 1280×800 viewport, and the 10,000-asset database over loopback. Cold loads used a fresh browser context with an existing session and measured initial navigation through a rendered table and local fonts ready. Warm navigation used the asset-list link through the details activity heading. UI feedback used the Add identifier button through the first rendered input for the new row. Both UI measurements waited for two animation frames after the expected element became visible. Latencies include Playwright interaction overhead. Scrolling used a 120-frame animation-frame trace across the rendered 50-row table. The bundle size is the production JavaScript artifact with `gzip -nc`.

| Metric | Samples | Median | p95 or observed result | Budget |
| --- | ---: | ---: | ---: | ---: |
| Add identifier feedback | 10 | 60.9 ms | 61.8 ms | 100 ms |
| Warm asset navigation | 10 | 104.1 ms | 113.8 ms | 200 ms |
| Cold authenticated load | 8 | 148.5 ms | 162.4 ms | 1,500 ms |
| Initial JavaScript gzip | 1 | — | 101,868 bytes | 200,000 bytes |
| Scroll cadence | 120 frames | — | 60.0 FPS average | 60 FPS |

All measured targets passed on this host. Name and identifier substring search remained the most expensive reads. These timings cover warmed database reads over loopback, desktop Chromium, and one browser client. They do not predict wide-area deployments, lower-end clients, or larger inventories.


## V0.2 spreadsheet transfers

Measured on 2026-12-15 on the same 16-thread Ryzen 7 5800H host with about 14 GiB of visible RAM, the production Compose image, rootless Podman, Python 3.14, and PostgreSQL 18.7 over loopback. Each row below is one timed workflow using an XLSX input with real synthetic asset codes, Unicode-safe text columns, inventory fields and identifiers. The 48-column workbook exercised the maximum of 10,000 rows and 48 columns, with 12 identifiers per asset and unmapped columns filling the remaining places. The isolated database already held about 32,000 assets from earlier runs. Upload includes request transfer, ZIP safety checks, and header detection. Parse is a separate full selected-sheet read. Preview includes parsing, validation, batch lookups and durable results. Exports used a matching inventory search and were reopened to count data rows. API process RSS was sampled every 15 ms during each workflow.

| Rows | Columns | XLSX input | Upload | Parse | Preview | Create | XLSX export | CSV export | Peak API RSS |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 15 | 12 KiB | 0.05 s | 0.02 s | 0.06 s | 0.03 s | 0.47 s | 0.36 s | 105 MiB |
| 1,000 | 15 | 68 KiB | 0.21 s | 0.22 s | 0.48 s | 0.18 s | 0.78 s | 0.44 s | 113 MiB |
| 10,000 | 15 | 629 KiB | 1.72 s | 2.14 s | 4.30 s | 1.93 s | 4.78 s | 0.84 s | 183 MiB |
| 10,000 | 48 | 1,933 KiB | 5.59 s | 6.99 s | 13.77 s | 5.26 s | 6.78 s | 1.10 s | 332 MiB |


A separate 10,000-row CSV of 12,580,035 bytes was accepted in 0.25 s, just below the default 12 MiB upload limit. The checksum matched, and the source was discarded afterward. The separate 10,000-row CSV update preview took 2.02 s, and committing 10,000 approved model changes took 16.24 s. Set-based inserts cut the earlier 10,000-row create from 18.15 s to 1.93 s on this host. Scoped serial lookup originally timed out on the dense file. The final form uses bounded indexed lookups. On an EXPLAIN ANALYZE sample of 1,000 scoped keys, PostgreSQL switched from a broad index scan to the scoped unique index, and execution fell from about 1.34 s to 10.43 ms. The global identifier plan used its existing unique index and ran in 6.32 ms for 1,000 keys.

One additional authenticated client repeatedly requested a 50-row active list over keep-alive during preview, execution, and exports, with a 25 ms pause between reads. These samples include concurrent spreadsheet work on a progressively larger database.

| Workbook rows | Columns | Read samples | Read median | Read p95 |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 15 | 18 | 24.19 ms | 65.20 ms |
| 1,000 | 15 | 28 | 26.47 ms | 109.79 ms |
| 10,000 | 15 | 124 | 51.53 ms | 154.94 ms |
| 10,000 | 48 | 257 | 64.38 ms | 147.08 ms |


All measured reads returned successfully. The 15-column, 10,000-row concurrent run exceeded the 150 ms target by 4.94 ms. The database had more than 40,000 assets during that phase. With no import running and 54,305 active records, 30 sequential authenticated requests per query measured p95 of 45.46 ms for listing, 54.89 ms for combined filters, and 63.99 ms for sorting. Substring search took 331.06 ms at that size. EXPLAIN ANALYZE showed an asset-table scan and a parallel scan of identifier values, with 155.71 ms spent in the database count alone. A separate production-style test with 11,102 active records measured p95 of 11.56 ms for listing, 72.15 ms for substring search, 15.72 ms for combined filters, and 25.02 ms for sorting, using the same 30-request methodology. Substring search remains a larger-inventory bottleneck.

Sandboxed Chromium 158.0.8127.18 ran on the warmed local stack at 1280×800. Using the prior browser methodology, cold authenticated startup p95 was 190.9 ms across eight fresh contexts, warm detail navigation p95 was 115.4 ms across ten navigations, Add identifier feedback p95 was 68.0 ms across ten interactions, and scroll cadence averaged 60.0 FPS across 120 frames. One 10,000-row CSV browser run showed the validation status after 66.1 ms and displayed the first results after 865.9 ms. The job view fit the 390 px viewport without horizontal page overflow. The production JavaScript served at port 8080 measured 107,293 bytes with `gzip -nc`. The browser measurements met the local budgets.

## V0.3 credential and inventory checks

Measured on 2026-12-15 on the same Ryzen 7 5800H host with the rootless Podman production images, PostgreSQL 18.7 and OpenBao 2.7.3 over verified TLS. Credential metadata measurements used 40 warmed authenticated loopback requests per query and size, one client and a 50-record page. Synthetic rows exercised metadata only.

| Synthetic credentials | List p95 | Substring search p95 | Filter and expiry-sort p95 |
| ---: | ---: | ---: | ---: |
| 100 | 4.38 ms | 3.34 ms | 4.71 ms |
| 1,000 | 5.02 ms | 6.26 ms | 4.92 ms |
| 10,000 | 9.96 ms | 29.05 ms | 7.71 ms |

Password confirmation retained the existing Argon2id settings. Its five requests measured 139.04 ms median and 155.55 ms p95. Fifteen single-field retrievals, including TLS, authorization and the audit commit, measured 7.77 ms median and 15.40 ms p95.

At 54,305 active assets, the same synthetic substring changed from 331.06 ms p95 in the V0.2 run to 20.77 ms over 40 requests. The active list measured 33.52 ms p95. In EXPLAIN ANALYZE on that dataset, the count moved from 160.97 ms to 7.87 ms, with both trigram indexes used. The inventory text and identifier indexes occupied 5,728 KiB and 9,880 KiB. A warmed 2,000-asset write took 67.59 ms before and 110.39 ms after indexing. For 2,000 identifiers, the median of three warmed insert trials was 37.83 ms without the new identifier index and 62.66 ms with it. Write trials were isolated and rolled back.

During preview, apply and XLSX export of a new 10,000-row, 15-column workbook starting with 54,305 active assets, a concurrent client measured 146.78 ms list p95 across 104 requests without errors. The earlier V0.2 run measured 154.94 ms. This repeat met the budget under its documented conditions. The runs used different initial inventory sizes and do not isolate a causal improvement for unfiltered reads.

Sandboxed Chromium 158.0.8127.18 measured 166.6 ms cold authenticated load p95 across eight fresh contexts, 168.4 ms warm credential navigation p95 across ten interactions, and 63.1 ms edit feedback p95 across ten interactions. A 120-frame trace averaged 60.0 FPS. Production JavaScript measured 112,241 bytes with `gzip -nc`. Keyboard and automated accessibility checks passed, and the detail page fit a 390 px viewport.

## V0.4 people and allocation checks

Measured on the Ryzen 7 5800H host with 16 logical CPUs and 14.9 GiB RAM. The production images ran in rootless Podman with PostgreSQL 18.7 on loopback. The initial fixture contained 10,000 people, 50,000 assets, 100,000 closed allocations and 5,000 active allocations. Each timed read used an authenticated connection, 3 warm-ups and 40 samples at concurrency 1 with 50 records per page. No errors or timeouts occurred.

| Read | Median | p95 |
| --- | ---: | ---: |
| People directory | 16.48 ms | 18.38 ms |
| People substring search | 6.61 ms | 8.25 ms |
| Department and employment filters | 6.18 ms | 7.30 ms |
| Inventory substring search | 10.69 ms | 13.01 ms |
| Current holder by asset | 4.06 ms | 4.99 ms |
| History by person | 4.72 ms | 5.75 ms |
| Unfiltered allocation history, initial | 100.02 ms | 103.67 ms |
| Unfiltered allocation history, optimized | 40.81 ms | 42.69 ms |
| Overdue returns | 7.40 ms | 8.63 ms |

For unfiltered history, EXPLAIN ANALYZE on the same dataset reduced the SQL fetch from 87.66 ms to 29.24 ms by paginating allocations before joining display data. This required no additional index. The optimized HTTP run included the additional 50 active allocations and 1,000 people created by the concurrent-write checks. Name and department conditions still apply before pagination when needed.

A 1,000-person CSV took 33.93 ms to upload and inspect, 72.01 ms to preview and 123.64 ms to apply. Nine concurrent directory reads overlapped that write with a 37.65 ms p95. A strict 50-asset bulk assignment took 208.96 ms. Eleven overlapping directory reads during that batch measured 20.10 ms p95. Each overlap used a separate reader and writer with no errors.

Sandboxed Chromium 158.0.8127.18 measured 205.1 ms p95 for cold authenticated directory load over eight fresh contexts, 99.6 ms p95 for warm person navigation over ten interactions and 94.3 ms p95 for allocation-form feedback over ten interactions. Timings include two animation frames after the target became visible. A 120-frame scroll trace averaged 60.01 FPS. The directory fit a 390 px viewport, and the browser loaded the two self-hosted IBM Plex Mono files. These are local synthetic measurements.

The final production JavaScript bundle was 119,414 bytes using `gzip -nc`.
