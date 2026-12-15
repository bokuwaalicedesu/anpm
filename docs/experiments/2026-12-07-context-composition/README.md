# When one ANPM context calls another

An oven reader and a retail offer can now supply an input to a separately stored numerical pathway. In ANPM we call the validated, typed connection into the receiving pathway a **dendrite**. Reading the temperature from a picture and interpreting who holds a coupon are different jobs. Once the caller has established those facts, the existing conversion or percentage graph can do the arithmetic.

## One request, from evidence to answer

For “What is the oven setting in Fahrenheit?”, the oven pathway runs its stored image-load and OCR nodes. A supplied adapter checks the caption, reads one unambiguous value with a unit and selects the registered unit conversion. On the measured 205 °C request the Celsius input node received 205. Its existing child graph scaled by 9/5, added 32 and rendered **401 °F**. Changing to a Fahrenheit image called a different child that subtracts 32 before scaling by 5/9. Inkling supplied the reverse equation and its expression in the available opcode set. The connector and permitted output port are engineered interfaces. A failed read can still consume OCR time before the request reaches Inkling. [Oven methods, real pixel inputs and timing pairs](oven/README.md)

For “The notebook costs $40. With a coupon, the notebook is 15% off. I have a coupon. What is the final price of the notebook?”, the retail parent established the priced item, intended item, offer membership and evidence of possession. It supplied the numerical base and rate to the admitted remaining-price graph, which returned **$34**. Changing the holder to the buyer's brother stopped this call. That guard deferred at language binding. It has yet to learn a general model of possession. [Paired desktop traces](phrasing/controls.json)

## What changed with training

| Test | Eligible | Earlier scope | New scope with teacher evidence | Second pass on wording |
|---|---:|---:|---:|---:|
| Prior scope questions, now development | 10 | 4 | 10 | 10 |
| First new panel, then used to develop the second pass | 9 | 1 | 4 | 9 |
| Independent panel for the second pass | 9 | — | 3 | 5 |
| Separate replication | 5 | — | 3 | 3 |

Counts show eligible questions that actually returned the correct graph answer. Both new policies deferred all nine guards on the independent second panel and all five on the replication. On that independent panel the earlier wording-only comparator got five eligible answers right and applied four discounts incorrectly. The revised parent matched its eligible coverage and avoided those four wrong calls. Four eligible requests on that panel and two on the replication still fell back. The scoped policy also deferred all 15 eligible prompts across two older general-percentage panels. Those prompts include tasks outside this checkout contract. [First independent audit](retail/independent-findings.md) · [Second-pass scores and per-case reasons](phrasing/evaluation.json) · [Publication checks and wording-only comparison](phrasing/publication.json)

Fourteen cache-disabled teacher calls consumed 10,152 positions. Twelve receipts passed independent checks. Two had a correct final price but misidentified which item was explicitly excluded. In an ablation on the first new panel, keeping the new parser while removing the new teacher contrasts reduced correct serves from four to two. Both recovered serves involved a storewide offer with a different item excepted. The second pass expanded the hand-authored clause reader and used zero additional training positions. Its improvement tests language binding to existing learned evidence. This study did not extract transformer activations or learn the complete grammar from demonstrations. [Acquisition environment](retail/identity.json) · [Qualification and methods](retail/learner-method.md)

## Local timings and persistence

| Matched request | Inkling alone | Desktop ANPM enabled | Executed route |
|---|---:|---:|---|
| Notebook, buyer holds the coupon | 8.074 s | 22.645 ms | ANPM only, 0 Inkling positions |
| Notebook, brother holds the coupon | 20.948 s | 20.317 s | ANPM → Inkling, 1,201 positions |
| Oven, 205 °C → 401 °F | 4.92 s | 178 ms | ANPM + local OCR, 0 Inkling positions |
| Oven, 356 °F → 180 °C | 4.64 s | 177 ms | ANPM + local OCR, 0 Inkling positions |

The original brother-coupon pair reached the 1,024-token generation budget on both arms with no visible answer. Its times measure a real fallback attempt. With the original prompt, the increased budget alone yielded an unjustified discount. After deferral, giving Inkling a conditional-answer instruction produced both prices correctly on the unchanged prompt, in 11.28 seconds for the desktop fallback. [Budget and instruction controls](phrasing/fallback-retry.json) These are single matched wall-clock observations. Across 51 subsequent full desktop calls the notebook hit median was 0.475 ms. A separate instrumented oven hit spent 166 ms in OCR and roughly 12 µs across the four temperature nodes. Across the whole 12-case oven panel only two of five numerical requests completed inside ANPM. All seven guard cases deferred. Across all hits and fallbacks the measured Inkling position count declined from 4,723 to 4,342. These counters measure evaluated positions, a proxy for neural work. They do not count GPU operations or other computation. [Retail timings](phrasing/controls.json) · [Oven timings](oven/evaluation.json) · [Independent perception audit](oven/perception-audit.json)

The ten existing numerical pathways were retained. The reverse temperature graph raised the warmed numerical store to eleven pathways and from 8,168 to 9,208 resident bytes. Scope evidence occupies 1,574 packed bytes on disk. Dendrites have separate checksummed binary records with compact contract references. Their serialized sizes and the numerical store’s resident-memory measure are different quantities. Neither accounts for the whole Python process. On a hit inference reads the published policy and numerical graph. Only qualification and publication write these policy checkpoints. [Oven memory and restart evidence](oven/publication.json) · [Retail checkpoint decision](phrasing/publication.json)

## Reproduction and inspection

Use the native WSLg application in the Linux checkout. Open **Memory → Persistent ANPM → 3D** for the registered relationships. **Experiments → 8 · Shared context roots** holds both studies. The first describes the new evidence and the image connection. The second isolates the change in wording. Its paired timings include a real teacher fallback.

```bash
cd ~/projects/anpm
bash scripts/dev.sh run python scripts/path_desktop.py --page Memory
bash scripts/dev.sh run python scripts/evaluate-context-retail.py audit
bash scripts/dev.sh run env PYTHONPATH=scripts python -m unittest discover -s tests
```

The retail audit rechecks the frozen decisions against the original graph checkpoints. The first scores are preserved in each study’s evaluation file. The transfer fixtures were fixed before candidate evaluation. The two positive images in the independent caption variation both deferred. One had correctly transcribed digits beneath a shorter caption. The other had unreadable OCR digits. A follow-up should vary caption and digit contrast independently. [Protocol](protocol.md) · [Sealed transfer images and prompts](../../../benchmarks/context-roots/transfer-v1.json)
