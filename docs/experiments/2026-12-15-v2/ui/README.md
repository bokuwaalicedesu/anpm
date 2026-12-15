# V2 desktop and native training checks

15 December 2026 JST · Ubuntu 20.04 under WSL2 · C++20 Release · Python 3.12 Tk on WSLg

## Reading the desktop

**Inference → V2 reader** starts in **assist** unless the environment specifies another mode. **Shadow** records a second opinion without letting the semantic reader serve the answer. **Off** selects the earlier native routing path. These controls are independent of Inkling-only bypass.

**Learning** is a read-only view of the selected desktop store. While the page is visible, a background thread reads the C++ coordinator, the router queue and sleep status every five seconds. Refresh starts another read only when none is running. It never executes a review. Missing snapshots are shown as unavailable, with the functioning subsystems still visible.

* **Teaching queue** covers all queued work, including older cases. A V2 review and removal from the general queue are separate events. Pending work may already have a semantic review.
* **Teacher work** sums prompt and decode positions reported by V2 review events. It excludes the original foreground answer and older teaching workflows. It is not a total for all inference.
* **Semantic model** shows the active version prefix, V2 example count reported by the coordinator and model file size. File size is independent of pathway RAM, packed index RAM and process memory.
* **Consolidation** reports the native schedule state, pending changes and completed cycles. **Sleep settings** and **Teaching queue** lead to the existing Training controls. The selected lesson shows prompt, decision, gap, reason, work, reviewed examples, contract and version IDs when present. **Model update** shows the latest recorded decision. The list contains up to 100 recent events.

## Captured diagnostic

These are real WSLg windows rendered from a disposable copy of the second discovery experiment on 15 December. The copy was opened in manual router mode with automatic consolidation disabled, inside an isolated network namespace. Those settings prevent in-flight review during the capture. No existing desktop or personal store was changed. These images precede follow-up teaching and are not a final evaluation panel.

[Receipt language lesson](learning.png) · [Procedure and dendrite](procedure.png) · [Model history](model.png) · [Minimum window size](small.png) · [Native snapshot](discovery2-status.json)

The snapshot recorded 17 teacher calls, 2,437 prompt positions, 3,250 decode positions and 7 examples. It reported three publications and three withheld reviews. The first two rate reviews took 24.04 s and 22.92 s respectively. The receipt review took 12.13 s. These are review times, not answer latency. The withheld reviews cited an unsupported grounded relation, a placing mismatch and an incomplete or mismatched teacher response. Each row can be selected independently. The captured 3,421,897-byte model had ID prefix `2420f2dcb12f`.

## Native training and replay

The **Training** page uses `anpm-train` for fee and discount lessons. The interactive order study and comparisons use `anpm-order-training`. Both run against the selected RAM-backed checkpoint store. The desktop formats the report and creates visual receipt previews outside measurements.

The order trainer validates that declared numeric operands agree with the request, executes both permutations of the admitted graphs and compares each teacher total with the resulting pair. An answer identifying one order supplies the class label. A clarification is separate evidence. A truncated teacher answer is rejected. Training checks the pathway results again before publication. The order learner records each teacher observation durably, verifies checksums on new receipts and takes a per-store lock. Legacy receipts have no such checksum. Their lesson and teacher identity, route, cache count and position accounting are checked. Offline replay requires all saved observations and does not install a candidate.

In the first negative check, changed amounts on two explicitly unordered questions bypassed numeric verification because the serving guard had already declined the prompt. The new training-only pass extracts the three slots while returning no serving decision. Both controls now reject altered amounts before a teacher call. The ordinary serving guard is unchanged.

The release replay used a **disposable copy** of the 169-record baseline, including the original order journal. All 42 labels and the model version matched the archived study. Of the 42 examples, 38 identified an order, 3 abstained and 1 was rejected for truncation. The model retained 18 features. The 14,390 teacher positions belong to the original study. The replay used zero new teacher calls and zero current teacher positions. These are reproducibility results, not fresh generalization scores.

[Source study](../../2026-12-07-learned-order/training.json) · [Replay counts](order-replay.json) · [All receipts and decisions](order-training.json) · [Candidate](order-candidate.json)

The separate [fee and discount recovery](native-curriculum.json) reused both original answers with zero teacher positions. The curriculum correctly rejected the copied journal's original absolute path on the first attempt. Only the scope path in the disposable journal header was relocated for this recovery test. Original examples, answers, teacher evidence and completed jobs were unchanged.

For new monetary comparisons the first direct Inkling call is preserved as warm-up and excluded, then a second direct call is timed. Each falling-back arm gets its own Inkling call. A prompt-cache hit invalidates the measurement. An Inkling-only control never opens a pathway store. Comparisons involving the earlier order reader report it separately. Reported elapsed time covers the command's relevant request interval and excludes receipt graphics. The older six-request **Experiments** reruns retain their historical Python methods and use the experiment root's separate `_historical` state.

## Reproduction and limits

Run from the Linux checkout with the configured project Python environment and a current native Release build. Use only disposable stores for these verification commands. The first command requires a copy containing the original 42 teacher receipts and both admitted arithmetic pathways. The archive alone deliberately cannot stand in for the complete journal.

```bash
"$BUILD/anpm-order-training" --store "$COPY" --output "$FRESH_OUT" \
  --curriculum benchmarks/curriculum/money-order-teaching-v1.json \
  --offline-replay docs/experiments/2026-12-07-learned-order/training.json

export PYTHONPATH="$PWD/scripts:$PWD/tests"
export ANPM_CHECKPOINT_DIR="$EMPTY" XDG_STATE_HOME="$TEST_STATE"
export ANPM_ROUTER_TEACHING=off ANPM_AUTO_SLEEP=off
export ANPM_TEST_SEMANTIC_MODEL="$HOME/.cache/anpm/semantic-v1/active.lsm"
unshare -Urn python -m unittest -v test_grounded_experiment_switch \
  test_learning_cycle_desktop test_semantic_desktop test_training_desktop \
  test_path_desktop test_maintenance_desktop
export ANPM_ORDER_BINARY="$BUILD/anpm-order-training"
export ANPM_RETAIL_LIBRARY="$BUILD/libanpm_retail.so"
unshare -Urn bash -c 'ip link set lo up && python -m unittest -v test_native_order_training'
setsid -w unshare -Urn python -m unittest -v test_moc_desktop test_moc_memory_live \
  test_learned_money_order test_money_composition test_order_evaluation \
  test_pipeline_desktop test_persistent_desktop test_desktop_throughput </dev/null
```

[Desktop tests](desktop-tests.log) passed 23/23. [Protocol tests](transport-tests.log) passed 4/4. The latter use a loopback observer fixture serving previously archived text and synthetic token metadata. They verify callback and transport conformance, warm-up exclusion, prompt-cache rejection, independent fallback calls, resume, repeatability, altered-slot rejection and receipt tampering. They do not measure live Inkling speed or quality. No new GPU teacher call was made by this desktop verification.

[A further 39 regression tests](regression.log) passed together. An earlier combined run hit Tcl thread cleanup when a later Memory test started its worker. The live test now explicitly collects stale Tk objects on the main thread before starting a new case. I ran the final combined test from a WSL shell file with standard input detached so nested desktop launches did not share the command pipe. [The three persistence checks](persistence.log) also passed in isolation.

[Current ownership map](../../../implementation-language.md) · [View](../../../../scripts/moc_learning_cycle_view.py) · [Native training CLI](../../../../src/order_training_main.cpp) · [Native lesson tests](../../../../tests/test_native_order_training.py)

## Corrected second review

[Learning view after the direction check](corrected.png) · [Native snapshot](../round2/status.json). The 14 event rows and serving model ID matched the saved snapshot in a network-isolated Xvfb session using a disposable copy of the corrected store. The selected east/west lesson was withheld because the two teacher nominations disagreed. Zero new calls on that row means the reviewer reused saved evidence. The four calls in the header count additional work recorded by this store. Manual teaching and disabled sleep kept the snapshot stable during capture.

[The same lesson after paired direction probes](paired.png) · [Updated native snapshot](../round2/paired/status.json). The review published a procedure and link with two new examples. It took 16.88 s and three additional teacher calls, with 432 prompt and 564 decode positions. The candidate and serving IDs match. The isolated desktop displayed all 14 saved event rows and the expected serving version.

## Replay in acquisition order

[The published same-direction lesson](replay.png) · [Verified retry](../verification/preserve/retry-fit.json) · [Native snapshot](../verification/preserve/status.json). Lesson `6e94` added two examples in 554.4 ms. The **0 calls** label reflects reuse of saved teacher receipts. The isolated desktop matched the final model ID and all 14 events. Later publications brought the total to 16 examples.
