# Eight purchase questions released for coaching

The reserve panel scored zero local answers in the previous experiment. Only after that evaluation, the eight eligible texts became new foreground observations. The acquisition worker received the original prompt text without the reference prices or operand assignments. All eight went to Inkling through the ordinary request entry. The pricing program already existed. This stage asks whether a teacher can bind an unfamiliar purchase to the program. Subsequent independent wording tests measure transfer.

The recorded source questions initially yielded four qualified lessons. The four remaining cases exposed different failures.

| Case | Original source and measured result | Initial qualification | Final conditions passed |
| --- | --- | --- | ---: |
| RP01 | Pan price given, rack price $7.00 | Qualified | 5 |
| RP02 | Lemons at 60 cents each, melon price $4.00 | One dollar sign failed the eligibility check | 7 |
| RP03 | Saucer price given, cup price $3.25 | The tutor quoted the requested cup instead of the declaration of three cups | 5 |
| RP04 | Paint at $9 a tin, brush price $5.00 | The quantity declaration and the priced container needed separate anchors | 9 |
| RP05 | Three pies and three loaves, pie price $5.00 | A single price-owner quote contained both instances of “three” | 7 |
| RP06 | Washer price given, bolt price $1.50 | Qualified | 5 |
| RP07 | Button price given, price of one spool of thread $2.80 | The existing occurrence repair corrected an ownership reversal | 5 |
| RP08 | Cap price given, belt price $6.00 | Qualified | 5 |

## What changed in automatic acquisition

The worker can now bind a USD amount to its complete literal unit. Changing 20 cents to $20 in the same example changed the required answer from $9.92 to $2.00. An incomplete numerical quotation cannot borrow a unit from elsewhere in the question.

A broad or misplaced inventory quotation triggers another read of the specific occurrences. Alternative declarations come from actual item names, counts and source offsets. Inkling must confirm the owner. The two quantities must occupy distinct spans. The original requested entity and the product with a quoted individual price must remain distinguishable when the quantities become unequal and the priced item changes. For “loaves” and “loaf”, the tutor independently produced the correct singular and plural.

A rate for packaged goods has both a commodity and a measure. The learner matched “tins of paint” to “Paint” and “tin”. Changing the measure in both statements, then changing the contents in both statements, yielded $5.00 in each genuine native calculation. Changing either occurrence in the rate alone makes the statements incompatible without an additional fact. The first whole-question teacher reads were inconclusive or copied the inventory noun. Independent reads of the literal rate identified “liter” and “Water”. The submitted controls retain the complete conflicting purchase texts. The older reads remain available for inspection.

Every case also includes two numerical changes, exchanged price ownership, the opposite whole-bundle amount and an independent price-scaling question. The researcher supplied the mathematical reference for these interventions. Inkling supplied the original spans, answers, identities and alternative units. [Eight submitted records](qualified.json) · [Before and after by source](replayed.json)

## Cost and reproduction

Acquisition used 125 unique native requests, including the eight foreground answers, failed proposals, rechecks and numerical tests. Inkling processed 24,008 prompt positions and 13,380 decode positions. The eight foreground requests account for 833 and 1,496 respectively. Their native elapsed times sum to 28.93 seconds. All requests completed normally. The 446.05 second sum across the entire ledger includes any queueing and differs from training elapsed time. The WSL supervisory process enforced the 10% available-memory floor. [Native cost ledger](native-costs.json) · [Original observations, first decisions and witnesses](work/)

Starting from the existing numerical graph and raw native receipts alone, a scratch replay rebuilt all eight qualified records identically. It required zero online teacher calls and wrote zero serving records. This stage establishes eight acquisitions on observed wording. It does not estimate accuracy on new wording.

Run from the WSL checkout to verify the published acquisition independently of live teacher calls.

```bash
export PYTHONPATH="$PWD/scripts:$PWD/tests"
d=docs/experiments/2026-12-14-purchase-relations/acquisition
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$d/replay-ram.json" -- python "$d/finalize.py"
bash scripts/dev.sh run python -m unittest test_purchase_relationships test_purchase_role_teacher
```

## Total native cost including shared language training

The initial census covered 268 requests through the buyer and vocabulary checks. A final pass added 23 short interrogations about wording by input role. All 268 originals are represented in the final census. The source-only ledger above is a subset of the following total. This census counts each native request once by ID, including discarded proposals, opposing cases and rechecks. It covers the eight foreground answers and the five new training activities. Earlier curriculum, prior acquisition of the arithmetic program and independent evaluation timings have their own accounting.

| Activity | Calls | Prompt positions | Decode positions | Total positions | Sum of client call times |
| --- | ---: | ---: | ---: | ---: | ---: |
| Eight ordinary answers | 8 | 833 | 1,496 | 2,329 | 28.93 s |
| Source annotations and tests | 117 | 23,175 | 11,884 | 35,059 | 417.12 s |
| Purchase language and relationships | 116 | 92,152 | 9,985 | 102,137 | 612.17 s |
| Wording by input role | 23 | 16,039 | 2,049 | 18,088 | 86.83 s |
| USD denominations | 7 | 1,252 | 96 | 1,348 | 33.42 s |
| Buyer identification and substitutions | 20 | 3,224 | 1,715 | 4,939 | 74.24 s |
| **Background teaching subtotal** | **283** | **135,842** | **25,729** | **161,571** | **1,223.79 s** |
| **All new native calls** | **291** | **136,675** | **27,225** | **163,900** | **1,252.72 s** |

The calls reported zero cached prompt positions. Each completed normally and sampled one final token beyond its evaluated decode positions. There were 27,516 sampled tokens. Engine prefill times summed to 474.98 s and decoding times to 464.14 s. Client durations include queueing, and concurrent submissions can overlap. A sum of call durations therefore differs from elapsed study time. Positions are numerical work counters from this engine and do not measure FLOPs or energy.

The background teacher evaluated 69.4 times as many positions as the eight ordinary answers. This is a measured upfront cost of these lessons, some of which apply across the cohort. Establishing how much of it can be recovered requires a later workload with measured local coverage and a matched teacher baseline.

The census can be rebuilt using Python's standard library and archived native receipts. The source directory contains the original 125 calls. The compressed archive contains the additional 166 teacher records from the personal learning store. The ledger includes each native ID, the SHA-256 of the original receipt bytes, and separate client and engine timings. An offline rebuild reproduced the identical JSON report. [Study census](study-native-census.json) · [Supplementary receipts](supplementary-native.tar.gz) · [Reproduction script](census.py)
