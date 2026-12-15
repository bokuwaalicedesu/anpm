# Automatic coaching after the second examination

The previous disconnected test answered one of four new receipts. Its three unanswered purchases are now eligible coaching inputs. The prompts concern a theater buying signs and lamps, a purchaser buying pens and pads, and a local choir buying booklets and ribbons. Only the original three user utterances were exposed to the teacher. Ground-truth prices, item roles, paired controls and the already served question were excluded from the new teaching inputs.

## Frozen comparisons

Each observed utterance starts independently from an exact copy of the same generation 4 store. A foreground fallback obtains an Inkling answer. The ordinary background purchase qualifier then checks the source proposition, original and changed quantities, exchanged ownership, grouped versus individual price, and purchaser substitutions. We retain each native call and all source-specific evidence. Rebuilding the combined candidate from those verified journals takes place offline. Prior reader generations and the seven-byte numerical graph survive.

Before these calls we fixed 12 researcher-written changes and 48 paired controls around the three missed wordings. Each scenario gets different products and amounts, then a second question with the same products and amounts but the opposite individual price owner and target. Substituting a new purchaser doubles the six questions to twelve. The distinct known and requested items and four physical amounts must match even if arithmetic coincidences produce the expected price. Ownership exchanges are independently calculable.

| Shared inputs | Requested unit price | Reversed ownership |
|---|---:|---:|
| Three pans, six mugs, total $81, individual price $5 | $11 per mug | $17 per pan |
| Five binders, four erasers, total $95.50, individual price $3.50 | $19.50 per eraser | $16.30 per binder |
| Six tickets, three posters, total $59.40, individual price $2.40 | $15 per poster | $8.70 per ticket |

Further checks are 60 changes in the scope of *every*, the existing 37 purchaser and total checks and 401 earlier receipt regressions. These are developer-authored repetitions and interventions. They measure preservation of previously taught relationships, responsiveness to new values, and sensitivity to pricing scope. The previously opened independent exam retains its original score.

The three source prompts have SHA-256 35f284bfe10e477bf570aaf1ca21d0cc1892407ef1a842966aa7d79b510e8da9. The ownership test has SHA-256 8002a830768e34dedaf3b82f8d388b377cefd3d078b3c6cd4538169cdc831f3b. The price-basis controls have SHA-256 de7efdf842f398ad5d5ed188fcf40a74ed82fc80cf4a34f9ab2bfa68c29168d3.

[Teacher inputs](inputs.json) · [Ownership interventions and expected numerical roles](engineering.json) · [Price-basis controls](basis-opposites.json) · [Baseline](engineering-baseline.json)

## What each source taught

Each independent coaching branch qualified just its own previously unanswered question. Alone, it served that one and still deferred on the other two. Combining the three source journals produced the following behavior.

| Source | Where the previous reader stopped | Verified price | First teacher call | Background qualification | Later ANPM lookup |
|---|---|---:|---:|---:|---:|
| R01 | *Our theater* as the party paying the bill | $7.00 per lamp | 4.699 s | 153.978 s | 0.560 ms |
| R02 | *Every pen cost…* as an individual price | $4.50 per pad | 5.680 s | 50.815 s | 0.738 ms |
| R03 | *A local choir* and the standalone statement of the total | $4.75 per booklet | 5.418 s | 91.413 s | 0.727 ms |

The first timing measures the teacher connector call after a miss. The background column is the elapsed qualification time, including all additional teaching checks and publication in a separate store. The last column is the median of ten warm production purchase lookups after one initial lookup. It excludes the desktop interface and other application work. Another acquisition shared the teacher during part of this run. These times have different boundaries and do not provide a controlled speed ratio.

The previously signed WordNet person and organization classes remained identical. Inkling taught the full theater and choir references and verified the sister reference. It contributed the singular ownership construction *every [named product] cost [amount]* and the complete total *the total came to [amount]*. The arithmetic graph, serving modules and routing rules stayed identical during the coaching round. Serving follows the numerical graph with the current request's amounts.

## Results and limits

The merged reader now serves all four opened questions, up from one. In the frozen developer variations it answered 12/12, up from 4/12. All three pairs of product ownership reversals returned the different expected prices with their correct named quantities and quoted unit price. All 48 nearby controls, 60 misleading quantifier controls, 37 earlier purchaser checks and 401 older receipt checks passed.

Across the 94 earlier ordinary application requests, the independent evaluator found 45 numerical answers, one previously supported clarification and 48 correct deferrals. In the next four sealed purchaser and relation recombinations, the improvement was 0/4 to 2/4 correct prices. Four paired controls remained protected. Two new wordings still needed the teacher. The 12/12 engineering result is bounded to modifications of signed constructions.

The source-specific teacher calls used 15,683 neural positions in total. Three foreground calls evaluated 897 positions. The 49 additional calls used 14,786 positions. All ended normally. The supervisor recorded 627 physical-memory samples and minima of 33.061% available on the Windows host and 73.59% in WSL. The compressed reader grew from 14,798 to 15,012 bytes. The newly qualified generation passed 455 ordinary checks on 71 signed purchases. The prior generation remains available for rollback, so the 214-byte increase refers to the difference between compressed images.

[Native calls and evaluation counts](incremental-cost.json) · [Individual coaching effects, source bindings and lookup timings](coaching-matrix-automatic.json) · [Reversals](engineering-automatic.json) · [Buyer and pricing controls](guards-5.json) · [Older developer suite](audit-automatic.json) · [Merged nomination](automatic.json) · [Memory reserve](teaching-ram.json)

## Replication without new teacher calls

The isolated evidence journal includes original teacher messages, changed inputs, answers and hashes. The following commands audit the receipts and rebuild from the original generation 4 snapshot. Choose a new name for each rebuild. The nomination process explicitly blocks native completion and socket connections.

```sh
cd /home/david/projects/anpm
export PYTHONPATH=scripts
D=docs/experiments/2026-12-14-purchase-transfer/recovery
bash scripts/dev.sh run python "$D/census.py" --verify
bash scripts/dev.sh run python "$D/nominate.py" nominate replay
bash scripts/dev.sh run python "$D/check.py" replay
bash scripts/dev.sh run python "$D/extras.py" replay
bash scripts/dev.sh run python "$D/validate.py" replay "$D/replay.json"
bash scripts/dev.sh run python "$D/matrix.py" replay
```
