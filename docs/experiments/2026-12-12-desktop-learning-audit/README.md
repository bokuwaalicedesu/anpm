# What the desktop learned on December 12

The personal desktop history recorded 18 requests from 22:06 to 22:29 JST. Inkling handled 15. Two of its answers produced reusable calendar pathways. Three requests ran on ANPM. Thirteen fell back without producing a new lesson. A subsequent replay of all 18 against the repaired personal store passed its checks with zero Inkling positions. The atmosphere check counted the 14 learned clauses and their three assembled paragraphs. The exact original teacher wording remains separately recoverable from its compressed archive. [Historical rows](desktop-traces.json) · [Personal replay](all-personal-retests.json) · [Atmosphere evidence](../2026-12-12-sky-explanations/README.md)

## What happened in the original session

Times below are end-to-end request observations in arrival order. “Learned” requires a recorded admission and “local” means an ANPM response with zero model positions. The native event stream has a matching route and finish for each of the 15 teacher calls. The application records the request variant but does not identify the person or automation that submitted a particular prompt. Two fixed-clock December 7 demonstration records were excluded. [Reproduce the filtered export](audit.py)

| Request | Original times | What ran and what it learned |
| --- | --- | --- |
| Why the sky looks blue at midday and sunsets look red, twice | 15.60 s, 15.51 s | Inkling returned an explanation both times. The reference score or margin was insufficient and neither request produced a lesson during that session. Later, the source answer was admitted by historical backfill. The duplicate supplied no new graph nodes. |
| “what day is today ?”, twice | 2.084 s, 0.867 ms | Inkling answered Saturday, 2026-12-12 and taught the local-date and formatting operations. ANPM used that pathway on the next request. |
| Tomorrow’s weekday and ISO date, Los Angeles then Tokyo | 3.022 s, 0.8 ms | Inkling answered and taught the tomorrow pathway on the Los Angeles request. The Tokyo variant bound a new zone and used the same durable contract. |
| Remaining contents and increased contents, each starting from 200 litres | 3.1 ms | ANPM returned 180 and 220 litres. Both graphs were present and the trace recorded one inter-pathway transfer. |
| “If I have 200 apples and I eat 3 how many do I have left ?”, twice | 1.95 s, 1.98 s | Both teacher answers said 197 apples. The reference score or margin was insufficient and no count lesson was recorded. |
| “200 apples minus 3 apples”, twice | 1.85 s, 1.77 s | Inkling returned 197 apples each time. The domain score or margin was insufficient. |
| “200 - 3”, twice | 1.93 s, 1.75 s | Both teacher answers gave 197. The domain score or margin was insufficient. |
| “what is 10%  of 200”, twice | 19.12 s, 19.44 s | The binder expected a percentage *change* involving an event. The ordinary teacher call also reached the limit after 1,023 generated decode positions on each run. Both visible answers were empty. |
| “what day is tomorrow” with or without a question mark, three times | 3.81 s, 3.38 s, 4.35 s | Inkling correctly returned Sunday, 2026-12-13 each time. The router classified the wording as non-calendar before lookup, although the earlier tomorrow pathway already existed. |

The historical date and clock came from each original request. Both newly admitted calendar contracts were present under their matching content IDs at audit time. The replay fixed each original clock, reopened the persistent personal pathways and disabled the native teacher function so unintended fallback would fail the test. Its end-to-end timings cover a replay in one Python process and exclude launching the desktop window. [Personal replay method](retest-history.py) · [Arithmetic induction outcomes](../2026-12-12-count-induction/README.md)

## How the percentage question now learns

An explicit percentage-of request supplies a base, a rate and a requested part. A loss event and a measurement unit are optional for that meaning. The existing amount-of-change graph already computes the same expression, so the binder can use its previously validated numerical contract. A scalar request has no unit. For explicitly countable units a fractional item count still defers. Unbound operands, extra operations or alternative quantities also defer.

An empty store first asks Inkling. The system asks for a result and an equation on two lines. The ordinary teacher uses a whitespace-only assistant continuation and a bounded llama.cpp output grammar. Inkling chooses the digits, operators and operand order. Admission checks the displayed result and unit, derives a graph from the visible equation, then proves its polynomial identity for variable base and rate using rational arithmetic. Repeating a single correct numerical answer cannot satisfy that proof.

| Full request in the final test | Answer | Route | Elapsed | Prompt / decode positions |
| --- | --- | --- | ---: | ---: |
| What is 10% of 200, empty | 20, with the equation 10/100 × 200 = 20 | Inkling and admission | 1,003.734 ms | 91 / 12 |
| Same question after reopening | 20 | ANPM only | 0.515 ms | 0 / 0 |
| Find 12.5 percent of 64 | 8 | ANPM only | 0.328 ms | 0 / 0 |
| Compute 125% of 40 | 50 | ANPM only | 0.286 ms | 0 / 0 |
| What is 7.5% of 240 litres? | 18 litres | ANPM only | 0.321 ms | 0 / 0 |
| Calculate 0% of 85 | 0 | ANPM only | 0.262 ms | 0 / 0 |
| Original percentage question, personal store | 20 | Existing ANPM pathway | 0.459 ms | 0 / 0 |
| 12.5 percent of 64, personal store | 8 | Existing ANPM pathway | 0.329 ms | 0 / 0 |

The five post-admission requests each used a newly opened store handle. Their answers generalize across both arguments, a fractional rate, a rate above 100, a zero rate and a unit. In the actual personal store the receipt traces to an earlier teacher request, `1fbcbccabfa746c5bfb6d91c04cb1a3c`. The new binder immediately reached that proven graph. Request timings have one sample per row. They include ordinary application work and exclude process startup and constructing the store handle. These timings describe route behavior on this machine. [Full results](percentage-results.json) · [Reproduction script](percentage.py)

Earlier development attempts explain the evidence-format change. An unconstrained model response finished but failed the two-line proof contract. The first grammar let its last number grow without bound, so Inkling kept emitting decimal digits until its token limit. Finite numerical fields and an explicit terminating newline corrected that failure. Two preliminary runs mentioned multiplication and division in the teacher instructions. The final measurements above used no operator or operand-order hint. [Unconstrained result](percentage-unconstrained.json) · [Unbounded number diagnosis](percentage-unbounded-grammar.json) · [Earlier teacher prompt](initial-format/percentage-results.json)

## Reproduction in WSL

From the ANPM checkout, the audit reads the personal log through the recorded final request ID. The separate percentage study creates a temporary empty store, then optionally exercises an already admitted personal graph. Use a new output directory when repeating a study to preserve the published timings.

```sh
python3 docs/experiments/2026-12-12-desktop-learning-audit/audit.py
bash scripts/dev.sh run python docs/experiments/2026-12-12-desktop-learning-audit/percentage.py --output /tmp/anpm-percentage-study --personal
bash scripts/dev.sh run python -m unittest discover -s tests -p 'test_*percent*.py'
```

## Verification and viewing in the desktop

The restarted native WSLg app shows the six comparisons under **Experiments → 19 · Desktop teaching and routing → What did ANPM learn from my desktop requests?** Each comparison carries the historical Inkling run, corrected personal ANPM run, and timing scope. The Cases tab also includes the controls. Selecting an older trace in Inference displays that trace's original outcome. New submissions use the current router and the persistent personal store. [Native study smoke test](native-view-smoke.json) · [Running services and visible window](restarted-desktop.log)

The final module-isolated project run passed 402 Python tests. The Release and ASan/UBSan configurations each passed seven CTests. The independent scene-renderer module passed its 12 tests, including isolated rendering and shutdown. [Python results](project-regressions-final.log) · [Release tests](ctest-Release.log) · [Sanitizer tests](ctest-Debug.log) · [Rendering tests](../2026-12-12-scene-rendering/all-module-tests.log)
