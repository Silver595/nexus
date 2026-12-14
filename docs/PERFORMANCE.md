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
