# How teacher evidence becomes a dendrite

Inkling 2 Mini is the current teacher. ANPM keeps observations from the frozen teacher and qualifies what it can reuse. **A route, a reusable operation and a value produced on one request have different lifetimes.** A router can recognize a discount question even while the buyer's eligibility is unknown. A multiplication can be shared across programs even when two requests give it different operands. A value can cross a dendrite only when the receiving computation has the required bindings.


## Automatic teaching during and between conversations

```mermaid
flowchart TD
    A[Ordinary user request] --> B{Usable verified relationship?}
    B -->|Yes| H[Execute the bound pathway]
    B -->|No| T[Ask the connected teacher]
    T --> V{Domain evidence and controls pass?}
    V -->|Yes| L[Commit a source-local relationship]
    V -->|No| F[Record the missing evidence]
    L --> Q[Queue other questions or propose wording]
    F --> Q
    Q --> W[Five-W background review]
    W -->|Supported new question| T
    W -->|Insufficient evidence| O[Keep an open question]
    L --> P[Freeze a prediction on a different source]
    P --> X{Independent target and controls pass?}
    X -->|Yes| U[Promote within verified scope]
    X -->|No| K[Quarantine the transfer]
    L --> S[Notify configured sleep scheduler]
    U --> S
```

A what, why, who, when or where label identifies a question the teacher can investigate. Each reusable answer still needs grounded source material and a scope check. For a scene edit the parent revision, mesh and material supply that scope. For prose the subject, relationship, and any verified setting or qualifier supply it. [Study and validation boundaries](experiments/2026-12-13-automatic-teaching/README.md)

## Who supplies what

| Component | What the teacher supplied in an actual study | What ANPM supplied and checked |
|---|---|---|
| Retail context routing | Inkling labelled item scope, applicability and price on matched prompts. Twelve of fourteen new observations passed qualification. | The reader bound the item, exception, requested result and voucher evidence. The grammar, product vocabulary and contrast axes were supplied. Removing the new teacher evidence while retaining the new parser dropped correct serves from four to two on nine eligible first-panel prompts. [Qualification and ablation](experiments/2026-12-07-context-composition/retail/independent-findings.md) |
| Numerical pathway admission | For a 120-litre tank losing 15%, Inkling returned 18 litres and the equation `120 * 0.15 = 18 litres`. | The compiler lifted the numbers to bound roles, verified the equation and output unit, and admitted the expression with the teacher receipt. The lesson consumed 401 Inkling positions. [Numerical lesson](experiments/2026-12-07-dendrite-discovery/training.json) |
| Numerical dendrite formation | The teacher examples had already established the two operations being compared. | The learner found the same typed ordered expression, rechecked each graph against its contract and compared port outputs on six changed rational inputs. It chose the actual endpoints and published the connection. A new teacher call per candidate pairing was unnecessary. [Discovery implementation](../scripts/moc_dendrite_numeric.py) |
| Grounded dendrite formation | Four Inkling answers referenced the specific training images through the supplied OCR and image digests. Each direction had two changed readings. | The supplied oven adapter exported a measured reading. Independent expected values and units were checked, and one compatible stored recipient had to qualify unambiguously. A matching port type alone leaves a proposal pending. [Experiment and teacher receipts](experiments/2026-12-07-dendrite-discovery/grounded/README.md) |

A separate compound-task observer was fit offline to labelled examples and produces task facets. Admitting a new graph through an interactive lesson does not itself retrain those classifier weights. The current evidence supports learning selected context decisions and executable relationships from a teacher's visible behavior. General context extraction from a teacher's hidden states remains untested. [Task observer method](experiments/2026-12-07-router-six/README.md)

For a later teacher backend, retain the model and tokenizer identities, prompt-template and engine configuration, exact request and visible answer, input evidence, and the verifier version alongside admissions. The current retail study already archives a model digest and engine and template identities. Keep teacher-specific routing evidence distinguishable when testing whether a numerical pathway transfers across models. [Archived teacher identity](experiments/2026-12-07-context-composition/retail/identity.json)

## What can be consolidated

A read-only WSL audit on 2026-12-07 counted **12 packed pathway records, 61 local nodes, 58 ordered operands and 6 active dendrites** in the personal store. The pathway files totalled **5,968 bytes**. Of those, 85 bytes encoded node arrays including their headers and output indices, and 58 bytes encoded operands. The six active dendrite certificates totalled **857 bytes**. These are serialized data lengths. Arena capacity, process RSS, archived certificates, journals and SSD allocation blocks are separate measurements.

| Current numerical connection | Receiver that must still work after consolidation |
|---|---|
| Increase multiply 4 → amount-lost multiply 4 | The receiving node is the exported final result of the loss pathway. |
| Increase multiply 4 → purchase-discount multiply 4 | The receiving result is the second operand of the price subtraction. |
| Increase divide 3 → remaining divide 4 | The receiving result is the second operand of the retained-fraction subtraction. |

Each of these three receiving sites currently uses one opcode byte and two one-byte operand indices. Their **nine bytes combined** describe the three operators alone. Whole subtrees, source slots, contract identity, proof receipts and the cost of replacement references all need separate accounting. A different representation can increase total footprint even when it stores fewer operation occurrences. The oven and retail dendrites mark boundaries between distinct tasks. Their existence supplies no equivalence proof for deleting either endpoint.

## Proposed purge milestone

1. **Inventory logical sites.** Identify each site by its immutable program identity and local ordinal, paired with a verified graph version or content digest. Existing numerical certificates already carry the contract identities, local ordinals and a structural fingerprint. Moving a node inside a process must preserve its logical identity for traces, open requests and recovery.
2. **Intern immutable computation.** For the first prototype, restrict merging to pure arithmetic with the same opcode, literal, ordered typed operands, binding roles, precision and rounding contract. Intern an instruction definition or expression template. Give each independent invocation its own input bindings and request-local values. The lone question “How much was lost?” must still execute its shared expression when the increase pathway has never run. Changes in amount, rate, unit or request lifetime must prevent accidental reuse of a prior value.
3. **Build a replacement generation.** Rewrite all incoming operands, exports, dendrite ports and logical-to-physical mappings before reclaiming anything. Keep original teaching evidence and versioned trace identities available for audit and replay. Validate types, reachability, operand order and acyclicity after all rewrites. A local equality proof alone cannot authorize a cyclic schedule or a change in effect ordering. First keep raw observations, grounded operations, policy state and effectful nodes outside the deletion set.
4. **Publish and reclaim.** Write and sync the replacement checkpoint and index, then publish the generation atomically. Requests pin the generation they started with. Reclaim the old arena pages only after the last reader releases them and all durable references have a valid target. A typed slot, slab offset or arena-owned pointer can identify the resident instruction during execution. Disk format and cross-generation references need relocatable IDs. A growable contiguous allocation can move on expansion, so any raw addressing scheme must guarantee a stable lifetime or relink its execution plans.
5. **Prove the gain.** Start with a dry-run manifest listing each proposed alias and every dependent reference. Compare standalone roots, combined requests, changed bindings, ambiguous prompts, old checkpoint loads and crash recovery before and after compaction. Measure live instruction and operand bytes, reserved arena bytes, retained checkpoints and p50/p95 wall time for identical requests. Include publication peak RAM while both generations are resident and the 10% available-memory stop. Release an actual purge only after the measurements show a net saving with identical results.

The current study keeps both logical programs intact and uses a verified dendrite for eligible transfers. The durable reference stores contract digests, role and types. Native preparation can resolve those identities once and keep typed handles within an arena generation. The lifetime rules above also apply when future compaction runs concurrently with training. [Binary reference format](../scripts/moc_context_links.py) · [Current packed graph format](../scripts/moc_graph_codec.py)

## Repeating the checkpoint inventory

Run this read-only inspection from the WSL checkout. It decodes existing certificates and checkpoint files directly.

```bash
bash scripts/dev.sh run env PYTHONPATH=scripts python - <<'PY'
from collections import Counter
from pathlib import Path
from moc_context_links import inventory
from moc_graph_codec import layout
from moc_ram import Packed

store = Path.home() / ".local/state/anpm/pathways"
totals = Counter()
for file in store.glob("*.apm"):
    row = Packed.read(file, bytes.fromhex(file.stem))
    if row.nodes:
        _, nodes, operands = layout(row.nodes, row.edges)
        totals.update(nodes=nodes, operands=operands, node_bytes=len(row.nodes),
                      operand_bytes=len(row.edges))
    totals.update(records=1, pathway_bytes=file.stat().st_size)
links, errors = inventory(store)
if errors:
    raise ValueError(errors)
totals.update(active_dendrites=len(links), certificate_bytes=sum(len(link.pack()) for link in links))
print(dict(totals))
PY
```

## Ordinary requests and teachable evidence

The desktop decision has three separate steps. Routing binds the requested inputs and outputs. A hit executes a previously validated graph. After a miss, an eligible compiler still needs a complete teacher observation that satisfies the contract. The Inference window exposes whether no compiler applied, the teacher exhausted the budget, a proposed lesson failed verification, or admission succeeded. A correct teacher answer can therefore coexist with zero new nodes. Repetition alone supplies no extra validation.

```mermaid
flowchart TD
    P[Prompt and live inputs] --> B[Bind the work and requested result]
    B --> G{Compatible pathway in RAM?}
    G -->|Yes| R[Execute with current values or select explanation subpaths]
    G -->|No| T[Inkling generates a visible answer]
    T --> V{Supported lesson and sufficient evidence?}
    V -->|Relative calendar| C[Check teacher date against clock and varied local dates]
    V -->|Integer operation| N[Check two changed inputs against Inkling]
    V -->|Causal explanation| E[Extract clauses and links from teacher text and check source coverage]
    V -->|Absent or incomplete| D[Record why learning stopped]
    C --> A[Admit graph into RAM and checkpoint under store policy]
    N --> A
    E --> A
    A --> G
```

The calendar contract binds the request's clock and zone. The count graph binds integers, including new values. An explanation stores source-backed clauses and typed links derived from the teacher's visible text. Its learned topic descriptors select subpaths on later requests. Its exact compressed original is archived separately for recovery and audit. [Calendar routing](experiments/2026-12-12-relative-day/README.md) · [Count induction](experiments/2026-12-12-count-induction/README.md) · [Explanation teaching](experiments/2026-12-12-sky-explanations/README.md)

## Scene generation from teacher operations

A successful image now supports a second kind of teaching evidence. The scene compiler lowers a supported teacher-written `createScene` to numerical constructors, parameters, material references, ordered scene mutations and output nodes. The object geometry and material relationships supply typed ports. Admission requires a second, independent render from those operations whose PNG bytes and scene statistics match Inkling’s. On a later request, the router checks the learned scene context, substitutes each supported material argument by its node ID, and emits the module for another isolated render. An exact repeat still builds a new scene. New colors produce different pixels with zero Inkling positions. The supported language and topology remain narrow. [Pipeline and code contract](../research/scene-renderer/README.md) · [Frozen visual comparisons](experiments/2026-12-12-scene-pathways/README.md)

Two adjacent routing tests concern ordinary textual inference. Independent calendar questions can invoke separate day graphs against a single clock. Inventory questions bind two counts, action and number-agreeing units before any attempt to learn explanatory prose. [Calendar before and after](experiments/2026-12-12-calendar-compound/README.md) · [Inventory before and after](experiments/2026-12-12-inventory-phrasing/README.md)

## What an unrecognized request teaches

When a normal foreground request reaches Inkling, the shared router journal records the missed request or independently executed subtask. Inkling's visible response can support pathway admission and a separate routing lesson. The background trainer asks for a domain or scoped language proposal and applies the available independent verifier. Unverified, ambiguous and unsupported proposals retain their reasons in the research record. A verified rule still has to bind all required inputs against an admitted graph on the next request. The Training view exposes the distinction between queueing an observation, withholding a proposal and publishing a rule. [Training flow and configuration](continual-training.md#router-teaching-after-an-ordinary-fallback) · [Live text and scene results](experiments/2026-12-12-automatic-scene-router/README.md)

For a one-owner inventory question, the current holding and a transferred count must refer to the same item. The incoming transfer frame binds the speaker as receiver and an external person as source. The original teacher answer and two changed-count observations must agree on one arithmetic operation. The graph can then operate on fresh values and another supported giver. A distinct verb can require its own lesson. Requests involving another owner, an outgoing transfer, packaging or conditions are outside this particular incoming graph. [Incoming transfer study](experiments/2026-12-13-inventory-transfer/README.md)

## Learning who gains or loses an item

In the initial incoming-transfer experiment, a programmer supplied the slots for the receiver, giver and requested holding. The router could nominate inventory arithmetic, but that nomination supplied no evidence about whose quantity changed. The current transfer learner treats the action wording and the position of the other person as inputs to a lesson. The owner is the speaker in this supported construction. Inkling nominates incoming, outgoing or neither. The verifier checks the speaker’s original result, changes the quantities and counterparty, and asks for the final holdings of *both* people from independently specified starting counts. Opposite directions produce different predictions even though the total across the two people is conserved. A second-item probe can also qualify a construction for a bounded class of physical count nouns. A disagreement on that probe keeps the construction specific to the first item.

```mermaid
flowchart TD
    Turn[New user turn] --> Bind[Bind speaker, action wording, item, count and counterparty]
    State[Verified holdings in this conversation] -->|Ground an omitted count or unique item| Bind
    Bind --> Gate{Verified graph for this construction?}
    Gate -->|Yes| Execute[Evaluate opening count and transfer amount with the stored operation]
    Gate -->|No| Teacher[Ask the connected teacher the ordinary question]
    Teacher --> Propose[Ask who gains or loses]
    Propose --> Verify[Change counts and counterparty and check both final holdings]
    Verify -->|Consistent| Store[Admit compact graph and checkpoint its evidence]
    Verify -->|Inconsistent or incomplete| Keep[Keep prior holdings]
    Store --> Update[Publish the verified holding to this conversation]
    Execute --> Update
    Update --> Next[Bind the next clause or turn]
    Bind -->|Ambiguous reference| Clarify[Ask for the missing item or starting count]
```

For a compound turn, the second action can consume the first action’s result. Verified holdings commit together. A question about a future possibility leaves today’s holdings in place. Starting a new conversation clears these per-speaker quantities. Admitted pathways remain available when the store is reopened. Each trace identifies the source turn for an inherited quantity, the graph operation, the original teacher positions and the cost of qualifying a new direction. [Study protocol and acceptance rules](experiments/2026-12-13-session-transfer/METHOD.md)

### How a missed scene edit becomes a teacher example

A rendered answer can contain evidence for an operation that the router missed. For the ring study, the earlier worker recognized a new composition but had no identity for its predecessor. A new blue-ring scene alone could not establish which object the user intended to edit. The learning job now carries the same-conversation parent revision, the requested change and the qualified child. Inkling identifies the changed object and nominates a material-bearing mesh separately in both programs. Numeric mesh IDs are local to each program. A verifier checks one diffuse-material owner, color, identity of the intended object, and negative probes. The admitted rule supplies a destination for a color in a new scene. The scene's existing camera, geometry and other materials remain bound to that scene's sealed revision.

```mermaid
flowchart LR
    A["Unresolved edit and sealed parent"] --> B["Inkling outputs a scene"]
    B --> C["Qualify the child graph and render"]
    A --> D["Queue parent, request and child"]
    C --> D
    D --> E["Inkling nominates property and mesh in each graph"]
    E --> F{"Role and negative controls pass?"}
    F -->|yes| G["Persist the scoped object-to-material rule"]
    F -->|no| H["Record why the lesson was withheld"]
    G --> I["Bind the role to an eligible material in another scene"]
    I --> J["Update color and render"]
```

The independent experiment removed the new ring rule while preserving the learned scenes. The eight requested recolors went from six ANPM hits to zero. Explicitly preserving another object in a second sentence still caused deferral. The earlier full-restatement repair can directly select a matching parent. That deterministic route and a request which specifically consumes a learned relation have separate trace fields. [Teacher study](experiments/2026-12-13-ring-color-followup/teaching/README.md) · [Independent transfer test](experiments/2026-12-13-ring-color-followup/independent/README.md)
