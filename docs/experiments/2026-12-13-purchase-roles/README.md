# Which price and quantity belong to each item?

The four purchase questions that the source-117 pathway missed make it possible to test two different abilities. One is solving a two-item receipt. The other is identifying which item owns the quoted price and which unit price the customer wants. Phase 3 stayed at public source 128 throughout this study. The original 0/4 and the original batch results remain in the preceding study.

## Final result

The growing personal ANPM received the reviewed reader. In a disconnected rebuild, the normal qualifier recreated the same program from the earlier arithmetic graph and the saved Inkling evidence. Repeating the qualification kept the same generation. Neither rebuilding from that saved evidence nor serving the numerical answer required a teacher connection. [Activation](reader/activation.json) · [Cold rebuild and packed-index readback](verification/rebuild.json)

| Cohort | First offline attempt | Final verified prices | Boundary result |
| --- | ---: | ---: | --- |
| Four historical purchases | 0/4 | 3/4 on the first turn, 4/4 after one clarification | 6/6 deferred |
| First four new purchases later coached by Inkling | 0/4 | 4/4 on repeat | The eight matched controls for this panel all deferred |
| Other four purchases from the same opened panel, held out of teaching | 0/4 | 0/4 | Included in the same eight controls |
| Independently sealed reserve | 0/8 before teaching | 0/8 at the first opening of the final reader | 8/8 deferred |

Every numerical success matched the grader's independent expected price, item identities and source offsets. The historical answers were $9.00 per mug, $8.00 per apron and $19.75 on the fourth receipt. The remaining historical question reached $5.00 after the user confirmed that $58 was the merchandise total. The four additional coached questions returned $5.00, $9.00, $5.00 and $1.70. No incorrect local price was served in these panels. [Historical grades](evaluation/historical/final.grades.json) · [Coached and uncoached grades](evaluation/fresh/final.grades.json) · [Reserve grades](evaluation/reserve/final.grades.json) · [Training exposure audit](verification/split-audit.json)

The reserve isolates the remaining difficulty. ANPM recognized 11 of 24 clauses. Six requests still lacked a verified expression for the purchase total, five for quantities, four for the quoted price and four for the target price. A single request can appear in multiple categories. Giving the same executable graph the correct four operands produced all eight expected amounts. Under a controlled recombination of learned language, the final reader answered 84 of 105 questions correctly, compared with 18 using only complete learned sentence patterns. This measures transfer within the taught language. It does not establish general comprehension of purchase questions. [Reserve stage failures](evaluation/reserve/final-diagnostic.json) · [Numerical isolation check](evaluation/reserve/final-oracle.json) · [Controlled recombination](reader/chart-final-ablation.json)

| Completed answer on the same prompt | First local run in this timing process | Warm ANPM median, five runs | Counted Inkling-only bypass, second run |
| --- | ---: | ---: | ---: |
| $9.00 mug, historical | 81.34 ms | 2.450 ms | 3.156 s |
| $5.00 item, coached P01 | 97.59 ms | 2.980 ms | 3.069 s |

The timed ANPM answers used zero prompt and decode positions. The teacher comparison includes a separate first bypass before the reported second one. Both measured teacher bypasses reported zero cached prompt positions. They evaluated 99 prompt positions and respectively 174 and 156 decode positions. These timings are for completed, familiar purchase questions. The reserve generated no completed local answer to time. [Mug local timings](evaluation/timing-final-historical-offline.json) · [Mug matched teacher bypasses](evaluation/timing-first-historical-inkling.json) · [Coached local timings](evaluation/timing-final-exposed-offline.json) · [Coached teacher timings](evaluation/timing-final-exposed-inkling.json)

Eight observed or teacher-clarified source purchases and the auxiliary curriculum produced 54 signed examples for a 6,444-byte compressed reader. Its 334 pre-publication checks used acquisition evidence. The packed C++ serving index for all personal pathways grew from 187,571 to 196,215 bytes, an increase of 8,644 bytes for the reader, the clarification and its reply handling. All earlier checkpoint files retained their original hashes. A separate 16-case owner/price/basis regression passed on the activated store. [Exact learned sources](reader/signed-manifest.json) · [Packed memory measurements](memory.json) · [Additional ownership controls](verification/active-ownership-controls.json)

The saved acquisition corpus includes 635 distinct local Inkling responses, 117,586 prompt positions and 112,177 decode positions, including withheld proposals and the stopped authoring pilot. Several concurrent training jobs submitted work to a one-slot 4,096-position server. Per-call wall times include queueing and cannot be added to estimate elapsed training time. The lowest recorded available RAM was 34.167% on Windows and 79.947% in WSL. Verification passed all 769 Python tests, 7 release CTests and 7 sanitizer CTests. [Native cost audit](teaching-cost.json) · [Python tests](verification/python-final.log) · [Release CTest](verification/ctest-release.log) · [Sanitizer CTest](verification/ctest-sanitize.log)

## What failed before teaching

For three of the four requests the older reader extracted only the two digit-written dollar amounts. It skipped quantities written in words. In the café question it extracted all four numbers, but the key derived from that complete wording had no admission. When we gave the existing seven-byte arithmetic graph the intended operands it immediately returned $9.00, $8.00, $5.00 and $19.75. The $5.00 calculation assumes that the $58 covers merchandise. Inkling challenged that assumption when reading the actual wording. [Per-request diagnosis](diagnosis-before.json)

## Teaching and serving

Inkling identifies spans in the purchase that name both goods, their quantities, the basis and owner of the supplied price, the purchase total and the requested item. The background learner tests that reading by changing amounts, exchanging the priced and requested items, and comparing a per-item price with a price for the whole group. A whole-request scope check also asks whether any charge or additional request changes the equation. The arithmetic relation and these test designs were supplied by the researchers. Inkling supplied the source spans, answers and alternative wordings. No evaluation phrases were added to the router.

An admitted purchase reader can put independently taught sentences together. It must account for the complete request and locate the same item in its count and price or question. The serving trace records the exact character offsets and which teacher witnesses licensed the reading. It then calls the existing receipt graph to compute (merchandise total − known quantity × known unit price) / requested quantity. The graph uses exact rational arithmetic and checks that the result is a whole number of cents. [Reader and worked ownership intervention](reader/README.md)

The normal desktop Inference tab exposes the bound items and arithmetic under **Link quantities and prices to their items**. The raw trace also retains the offsets and program identity. [Native inspector showing the $9 mug calculation](verification/live-role-inspector.png)

```mermaid
flowchart TD
    A[Purchase request] --> B[Read quantity and item mentions]
    B --> C[Link known price to its owner and question to its target]
    C --> D{Both items and the merchandise total are established?}
    D -->|Yes| E[Run the admitted receipt equation]
    E --> F[Price per requested item]
    D -->|Previously taught ambiguity| G[Ask which amount covers the goods]
    G -->|User supplies or confirms the total| E
    D -->|Unresolved| H[Inkling answers when connected]
    H --> I[Background teacher labels spans and changes amounts and owners]
    I --> J{Do the source and counterfactual checks pass?}
    J -->|Yes| K[Publish checked reader for future requests]
    J -->|No| L[Keep the missed example and reason on SSD]
```

### Merchandise total or shipping charge?

The historical prompt began “A delivery cost $58.” The test writer intended merchandise. Inkling also found a plausible shipping-only meaning. In the teaching interventions, explicitly identifying $58 as the merchandise total gave $5 per notebook. When $58 meant shipping alone the item price was undetermined. Supplying a separate $64 merchandise total changed the answer to $6. These interpretations need distinct conversational outcomes. An initial clarification is graded separately from a first-turn numerical answer.

### An authoring pilot that failed

In a first constrained authoring trial Inkling sometimes copied instructions such as “ask the reader” into the word problem. A grader told to calculate a price can produce the intended number even when a prompt asks for something else. We stopped this pilot and excluded its rows. The subsequent authoring jobs collected ordinary text and separately checked the actual question, unit-versus-group scope and meaning of the total. They also changed the numerical world and exchanged the two counts. Rejected evidence remains available on SSD. [Stopped pilot](structured_pilot.py) · [RAM monitor](curriculum-ram.json)

## Evaluation design

The ordinary inference entrance runs in a new WSL network namespace with Inkling unreachable. The numerical grader checks both the answer and the item and money spans. It reports the original four and six controls separately from the independently written purchases, and distinguishes a quick deferral from a completed answer. The original four are known regression cases. The first release had no access to any independently written purchase. After its first score, Inkling received the text of the first four missed purchases (P01–P04) as new observations. Their original grades remain intact and their later scores are coached regression results. P05–P08 stayed out of teaching. A second set of eight purchases and eight boundaries was sealed before the first score and stayed unopened through final nomination. [Protocol](evaluation/README.md)


### First prospective result

An intermediate release with 16 signed sources answered three historical questions directly and asked for the meaning of the delivery charge on the fourth. It deferred on all six historical controls. On its first prospective attempt it returned 0/8 direct prices and deferred on all eight matched controls. Five of 24 clauses had a complete reading. Missing constructions included clauses that introduced both quantities and the payment in one sentence and questions that requested one particular item's unit price. We retained this release and its evidence before breaking the reader into smaller typed facts. The first four observed misses were then eligible to teach the ordinary worker, through Inkling's own answers and interventions. [Frozen intermediate reader](reader/intermediate1.json) · [First prospective grades](evaluation/fresh/first.grades.json) · [Text released for the second learning round](second-round/observed.json)

## Reproducing the checks in WSL

Use the Ubuntu-20.04 checkout. The preceding study's baseline clone includes the original source-117 arithmetic graph. An empty installation would first need that graph to be taught. The normal application adds a purchase-role reader to the growing store, and later requests validate the numerical dependency before using it.

```bash
cd /home/david/projects/anpm
export PYTHONPATH="$PWD/scripts:$PWD/tests"
D=docs/experiments/2026-12-13-purchase-roles
bash scripts/dev.sh run python -m unittest discover -s tests -p 'test_purchase*.py'
bash scripts/dev.sh check
bash scripts/dev.sh sanitize
```

To compare an independent copy of the final personal store on the frozen panels, choose a new run label so the study harness creates a fresh snapshot. The harness starts each inference cohort in an isolated network namespace. These files are now public evaluation material.

```bash
bash "$D/evaluation/run.sh" reproduction "$HOME/.local/state/anpm/pathways" historical fresh reserve
```

The study was opened in the native WSLg viewer. Its 42 before/after pairs, 42 case inspectors and 20 measurements were verified. [Native window verification](evaluation/native/live-window.json) · [Paired results in the desktop app](evaluation/native/purchase-roles-pairs.png)

```bash
bash scripts/dev.sh run python scripts/path_desktop.py --study purchase-roles
```

[WSL, hardware and teacher configuration](verification/environment.json) · [Native study protocol](evaluation/README.md)
