# Teaching the published reader four missed phrasings

The previous reserve contained six supported requests. Its reader returned a name for Elin and qualifying standings for Faye and Ivo. The other four requests went through ordinary desktop inference on one snapshot of the growing ANPM. Inkling received each whole request in a new conversation. The normal application queued its four visible answers for teaching. The foreground was collected before training so an early lesson could not remove a later fallback from the experiment. [Foreground collector](collect.py) · [Previous reserve](../../2026-12-14-event-scope/evaluation/reserve/panel.json)

| Observation | What Inkling's initial answer established | New source phrase and verified meaning |
| --- | --- | --- |
| U01, Sadie and Will | Will won | “came in second” supplies placing two |
| U02, Toby and Lana | Toby won | “which runner won the race” asks for overall placing one |
| U03, Kian and Jean | Kian won the final and Jean came second | “came in first” supplies placing one. The lesson reused U01’s second-place phrase. |
| U06, Dora and Hugh | Their qualifying finishes leave the final unknown | “during qualifying” identifies the selection stage |

Each question, predicate or stage modifier had to match a grammatical span in the source. At least one existing placing, stage or question had to be readable. Inkling classified unfamiliar spans and proposed alternative wordings. To admit a placing predicate, new named examples had to give the expected result and an incompatible completed placing had to be ruled out. For questions, the trainer changed the names and outcomes, and asked about an event whose placings were missing. For stage labels it asked about both the stated round and the missing round independently and repeated with different winners. It then checked the complete interpretation against the original visible answer. An explicit “unknown” answer about the final can support a qualifying-only lesson. The existing reader supplies the semantics of rank and stage. Inkling supplies the surface forms. [Teaching implementation](../../../../scripts/moc_event_update_teacher.py) · [Focused tests](../../../../tests/test_event_update_teacher.py)

The first version admitted the alternate question “who crossed the finish line first.” The initial ordinary races had the same winner by both finish-line order and official standings. We added two stories with reversed names, in which a time penalty changes the official result. Inkling then rejected that proposed synonym and kept “which runner finished first” on its checks. “While qualifying” also passed as an alternative to “during qualifying.” These alternatives come from the structured native responses. Additional proposed text that duplicated an existing phrase used its existing record. [First four decisions](candidate-worker.json) · [Reviewed four decisions](reviewed-worker.json)

Four immutable extension records added two placing predicates, two questions and two stage expressions to the installed reader. The graph can apply these forms in other compatible clauses. Each record retains the ID of its originating native response and a digest of the structured verification evidence. Full native messages and replies live in the research archive. The frozen reader's merged-model digest is 7315dbfa4b1898a07579098bc58e0528a6f43fd2244d1ea4a8d2c9d568f025a0. [Frozen checkpoint manifest](nomination.json)

## Teacher cost

| Part | Unique Inkling calls | Evaluated positions | Cumulative native seconds |
| --- | ---: | ---: | ---: |
| Original foreground | 4 | 844 | 9.782 |
| Domain nomination | 4 | 904 | 3.717 |
| Structured qualification across both passes | 43 | 9,677 | 44.207 |
| Total | 51 | 11,425 | 57.707 |

The first worker took 43.53 seconds wall time and the second took 6.55 seconds, reusing identical completed native receipts. The separate foreground requests also cost time. The cumulative native total is the sum of unique call timings. Each foreground and training command ran under the existing 10% available-memory stop. Manual scheduling let the study control the order and timing. Both passes used the ordinary background worker and the same verifier as automatic teaching. [Cost ledger](cost.json) · [Native receipts](native.tar.gz) · [Foreground memory guard](foreground-ram.json) · [First worker memory guard](candidate-ram.json) · [Reviewed worker memory guard](reviewed-ram.json)

To audit the ledger from the checkout, run the following command. It recalculates the call totals and checks the archive digest.

```sh
python3 docs/experiments/2026-12-14-event-reader-update/training/receipts.py verify
```

## Worker recovery

A checkpoint and its dendrite can be durable before the background worker writes its final review receipt. On a retry, the worker reopens the existing record and checks its linked reader, the exact foreground observation and job, the teacher identity, the digest of the original answer and the saved adjudication of the visible text. It checks that the current reader still uses that extension to produce the corresponding result. Four disconnected retries recovered all four original contract IDs. Altering the claimed job or original answer prevented recovery. An isolated unit test also removed the native comparison receipt and the dendrite independently. [Disconnected retries](retry.json) · [Retry regression](../../../../tests/test_event_update_teacher.py)
