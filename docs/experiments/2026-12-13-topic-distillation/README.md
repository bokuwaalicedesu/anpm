# Can Inkling extend ANPM’s wording and teach a related pricing rule?

The native Inkling 2 Mini was the only teacher. Phase 1 held the existing numerical graphs fixed and taught language to a candidate in a copy of the growing store. Phase 2 asked Inkling to explore the topic of unit pricing. A separately frozen follow-up changed the source verifier after the initial teacher observations and trial results had been preserved. The ordinary desktop and loopback HTTP inference paths were both tested with the teacher disconnected. [Protocol](protocol.md) · [Model and environment](../2026-12-13-example-induction/environment.json)

## Phase 1 · Recognizing a purchase

| Panel | Before teaching | After teaching | After removing learned wording |
| --- | ---: | ---: | ---: |
| Familiar tessel purchases answered correctly | 4/6 | 6/6 | 4/6 |
| Independently written purchases answered correctly | 0/8 | 0/8 | 0/8 |
| Matched fresh per-strip controls deferred | 8/8 | 8/8 | 8/8 |
| Historical and other fresh scope controls deferred | 12/12 | 12/12 | 12/12 |

Inkling provided wording examples and contrasts for order quantity, price basis and requested result. The harness bound numbers to slots and combined validated clauses. On one diagnostic outside the teaching sentences it composed 84 loose items with the existing price graph and returned $39.48. The numerical checkpoint hashes stayed fixed across the experiment. On the independent purchases, whole clauses still contained expressions the learner could not bind. In particular, the small change from “Each loose item costs” to “Each loose item is” was enough to miss. All eight matched pairs deferred on both sides. This is safe abstention and zero demonstrated discrimination on those pairs.

Across four cycles, the teacher used 19,330 native positions over 34 calls. The candidate gained zero correct fresh purchases per 1,000 positions. It reached the familiar 6/6 target, but the preregistered live-promotion criterion also required improved independent coverage. The candidate and its lessons remain available in this study. Removing only the learned wording reproduced the original 34 outcomes. [Teacher budget](wording/budget.json) · [Before/after and ablation](evaluation/attribution.json) · [Language diagnostics](evaluation/README.md)

On the first repaired development prompt, the desktop candidate priced five tessels at $1.60 per loose item in 0.646 ms. A warm native Inkling control took 6.127 seconds and returned the same $56.00. Replacing “Each loose item” with “Each strip” gave $8.00 on native Inkling in 6.259 seconds. A container-price computation is outside the candidate's loose-item contract. Both bypass measurements are second runs with the source definition in context and prompt caching disabled. Each quoted timing is a single observation. [Control method](bypass/method.md) · [Loose-item receipt](bypass/individual-scored.json) · [Strip receipt](bypass/strip-scored.json)

## Phase 2 · Exploring unit pricing

Inkling proposed four patterns in one computational family and returned all six challenged numerical values correctly. One separate suggestion for reverse pricing confused a count with a price. The verifier withheld a rule for kelvos even though the inferred five-byte instruction matched all 64 expected outputs. The source named a package with the word “One” before stating the five washers per package and the two additional washers per order. The verifier required each occurrence of a number to appear among the arithmetic evidence. Asking Inkling to rewrite the lesson produced the same wording. In the original pilot and its feedback retry, ANPM served zero of three purchases. Nine teacher calls used 5,710 positions. [Initial results and failed retry](phase2/README.md)

## Source-admission repair

ANPM now checks whether a numerical word is part of a complete naming statement about the verified unit alias. It records the role and original character offsets. Every other quantity must still be covered by the matching per-unit or once-per-order evidence and agree with the program throughout its declared domain. When retrying an older lesson withheld for an unaccounted quantity, the ordinary teaching API preserves the old decision and checks its existing observations again. A missing response keeps that retry offline and withheld.

The original kelvo and fresh velnit lessons both moved from withheld to admitted with their original query and response hashes intact. Kelvo supplies five washers per package and two per order. Velnit supplies eight clips per packet and **one** per order. Only the naming occurrence of “One” was ignored. All six eligible purchases answered correctly, all eight public controls deferred, and both programs passed 64/64 quantity checks. A valid source using “spool” was still withheld because the recognized physical-container vocabulary did not cover that usage. Four of five additional source-role probes matched their oracle, with no unsafe admission. [Same-receipt replay](phase2/fix/offline-requalification.json) · [Independent acceptance and error analysis](phase2/fix/evaluation/README.md)

Only the original kelvo pathway was promoted into the personal store; velnit remains an independent evaluation artifact. Personal checkpoints went from 44 to 45, adding 633 bytes, and all 44 prior checkpoint hashes remained identical. The new graph returned 62 washers and $67.58 on 12 kelvos at $1.09 per washer with no teacher connection. Repeating the import was idempotent. Both the old tessel and lunet transfer packets still reproduce byte-for-byte. [Personal promotion](phase2/fix/personal-promotion.json) · [Personal readback](phase2/fix/personal-kelvo.json) · [Compatibility](phase2/fix/legacy-source-readback.json)

Open **Experiments → 25 · Teaching purchase language** to inspect phase 1, the original phase 2 pilot and the source-admission repair as separate studies. The repaired and original views include per-case routes and costs, including deferrals. [Desktop study](desktop-study.json) · [Repair view](phase2/fix/evaluation/native/fresh-transfer.png)

The final project regression passed 618 Python tests and all seven CTest targets in each of the release and sanitizer builds. To repeat the pre-fix acquisition, use a new output directory with `phase2/fix/acquire-fresh.py --output /path/to/a/new/run`; it launches the archived pre-fix service over the same source lessons. [Project tests](project-tests.log) · [Release CTest](ctest-release.log) · [Sanitized CTest](ctest-sanitized.log)
