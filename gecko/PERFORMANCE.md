# Minefox 0.15: process and memory tradeoffs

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
