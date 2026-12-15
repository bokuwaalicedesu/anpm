# Teaching wording before the counting graph exists

In an isolated, empty ANPM, Inkling answered a question about possible tunes before ANPM knew how to count them. We then supplied a different question about secret codes. Learning the calculation from that second answer automatically reopened the earlier tune observation. ANPM subsequently handled a change from five beats to four with the teacher disconnected. [Study summary](summary.json)

| Request | Answer route | Result | Elapsed |
| --- | --- | --- | ---: |
| Three alternatives for each of five ordered beats, with repetition | Inkling 2 Mini | 243. The first wording review recorded that no matching calculation was available. | 3,199.53 ms |
| Seven peg colors for each of four positions, with repetition | Inkling 2 Mini | 2,401. Independent checks admitted the ordered-product graph. | 5,895.31 ms |
| Three alternatives for each of four beats, after both lessons | ANPM, disconnected | 81 | 16.67 ms |
| Original tune with a final correction forbidding repetition | ANPM, disconnected | Deferred | 28.26 ms |

Each foreground time is one wall-clock measurement. Native background work passed source, scope and changed-input checks, then linked the original tune wording to the new calculation. The first wording review took 13.34 seconds from enqueue to publication. The graph review took 14.25 seconds. The later wording review took 225.72 seconds including two environment-related retries and recovery. These durations include scheduling. The two offline rows ran in a fresh process using a copied store and isolated network namespace. It recorded zero attempts to connect to a teacher. The offline panel came from the previous installation study. Its change of magnitude was new to this profile's foreground conversation. [Original miss](wording-before-graph-review.json) · [Calculation](graph-seed-review.json) · [Reopened wording lesson](backfill-review.json) · [Disconnected traces](offline.json)

The initial launcher used an interpreter missing the worker's JSON Schema dependency. Its foreground receipts and calculation completed successfully. The wording review retried twice. We preserved its pending state, restarted only this profile's worker with the locked project environment and resumed the same work ID. Neither foreground request was submitted again. The script now imports the validation dependency before acquisition. RAM supervision sampled every half second and enforced a 10% floor. Available memory stayed at or above 80.42% in WSL and 43.42% on Windows across the two monitored intervals. [Retried jobs](worker-retry.json) · [First RAM interval](ram.json) · [Resumed RAM interval](ram-resumed.json)

To repeat independently, run this from the WSL checkout with the native Inkling service available. Choose a fresh output directory for a new profile. Reusing that directory resumes its existing receipts.

```bash
study=docs/experiments/2026-12-13-choice-role-teaching/acquisition/backfill-installation
out=$(mktemp -d)
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$out/ram.json" -- \
  python "$study/run.py" --output "$out"
```

