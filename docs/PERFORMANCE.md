# Performance

| Metric | Budget |
| --- | --- |
| UI feedback | 100 ms |
| Read API p95 | 150 ms |
| Warm navigation | 200 ms |
| Cold load | 1.5 s |
| Initial JavaScript | 200 KB gzip |
| Scrolling | 60 FPS |

Measure a production build against PostgreSQL with 100, 1,000, and 10,000 synthetic assets. Record hardware, browser, network and cache conditions, measured concurrency, and sample count. Measure list, search, filters, and sorting separately and use query plans to investigate slow operations. Use browser timings for startup and navigation and a scroll trace for frame measurements. Full benchmarks are scheduled for Milestone E.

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
