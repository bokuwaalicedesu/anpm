# Can one retail root handle exceptions and still require the right voucher?

A customer asking for the checkout price activates the retail root. Three separate questions determine whether a stored percentage calculation can run. Which item has the supplied price? Does the promotion include that item after accounting for its exceptions? If the promotion requires a credential, does this buyer hold the required kind? Each decision produces typed evidence that the caller can inspect.

Consider “Everything is 25% off except the stapler” when the customer wants a thermos. The reader binds the price and query to the thermos. It recognizes a storewide offer, emits an exclusion naming the stapler, and checks whether the two product names denote disjoint types. The learned evidence table can then authorize the storewide offer with an unrelated exception. If a voucher is required, a separate inherited evidence table checks the credential. Only a positive decision releases the bound base, rate, unit and requested operation to the admitted percentage pathway. Changing the exception to “thermos” changes the decision before arithmetic runs. An unknown material, condition, type relationship or unsupported expression can cause fallback.

## What came from the teacher

We wrote 14 matched English lessons in two families. One priced a thermos at $240 with a 25% reduction. The other priced an apron at $160 with a 15% reduction. Within each family the product, currency, starting price and rate stayed fixed. We varied storewide versus named eligibility and which item, if any, was excepted. The teacher saw only the customer request and a fixed five-field response policy. It had to identify the target, offer scope, explicit exception, applicability and final price. Each request went to the pinned local Inkling model with prompt caching disabled. All 14 reached EOS.

The compiler cross-checked every field against the independent scene labels. It checked the target and exception against the input and compared the price to exact rational arithmetic. Twelve observations qualified. In both rejected responses, Inkling identified the right final price but described the target as an *explicit exception* when the promotion had only named a different eligible product. Recording those answers would have erased the distinction between an explicitly excluded item and one outside a named list.

A learning pair consists of two qualified observations in the same family with different applicability and exactly one changed relation axis. A new applicability state requires supporting contrasts in both product families. Five states qualified. Indirect membership with an unrelated exception is available only when the reader can establish that the items are disjoint. No vote generalizes to an unknown category relation. A positive scope decision still goes through the separately evidenced credential gate.

| Offer scope | Exception relative to target | Teacher label | Supporting ordered contrasts |
|---|---|---|---:|
| Storewide | None stated | Applies | 2 |
| Storewide | Other item | Applies | 4 |
| Storewide | Target itself | Does not apply | 4 |
| Named list includes target | Other item | Applies | 2 |
| Named list omits target | Other item | Does not apply | 4 |

The original 487-byte table supplies seven prior item and credential states, including absent or unconfirmed vouchers. It is embedded byte-for-byte in the 1,574-byte candidate checkpoint. Each new contrast stores two 32-byte prompt digests and three one-byte relation/label indices. The checkpoint has a versioned header, lengths and CRC32. Publication locks the path, takes the union with existing evidence, fsyncs a temporary file, replaces the old file atomically and fsyncs the directory. The checkpoint size measures durable evidence. It excludes Python objects, tokenizer and model memory, the compiled numerical graph, serving-process RSS, and archived teacher traces.

The English clause patterns, role vocabulary, finite disjoint-product catalog, signature axes and admission rule are supplied architecture. Inkling supplied observations supporting particular applicability decisions. The examples do not train the grammar, discover the retail root, establish every possible synonym or record internal transformer activations. The compound graph that consumes the resulting binding is evaluated separately.

## Development and resource accounting

The previously published 24-item panel became development material. The prior policy served 4 of its 10 eligible requests. The new reader plus checkpoint correctly bound and served all 10 in development. All 14 ineligible or indeterminate requests were deferred. This development comparison is intentionally separate from the independently frozen panel. The supplemental replication panel was written after the candidate was frozen and before the author saw fresh evaluation outcomes.

Training used 2,700 prompt positions and 7,452 decode positions for 10,152 total. Summed request timers recorded 187.175 seconds. These are training costs. Online prediction performs a CPU parse and evidence lookup and does not train or sync. With the 10% memory reserve active, the 375 samples reached minima of 81.886% available in WSL and 16.577% on Windows. The raw acquisition identity, samples summary, individual answers, qualification decisions and model seal are preserved alongside this note.

To reproduce in Ubuntu-20.04 from the checkout root, run the following commands. The acquisition reuses matching durable observations when present. Set `study` to a distinct empty directory for a genuinely new teacher run. Fresh native timings can differ.

```bash
study=docs/experiments/2026-12-07-context-composition/retail
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$study/training-ram.json" -- python scripts/teach-retail-context.py --study "$study"
bash scripts/dev.sh run python scripts/compile-retail-context.py --study "$study"
bash scripts/dev.sh run python -m unittest discover -s tests -p test_retail_context.py
```

[Acquisition identity](identity.json) · [Per-lesson evidence and qualification](qualification.json) · [Development cases](development.json) · [Physical RAM guard](training-ram.json) · [Candidate seal](candidate-seal.json)
