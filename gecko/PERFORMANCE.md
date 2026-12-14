# 14 December 2026: controlled process-budget comparison

Two sequential isolated runs used the same Minefox 0.19.0 binary, bundled signed uBlock Origin, one warm-up and two measured starts, with 20 seconds to settle. The comparison overrides only `dom.ipc.processCount.webIsolated=1` and `dom.ipc.keepProcessesAlive.privilegedabout=0`. It does not measure newer features being developed after 0.19.0, including Dark Reader. Other development work was running on the PC, and these small samples do not establish a general startup-speed change.

Memory below is summed Windows process-tree **private commitment**, not physically resident RAM. Working-set sums in the raw reports double-count shared pages. Starts use a warm filesystem cache and include the WebDriver session plus the first local page; they are not desktop cold starts.

| Fixture | 0.19 defaults | Lower per-site process budget |
| --- | ---: | ---: |
| Median idle private commitment | 435.58 MiB | 416.71 MiB |
| Idle process count | 6 | 5 |
| Thirteen same-site fixture tabs, twelve retaining 20 MiB each | 987.96 MiB | 903.60 MiB |
| Loaded process count | 9 | 5 |
| After pausing twelve background tabs | 400.00 MiB | 377.06 MiB |
| Paused process count | 6 | 5 |
| Median session/page-ready time | 2.5407 s | 2.6349 s |

The controlled idle sample used about 4.3% less private commitment, and the same-site loaded fixture about 8.5% less. This is a per-site process budget: tabs belonging to the same site can share a content process, reducing overhead and same-site parallelism. Distinct sites still require isolated processes, so these process counts are not a promise for arbitrary browsing. Desktop mode can also require GPU and other processes absent from this headless measurement.

A separate local probe verified Fission enabled, content sandbox level 9, the budget preferences applied, and successful page/script responses. Two `127.0.0.1` tabs shared one web-isolated PID while `localhost` used a different PID and remote type. Media utility/RDD isolation, extension separation and signature enforcement were not disabled.

Reproduce the two runs with `gecko/tests/benchmark_gecko.py --samples 2 --idle-seconds 20`, first with default preferences, then with `--preference dom.ipc.processCount.webIsolated=1 --preference dom.ipc.keepProcessesAlive.privilegedabout=0`. Raw reports: `qa-artifacts/performance-0.19-baseline/benchmark.json`, `qa-artifacts/performance-0.19-sitebudget/benchmark.json`, and `qa-artifacts/performance-0.19-sitebudget/isolation.json`. Generated QA profiles were separate from personal browser profiles. Final-release measurements must be repeated after any additional default extension or feature changes.

## Historical Minefox 0.16: memory controls and measured limits

Windows x64, 13 December 2026. Idle pausing now defaults to two minutes, with 1/2/5/10-minute options. The global back/forward document-cache limit defaults to two instead of Gecko's memory-derived limit (capped at eight). Users can select Automatic or Minimum memory. Existing explicit preferences are preserved. Closing tabs schedules one native memory-minimization pass after ten seconds of inactivity; this is cancellable/disableable and does not erase active page data. A single foreground tab no longer initializes the tab-saver download/session machinery each minute.

Two sequential headless runs, each with a warm-up and two measured starts, used a 20-second settling interval and signed uBlock Origin. Metrics are **Windows process-tree private committed memory**, not resident RAM. Working-set sums in the raw reports double-count shared pages.

| Fixture | Automatic cache | Two-page cache |
| --- | ---: | ---: |
| Median idle private commitment | 431.05 MiB | 444.72 MiB |
| Thirteen tabs, twelve retaining 20 MiB each | 1,105.71 MiB | 1,111.00 MiB |
| After pausing twelve background tabs | 456.55 MiB | 468.66 MiB |
| Loaded / paused process count | 9 / 6 | 9 / 6 |
| Median session/page-ready time | 4.5457 s | 5.1133 s |

Pausing saved about **58%** in this synthetic fixture. These runs do not establish lower idle memory or a startup speedup from the cache limit. Startup remains variable and is slower here than the earlier 0.15 sample. No general browsing or cold-boot speed claim is made.

A separate cacheable-history fixture navigates eight documents retaining 64 MiB each, in the order two-page / automatic / zero / automatic / two-page, within one warmed browser. It verifies actual back navigation: cached restoration works at two/automatic and is absent at zero. Results remain noisy even after native GC/CC without memory-pressure cache eviction: two-page incremental private commitment ranged from 250.95 to 741.63 MiB; automatic ranged from 576.15 to 590.48 MiB. This is insufficient to claim a stable total-memory reduction. The earlier run without GC/CC is retained as well. Fewer retained documents are a resource budget, not a guarantee that the allocator immediately returns all freed memory to Windows.

Reproduce with `gecko/tests/benchmark_gecko.py` and `gecko/tests/benchmark_history_gecko.py`. Raw reports: `qa-artifacts/performance-0.16-auto`, `performance-0.16-low`, `performance-0.16-history`, and `performance-0.16-history-gc`. The exploratory `eight_history_pages` fields in the first two reports used the non-cacheable integration fixture and a minimization pass; do not use those fields as cache evidence. The dedicated history script uses cacheable headers and avoids cache-evicting minimization during measurement.

Site isolation, sandboxing, signature verification, hardware acceleration and uBlock remain enabled. Process count is an implementation detail rather than a RAM target; desktop/GPU process counts can differ from headless measurements.

## Historical Minefox 0.15: process and memory tradeoffs

With uBlock Origin installed by default, this build is not universally lighter or faster than 0.14. Early one-second samples showed about 1 GiB private commitment, with substantial temporary allocations in the extension process. This regression is explicitly retained in the raw reports, not hidden.

The memory saver now requests Gecko's native parent/child memory minimization after startup idle time and after pausing tabs. A subsequent run with 20 seconds settling time measured 579.71 MiB median idle private commitment, 984.93 MiB with the synthetic tab fixture, and 395.21 MiB after pausing. The loaded process tree had nine processes and six after pausing. This is a headless two-sample run plus warm-up; physical desktop/GPU process counts can differ. The session/page-ready median was 2.8269 seconds, slower than 0.14 in this fixture. uBlock's filter startup has a real cost, even though it can reduce work on advertising-heavy sites; such sites were not benchmarked.

Raw reports: qa-artifacts/performance-0.15, performance-0.15-final, performance-0.15-diagnostic and performance-0.15-settled. Memory means summed private committed bytes, not physical RAM. UI/process isolation and script-blocking tradeoffs are exposed in Settings; sandbox, Fission and extension process separation stay enabled.

Historical 0.14 comparison follows. Do not treat those numbers as 0.15 results.

# Minefox 0.14 performance measurements

Windows x64, approximately 16 GiB physical memory. Both versions use Gecko 162.0. These are isolated headless local-fixture measurements, not measurements of personal browsing.

The final sequential comparison uses seven samples per version after one unreported warm-up. Profiles are separate. Startup means WebDriver session plus the first local page ready, with a warm filesystem cache. It excludes a desktop cold boot and the outer Rust launcher's lifetime.

| Measurement | 0.13 | 0.14 |
| --- | ---: | ---: |
| Median session/page readiness | 0.9352 s | 0.8657 s |
| Median idle private committed memory | 573.38 MiB | 533.32 MiB |
| Loaded fixture tabs, private committed memory | 998.81 MiB | 873.16 MiB |
| After explicitly pausing background tabs | — | 567.41 MiB |
| Process count with loaded fixture tabs | 12 | 10 |
| Process count after pausing | — | 7 |

Idle private commitment decreased by about 7.0%. The loaded-tab fixture decreased by about 12.6%. Pausing eligible tabs saved about 35.0% relative to the loaded 0.14 fixture.

The fixture has thirteen tabs, with twelve allocating 20 MiB ArrayBuffers. Selected tabs remain loaded. Memory is the sum of Windows private committed bytes over the browser process tree; it is not the same as physically resident RAM. Working-set sums are also recorded but double-count shared pages. Post-pause memory is sampled three seconds later.

Startup needs caution: an earlier comparison measured 0.8552 s versus 0.8425 s, nearly equal. The final run favors 0.14, but the variation does not establish a reliable general startup speedup. No OS-wide cache flush, true cold-start experiment, public-site benchmark or CPU/JavaScript speed claim was made.

Production changes include one preallocated content process, on-demand restoration including pinned session tabs, the launcher exiting after spawn, disabled browser ML features and preserved Mozilla optimized archive read-ahead. Tab pausing is functional and measured. Site isolation, sandboxing, JIT, WebAssembly and hardware acceleration remain enabled.

Reproduce with gecko/tests/benchmark_gecko.py. Final raw reports are qa-artifacts/performance-0.13-final/benchmark.json and qa-artifacts/performance-0.14-final/benchmark.json. Earlier comparison reports are under performance-0.13 and performance-0.14. Generated profiles remain in QA directories and are not distributed.
