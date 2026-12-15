# Teaching ANPM from another model

ANPM can request a proposal from its configured teacher or accept a proposal submitted by an external client. Both routes use the same capability registry, verifier and persistent pathway store. For a registered capability, the teacher proposes an implementation and ANPM grades it against its typed inputs, changed examples and boundary controls. Through example discovery, a teacher can also introduce a new bounded quantity concept. ANPM infers its program, validates the source quantities and connects it to an existing consumer.

## Native host

Use the Release executable for callback lessons and the loopback API. The same C++ host now handles verified discovery, evidence export and import, wording, lesson status and offline query in both launchers. [Measured trial, limitations and reproduction](experiments/2026-12-15-semantic/api/README.md)

```bash
server="${ANPM_BUILD_DIR:?set the Release directory}/anpm-portable-server"
store="$(mktemp -d)/pathways"
"$server" --store "$store" --teach line_subtotal lesson-001
"$server" --store "$store" --host 127.0.0.1 --port 18871
```

The older Python curriculum and plugin examples below document compatibility workflows. The native host uses registered native capabilities.

## Run a curriculum

Run these commands from the ANPM checkout in WSL. Choose a fresh directory to reproduce the two-lesson experiment. Leaving out `--store` for ordinary teaching selects the configured persistent ANPM.

```bash
study_store="$HOME/.local/state/anpm/portable-demo"
pt() { bash scripts/dev.sh run python scripts/portable-teacher.py --store "$study_store" "$@"; }

pt describe
ANPM_TEACHER_ADAPTER=native pt train exclusive_tax first-exclusive-tax

# Use the URL and exact served model ID of the second teacher.
export ANPM_TEACHER_URL=http://127.0.0.1:18870/v1
export ANPM_TEACHER_MODEL='unsloth/Phi-4-mini-instruct-GGUF:Q4_K_M'
ANPM_TEACHER_ADAPTER=http pt train line_subtotal first-subtotal
pt ask 'How much tax and total for 4 notebooks at $3.70 each with 5% sales tax?'
pt result first-subtotal
pt export /tmp/portable-demo.bundle
bash scripts/dev.sh run python scripts/portable-teacher.py \
  --store "$HOME/.local/state/anpm/portable-demo-restored" import /tmp/portable-demo.bundle
```

`describe` shows input and output ports, the result shape, the allowed proposal language, registered verifiers and installed capabilities. `train` gives the model a bounded opportunity to revise an observed proposal that failed its verifier. The default is three attempts. Use `--attempts N` for one through eight. A new revision has its own lesson ID, such as `first-exclusive-tax-r2`. Train returns the entire attempt history and the last result. `teach` requests a single proposal. Pass `--revise EARLIER_ID` to send that lesson's recorded diagnostic back to the same teacher. A stale generation or conflicting previously admitted root ends the transaction.

## Teach through ANPM’s API

Start the loopback server on the selected checkpoint. An external teacher reads `GET /v1/describe`, selects a capability, then submits its proposal and receipt to `POST /v1/lessons`. It can inspect the outcome at `GET /v1/lessons/{lesson_id}`. A stable lesson ID identifies a retry. An optional expected generation protects a client that prepared its lesson against an older version. A client-supplied model identity identifies the submitter's claim. The local verifier establishes what its proposal can execute. [API setup and request fields](portable-teacher-transport.md) · [Third lesson submitted from this chat](experiments/2026-12-13-portable-teachers/api-lesson/teach_and_run.py)

```mermaid
flowchart LR
    A["Curriculum"] --> B["Configured model adapter"]
    B --> C["Inkling locally or a model's HTTP API"]
    C --> E["Candidate and model receipt"]
    D["External teacher calls ANPM's API"] --> E
    E --> F["Compile in a bounded language and run independent checks"]
    F -->|failed| G["Keep diagnostic and observed answer"]
    G -->|another attempt available| B
    F -->|passed| H["Persist graph, source claim and verifier evidence"]
    H --> I["Bind a new request"]
    I --> J["Subtotal pathway"]
    J -->|subtotal in cents| K["Tax and total pathway"]
    K --> L["Answer with teachers disconnected"]
```

## Discover a quantity concept from an example lesson

`POST /v1/discover` accepts a short natural-language lesson. The client supplies a stable `lesson_id` and the `lesson` text. The configured teacher supplies observations, and ANPM searches for a program consistent with them. The current release handles unconditional, uniform groups of individual items, including a supported fixed addition per order. Submit both singular and plural unit names literally in the lesson if users need both.

Start the WSL service on a store with an admitted consumer of a `quantity` port, such as the verified `line_subtotal` capability above. This example uses a fictional packaging unit and prices the individual pieces.

```bash
anpm_service=http://127.0.0.1:18871
curl -sS -H 'Content-Type: application/json' --data-binary @- "$anpm_service/v1/discover" <<'JSON'
{"lesson_id":"packaging-example-01","lesson":"In this shop, a vella is a packet of five individual pieces. Staff call the unit vella or vellas. Each piece is priced separately."}
JSON
curl -sS "$anpm_service/v1/lessons/packaging-example-01"
curl -sS -H 'Content-Type: application/json' --data-binary @- "$anpm_service/v1/ask" <<'JSON'
{"prompt":"How much do 4 vellas cost at $2.15 per item?"}
JSON
```

This is a usage example. Its independent arithmetic expectation is 20 pieces and $43.00. Check the discovery status before interpreting an answer. The measured study includes an earlier incorrect admission and the subsequent source-grounded verifier. [Study, methodology and observed limitations](experiments/2026-12-13-example-induction/README.md)

**What the local verifier checks**

1. The first teacher response describes the count phrases and results at four inputs and chooses a typed result port. Each candidate unit name must occur literally in the original lesson. A second call chooses the result port again, supplies results at three different counts and distinguishes the aliases from unrelated units.
2. ANPM searches a bounded family of one-input integer programs. Demonstrations choose a candidate. Changed inputs test it. Remaining plausible programs must agree throughout the declared domain.
3. A third call reads the original lesson and quotes the source of the per-unit amount and any one-time order addition. The local checker verifies the role and scope of those quotations, accounts for the source’s explicit numbers and compares independent arithmetic against the candidate at **all 64 inputs**. Agreement between two example sets by itself proved insufficient in the first study.
4. A successful admission records aliases, domain, port, evidence identity and compact program. Serving binds the user’s unit and count, runs the admitted program, and passes the resulting `quantity` to an admitted price calculation when requested. Each connection in the trace identifies the producing graph, receiving graph, port and actual value.

The current discovery domain is the integers **1 through 64**, inclusive. The input lesson is limited to 4,000 characters. Conditional bundles, uncertain quantities, conflicting meanings, unsupported language, and source quotations that fail the verifier can produce a `withheld` decision. Teaching can take several model calls. A successful HTTP response may contain a withheld result and its reason. Repeating the identical completed lesson ID returns its retained decision. Resubmitting different text under that ID is rejected. An incomplete job can reuse its saved observations after a transient failure when the same source and teacher identity are available. Check `GET /v1/lessons/{lesson_id}` before retrying.

**Transfer just the discovery evidence**

Export from a source with a verified v2 lesson. Run a second loopback service against the recipient checkpoint, which needs compatible admitted consumer ports. The example below assumes the source listens on port 18871 and the recipient on 18872.

```bash
curl -fsS http://127.0.0.1:18871/v1/discover/packaging-example-01/evidence \
  -o packaging-evidence.json
curl -sS -H 'Content-Type: application/json' --data-binary @packaging-evidence.json \
  http://127.0.0.1:18872/v1/discover/import
```

The `anpm.induced-evidence.v2` JSON packet carries the source lesson, teacher identity, query schemas, three observations, derived evidence and a checksum. The recipient reconstructs the queries, checks the receipts, reruns program synthesis and the source audit, then verifies the graph and evidence against the donor’s proof. Import requires **zero destination teacher calls**. The donor’s provider identity is self-asserted. A local successful replay verifies the recorded relationship and its consistency with the source. This packet transfers one lesson. The registered-capability bundle below handles other portable pathways.

Use an identical packet to resume an interrupted import. A changed packet, incompatible port, unsupported verifier version, conflicting alias or different observation under an existing ID prevents replacement. The HTTP service bounds a request body to 192 KiB. Transport and API errors are distinct from an ordinary `withheld` lesson or `deferred` offline answer. [Local API, authentication and limits](portable-teacher-transport.md)

## What transfers

The portable catalog tracks lessons admitted through this protocol. The binary graph records use the existing ANPM checkpoint format. The teaching journal, model response, verifier version, independent checks and content-addressed witness stay on disk. If publication is interrupted after the response is recorded, ANPM can finish from that observation. If a remote provider completed a request before its response was saved, a retry may require another model call. Bundle import stages, checks and regrades the registered capabilities before publishing to a fresh destination. Importing an identical bundle into its unchanged destination is idempotent. [Bundle format and consistency guarantees](experiments/2026-12-13-portable-teachers/bundle-format.md)

## Extend it to another domain

Install a trusted Python module in the WSL environment, expose a function returning `Capability` definitions, and select it with `ANPM_TEACHING_PLUGINS=module:function`. Each definition owns a named contract, typed ports, a proposal schema, compiler and independent verifier. The compiler emits bounded bytes. The verifier must exercise a positive target and a control. The three initial capabilities cover line extension, exclusive tax and a positional command-line interface. A new domain also needs an executor and a route for using its learned representation. The teacher cannot install code or alter a verifier by submitting a lesson. [Capability interface](../scripts/moc_portable_capabilities.py)

The two-concept purchase route binds a declared item count, dollar unit price and explicit tax rate. It works backward from the requested output ports to find their unique producers. The resulting execution order can differ from the order in which the teachers supplied the programs. Its receipt exposes each graph and the intermediate subtotal in integer cents. The public offline `ask` operation uses this bounded purchase binder. The ordinary ANPM harness additionally exposes the earlier application builder, explanation, scene and other routes. The model contributes the executable procedures in this experiment. The purchase grammar, typed port declarations, rounding contract and tests were supplied by the harness. The port planner discovers the connecting edge from these declarations. The experiment evaluates cross-teacher execution of those procedures. It does not establish independent discovery of a tax concept or arbitrary natural-language composition.

### Feedback on representation

A capability can offer a second proposal schema on revision. The subtotal teacher can send its single arithmetic expression. The sales-tax teacher can send two separate strings containing its expressions for the tax and total. ANPM parses each string as an expression and feeds both through the same integer compiler and independent verifier used for a complete function. A malformed function, a forbidden operator, or a wrong half-cent result leaves the serving generation unchanged. The lesson journal retains the format actually requested, the response actually observed, and the diagnostic that motivated a retry. The examples used for coaching are separate from the frozen application questions.

Open the measured study directly from the WSL checkout with `bash scripts/dev.sh run python scripts/path_desktop.py --study portable-teachers`. Its paired timings include the answer grade for each route. Its assets show the graph identities, intermediate value and output from the recorded request. [Study and frozen results](experiments/2026-12-13-portable-teachers/README.md)

### Retrying a withheld count lesson

A repeated `POST /v1/discover` with the same lesson ID and source can now repair a historical rejection for an unaccounted count. The verifier checks documented naming spans against the aliases and the physical unit linked to the per-unit quantity. “One package is called a kelvo” can identify an alias, while “one additional clip per order” remains an operand. The old result is saved in `before-count-roles-v1.json`. Offline requalification reuses all three original teacher responses and their queries. A missing observation, incompatible referent or unresolved arithmetic keeps the lesson withheld. The response's `source_check.naming_number_spans` records the offsets and role for a reviewed naming number. [Study and counterexamples](experiments/2026-12-13-topic-distillation/phase2/fix/evaluation/README.md)

## Learning from an ordinary conversation

With automatic teaching enabled, a completed Inkling fallback supplies the prompt, its source spans, the visible answer and the teacher request identity to the background worker. The user can continue the conversation before qualification finishes. In a measured empty installation a biscuit question took 3.36 seconds for Inkling to answer and another 19.64 seconds for the automatic worker to persist the reference and arithmetic. Reopening that store with Inkling disconnected produced the correct count on changed inputs. [Empty-profile evidence](experiments/2026-12-13-scope-teaching/acquisition/from-empty/Q08.json) · [Disconnected response](experiments/2026-12-13-scope-teaching/acquisition/from-empty-offline.json)

For a container question the teacher establishes what measured whole the fraction applies to and which unit to count. The worker varies the numbers and contrasts the original whole with an unrelated, unmeasured object. It independently checks the teacher’s arithmetic before recording a reference to the shared numerical graph. Incorrect answers, incompatible units and unresolved references keep the candidate withheld. The next serving process reads the durable result. An upgrade to a verifier can automatically reconsider a preserved foreground receipt. A new review records its own teacher calls and decision, leaving the original outcome available for comparison. [Container study](experiments/2026-12-13-scope-teaching/README.md)

The Phase 3 batch runner uses this conversation path with the configured teacher and persistent store. It records original answers, normal background decisions and separate follow-up proposals under the physical RAM guard. The disconnected evaluator exercises changed requests against a disposable copy. Recovery and queue controls, along with the exact shell commands, are in the [ordered corpus study](experiments/2026-12-13-phase3-next-eight/README.md).

An ordinary fallback can also teach the router which source words supply the operands of an already-admitted count. Inkling identifies the number of alternatives, the number of occupied positions and the permission to reuse alternatives in ordered outcomes. The worker verifies source quotations and separately changes the counts and the permissions. Its durable result can serve new numbers or independently qualified clauses after Inkling disconnects. The implementation supplies the counting family and qualification rules. The teacher supplies the examples, operand spans and candidate rewrites. [Architecture, independent trials and limits](experiments/2026-12-13-choice-role-teaching/README.md)

The applicability study distinguishes a numerical operand from a condition that licenses the calculation. An autonomous background reviewer collects the teacher’s source words and contrasts permissible and forbidden assignments. Independent arithmetic and a neutral teacher answer can expose an incorrect structured label. A separately verified clarification can retain the earlier request and ask the user which consequential interpretation to use. The current scope verifier was supplied with the mathematical counting family. The study measures which new words and cases the teacher could connect to it. [Teaching, deferral and conversation flow](experiments/2026-12-13-count-scope/architecture.md)

A counting lesson can now retain a clarification about which entities correspond or which observable distinctions define a result. The dialogue rechecks the durable clarification before passing the user's reply to an independently admitted calculation. Ordered assignments, one-to-one correspondence and distinguishable alternatives have separate evidence requirements. The phase records direct arithmetic, complete source understanding, changed numerical inputs, and previously unseen wording independently. [Counting study and worked conversations](experiments/2026-12-13-count-meaning/README.md)
