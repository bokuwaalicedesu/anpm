# Scope transfer with a disconnected teacher

A share can refer to a container, its contents, a different container, a single item, or another quantity. The oracle checks the number and the counted unit. Every supplied test opens a new conversation through the desktop's ordinary inference entry point.

## Panel and sequence

The first 28 prompts reproduce 12 numerical questions and 16 controls from the earlier portion-count study. Before code or lesson changes, the evaluator wrote 12 additional numerical prompts and 12 controls, committed their exact wording and expected results to the hashes in `freeze.json`, and withheld the prompts from implementation and acquisition. Six new numerical questions change facts or phrasing for previously observed container nouns. Four introduce different container nouns. Two check a direct reference and a further paraphrase. The additional eight-prompt confirmation set stayed separate until final scoring.

Each evaluation reopens a disposable copy of a persisted store, disables the teacher, creates an isolated Linux network namespace, and rejects any attempt to open an external connection. The receipt records process and network isolation, exact serving-module hashes, route, elapsed wall time, full request stages and answers. A control earns credit for a deferral or an independently prespecified correct alternative. A disconnected deferral measures only the time to request help. Native teacher, foreground learning and background review times appear separately in the connected comparison.

## Reproduction

Run from the WSL checkout with the retained pre-teaching and post-teaching snapshots. Use unused output paths because the scorer protects existing results. Set `ANPM_PHASE3_SERVING_SCRIPTS` to the preserved historical scripts to reproduce the first arm. Clear that override for the next two.

```sh
study=docs/experiments/2026-12-13-scope-teaching/evaluation
export ANPM_STATE_DIR="$HOME/.cache/anpm/20a8e6a8079f"
before="$HOME/.cache/anpm/study/phase3-scope/before-store"
original="$HOME/.cache/anpm/study/phase3-scope/original-code/scripts"
ANPM_PHASE3_SERVING_SCRIPTS="$original" bash scripts/dev.sh run python "$study/score.py" before "$before" /tmp/scope-baseline.json
bash scripts/dev.sh run python "$study/score.py" code-only "$before" /tmp/scope-code-only.json
bash scripts/dev.sh run python "$study/score.py" after "$post_teaching_snapshot" /tmp/scope-after.json
bash scripts/dev.sh run python "$study/score.py" after "$post_teaching_snapshot" /tmp/scope-confirmation.json --confirmation
```

`publish.py` checks hashes and each response against the frozen answer key. `publish_routes.py` also checks that direct Inkling and the old fallback received identical input token IDs. `verify_desktop.py` opens the actual Tk/WSLg panels, checks that the before and after answers are visible, and captures the windows. The desktop launch argument is `--study scope-teaching`.

## Observed outcomes

| Disconnected set | Original software and memory | Updated software, original memory | Updated software and taught memory |
| --- | ---: | ---: | ---: |
| Earlier numerical | 9/12 | 9/12 | 12/12 |
| Earlier controls deferred | 16/16 | 16/16 | 16/16 |
| Untouched numerical | 1/12 | 1/12 | 5/12 |
| Untouched controls deferred | 12/12 | 12/12 | 12/12 |

A second independently sealed check measured 0/4 → 2/4 on positive cases and 4/4 → 4/4 on guard cases. All local numerical answers on both panels matched the expected units and values. All offline runs recorded zero teacher connection attempts.

The new-code counterfactual establishes the importance of the three stored lessons. New wording and quantities referring to the same biscuit box, pizza order or ribbon roll could reach the existing calculation. Six of the seven remaining fresh misses extracted the quantities and identified the container/contents relation, then deferred because that specific combination had no verified binding. These included a box of chocolates, a roll of felt and four entirely new container nouns. The seventh changed how the facts were arranged and the router abstained before the calculation. The originally supported direct tart reference stayed correct in all arms.

On reopen the personal ANPM grew from 46 to 49 records and from 16,162 to 16,846 resident pathway bytes. Total checkpoint data grew from 31,419 to 37,461 bytes. The arithmetic graphs still had 84 nodes across the store. These figures exclude process RSS.

For the three repaired source prompts, the second direct Inkling call, original fallback, and learned local answer took respectively 4.056 s / 4.452 s / 2.201 ms for biscuits, 3.199 s / 3.196 s / 0.615 ms for pizza, and 3.483 s / 3.467 s / 1.862 ms for ribbon. These are individual observations. The primary comparison arms and sealed confirmation were submitted concurrently in separate isolated CPU processes. More background load or a different prompt order can affect these single timings.

The public desktop opens the 52-case paired comparison. Additional studies in architecture 29 show the three measured routes, the eight secondary probes and the separate true-empty run. Source records are available in every study.

## Regression after Phase 3 continued

After source ordinals 49–80 and separate targeted reviews, the final personal store contained 52 records. The deployed code was checked again after the counting guard review. All 60 scope questions returned the same answers, routes and grades as the original scope-only release. Of these, 19 answered locally and 41 requested the disconnected teacher. No connection was attempted. See `final-smoke-grades.json`, `final-guard-smoke.json` and `confirmation/final-guard-smoke.json`.

The desktop archive also includes the four source-order batches, each targeted mathematical review, and the independently frozen checks. On the 32 broad questions, immediate transfer was 0/32 and the joint final run served one verified factorization. Across the four batches, the foreground training calls totaled 404.6 seconds and the observed waits after answers totaled 258.1 seconds. Narrow development panels and independently written probes appear as separate studies.

Eighteen published studies were opened in native WSLg. The study verification checked tab selection, case counts, timing pairs and populated answer panes. The window was left displaying the original scope comparison. See `native/verified.json` for inspected studies and `native/live-window.json` for the process and displayed window.
