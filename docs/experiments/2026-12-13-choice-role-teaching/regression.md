# Release verification

We ran all 692 Python tests in the WSL checkout. The release build and the sanitizer build each passed all seven CTests. Python test modules ran in separate processes to isolate process-wide serving state and desktop configuration. The study did not switch the AI teacher, compiler mode, neural engine build or promoted sleep layout. [Environment and versions](verification/environment.txt) · [Python test log](verification/python.log) · [Release CTest log](verification/release.log) · [Sanitizer CTest log](verification/sanitize.log)

Run the following from the Linux checkout.

```bash
D=docs/experiments/2026-12-13-choice-role-teaching
env PYTHONPATH="$PWD/scripts:$PWD/tests" bash scripts/dev.sh run python "$D/verification/run_python.py"
bash scripts/dev.sh check
bash scripts/dev.sh sanitize
```

The scientific panels exercise the ordinary serving path through a disconnected network namespace. The full release rerun covered 50 requests plus nine clause recombinations and boundary cases. Every grade and routed numerical value matched the first qualified release. Both negative controls and queries outside learned language coverage are visible individually. The packed readback on the 14 original prompts across five alternative layouts matched the reference byte-for-byte in the archived result. All five assessed layouts used native packed lookup with the existing Python numerical executor. The four desktop studies and the actual inference role inspector were opened under WSLg. [Matched output grades](evaluation/post-veto-regression.json) · [Nine clause-family requests](clause-composition/worker-offline-post-veto.json) · [Packed readback](binding-audit/packed-after-veto.json) · [Native desktop verification](evaluation/native/verified.json)

We checked the two public training windows and their changed prompts against their frozen SHA-256 files. The live top-level checkpoint names and digests matched the frozen 71-record image after Phase 3. Unit regressions additionally cover invalid admission, interruption between guard and executable publication, repeated quantities, review of an older wording when its arithmetic arrives, and competing routing rules. The connected model was used for the acquisition study. The Python regressions use deterministic fixtures for external teacher responses.
