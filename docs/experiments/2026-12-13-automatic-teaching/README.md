# Learning a relationship during conversation

The initial experiments asked two questions. Can ANPM learn what a user means by “it” in an image edit, then transfer that connection to a different house? Can it learn several independently answerable questions about one subject from the connected teacher? All model observations in these experiments came from the local Inkling 2 Mini service in Ubuntu-20.04 WSL2. The desktop kept its personal pathway store. Controlled experiments also used separate empty stores.

## What the default loop does

A completed ordinary fallback supplies the original question, visible teacher answer, model identity and request ID. The existing domain verifier checks a proposed relationship. In the background, the router can nominate wording for the relationship. The five-W worker asks **what** the subject is, **why** it behaves that way, **who** benefits, **when** it is used and **where** it is used. Each supported facet needs evidence of its own. The source question can schedule the other four after one local admission. An unrelated request, a procedural observation or an unsupported domain can receive a five-W review of its evidence. Such a review can identify a missing input or a future lesson. It cannot publish an executable operation.

For the house the teacher selects the editable material. The verifier checks ownership, the changed pixels and preservation of the other parts. The first verified source is local. On a differently constructed house the learner must commit the predicted connection before collecting the grading observation. An independently verified positive result can promote the relation. A failed transfer can quarantine it. The current artifact must still bind to its own verified material. [House experiment, images and independent checks](../2026-12-13-conversational-recolor/README.md)

For explanations each subject has a root and each supported question has a separate relationship. The question and answer supply the source. The verifier asks the teacher to choose the supporting passage and to reject insufficient evidence. Source clause order, evidence references and active scope are retained. Asking about a benefit cannot unlock a date of invention. A more specific question can require a further qualifier or a different pathway. Teacher agreement establishes fidelity to the source. Independent grading is still needed to establish factual completeness. [Frozen questions](../2026-12-13-concept-explanations/panel.json) · [Untouched wording and conditions](../2026-12-13-concept-explanations/reserve.json)

## One question in an empty store

We submitted only “What is RAM?” and waited for the default worker. The first answer and admission took 5,003.86 ms, including 1,672.71 ms for two qualification probes. Four queued lessons ran without another user turn. All four passed both passage checks. The worker also made five verified wording nominations, one per relationship. Each nomination used an alternate facet as a control.

| Subsequent user question | Answer route | Whole request | Inkling positions |
|---|---|---:|---:|
| Define RAM. | ANPM | 0.87 ms | 0 |
| Why is RAM like that? | ANPM | 0.60 ms | 0 |
| Who benefits more from RAM? | ANPM | 0.71 ms | 0 |
| When do systems use RAM? | ANPM | 0.66 ms | 0 |
| Where do we use RAM? | ANPM | 0.54 ms | 0 |

The five answers were measured in the same process after teaching, with teacher calls blocked. The initial answer and its checks used 559 positions. The four additional lessons used 3,219 positions. The five wording nominations added 1,161 positions. These are prompt plus decode positions. Training and service timing are reported separately. A different fresh-process panel graded narrower questions. None of three initially ran locally. After further scoped lessons, ANPM bound all three new phrasings correctly. The answer-content rubric awarded two full passes and one partial. [First teacher call](default-run/first.json) · [Default worker and five local answers](default-run/result.json) · [Independent question panel and grading](../2026-12-13-concept-explanations/README.md)

## An unsupported request

From a new store we asked which shelf held a missing sketch while explicitly withholding the room and the sketch identity. Inkling asked for those two inputs. The automatic reviewer recognized the missing room and shelf information. The worker used another **279 model positions** for the review, published **zero routing rules**, and saved a proposal. This result demonstrates a teaching outcome for an unsupported domain without inventing a location. [Ordinary call](unresolved-first/ordinary.json) · [Five-W receipt](unresolved-first/result.json)

## Timing and storage boundaries

Timing a returned answer, training a relationship, and rendering an image measure different work. The first house took 7.43 seconds of qualification and the second 8.68 seconds. On a later edit ANPM selected and executed the graph in 0.960 ms and the software renderer took 758.12 ms. The warmed Inkling-only edit took 18,561.66 ms of model work and 768.06 ms to render. Each timing is one observation. [Timed pair and asset checks](../2026-12-13-conversational-recolor/README.md)

A teaching claim has a 13-byte header, a 65-byte entry per source, and a 4-byte CRC. Two sources need 147 bytes in this index. The house component binding, executable scene, and evidence have separate storage. The index contains the source hash, verdict and evidence digest. Full teacher observations and transfer predictions stay on SSD. These sizes describe serialized data. They exclude Python or allocator overhead and cannot be used as process RSS measurements.

New qualified claims notify the existing sleep scheduler. The personal scheduler retains its configured trigger. Manual operation and automatic thresholds are separate from inline qualification. The worker waits for foreground activity to subside before starting an exploratory question and monitors the existing RAM reserve while waiting for the teacher. A teacher call already in progress can still compete with a newly arriving request for the single model slot. [Sleep failure, original backlog and recovery](../2026-12-13-sleep-recovery/README.md)

## Reproduce in the Linux checkout

Start the normal native teacher service. Give each run a new output path. The first command asks one ordinary question and waits for the real worker. The second exercises the unresolved path.

```bash
study=docs/experiments/2026-12-13-automatic-teaching
out=$(mktemp -d)
PYTHONPATH=scripts bash scripts/dev.sh run python "$study/check-default.py" "$out/ram"
ANPM_ROUTER_TEACHING=on ANPM_ROUTER_MAX_WAIT_S=1 PYTHONPATH=scripts \
  bash scripts/dev.sh run python "$study/check-unresolved.py" "$out/shelf"
```

In the personal store teaching is on by default. The existing `ANPM_ROUTER_TEACHING` policy supports manual operation or disabling teaching. `ANPM_FIVE_W=off` disables the exploratory questions. `ANPM_FIVE_W_MAX_TOKENS` controls their generation budget. **Training → Router teaching** shows the covered questions, unresolved ones, active source count and latest receipts. **Experiments → 21 · Scene context routing → Teaching a house to change color in conversation** shows the image comparison. [Router and teaching tests](teaching-tests.log) · [Release CTest](ctest-release.log) · [Sanitizer CTest](ctest-sanitized.log)
