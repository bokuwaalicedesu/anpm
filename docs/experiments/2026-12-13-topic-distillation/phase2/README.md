# Can Inkling teach pricing patterns around one topic?

This pilot separates three things that otherwise look alike in a transcript: an example suggested by Inkling, a numerical claim checked against independent shop facts, and an executable pathway ANPM can serve with the teacher disconnected. We seeded one type of packaging and one billing rule. All tuition came from the native Inkling 2 Mini API. There was no update to Inkling’s weights, the ANPM router, the numerical instruction set or the source verifier.

## Experiment

A *kelvo* contains five loose washers. An order adds two loose washers once, regardless of how many packages were bought. A per-washer price applies to every washer delivered. Hence buying n kelvos at c cents per washer costs (5n + 2)c cents. With a package-denominated price a different interpretation applies. ANPM’s tested purchase interface accepts a per-item price and should defer other interpretations. These are fictional conditions supplied by the investigator, so the arithmetic in the oracle is independent of Inkling.

The frozen protocol gives three purchases at different counts/prices and three scope controls. The positives exercise the same relation with different inputs, and use the already admitted generic price pathway. They test numerical transfer. They do not test broad language understanding. None of these test prompts or price/count combinations were passed to the teacher. Inkling incidentally used a count of three in an exploratory example; that purchase uses a different price. [Original protocol](protocol.json) · [Digest](protocol.sha256)

1. Measured ordinary ANPM inference on a scratch copy of two pre-existing, teacher-validated goods pathways. All three purchases deferred before teaching. Ran all evaluations with the native teacher disabled and unreachable in a private WSL network namespace.
2. Requested four pricing families with a typical example and a contrast, together with a concise explanation of the seeded shopping rule. A separate native request supplied six numbers for two new orders, alternating between per-washer and per-package prices. The external integer oracle graded all six.
3. Submitted the teacher-written source unchanged to the existing discovery API. It requested demonstrations, disjoint numerical challenges, and a third source audit. Checked whether a new program was actually admitted and executed.
4. After the first source failed, registered a single recovery attempt. Inkling received its previous source, the original facts, and the exact reason for rejection. It was asked to disambiguate numerical quantities from grammatical examples, and to propose two further families. No held-out case was supplied. Retained the initial failed store and scored its distinct successor on the same frozen cases. [Corrective protocol](repair-protocol.json) · [Digest](repair-protocol.sha256)

## Independent contrast check

| Order | Delivered washers | Total at the per-washer price | Total if the price is per package |
|---|---:|---:|---:|
| 6 kelvos, 23¢ | 32 | 736¢ | 138¢ |
| 15 kelvos, 41¢ | 77 | 3,157¢ | 615¢ |

Inkling supplied **6/6 correct values**. That is evidence for the teacher’s understanding of these examples. Only a subsequently qualified ANPM graph counts as transferred capability. [Actual teacher output](contrast.json) · [Oracle and grade](contrast-grade.json)

## First acquisition

Inkling supplied four initial examples as requested. All four named their family “unit pricing.” All four ordinary examples use the same package multiplier and once-per-order addition. Their contrasts mention other charging bases, but include an underspecified flat fee and an example which repeats the original calculation. Counting four prompts as four distinct mastered families would overstate coverage. [Curriculum proposals](proposals.json)

The new lesson correctly identified five washers per kelvo plus two per order. Inkling gave consistent values on all seven numerical examples. Its source nevertheless began “One package is called a kelvo,” adding an unassigned numerical statement according to the verifier. The executable relationship was withheld. Every purchase still deferred, and the controls still deferred. [First receipt](acquisition.json) · [Teacher’s exact source audit](pilot-store/example-induction-v1/jobs/inkling-topic-kelvo-initial/source-audit.json) · [Disconnected first-pass results](after-offline.json)

The guarded runs use the project’s 10% available-RAM floor. Prompt positions, decode positions, study-store checkpoint sizes, and ordinary offline request latencies are different measurements. The pilot does not update the personal pathway store. The scratch qualification store and re-opened after-state are archived next to the individual evidence receipts.

## What the feedback round changed

Inkling repeated its original source word for word, including the unused “One”. The verifier again withheld the source. A diagnostic reconstructed the numerical program from its observations: both attempts produced the same five bytes, and both matched the independent 5n + 2 oracle on **64/64** possible inputs. No admitted program existed for execution. A numerically correct fit can fail source validation. [Feedback and repeated lesson](repair-proposal.json) · [Second admission decision](repair-acquisition.json) · [All 64 diagnostic values](candidate-diagnostic.json)

Three eligible purchases and the three controls deferred on all three measured runs. The scored prompts resulted in zero teacher connections. The second directed curriculum prompt produced a reverse-pricing suggestion and a comparison suggestion. The former proposed dividing washers by orders to recover a monetary price; that quotient has the wrong units. Neither was qualified. Over all **9 native calls** the pilot processed **4,572 prompt and 1,138 decode positions**, or **5,710 total**. Correctly served fresh purchases per thousand teacher positions was zero. The verifier remained conservative, with **0/3** false accepts on the controls. [Per-question before/after](summary.json) · [Disconnected final run](repair-offline.json)

A next test could ask Inkling for exact counted spans and their roles, explicitly distinguishing a unit-name declaration from an operational quantity, before it generates any curriculum examples. For topic coverage, track distinct computations and dimensional correctness. Check the pricing numerator and denominator whenever a candidate proposes a division. This pilot provides no estimate of the fraction of the full model that could be transferred.

## Reproduction

In the project’s WSL checkout, these commands use a new workspace and the existing Inkling teacher. The two proposal queries and two qualification arms are live native requests. This script reproduces the acquisition from the saved protocols; a model response can differ from the archived receipt.

```bash
D=docs/experiments/2026-12-13-topic-distillation/phase2
export ANPM_TOPIC_PILOT_RUN="$(mktemp -d)"
export ANPM_TEACHER_ADAPTER=native ANPM_NATIVE_URL=http://127.0.0.1:18769
export PYTHONPATH="$PWD/scripts"
bash scripts/dev.sh run python "$D/offline.py" baseline
flock /tmp/anpm-topic-inkling.lock bash scripts/dev.sh run python "$D/pilot.py" propose
flock /tmp/anpm-topic-inkling.lock bash scripts/dev.sh run python "$D/pilot.py" train
bash scripts/dev.sh run python "$D/offline.py" after
```

The repair arm requires a withheld initial source. Run it only if that precondition holds and the initial contrast passed.

```bash
flock /tmp/anpm-topic-inkling.lock bash scripts/dev.sh run python "$D/repair.py"
bash scripts/dev.sh run python "$D/offline.py" repair
bash scripts/dev.sh run python "$D/candidate.py"
bash scripts/dev.sh run python "$D/summarize.py"
```
