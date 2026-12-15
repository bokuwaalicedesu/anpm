# Blind transfer to new purchases

The growing ANPM already had a verified equation for a two-item purchase. This test asked whether additional teaching repaired four remaining failures and transferred to eight independently worded transactions. Five earlier question files were copied byte for byte. Their SHA-256 digests were checked against those from the prior experiment. The new paired exam was written before nomination. The personal store was copied to a private study snapshot in Ubuntu WSL and the purchase-related Python source hashes were verified across the baseline run.

An accepted price passes the primary endpoint only when the actual request trace names both counted goods, links the quoted price and requested item to the correct goods, preserves the original text offsets, and normalizes both monetary values to the correct number of US cents. When a quote gives the quantity unit separately from the product, the stated package has to match. The arithmetic oracle checks the existing executable using evaluator-supplied operands as a diagnostic. The original English plural normalizer includes the previous study’s adjudication for “pie” and exact regular plural matches.

Every disconnected arm ran the usual conversation entry in a fresh Linux network namespace with a disposable working store. The case label, criterion and expected role values are retained only by the evaluator. The model and ordinary inference code see the prompt. A deferral ends without an answer when the teacher is disconnected.

## Results at the first opening

| Endpoint | Earlier reader | Nominated reader |
| --- | ---: | ---: |
| Four deliberately taught misses | 0/4 | 4/4 |
| Complete unit prices across all prior questions | 29/34 | 33/34 |
| Historical clarification of what the $58 covered | 1 | 1 |
| Independent new unit prices | 5/8 | 5/8 |
| Prior scope changes correctly deferred | 36/36 | 36/36 |
| New scope changes correctly deferred | 8/8 | 8/8 |

The four recovered prices were $16.00, $10.00, $5.75 and $2.00. Each used the existing arithmetic with verified item links. The independently written purchase set gained no new answer during this round. The remaining three deferrals first encountered “neighbors,” “entire” and “team” when checking the full transaction. Given the four verified numerical operands, the existing calculation produced all eight reference prices. Exact case-insensitive comparison found no whole fresh prompt in 98 teaching evidence files at the time of scoring.

The packed index increased by 11,555 bytes when the new reader was added alongside the previous generations. Its training used 19,796 teacher positions across 62 calls. A post-exam study that teaches any of the missed prompts can measure retention and transfer to a fresh test only if the first score is preserved.

[First scores](final-scores.json) · [Independent reference digest](prospective/freeze.json) · [Deferral traces](prospective/final-misses.json) · [Operand-only check](prospective/final-oracle.json)

## Reproduction

From the WSL checkout, repeat the original six cohorts with a new output label. The candidate directory stores checkpoints from before any subsequent teaching. Source hash files identify the code used for each original arm.

```bash
D=docs/experiments/2026-12-14-purchase-transfer
C="$HOME/.cache/anpm/study/2026-12-14-purchase-transfer"
bash "$D/evaluation/run.sh" repeat "$C/final"
```

## Targeted second exam

After opening the initial eight, a second test of four purchases and four variations was independently frozen. The nominated reader includes WordNet ancestry for buyers and constraints on buyer actions. On the first, already opened eight it improved to 8/8. On the second four it went from 0/4 to 1/4. All 48 controls remained protected, including the additional four. The newly answered question referred to the buyer as “My aunt”. The reader matched the person category, attributed $14 to a pillow, used the purchase total of $49 and returned $7 per towel.

Other readings stopped at buyer or scope terms such as “theater,” “every” and “local”. The calculator still produced 4/4 given reference operands. The proof for the reader includes WordNet membership, a learned purchase action, and active category evidence. The same complete question was absent from 106 teaching and development files checked at the time of scoring.

### Correction to the evaluation runner

An initial label, `types`, coincided with a previously created directory above the actual nominee. The evaluator opened that directory with zero serving checkpoints, leading to deferrals across the entire run. The invalid traces retain that label for audit. No model, reference labels or serving rules were changed in response to this setup error. With label `g4` we opened the correct 106-checkpoint nominee and verified the released binary digest. The revised runner rejects an empty source or an arm name already bound to a different directory.

[Second digest](second/freeze.json) · [Confirmed grades](second/g4.grades.json) · [Failure evidence](second/g4-misses.json) · [Invalid snapshot](types-checkpoints.json) · [Scored snapshot](g4-checkpoints.json)

## Reusing new relationships after coaching

The normal teacher taught the three newly observed misses after the second exam closed. The deployed generation answered 4/4 on the opened four. On a third test deliberately recombining the new buyer and per-item relationships, ANPM went from 0/4 to **2/4** verified prices. The previous prices remained correct and the original ambiguous purchase still elicited a clarification. All 52 old and new controls were protected. The first 5/8 and 1/4 results remain separate.

In the new combinations L02 linked a theater to two posters and five brushes and correctly returned $5 per brush. L04 linked “Every folder” to the three folders on a choir purchase and returned $6.25 per notebook. Both “A local club” and “A local school” deferred. In a post-exam binding check, replacing only the buyer with six recognized descriptions restored the reading **12/12** times. The arithmetic scored 4/4 with the reference inputs supplied by the evaluator. The failed parse traces include *alternative* interpretations of each clause. One failed interpretation tried to treat the cost of a whistle as the total. That alone is insufficient to identify the missing relationship. The controlled buyer swap isolates the stronger explanation.

[Last freeze](third/freeze.json) · [Price and role grades](third/g5.grades.json) · [Buyer substitution diagnostic](third/buyer-swap.json) · [Teacher cost](../recovery/incremental-cost.json) · [Native desktop](native/recovery-pairs.png)

## Last two observed failures

After the third panel closed, Inkling taught L01 and L03. [Generation 6](../final-coaching/automatic.json) answered both on repeat. Across all 102 exposed inputs this gives 49 verified numerical prices, one local clarification and 52 protected controls. [Final teaching](../final-coaching/incremental-cost.json) adds 33 calls and 10,654 positions. The compressed reader grew from 15,012 to 15,140 bytes. These measurements concern the new reader payload. They exclude older checkpoints and the serving index.

[All final scores](../final-coaching/scores.json) · [Last four prices](third/g6.grades.json) · [Native desktop](native/final-coaching-pairs.png)

## Matched inference time

| Repaired purchase | Inkling alone | ANPM only | Same result |
|---|---:|---:|---:|
| X5 | 5.751 seconds | 3.151 milliseconds | $16.00 |
| X6 | 5.322 seconds | 3.504 milliseconds | $10.00 |

For each prompt, discard the first of two Inkling calls and the first of six ANPM calls. Report the remaining Inkling call and the median of the remaining five local calls. Inkling reused zero prompt positions and produced a worked explanation. ANPM produced a price using zero Inkling positions. The user-visible price is comparable but answer lengths differ.

[Complete results](../timing/summary.json) · [Native comparison](native/timing-pairs.png)
