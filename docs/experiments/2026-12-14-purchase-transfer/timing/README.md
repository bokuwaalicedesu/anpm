# Prices on the two original missed purchases

Both Inkling and the growing ANPM returned the correct requested amount on the identical prompt. ANPM returned just the price. Inkling named the item and explained the arithmetic. These are timings for the two routes as delivered. They do not compare generation of equal-length output.

| Request | Answer | Inkling only | ANPM only | Inkling positions, bypass / ANPM |
|---|---:|---:|---:|---:|
| X5, shirts and pins | $16.00 per shirt | 5.751 s | 3.151 ms | 308 / 0 |
| X6, hats and scarves | $10.00 per hat | 5.322 s | 3.504 ms | 293 / 0 |

## Methods

We used the original text from [the acquisition inputs](../teaching/inputs.json) and an empty conversation history. For each question we timed two ordinary Inkling-only calls with ANPM bypassed, then excluded the first. The teacher finished all four normally. Its KV cache reported zero positions reused each time. We timed from before the control call until the answer returned.

For ANPM we copied the personal checkpoints into temporary directories. We verified that the active generation 6 purchase checkpoint matched the published SHA-256 both before and after each run. The ordinary chat entry point used a new conversation each time, sharing an open memory store. We recorded six wall measurements per prompt and report the median of the last five. The first excluded calls took 119.558 ms and 4.588 ms respectively. The five warmed local requests ranged from 2.956 to 3.246 ms and 3.401 to 4.007 ms. Initialization of the temporary memory store, the desktop interface, and training time were excluded. One measured teacher response per prompt gives no estimate of variance for the bypass.

We disabled the local teacher, isolated the process in a network namespace with only loopback and audited attempted contacts. There were no service connections, fallback calls or Inkling positions on that route. A separate [offline role inspection](../evaluation/recombine/g6.grades.json) verified the counted items, unit-price owners, totals and targets. These are learned requests. Their times do not establish coverage on new language or a general latency ratio.

## Evidence and reproducibility

[Comparison and both answers](summary.json) · [Shirts, Inkling only](X5-inkling.json) · [Shirts, ANPM only](X5-offline.json) · [Hats, Inkling only](X6-inkling.json) · [Hats, ANPM only](X6-offline.json)

To regrade the saved timings, run the following in Ubuntu WSL.

```sh
cd /home/david/projects/anpm
D=docs/experiments/2026-12-14-purchase-transfer/timing
PYTHONPATH=scripts bash scripts/dev.sh run python "$D/grade_timings.py"
```

To make separate measurements with generation 6 active, copy both scripts into a new sibling directory and run measure.py once with the inkling argument, then once with offline. The runner uses the existing measurement harness from the preceding purchase study, the 10% available physical memory stop and the active Inkling control route. It refuses to overwrite the individual timing records.
