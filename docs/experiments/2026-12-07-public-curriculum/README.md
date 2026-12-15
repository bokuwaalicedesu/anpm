# Teaching ANPM with other projects’ public prompts

Can an external corpus supply the questions while the local Inkling checkpoint supplies the computations? In this pilot a public training question yielded a verified percentage pathway. The growing ANPM retained it after restart and used it on two new questions. A broader sample measured which experts Inkling selected. These are two separate experiments with different denominators.

## What ran in WSL

| Panel | Inputs | What was measured |
|---|---|---|
| Teacher exposure | Six fixed SmolTalk training inputs across conversation, math and Python | Native Inkling answered all six in 32.69 s of summed requests, evaluating 385 prompt and 1,710 generation positions. The two math answers and both generated functions passed independent checks. Two greeting controls were ungraded. No graph acquisition was attempted on these six. |
| Expert selection | The recorded prompt and consumed output tokens for the same six | A separate CUDA reference pass observed 804,480 top-eight assignments across 48 logical visits. It reached 3,021/3,072 physical layer–expert pairs and 5,863/6,144 logical visit–expert pairs. Its next-token argmax agreed with serving at 1,698/1,716 checked positions. |
| Training and transfer | One targeted GSM8K training question, two new supported prompts and one ambiguous guard | Inkling answered the source question. The existing compiler proved the visible equation and added one new contract to the personal RAM store. Its seven nodes and six edges compute the quantity remaining after a percentage reduction. |

The native requests used the RTX 4070, the 8GB Inkling GGUF, a 2,048-token serving context, one slot, greedy decoding and disabled prompt caching. The two studies used different system prompts. The six broad exposure requests had no percentage instruction. The targeted teaching request asked for a value with units and a visible equation. All reported native calls reached EOS. The 10% reserve was active during acquisition. The reference probe sampled a minimum of 19.155% available physical RAM on Windows. [Environment](environment.json) · [Frozen broad sample and grades](source-method.md) · [Expert measurements and parity](expert-exposure/README.md)

## What the growing graph learned

Inkling solved a newspaper problem involving an $80 subscription and a 45% discount. The published solution was withheld from Inkling. Its answer was $44. The compiler used human-supplied argument roles, generalized the visible equation to `base × (1 − rate / 100)`, and checked polynomial identity for the supported domain. Inkling took 7.893 s for the source lesson. Background qualification took 20.530 ms. Persisted contracts grew from 9 to 10. Retained pathway RAM grew from 6,932 to 8,168 bytes, and checkpoints grew by 987 bytes. A purchase-discount graph already existed under another contract. This particular admission added a reusable remaining-quantity procedure in the percentage domain. [Lesson and matching graph](gsm8k-lesson.json) · [Restart check](gsm8k-restart.json)

| Fresh prompt | Correct output | Inkling only | ANPM only | Inkling positions, direct / ANPM |
|---|---|---:|---:|---:|
| A tank held 360 litres and lost 15 percent. How much remains? | 306 litres | 8.511 s | 2.417 ms | 576 / 0 |
| A shipment contained 240 boxes and lost 5 percent. What is the remaining quantity? | 228 boxes | 5.362 s | 0.337 ms | 424 / 0 |

These are single wall-clock observations using the full client call on each supported prompt with tracing and history settings documented in the targeted study. The third, ambiguous prompt was tested only for a routing decision. A numerical FLOP-based NCAR was unmeasured. The saved model equations and graph represent an observable calculation. The coverage probe counted expert selections and did not recover the transformer’s internal arithmetic as ANPM nodes. [Matched Inkling controls](gsm8k-controls.json) · [Timing method and limitations](gsm8k-study.md)

## Which examples should come next?

Measuring distinct experts once has rapidly diminishing returns. The first greeting reached 2,073 physical layer–expert pairs. The final code prompt added only 15 to the cumulative count in this fixed order. Applying the unchanged percentage binder to the first 1,000 GSM8K training rows gave zero matches. Among three manually classified discount candidates, two were eligible forward discounts, both unrecognized. Percentage wording occurs in 145 rows and includes problems outside this graph's scope. The denominator of all eligible examples in the prefix is unknown. [Audit with source and binder digests](gsm8k-binder-audit.json)

The next controlled comparison is uniform sampling versus selecting fresh, independently checkable operations and combinations, with an equal Inkling token-position budget. Preserve examples the current router misses. Have Inkling propose typed input roles for them. Qualify proposed bindings on independently authored quantities, reversals and missing-input controls before they can teach the router. Freeze wording families and evaluation examples before choosing the training batch. Track correct answers served on the untouched panel, wrong acceptances, new validated pathways per 1,000 teacher positions and retained bytes. Use marginal expert exposure as a secondary diagnostic. [Public datasets, provenance and sampling plan](../../public-teacher-curricula.md)

## Reproduction

The desktop study is in **Experiments → 6 · Continual pathway training → Learning from other projects’ public prompts**. Its paired timings show both model outputs and both request times. The Cases view includes the six broad teacher outputs, each independent grade and the ambiguous routing result.

The following commands use a fresh directory for an independent broad run. Reusing that directory resumes verified, completed observations. The link after the commands gives the separate targeted and expert-probe procedures.

```bash
work=$(mktemp -d)
bash scripts/dev.sh run python scripts/prepare-smoltalk-pilot.py --verify-remote
bash scripts/dev.sh run python scripts/with-training-ram.py --report "$work/observation-memory.json" -- \
    python scripts/observe-public-curriculum.py --output "$work/observations"
bash scripts/dev.sh run python scripts/grade-smoltalk-pilot.py "$work"
```

[Targeted lesson and direct controls](gsm8k-study.md) · [Instrumented reference procedure](expert-exposure/README.md) · [Python regression suite](unittest.log) · [Release CTest](ctest-release.log) · [Sanitizer CTest](ctest-sanitize.log)
