# Native teaching host and desktop maintenance · 15 December 2026

## What changed in serving

The bare C++ HTTP executable used a null hook table. On an isolated copy of the historical two-concept store, the former Python host listed both concepts, found the discovery lesson and computed 25 loose items at $0.25 each. The old executable listed zero, returned 404 for the admitted lesson, 503 for discovery and evidence export, and deferred the purchase. [Before](before.json) · [After](after.json)

Both the executable and the compatibility binding now start the same C++ host. It binds the native discovery, evidence, wording, active-record and lesson-result interfaces above the base server. Offline purchase execution checks the learned unit and pricing basis. A negative lookup error fails closed. The lower-level ABI still allows embedders to omit callbacks, which deliberately returns 503 on discovery. Local HTTP requests cannot set trusted lesson identity or supply a replay file path. The outbound callback uses the configured teacher transport and the existing capability verifier. The native host serializes writers separately from readers. A test held a discovery job lock, issued a simultaneous purchase question and confirmed the answer arrived before releasing the job. Embedders using the base server retain the original serialized hook contract.

## Fresh connected trial

I used an empty, disposable WSL store, the existing local Inkling 2 Mini observer on port 18769, and the Release executable. No user store was changed. I kept the 10% host memory floor. The teacher's existing bounded compiler remains responsible for executable content. The native server does not execute free-form submissions.

| Stage | Teacher calls | Input positions | Output positions | Observed result |
|---|---:|---:|---:|---|
| [Callback](connected-callback.json) and [same ID retry](connected-repeat.json) | 1 | 313 | 47 | The subtotal passed both checks. The retry returned the original receipt. |
| [First discovery](connected-withheld.json) | 3 | 1,473 | 193 | “One noret” left an explicit count unaccounted for in the source audit. The [subsequent question](connected-withheld-query.json) deferred. |
| [Second discovery](connected-discovery.json) | 3 | 1,473 | 193 | I changed “one noret” to “a noret” under a fresh ID. Four demonstrations, three challenges and a source audit verified five items per noret for inputs 1 through 64. |
| [Offline ask](connected-query.json) | 0 | 0 | 0 | Four norets at $2.15 per item produced 20 items and a $43.00 total. The quantity edge and both graph IDs are in the trace. |
| [Wording lesson](connected-wording.json) | 2 | 936 | 280 | The teacher's changed examples predicted 200 and 400 cents where 1,000 and 2,000 were required. The verifier accepted zero patterns. A [new question](wording-query.json) deferred. |
| Total | 9 | 4,195 | 713 | 4,908 positions and 31.703 seconds summed across teacher receipts |

[Teacher work by request](teacher-work.json) · [Checkpoint](checkpoint/) · [SHA-256 manifest](checkpoint.sha256)

The image of the two programs contains 7 bytes of executable code. Their two APM files total 1,109 bytes. The complete saved trial checkpoint occupies 33,994 logical file bytes, including trials, claims and proofs, excluding logs and lock files. These figures do not estimate process RAM. The teacher elapsed sum excludes HTTP, qualification and checkpoint work. The trial tests an existing count representation and an existing consumer. It does not demonstrate open-domain language comprehension. The source change was manual and neither withheld result counts as learned.

A separate archived tessel check exposed a serialization incompatibility. Earlier requests used insertion order for JSON fields inside a user message. The C++ serializer sorted the keys. The verifier correctly refused a different message. The replay adapter now reconstructs the exact previous order from current inputs and preserves the full query, schema and identity checks. Three recorded wording variants requalified with no new teaching. Six tessels at $2.10 produced 42 items and $88.20. Appending a space to the saved query failed with 400 and left the active artifact unchanged. This is historical replay, separate from the new noret wording failure.

## Desktop lifecycle

The desktop starts one native owner per store using a nonblocking file lock. If automatic sleep is off and teaching is off or manual, no owner starts. The C++ host calls the existing router worker one batch at a time. It respects batch thresholds, oldest-item wait, retries, foreground priority, the reserve and the worker service lock. It uses the existing sleep manifest and policy, including manual mode. Checkpoint notifications use C++ hooks. Reconciliation also runs on startup, after completed batches, when the store directory changes and every 60 seconds to find nested publications. Closing the UI joins the worker after the active batch. Other callers can continue to use the explicit worker API. A long teacher call can delay shutdown.

[Native owner test](maintenance-native.log) covers disabled startup with no new directory, duplicate ownership, manual policy, foreground pause, a simulated reserve stop, durable recovery and two queued clarification receipts. The fixture disables automatic follow-up inquiries to isolate queue ownership. No new inference or promotion is claimed by that test. The [desktop checks](desktop-tests.log) exercise startup with the former Python maintenance methods disabled, native notification hooks, policy display and owner release on window destruction. The first isolated run also exposed stale Tk timers in Training and Experiments. The UI now cancels callbacks when a panel is destroyed. The combined rerun passed all 16 cases without Tcl timer errors.

[Native server checks](portable-native.log) · [10 Python integration checks](portable-tests.log). A concurrent build briefly reduced available Windows host memory to 9.299%, so guarded fixtures stopped. The final run passed after a fresh measurement of 12.742%. No reserve override was used to resume the live study.

### Follow-up on queue ownership

The renderer previously launched the legacy Python router worker after a fallback. In desktop mode, image, preservation and text receipts now enter the C++ worker journal through the native ABI. The child suppresses its own scheduler launch and the desktop reconciles durable commits. A preservation receipt must retain the two teacher IDs and matching conversation, parent and child revisions. This check establishes eligibility for review only. The native worker still needs a registered scene qualifier to promote the full set of specialized edit rules. Scene qualification, editing and the standalone research launcher retain Python paths. The change does not claim full image-teaching parity.

[16 targeted cases](queue-and-concurrency.log) passed after the ownership and server changes. They include native queue capture with the legacy writer and launcher disabled, duplicate observations, bypass and off modes, a mismatched conversation, the blocked discovery experiment, and existing UI and HTTP regressions. The native portable and maintenance tests also passed again.

## Reproduce

Use the project's WSL Release build and its configured native observer. Run commands below from the checkout. The unit tests take disposable copies, including for evidence import. The final command invokes the teacher. To repeat both new discoveries, POST each saved lesson ID and lesson text from the checkpoint's example-induction-v1/jobs request files to /v1/discover in order. Submit only the two public fields. For wording send lesson_id, graph_id and prompts from the saved wording request to /v1/discover/wording. Fresh model samples may differ.

```bash
export PYTHONPATH=scripts:tests
export ANPM_CHECKPOINT_DIR="$(mktemp -d)/pathways"
export ANPM_AUTO_SLEEP=off ANPM_ROUTER_TEACHING=off
bash scripts/dev.sh run python -m unittest test_portable_native_host test_portable_server test_induced_route
bash scripts/dev.sh run python -m unittest test_maintenance_desktop test_path_desktop test_training_desktop test_request_map
bash scripts/dev.sh run python tests/test_portable_native_host.py --observe
(cd docs/experiments/2026-12-15-semantic/api/checkpoint && sha256sum -c ../checkpoint.sha256)
export ANPM_TEACHER_ADAPTER=native
"${ANPM_BUILD_DIR:?set this to the Release build directory}/anpm-portable-server" \
  --store "$ANPM_CHECKPOINT_DIR" --teach line_subtotal semantic-callback-01
```
