# What did the C++ arena change?

Three previously admitted Inkling equations calculated a price increase, purchase discount and amount lost for $87 at 12.5%. The shared intermediate was $10.875. Running the increase first let the other two pathways reuse that value and eliminated four of eight arithmetic operations. All four arms reproduced the exact rational results, intermediate values and expected transfer identities.

## Measured latency

| Three calculations, producer first | Independent median | Linked median | Independent p95 | Linked p95 |
|---|---:|---:|---:|---:|
| Python reference, complete numerical request | 162.583 µs | 292.630 µs | 278.211 µs | 410.176 µs |
| Prepared C++ plan through Python, decoded trace | 32.776 µs | 34.795 µs | 58.438 µs | 63.520 µs |
| Inside the native evaluator, including native trace writes | 174.8 ns | 116.5 ns | 199.9 ns | 122.5 ns |

The native evaluator reduced its own execution time by 33% when it reused the intermediate. Through the Python binding the linked request took about 2.0 µs longer than the independent C++ request. The connected C++ binding was **8.4× faster** than the previous connected Python request. Both the implementation language and the amount of work done during preparation changed. The experiment cannot assign a share of the gain to cache locality or allocation layout. None of these arms invoked Inkling. [All samples, graph identities and traces](timings.json)

The desktop cross-check ran the two independent 200-litre questions using the public numerical desktop evaluator. With the checked link active, both implementations answered **20 litres** and **220 litres** in user order, with one observed transfer. Warm median time was **409.983 µs** in Python and **335.290 µs** through C++. This includes binding the questions, checking current admissions, scheduling, preparing the result text and producing the visit trace. GUI drawing falls outside the timer. Retiring the link in the temporary store prevented the warmed native desktop plan from using it on the next request. Rediscovery restored the same connection. [Desktop trace and revocation result](timings.json)

The donor-last workload ran eight operations with both plans. Changing the base, rate or unit blocked transfer. A pair with the same numerical product but different inputs also computed independently. Every changed-input workload was checked against the formula implied by the task as well as the existing reference executor.

## Preparation and memory

Loading the shared library and creating the first empty arena took 1.055 ms. Adding the three verified graph records took 198.6 µs. Preparing the donor-first plan took 74.2 µs without links and 152.0 µs with both links. These are single setup observations. The Python graph validation code had already performed discovery.

The initial arena reported 120 bytes. With all 17 node occurrences loaded, it reported **261 used and 1,472 reserved bytes**. The independent plan reported 296 reserved bytes and the two-link plan reported 328. Both plans referenced the same arena. These native totals exclude Python objects, decoder and request scratch, allocator overhead, teaching evidence and disk checkpoints. All 17 node occurrences remain available to execute independently. The benchmark purged zero nodes and measures no persistent memory saving.

## Measurement and reproduction

WSL2 with Ubuntu 20.04, kernel 6.6.87.2, Intel Core i5-14400F, g++ 13.1.0, C++20, release build with -O3, Python 3.12.16. The process was pinned to logical CPU 2. Four arm orders were balanced over 400 observations per arm and scenario after 24 warm-ups. The internal C++ figures summarize 25 blocks of 1,024 complete requests each and exclude Python argument conversion and result materialization. The p95 for that row is the p95 of block means. The other rows use individual requests. The native input domain uses checked 64-bit rationals. The selected teacher graphs, captured adapter source hashes, release library hash and observed host load accompany the samples. These measurements describe one machine and workload. [Frozen protocol](protocol.md)

```bash
cd ~/projects/anpm
bash scripts/dev.sh check
bash scripts/dev.sh run python scripts/bench-native-arena.py --cpu 2 --out /tmp/anpm-arena-repeat.json
bash scripts/dev.sh run python scripts/path_desktop.py --page Experiments
```

Select **10 · Native numerical arena → How much does a prepared C++ dendrite cost?** to view the latency pairs, the checked routes, and the retained memory measurements.

A later change appended the memory inspector’s resident-byte observer to the Python wrapper. The archived wrapper exactly matches the SHA-256 saved with the timing run. The final release library matches the measured binary byte for byte. [Timed wrapper](timed-wrapper.py) · [Build verification](source-verification.json)

The normal desktop entry also ran the personal 200-litre pair with a newly prepared plan and a warm plan. Both returned 20 and 220 litres, transferred the same 20-litre intermediate and used zero Inkling positions. All 19 inspected persistent files retained their checksums. [Personal-store trace and resident capacity](desktop-live.json)

Verification passed 237 Python tests and all five CTests in both configurations. [Python suite](unittest.log) · [Release](ctest-release.log) · [Address and undefined-behaviour sanitizers](ctest-sanitize.log)
