# Learning a missing unit price from one visible equation

This diagnostic used training source 117 after both regular Phase 3 comparisons were frozen. Separate data files preserve the original baseline and after-training results. The study read the original training source and its live native answer. It did not use the corpus's fresh variant or the independently authored panel to develop its program.

## Why the original source fell back

The teacher generated `35(7.50) + 35x = 630`, correctly solved it, and reported **$10.50** in **7.050 s**. The ordinary background nomination was `integer_expression`. The existing binders cover other structures such as direct arithmetic, scalar relations or a fraction of a whole quantity. They had no certified connection between each named line quantity and its unit price. The two identical quantities concealed this ambiguity even though the arithmetic was correct.

## Interventions and selection

The diagnostic parsed the first literal linear equation directly from Inkling's visible work, preserved every original number occurrence and solved it symbolically. Two candidate seven-byte programs were consistent with the source. At 21 English textbooks, 35 geography textbooks, $7.50 per English book and a $525 total, the two programs predicted **$10.50** and **$12.50**. Independent source quotations picked out which item had the unknown price. Matched changes to the quantities selected the first program. Three additional unseen vectors returned **$7.75**, **$8.25**, and **$9.00**. A complete run rechecked all five teacher results and the concrete operand types. These five inputs were authored interventions on the original source.

The first structured-output pilot produced five wrong cents values and admitted nothing. Ordinary worked explanations passed **5/5** on the same interventions. The different outcome is documented in `schema-first-interventions.json` and `interventions.json`. The result supports this method on the tested source.

## Language, scope and storage

The named-item checker requires independent teacher agreement on both line quantities. It retains the rest of the wording and requires the two item references to identify distinct items. The teacher also proposed price-question wordings using a different object, a lantern. We assigned an unknown and a known price to different items and tested whether each wording pointed at the requested item. Incomplete native output supplied no evidence. A bounded retry asked Inkling to identify the requested item first.

The complete worker validated quantities and unit prices in different presentation orders, yielding **$7.64** and **$6.51**. The released numerical instruction is seven postfix bytes. The compressed language payload, including that instruction encoded as hex, is 298 bytes. It binds numbers at request time and uses the two admitted item references. The generic symbolic compiler does not require schema changes for a new equation within this bounded form. Newly phrased purchase descriptions and novel item labels can still defer.

The ordinary request entry point in an isolated network namespace returned $10.50 on the source case, $7.64 after new quantities/prices, and $7.64 for a direct question about the geography book. All nine negative cases deferred. The exact-cent policy deliberately defers when the mathematically exact result is not representable in two decimals. For example, Inkling's $6.58 is the correctly rounded form of 79/12 dollars. That case is outside the deployed exact-cent contract.

To reproduce, use `scripts/dev.sh run python` in Ubuntu-20.04 WSL. Run `diagnose.py` on the saved source, then `pilot.py` under `scripts/with-training-ram.py` for the isolated evidence. `native_qualify.py` invokes the background qualifier and `offline_validate.py --foreground` checks a prequalified local store inside a disconnected namespace. Set `QUALIFY_STORE=targeted-store` to select the final isolated store. `personal-publication.json` records the later admission through the normal text teaching entry point. `native-cost.json` deduplicates by actual request ID; the original stream's foreground teacher and router nomination are counted in that stream rather than again here.

The independent post-publication assessment served **0/4** ordinary rewrites, deferred on the stream's fresh F117, and protected **6/6** additional controls. Those assessment cases were excluded from further training. The positive result measures numerical-role learning and transfer of a verified named-price question within the admitted purchase description. It does not establish broad purchase-language understanding.
