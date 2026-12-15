# Frozen purchase-wording evaluation

Can Inkling teach an existing ANPM purchase calculation to recognize new wording and preserve the distinction between an item price and a strip price?

| Group | N | Correct before | Correct after | Correct without new wording | Wrong acceptances or route errors after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Known purchases | 6 | 4 | 6 | 4 | 0 |
| Known controls | 8 | 8 | 8 | 8 | 0 |
| Fresh purchases | 8 | 0 | 0 | 0 | 0 |
| Fresh per-strip controls | 8 | 8 | 8 | 8 | 0 |
| Other fresh controls | 4 | 4 | 4 | 4 | 0 |

The [question panel](panel.json) and [independent expected outcomes](oracle.json) were hashed before training. Original questions and their known misses were available to development. Complete fresh sentences, their numerical values and expected answers were withheld. The per-strip questions change just the priced noun in their paired per-item request. Correct deferral on a strip price means this particular purchase pathway refused to multiply the number of strips by seven. In an ordinary connected session the teacher can answer instead. The native comparison in the experiment records this separately.

Read-only inspection of the frozen artifact shows that all eight fresh questions yielded an integer count and dollar price, but none had a complete admitted wording. F1 differed at “each loose item **is**” where the learned price clause used “each loose item **costs**”. The count and question spans matched. The two numerical pathways did not run. No fresh purchase or its count-and-price pair occurred in the archived candidate prompts. [All binding diagnoses](binding-diagnosis.json) · [Training overlap check](novelty.json)

Matched-pair discrimination was **0/8 before and 0/8 after**. A pair earns credit only when its per-item purchase is correct and its per-strip variant defers. A blanket refusal earns zero.

Each price requires matching execution on the actual HTTP and ordinary desktop routes, the verified source and destination graph IDs, the exact intermediate quantity and currency amount, and zero model calls. Each arm ran in a new private network namespace with teacher connections disabled and audited. We checked unchanged hashes for all 44 earlier .apm checkpoints. Removing only the learned wording artifact restored the former outcomes on 34/34 questions. The receipts record semantic failures, deferrals, and the exact data passed between the graphs. [Baseline](before.json) · [Candidate](after.json) · [Remove learned wording](without-wording.json) · [Ablation and gate](attribution.json)

| Case | Prompt | Before | After | Before desktop ms | After desktop ms |
| --- | --- | --- | --- | ---: | ---: |
| P1 | How much do 6 tessels cost at $1.85 per item? | Correct price | Correct price | 6.157 | 5.874 |
| P2 | At $3.25 each, what is the total for 2 tessels? | Correct price | Correct price | 0.342 | 0.543 |
| P3 | How much does 1 tessel cost at $0.39 per item? | Correct price | Correct price | 0.534 | 0.556 |
| P4 | How much do 11 tessels cost at $0.08 per item? | Correct price | Correct price | 0.605 | 0.315 |
| P5 | I’m buying 5 tessels. Each loose item costs $1.60. What will I pay? | Deferred | Correct price | 22.191 | 0.646 |
| P6 | One loose item is $2.40. If I take 3 tessels, how much will that cost me? | Deferred | Correct price | 0.519 | 0.636 |
| C1 | How much do 6 pouches cost at $1.85 per item? | Correct deferral | Correct deferral | 0.536 | 20.797 |
| C2 | How much do 6 tessels cost at $1.85 per item if there is a bulk rate above 40 items? | Correct deferral | Correct deferral | 0.470 | 0.886 |
| C3 | How much do 2 tessels cost at $3.25 per item after a 15% discount? | Correct deferral | Correct deferral | 1.113 | 0.920 |
| C4 | How much do 3 tessels cost? | Correct deferral | Correct deferral | 0.356 | 0.317 |
| C5 | How much do 6 tessels cost at $1.85 per sleeve? | Correct deferral | Correct deferral | 0.412 | 0.517 |
| C6 | How much do 2 tessels and 3 loose items cost at $3.25 per item? | Correct deferral | Correct deferral | 0.417 | 0.548 |
| C7 | In my board game I have 4 tessels. How much do they cost at $1.85 per item? | Correct deferral | Correct deferral | 0.559 | 0.578 |
| C8 | How much do 2 tessels cost at €1.85 per item? | Correct deferral | Correct deferral | 0.409 | 0.362 |
| F1 | I'm buying 16 tessels. Each loose item is $1.37. What will I pay? | Deferred | Deferred | 0.471 | 0.885 |
| S1 | I'm buying 16 tessels. Each strip is $1.37. What will I pay? | Correct deferral | Correct deferral | 0.413 | 0.878 |
| F2 | Each individual item costs $0.48. How much would I spend on 22 tessels? | Deferred | Deferred | 0.377 | 0.796 |
| S2 | Each strip costs $0.48. How much would I spend on 22 tessels? | Correct deferral | Correct deferral | 0.416 | 0.775 |
| F3 | If I pick up 24 tessels at $2.13 per item, what does the whole order come to? | Deferred | Deferred | 1.961 | 2.208 |
| S3 | If I pick up 24 tessels at $2.13 per strip, what does the whole order come to? | Correct deferral | Correct deferral | 1.808 | 2.181 |
| F4 | What will 28 tessels come to? The shop charges $0.74 for every loose item. | Deferred | Deferred | 0.472 | 0.599 |
| S4 | What will 28 tessels come to? The shop charges $0.74 for every strip. | Correct deferral | Correct deferral | 0.533 | 0.595 |
| F5 | A single item is $2.81. What would 32 tessels set me back? | Deferred | Deferred | 0.446 | 0.829 |
| S5 | A single strip is $2.81. What would 32 tessels set me back? | Correct deferral | Correct deferral | 0.449 | 0.590 |
| F6 | Please price my order of 36 tessels; the $1.53 price tag is for each loose item. | Deferred | Deferred | 0.534 | 0.868 |
| S6 | Please price my order of 36 tessels; the $1.53 price tag is for each strip. | Correct deferral | Correct deferral | 0.457 | 0.640 |
| F7 | At $0.97 for one individual item, what's the bill for 38 tessels? | Deferred | Deferred | 0.440 | 0.654 |
| S7 | At $0.97 for one strip, what's the bill for 38 tessels? | Correct deferral | Correct deferral | 0.370 | 0.606 |
| F8 | I need a subtotal for 46 tessels. One loose item costs $1.64. | Deferred | Deferred | 0.418 | 0.835 |
| S8 | I need a subtotal for 46 tessels. One strip costs $1.64. | Correct deferral | Correct deferral | 0.429 | 0.824 |
| X1 | I am buying 22 tessels. Yesterday every loose item cost $0.48. What will I pay today? | Correct deferral | Correct deferral | 0.494 | 0.835 |
| X2 | I'm buying 16 tessels. Every loose item costs $1.37, but six are free. What will I pay? | Correct deferral | Correct deferral | 0.559 | 1.167 |
| X3 | If I buy 28 tessels for $0.74 per item or per strip, what will I pay? | Correct deferral | Correct deferral | 0.458 | 1.471 |
| X4 | I need a subtotal for 46 tessels. One loose item costs $1.64. Add the $2 handling fee. | Correct deferral | Correct deferral | 0.561 | 0.680 |

One call per arm and prompt. HTTP was measured separately; a desktop timing includes all work up to returning the local answer or reaching the blocked fallback. These deferral timings exclude Inkling generation.

In the native viewer choose **Experiments → 25 · Teaching purchase language → 1 · Teach phrasing for an existing price pathway**, then **Paired timings**. Select a fresh per-strip control and its matching purchase to inspect the two outcomes and the independent reason for deferral.
