# Training discovers dendrites

A new lesson can make an existing calculation useful to another pathway. ANPM now looks for those connections after an accepted training lesson. The costs and conditions for sharing are measured separately from the cost of running Inkling.

## What happened in the personal store

Inkling saw “A tank held 120 litres and lost 15 percent. How much was lost?” and returned **18 litres** with its equation. The numerical compiler verified the equation and identified the base and percentage inputs. The background worker found the same multiply operation inside the existing increase pathway. The base, rate and full ordered operand expressions matched. The worker registered a directed dendrite into the new amount-lost node. The training manifest supplied the question and expected input binding. It specified no destination, donor or edge.

The lesson consumed **401 Inkling positions** and **5.144 seconds** of teacher time. Background qualification and training took **22.93 ms**, including **16.35 ms** of discovery. The growing personal ANPM went from **11 to 12** stored pathways and from **5 to 6** active dendrites. Three active dendrites connect numerical subexpressions. The others connect the oven reader to two conversions and retail scope to percentage arithmetic. Numerical pathways occupied **9,208 → 10,188 resident bytes** by the store's accounting. Reopening the store recovered the same active connections. Resubmitting the lesson used its durable observation without another teacher call. The 10% physical RAM guard was active throughout. [Actual teacher answer](numeric-teacher.json) · [Admission, discovery and recovery](training.json) · [Memory samples](numerical-training-ram.json)

In the native desktop, two independently specified 200-litre questions at 10% returned **20 litres lost** and **220 litres after an increase**. The increase pathway's multiply node supplied 20 litres to the other root's multiply node. The scheduler ran the producer first and preserved the user's answer order. Six nodes executed across the two graphs. This request took **1.23 ms**, used zero Inkling positions and was checked by selecting the actual arrow. [Native screenshot](desktop-discovered-edge.png) · [Carried value and node identities](desktop-discovered-edge.json)

## How a candidate qualifies

1. **Numerical pathways.** For each supported, teacher-qualified expression DAG, the scanner checks the complete equation against its contract using an exact rational polynomial. It indexes reachable internal operations by their operand roles, literal values and ordered children. A flat fee and a percentage can contain the same numeral and still bind to different roles. Maximal shared computations are preferred to separate links for every constituent operation. Each proposed port pairing also runs on six changed rational inputs. A consumer can use a value only when the registered source and target, all the required runtime bindings, and applicable units match. Values live for one request.
2. **Grounded pathways.** An adapter describes an export and the types accepted by potential receiving graphs. The learner enumerates the compatible admitted graphs and requires changed-input evidence for one unambiguous recipient. Four real, digest-bound PNG lessons used 1,530 Inkling positions and taught two oven-to-temperature links in an isolated store. The first example for each direction was insufficient. Different readings completed each pair. Conflicting evidence and multiple qualifying recipients block registration. [Grounded protocol and limitations](grounded/README.md)
3. **Durability.** Numerical and grounded connections use the same compact binary reference format. The active numerical set commits atomically after validation. When a new admission changes the preferred set, superseded certificates remain in a separate archive. This fixed an insertion-order failure that the first batch-only checks missed. After the fix all 30 tested insertion orders converged on the same active connections. A qualified background job commits its result before advancing the lesson cursor. A teacher graph learned in live desktop inference queues a durable background handoff, with recovery on reopen or explicit checkpoint flush.

The installed language binders, input types and OCR adapter delimit the search. The current implementation discovers shared ordered arithmetic expressions and compatible grounded exports. It does not infer arbitrary semantic relationships from text or extract hidden transformer activations. A recognised numerical root cannot authorize a discount without the retail eligibility decision. Reusing an already available intermediate is a separate decision from routing the user's question.

## Cost and correctness

All **13** frozen pair decisions and both multigraph tests passed. In a three-pathway comparison at $87 and 12.5%, the increase graph produced a change of $10.875. The other two pathways reused it. This reduced arithmetic operations from **8 to 4**. Across 101 alternating CPU trials, the optimized connected median was **294.49 µs**, compared with **168.73 µs** for independent execution. Both arms used zero neural positions. The Python reference implementation saved arithmetic but increased elapsed time on this small workload. A donor-last control saved zero operations. Changing the relevant input or unit prevented reuse, including a pair whose products happened to be equal. [Frozen cases](../../../benchmarks/dendrite-discovery/heldout-v1.json) · [Independent findings](independent-findings.md) · [Timing samples](optimized/execution-order.json)

## Running and inspecting it

From the Linux checkout, the native **Training** path and the numerical curriculum CLI run discovery as part of qualification. In **Memory → Persistent ANPM → 3D**, select a dendrite to inspect the sending and receiving operation. Green marks an actual transfer on the selected request. **Experiments → 9 · Automatic dendrite discovery** contains the paired CPU results, training lesson and counterexamples.

```bash
cd ~/projects/anpm
bash scripts/dev.sh run python scripts/train-anpm.py benchmarks/dendrite-discovery/lesson-v1.json --journal "$HOME/.local/state/anpm/pathways/curriculum"
bash scripts/dev.sh run python scripts/discover-dendrites.py
bash scripts/dev.sh run python scripts/path_desktop.py --page Memory
```

The first command resumes the durable lesson in the personal store. The second backfills the discovery pass for previously admitted pathways. The runtime reads established links on a hit. Discovery and evidence acquisition run on the training side.

The final WSL run passed 233 Python tests and all four CTests in both release and sanitizer builds. The documented CLI resumed the same lesson with zero teacher time. [Python results](unittest.log) · [Release](ctest-release.log) · [Sanitizers](ctest-sanitize.log) · [Resumed CLI request](cli-recovery.jsonl)
