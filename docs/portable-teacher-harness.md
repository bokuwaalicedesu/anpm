# Proposal for a portable ANPM teaching harness

The text below records the original proposal. The implemented text-teaching protocol, supported operations and transfer limits are documented in the [portable teaching guide](portable-teaching.md).

The same persistent ANPM should be able to learn arithmetic from a local model today and a new concept from a stronger model over an API tomorrow. ANPM owns the graph, router, verifier registry and teaching history. A teacher supplies interpretations, examples and candidate relationships. A request that ANPM can already solve can execute with the teacher disconnected.

## What we can reuse

The current text adapter is selected with `ANPM_TEACHER_ADAPTER=module:function`. Foreground text inference and background router probes can call it. A teacher receipt includes model identity, completion status, visible answer, request ID and prompt/decode counters. Existing tests substitute a small in-process provider and exercise an actual transfer lesson, a later teacher-free answer, and rejection when the model changes mid-lesson. These four tests passed locally. A second provider's real service has yet to pass a cross-domain training trial. Native context budgeting, choice decoding, measurement and some image integration still assume properties of the Inkling harness. [Existing adapter](../scripts/moc_connected_teacher.py) · [Tests and results](experiments/2026-12-13-preserved-scene-edits/teacher-interface-checks.log)

## One teacher interface for every domain

I would give ANPM one logical call, `teach(request) → proposal + receipt`. An adapter translates it into a local runtime call or a remote provider's API. The request identifies the lesson and the task: explain a concept, propose an executable relation, bind language to roles, generate alternatives, or critique a proposed change. A provider advertises available modalities, limits, and support for structured responses. A text model could work on a signed scene inventory; a visual question requiring the actual pixels calls for an image-capable adapter.

**What the model receives.** The first part is a short, versioned ANPM teaching guide describing concepts, contracts, pathways, dendrites and the lifecycle of a lesson. The second is generated at request time and contains the relevant known capabilities, available operations and types, the observation that needs explanation, and the allowed proposal schema. For an image edit it includes the sealed parent and grounded objects. For a tax app it includes the component contracts and rounding policy. A lesson can start from an explicit curriculum or an ordinary inference miss.

An example instruction for a newly connected teacher is:

> ANPM learns reusable relationships from examples. Inspect the known inputs, outputs and active graph excerpt for this lesson. Identify which existing capability applies and what relationship is missing. State its inputs, output, prerequisites, and a case where it should defer. If the current operations cannot express the relationship, describe the missing capability. Return a proposal in the supplied schema. ANPM will test it on a different input.

**What the model returns.** A proposal can add a concept, connect typed inputs and outputs, teach a router phrase, narrow an existing rule, or suggest a replacement. It names the source observations and the expected behavior under a changed input. The adapter attaches provider and model ID, reported revision when available, request ID, stop status, duration and reported usage. Structured generation and validated text parsing are two ways to produce the same proposal. Unsupported or missing measurements remain explicitly unknown. Native compute positions and API billing tokens have different meanings.

**How an external model could initiate a lesson.** I would expose three small operations to an LLM client as well. The `describe` operation returns ANPM's teaching guide, capabilities and accepted schemas. The `submit_lesson` operation stages a proposal against a specified ANPM generation. The `get_result` operation reports what passed, what failed and which graph version is serving. An HTTP client or local CLI can use the same contracts. Jobs carry a stable lesson ID so a retried submission can recover its outcome. A remote model gets only the examples and artifacts explicitly selected for its lesson.

**Who can change ANPM.** The local harness checks a candidate on an eligible example, a changed input and cases that must remain untouched or defer. Admission or replacement is a versioned transaction. Conflicting proposals preserve the previous capability until the verifier distinguishes them. If a concept requires a new opcode, source of truth or verifier, the teacher can propose an engineering change with tests and a migration. That change has a separate review path. A persuasive answer or agreement between two models is insufficient evidence of correct execution.

```mermaid
flowchart LR
    Inbox["User miss or curriculum lesson"] --> H["ANPM teaching harness"]
    H --> A["Configured teacher adapter"]
    A --> M["Local model or remote API"]
    M --> P["Typed proposal and model receipt"]
    P --> V["ANPM verifier and held-out cases"]
    V -->|passes| G["Versioned graph or router change"]
    V -->|fails| E["Withheld lesson and reason"]
    G --> Q["Teacher-disconnected replay"]
```

## Changing teachers and moving between machines

A model switch takes effect at a new lesson boundary. An unfinished lesson keeps the teacher identity that supplied its evidence. A second model may independently challenge or extend it in a linked lesson. Teacher-independent operations, such as a typed calculation, can be shared directly. Any stored token IDs, neural activations or KV state belong to the specific model/tokenizer/runtime namespace that produced them.

For moving machines I would use a versioned export manifest containing the graphs, router rules, operation/validator versions, source claims and required artifact digests. References use stable IDs. An importer resolves IDs and rebuilds the RAM index for that machine. Provider credentials and local filesystem addresses belong in runtime configuration. The current experiments still contain machine-local paths, so this is a proposed format.

## First portability trial

Start from one checkpoint. Let Inkling teach one concept and a second real provider teach another through the same interface. Use an arithmetic relation and a language-binding relation so the test covers more than one verifier. Restore that checkpoint on a clean process or machine, disconnect both teachers, and ask for a previously unseen composition requiring both lessons. Compare against each lesson removed in turn. Record correctness, false acceptances, teacher usage by provider, storage growth and serving latency. The first implementation can use Inkling plus one HTTP adapter. Choosing a larger default model can wait for the comparison.
