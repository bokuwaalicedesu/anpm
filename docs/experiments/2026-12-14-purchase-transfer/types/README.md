# Reusing buyer roles and complete order prices

After the first independent examination, the signed purchase reader answered five of eight questions. We explored two ways to reuse existing evidence. Inkling supplied **zero additional examples or model calls** for this step. We installed no additional dependencies.

## Why three questions deferred

Two receipts introduced the buyers as *my neighbors* and *our team*. The previous controller knew the payment predicates and understood the purchase. It lacked a qualified way to recognize these two subjects. The third unanswered question made the complete order the subject of a sentence. The earlier teacher had already supplied the phrase *for the entire order*, but the reader required that same preposition. These problems arose before executing the arithmetic graph.

## How the reader learned the relationships

The offline qualifier takes buyer names from Inkling's accepted purchaser spans and its labelled role words. An optional local WordNet index links nouns to more general meanings. Within the person and group noun families, the qualifier requires two or more distinct first senses and computes their unique closest common ancestor. A common ancestor outside that noun family needs an explicit teacher label. Only single-word members with a tagged first sense, a matching family and a path to that ancestor enter the table.

The verified buyer, client, customer, consumer, shopper, teacher and visitor anchor senses converged on *person*. Club and association converged on *organization*. In the installed dictionary, the first sense of *club* means a baseball club. The program retained *neighbor* through its direct *person* ancestor and *team* through *unit* and *organization*. The member strings are exact matches after ordinary plural handling. The packed reader requires a grammatical determiner or possessive and one noun immediately preceding a witnessed buyer action. A bare organization name, a price qualifier or a second competing buyer cannot use that link. Accepting a noun's first sense requires a narrow context because many English nouns have other meanings.

A separate grammar change takes an independently labelled phrase naming a total and derives its subject form. “For the entire order” can support “The entire order was $37.80”. The shortened form must retain the determiner, modifier and noun, followed by a copula and the full monetary amount. Scope changes such as “at most” and “before taxes” prevent this match.

The researchers supplied the noun-family and syntax constraints. The pre-existing teacher evidence supplied the seeds and predicate forms. WordNet supplied general English ancestry. The qualifier writes the detailed paths to permanent storage. The active generation embeds only the class labels, exact membership strings and a proof fingerprint. An already packed generation serves without WordNet installed.

## What changed in the results

| Reader applied to the eight already examined receipts | Correct prices | Wrong acceptances on eight paired controls |
|---|---:|---:|
| Generation 3 | 5 | 0 |
| Nominal total only | 6 | 0 |
| Buyer types only | 7 | 0 |
| Both changes | 8 | 0 |

These eight are development data for this mechanism. In the separately frozen four-question test, the nominated route improved from zero to **one of four** without new teaching. Three still deferred. Across all earlier and new panels the evaluator reported 48 correct protective decisions, 33 earlier prices preserved and the existing clarification preserved. Broad transfer remains limited.

The first candidate and the preceding chart both accepted the malformed claim “My bill bought four pens and three pads”. The chart recognized purchase and price vocabulary while bypassing a buyer check. Before final nomination we required a recognized actor whenever this grammatical pattern introduces a quantity or payment. The final candidate passed all 37 new checks, all 401 previous developer checks and all 434 ordinary qualification checks. Forty-six focused Python tests passed. No examination prompt or expected numerical answer was supplied to the teacher for this step.

## Storage and replication

The compressed reader grew from 9,182 to 14,798 bytes, an increase of 5,616 bytes. It now represents 1,186 person nouns and 107 organization nouns. The separate ancestry record is 146,459 bytes before compression. The original seven-byte arithmetic graph still handles the pricing calculation. Preserving earlier generations in the index incurs additional storage. The compressed image measurement excludes the Python process and earlier images.

We ran nomination in Ubuntu WSL with a ten percent available-memory floor. During this run the minimum was 31.912% available on the host and 74.43% in Linux. The nomination worker disabled networking and teacher completion. A later check blocked WordNet loading as well. The nominated generation fingerprint is d0f632d4d06d701394d3e08a1fedabca099a7ab98b7d9c7f1fb6bc9da3bc8df2. The full uncompressed ancestry proof has SHA-256 43e91406483d8ac6d1676d38130f6a75f7fedc719a8b3444b6597e78c50898c0.

[Initial malformed-subject error](checks-probe.json) · [Prices, controls, source spans and ablation](checks-guarded.json) · [Earlier developer panels](audit-guarded.json) · [Nomination and source hashes](guarded.json) · [WordNet ancestry and source hashes](ancestry.json.gz) · [Princeton WordNet copyright and license](WORDNET-COPYRIGHT)

The commands below use a fresh clone of the generation 3 evidence. This replay computes a candidate independently of the personal serving store. Choose a fresh label for each repetition.

```sh
cd /home/david/projects/anpm
export PYTHONPATH=scripts
D=docs/experiments/2026-12-14-purchase-transfer/types
bash scripts/dev.sh run python "$D/nominate.py" nominate replicate
bash scripts/dev.sh run python "$D/validate.py" replicate "$D/replicate.json"
bash scripts/dev.sh run python "$D/checks.py" replicate
```
