# Training a context router on requests with several requirements

“Get the latest ferry fare and calculate the cost for six passengers” needs two capabilities. One obtains a fresh observation, and one computes a result from it. A router that recognizes only live lookup has lost the dependency that makes the second step possible. The mixed model made this omission on the held-out ferry prompt.

## Teaching protocol

Six independent supervised heads label explanation, computation, current external lookup, artifact generation, visual inspection and civil calendar operations. Multiple labels can apply. A label refers to work the system must perform for the present request. Writing a spreadsheet that will calculate a subtotal requires an artifact. Returning the actual subtotal as well adds a computation requirement. An empty label set covers out-of-scope tasks and underspecified requests. An empty prediction means that all six scores fell below the fixed threshold.

The first study used 72 authored single-facet examples and 16 other or underspecified examples. Labels were written for this experiment without copying model answers. Each logistic head sees binary word and adjacent-word-pair features. Numerals are normalized. The fixed acceptance threshold for each head was 0.60. After fitting, parameters were quantized to signed 8-bit values with a separate scale per head. The 30 prespecified held-out prompts use different wording families and include minimal pairs, combined requests, and instructions that mention a capability without requesting it. The classifier saw none of those prompts at training time. No held-out item duplicates the normalized feature set of a single training prompt. All splits are small, researcher-authored English samples. [Corpus and protocol](../../../benchmarks/moc-task-facets-v1.json) · [Fit and evaluation code](../../../scripts/bench-task-router.py)

After scoring the first model, we made an exploratory comparison. We joined clauses from the original positive training sentences into 264 two- or three-facet lessons and trained a second model. Each lesson's label set is the union of its clauses. Every original training example stayed in the corpus. We fixed the clause selection schedule and a fresh set of 16 challenges before fitting. The loss, features and threshold stayed the same. The longer lessons changed vocabulary size by adding adjacent-word features. The original 30 were reused for comparison, so the 16 fresh prompts give the more informative follow-up check. [Additional lesson specification and fresh prompts](../../../benchmarks/moc-task-compounds-v1.json)

## Measured results

| Exact match of the full label set | Single-task teaching | Mixed teaching |
|---|---:|---:|
| Initial held-out set | 11/30 | 13/30 |
| Initial set, single requirement | 9/13 | 10/13 |
| Initial set, multiple requirements | 0/11 | 1/11 |
| Initial set, correctly deferred other or ambiguous requests | 2/6 | 2/6 |
| Fresh set, all | 7/16 | 7/16 |
| Fresh set, multiple requirements | 0/6 | 0/6 |
| Fresh set, correctly deferred other or ambiguous requests | 2/4 | 2/4 |

On the original set, the singleton-trained model abstained ten times. The mixed model abstained eight times. On the fresh set, they abstained five and four times respectively. An abstention on a complex, labelled request is counted as an error, as are partial predictions. The mixed model got one more of the original cases right than a control that chose only its highest-scoring label. The one additional success used compute and artifact generation together. On the fresh sample, both missed every complete compound label set. Four of six original negative controls activated a spurious label, including a quotation of an instruction to read a photo. [All original predictions and per-head rates](router-study.json) · [Mixed-model predictions and ablations](router-mixed.json)

Warm CPU observation of the mixed model took a median 31.51 µs and p95 40.19 µs over 600 calls. The serialized model including vocabulary occupies 19,603 bytes, of which 5,682 are int8 weights. Offline fitting took 122.29 ms in the original run. These measurements exclude teacher time, graph traversal and UI rendering. An independent rebuild reproduced both model files byte for byte and all scored predictions.

The mixed-weight observer is exposed to the live trace. Its scores are uncalibrated. It reads the text, including references to an image, and cannot confirm that image bytes were supplied. The admission store remains responsible for serving decisions. The article's examples are separate qualitative probes. In particular its multiplication prompt has the same normalized features as teaching example train-015 after number normalization. A correct arithmetic label on that probe earns no generalization credit.

## Next training experiment

Record the requested output, the required inputs and how one operation consumes another's output. For the ferry example, explicitly label the live fare, bind it as the price per passenger, multiply by the supplied count and validate the total. Pair this with quoting the fare question, writing a fare calculator and computing from a fare supplied directly in the prompt. Label the clause and its argument spans in each case. Preserve entire paraphrase and capability-combination families for evaluation. The present scores support testing such scope-aware supervision before any use of the observer to select executable pathways.

## Reproduction in WSL

```bash
cd ~/projects/anpm
out=$(mktemp -d)
export OPENBLAS_NUM_THREADS=1
bash scripts/dev.sh run python scripts/bench-task-router.py --model-output "$out/single.json" --report-output "$out/single-results.json"
bash scripts/dev.sh run python scripts/bench-task-router.py --with-compounds --model-output "$out/mixed.json" --report-output "$out/mixed-results.json"
cmp "$out/single.json" benchmarks/moc-task-heads-v1.json
cmp "$out/mixed.json" benchmarks/moc-task-heads-mixed-v1.json
bash scripts/dev.sh run python -m unittest discover -s tests -p 'test_moc_task_router.py'
```
