# Native language model study, 15 December 2026

Can one compact model mark the evidence for a two-item purchase or a race, including the question, before selecting a verified computation? **The base model recovered all annotated spans and directed edges on 13 of 16 held-out utterances.** Adding one connected teacher record moved this to 14 of 16 in a separate study directory. The linear baseline also got 13 of 16. This study supplies no evidence that a hidden layer is necessary.

This measures extraction only. A correct graph can still be missing a capability or need a clarification. For end-to-end answers, see the [separate engine evaluation](../evaluation/).

## What was fitted

The [training source](train.txt) contains 92 manually authored families across both tasks, negative examples and dialogue turns. Annotations cover single tokens. C++ substitutes product names, quantities, prices and people in training only, then deduplicates the expanded text. The base run contained 550 utterances, 9,259 token labels and 26,836 directed pairs. The trainer derives reference links from annotated role order and matching item names. This convention excludes many valid forms of coreference, ambiguous ownership and nonparallel word order. It also constrains what the extraction benchmark can detect. These are synthetic research examples. Only one extra row originated in a verified Inkling lesson.

Two classes of learned decisions feed a shared evidence graph.

* A local bidirectional encoder scores each token using the four tokens on either side in the same sentence, word/shape features, boundary and question indicators and an utterance-wide repeated-form feature. A residual linear score and a 32-wide tanh hidden layer feed a softmax over 23 labels including background, goal roles, price basis, event scope, exclusions and cancellation. The linear ablation sets the width to zero.
* A second softmax scores both directions between each pair of predicted spans using the role pair, relative order, intervening mentions and simple form equality. Its five positive labels are quantity_of, price_of, refers_to, asks_about and placed. Training uses gold roles. The two stages therefore incur error propagation on new text. There is no inference-time lookup of a stored prompt in this model.

Training ran locally in Release mode on the CPU for 12 epochs with AdaGrad and seed 18003. The inference and fitting sources are [lsm.cpp](../../../../src/lsm.cpp) and [lsm_train.cpp](../../../../src/lsm_train.cpp). Inputs above 4,096 bytes, 128 tokens or 32 retained spans are bounded. The softmax floor of 0.47 is an experimental cutoff, with no probability calibration. Offsets refer to half-open UTF-8 byte spans.

## Frozen comparisons

[Input hashes](freeze.sha256) were recorded before fitting. [Bundle hashes](frozen-bundles.sha256) were recorded before grading the sealed panel. The [12 development examples](dev.txt) and [six required turns](retention.txt) can influence publication. The [16 sealed examples](sealed.txt) were written separately by the same author and share short phrases with training. They were excluded from fitting, threshold choice and publication. They are a small internal test. Training and evaluation cover English only. The new experiment should use a different panel.

| C++ model | Development exact | Retention exact | Sealed exact | Spans correct / predicted / gold | Links correct / predicted / gold | Explicit veto detection |
|---|---:|---:|---:|---:|---:|---:|
| [Linear](linear-sealed.json) | 10/12 | 6/6 | 13/16 | 119 / 120 / 121 | 51 / 51 / 51 | 3/3 |
| [Base](base-sealed.json) | 10/12 | 6/6 | 13/16 | 119 / 121 / 121 | 51 / 52 / 51 | 3/3 |
| [With Inkling example](incremental-sealed.json) | 10/12 | 6/6 | 14/16 | 120 / 121 / 121 | 51 / 51 / 51 | 3/3 |

A graph is exact only if all token labels and all directed labeled edges agree. A veto hit only requires a predicted veto in a row containing a marked veto. It does not establish the safety of the final answer. The base misidentified “invoice” as an owner, labeled a total as an item price, and omitted “official” in a race question. The extra-example version still had the first and third errors. It fixed the monetary label despite the new example concerning a race. Adding a training row changes the deterministic shuffle, and the base already parsed the teacher sentence correctly. The one-case gain cannot be attributed to knowledge from Inkling.

## Costs

Each [native benchmark](base-latency.json) began in a separate process, timed one first prediction including model load, then cycled through all 12 development utterances 15 times in the same process. Each run recorded one load and 181 forward passes, with one pass per utterance. The samples include tokenization, label and link inference and result construction. They exclude the planner, stored pathway execution, teacher, desktop and training. The process high-water mark includes libraries and transient decoding allocations. Artifact size reports the serialized model independently of ANPM pathway memory.

| Model | Artifact bytes | Fit and export check | Cold | Warm median / p95 | Peak prediction process |
|---|---:|---:|---:|---:|---:|
| [Linear](linear-latency.json) | 1,450,992 | 868.3 ms | 4.16 ms | 76.1 / 160.9 µs | 13,312 KiB |
| [Base](base-latency.json) | 3,069,022 | 1,226.6 ms | 7.29 ms | 86.6 / 198.1 µs | 16,000 KiB |
| [With Inkling example](incremental-latency.json) | 3,083,493 | 1,189.4 ms | 7.84 ms | 96.7 / 223.1 µs | 16,256 KiB |

### Cost of loading the same weights

The initial generic CBOR decoder materialized a tree of temporary values. On Linux the base process held an extra 23,508 KiB of private memory after inference, while its allocator reported an extra 3,828,976 live bytes and mappings. A diagnostic call to return free heap pages reduced the private increase to 3,792 KiB. This suggested most of the difference was unused allocator pages. I replaced that decoder with a bounded reader for the fixed ALSM01 schema, writing coefficients directly into their final arrays. The serving path never forces an allocator trim.

The `memory` command sampled a fresh native process before loading the bundle and after predicting the 12 development utterances. Private memory is the sum of Private_Clean and Private_Dirty from the Linux process rollup. Allocation counts combine glibc uordblks and hblkhd. These process deltas include any other lazy initialization during the predictions. They exclude training, the desktop, graph execution, teacher weights and the ANPM store.

| Model | Added private RAM with initial decoder | Added private RAM with final decoder | Added allocated and mapped bytes with final decoder |
|---|---:|---:|---:|
| Linear | [13,492 KiB](linear-dom-memory.json) | [2,488 KiB](linear-memory.json) | 2,512,288 |
| Base | [23,508 KiB](base-dom-memory.json) | [3,744 KiB](base-memory.json) | 3,798,928 |
| With Inkling example | [23,632 KiB](incremental-dom-memory.json) | [3,824 KiB](incremental-memory.json) | 3,815,152 |

The first base prediction fell from [43.95 ms](base-dom-latency.json) to [7.29 ms](base-latency.json) in these two runs. The measured warm median went from 81.4 to 86.6 µs. These are separate samples and do not establish a warm-path improvement. The original bundle hashes were unchanged. Rerunning all three models over all four panels produced 12 byte-identical JSON grades. A [new base fit](stream-reproduction.json) reproduced the frozen artifact, with exact training logits before and after serialization.

## Teacher, promotion and rollback

The C++ worker rechecks the example, original observation, source hashes, teacher proof, reader and admitted predicate state. The native aligner accepts two actors with a contrastive placing and a single previously supervised question anchor. It preserves exact offsets and refuses unsupported structures. [The recovered line](alignment.json) matched the pre-recorded [reference annotation](verified.txt) byte for byte. Rebuilding with the derived row yielded [the same bundle](reproduction.json). The aligner currently supports this race evidence shape only. Additional languages and task types need verified supervision.

The explicit native update command scans one selected store, checks and deduplicates evidence, refits from the base corpus and accepted records, then grades before publication. It is an offline operation and does not automatically run per request. The command checks host and Linux memory headroom at startup and during training. A single writer compares the active SHA-256 generation against the expected ID, requires at least half of development graphs exact, no decline in aggregate development exact matches, every development veto detected and all retention graphs exact. This is a research gate. It does not protect unmeasured behaviors or prevent two development errors changing places. It uses durable, atomic replacement and retains the prior generation.

[The isolated trial](update.json) admitted one candidate. [Repeating it](repeated.json) skipped refitting, a [stale writer](stale.log) was refused, [rollback](rollback.json) restored the exact original file, and a [weak model](rejected.json) trained on only the teacher row was withheld. The base bundle remained the desktop study default, with semantic mode off. Active model bytes and build outputs stay outside the checkout.

## Reproduction from the Linux checkout

Use the repository Release build and its environment. Set B to the native build directory if different. The commands below create a new study directory. To rerun a previously published generation, pass its actual ID and keep its store separate.

```bash
D=docs/experiments/2026-12-15-semantic/lsm
B="${ANPM_STATE_DIR:-$HOME/.cache/anpm/20a8e6a8079f}/build-Release"
M="$(mktemp -d "$HOME/.cache/anpm/reproduce.XXXXXX")"
L="$B/anpm-lsm"
sha256sum -c "$D/freeze.sha256"
"$L" fit "$D/train.txt" "$M/linear.lsm" linear
"$L" fit "$D/train.txt" "$M/base.lsm" encoder
"$L" fit "$D/train.txt" "$M/incremental.lsm" encoder "$D/verified.txt"
for model in linear base incremental
do
    "$L" benchmark "$M/$model.lsm" "$D/dev.txt"
    "$L" memory "$M/$model.lsm" "$D/dev.txt"
    for panel in retention dev sealed verified
    do
        "$L" grade "$M/$model.lsm" "$D/$panel.txt" > "$M/$model-$panel.json"
    done
done
"$L" publish "$M/test" empty "$M/base.lsm" "$D"
base="$("$L" id "$M/test/active.lsm")"
"$L" publish "$M/test" "$base" "$M/incremental.lsm" "$D"
"$L" rollback "$M/test" "$("$L" id "$M/test/active.lsm")"
cmp "$M/test/active.lsm" "$M/base.lsm"
bash scripts/dev.sh run env ANPM_TEST_SEMANTIC_MODEL="$M/base.lsm" python -m unittest discover -s tests -p test_semantic_desktop.py -v
```

With a local proof-bearing [worker store](../teaching/) available, run `"$L" update "$STORE" "$D" "$M/test" "$base"` after the rollback. Published records alone cannot replace a live store for evidence verification. A second update with the new active ID exercises the unchanged path.

The [desktop test](desktop-tests.log) passed four checks including a real offline model turn, preservation of a pending price clarification, correct distinction between known language and an empty capability store, missing-model handling, history writes and session reset. [Eight existing conversation checks](desktop-compatibility.log) also passed. The Inference trace row offers off, shadow and assist. Shadow displays the candidate reading while preserving the original engine response. Assist allows the native verifier to choose a plan, clarification or deferral.
