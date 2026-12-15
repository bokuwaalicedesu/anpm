# Teaching a third capability through ANPM’s API

This follow-up starts from a verified import of the two-teacher bundle in its own persistent directory. The serving graphs that produced the price and tax are already present. The new lesson teaches how to build a positional receipt program. Codex authored the proposal in this chat and sent it through a real loopback HTTP connection to ANPM. Its six operations gather arguments, check their count, parse integers, enforce their range, apply the calculation and print the requested labeled outputs.

ANPM checks the requested generation, compiles the proposed ordering, runs an independent verifier against a geometry calculation and invalid CLI calls, and records a witness. Its evidence identifies the submitted origin as client-asserted. The API exchange records the submitted JSON, acceptance, lookup and catalog change. There is no API token-usage estimate for the chat-authored lesson.

The script then stops the teaching endpoint, launches the ordinary ANPM request harness in an isolated network namespace, generates a Python receipt app for sticker sales at an explicit fictional 6.25% tax rate, and executes the resulting artifact. The checks cover an ordinary sale, a half-cent tie, a zero-quantity sale, a negative value, a missing argument and a fractional input. The captured source is available as a standalone file.

Run in WSL with a fresh result directory to preserve the original measurements.

```bash
trial=docs/experiments/2026-12-13-portable-teachers
PYTHONPATH="$PWD/scripts" bash scripts/dev.sh run python "$trial/api-lesson/teach_and_run.py" \
  /tmp/anpm-api-lesson-repeat "$trial/transfer/two-teachers.bundle"
```

[Actual HTTP submission](measured/api-exchange.json) · [Verified execution trace](measured/offline-run.json) · [Generated receipt app](measured/sticker-receipt.py)

The observed admission changed generation 2 to 3 in a 471.84 ms localhost round trip including independent CLI tests and checkpoint publication. The normal, disconnected ANPM request generated the new app in 18.93 ms and recorded zero teacher calls. All six executions passed. For six stickers at $3.19 apiece the app printed a 1,914-cent subtotal, 120 cents of tax and a 2,034-cent total. The first verification process encountered WSL's permission restriction on reading the init process’s namespace ID. The corrected checker compares its own namespace with the ID captured by the parent immediately before isolation. It verified the already admitted lesson without submitting it again.
