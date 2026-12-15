# Learning when a resource upgrade can help

An earlier RAM explanation identified memory-intensive users, but omitted a decisive variable: the usable capacity compared with concurrent demand. This experiment asks whether a connected teacher can ground that relationship, then answer changed numbers through the normal ANPM request path. A disk-installation example tests reuse of the same induction and execution code with a different consequence.

## Design and what is learned

The binder accepts two explicitly identified quantities, the available or installed resource, and the demand for that same resource. It normalizes decimal and binary byte units before comparison. Named nonclinical count resources such as seats and desks use the same relationship. The complete question has to ask about adding that resource. Ranges, negations, unknown demand, compound tasks, requests for a guaranteed percentage speedup and mismatched resources defer.

The comparison and signed difference are arithmetic primitives supplied by the implementation. The teacher supplies observations of the benefit at a shortage, exact fit and spare capacity, plus an explanation of the mechanism. It chooses from constrained candidate meanings. Each resource has to earn its own program. An observation about the installation fitting on disk cannot authorize an answer about memory paging. The stored compact program contains the two input reads, comparison, three branch IDs inside one opcode and a mechanism ID. Its contract also binds the dimension and resource. Raw prompts, returned teacher labels and request identities are retained in checkpoint evidence.

The primary answer must close normally and establish a supported result. ANPM compares changed numbers in both clause orders, with three cases for fitting the branch outcomes followed by three new cases testing them. An omitted-demand probe must abstain. Independent mechanism observations use different cases and answer order. Contradictory first-token choices trigger a normal teacher completion that explains its selection and supplies an explicit final choice. Agreement and dimensional checks gate admission. A failed observation keeps the original teacher answer available. The router and sleep services continue to use the normal admissions API.

## Measurements and scoring

The local CPU executes admitted graphs; the native Inkling 2 Mini model uses the RTX 4070 for teaching and baseline calls. An ordinary prompt starts each subject in an empty study store. The six RAM requests use new numbers and include reversed clause order, fractional quantities, equality and binary-unit conversion. Positive evaluation runs patch the public harness's teacher entry to throw if reached. Negative controls go through the full ordinary path and can use Inkling. We score route, sign, numeric magnitude and proper benefit classification, then inspect the physical mechanism separately. The panel was recorded and hashed before implementing this module. The implementation author saw these prompts while developing the input grammar, so this is a regression/transfer panel. A separately authored reserve evaluates language coverage more independently. [Panel](panel.json) · [SHA-256 freeze](panel.sha256)

The machine is shared with concurrent studies on the single-slot teacher. Model response and teacher qualification have separately recorded timings. ANPM-only timings include public Python routing, binary contract lookup and formatting. They exclude UI repaint. The bypass comparison primes the identical prompt once and uses the second model completion. Warm ANPM measurements additionally retain 30 individual request times per question. A model position counts one prompt or decoded token position. Exact operation counts depend on the model.

## RAM results

All six changed RAM requests returned the correct nominal gap, its direction, and the applicable benefit using zero Inkling positions. A 6 GB machine with an 11 GB total working set had a 5 GB shortage, so enough added RAM could reduce paging when paging is the bottleneck. A 24 GB machine with 9 GB demand had 15 GB spare. A 14 GiB machine with 14 GiB demand had zero headroom at nominal capacity. The response distinguishes installed RAM from usable RAM. First qualification took 181.50 s of wall time with several experiments sharing the native server. The ordinary answer used 12.73 s. The lesson verifier used 2,238 prompt positions and 821 decode positions over twelve probes. [Initial answer and all probes](reasoned/ram-teaching.json) · [Six new public requests](reasoned/ram-fresh.json)

| Comparison | Second Inkling call | Native prefill + decode | Inkling completion | ANPM median, 30 calls |
|---|---:|---:|---|---:|
| 6 GB installed, 11 GB demand | 22.44 s | 8.89 s | Answered | 0.089 ms |
| 24 GB installed, 9 GB demand | 27.69 s | 6.43 s | Answered | 0.077 ms |
| 14 GiB installed, 14 GiB demand | 53.14 s | 23.81 s | Budget exhausted before a visible answer | 0.063 ms |

These are wall and engine measurements on the same three questions. All three second bypasses reported zero reused prompt positions. Other experiments exercised the single native slot between calls. The exact-fit row measures time to a failed answer at the 1,400-token budget. It cannot establish a speed ratio for equally correct answers. [Model counters, ordinary answers and 90 graph timings](warmed.json)

A separate seeded sweep varied 300 numeric input pairs within one sentence construction. It covered 161 shortages, 85 positive margins and 54 equalities. An independent rational-number oracle confirmed all 300 signs and amounts, including cross-unit inputs. All had zero teacher positions. Median latency was 0.084 ms and p95 was 0.170 ms. An earlier Decimal-based test oracle rounded one mixed-unit subtraction before comparing it; the exact rational oracle removed that scoring artifact. This sweep measures arithmetic over new values. The distinct-wording panel is the language test. [Sweep results](reasoned/numeric-stress.json) · [Initial oracle output](initial-stress-oracle.json) · [Sweep driver](sweep.py)

## Transfer to a second resource

The same teaching path learned a distinct installation mechanism from a disk-space question. With 30 GB free and 46 GB required, ANPM computed a 16 GB shortage and explained how enough space could let the installation fit. With 120 GB free and 45 GB required, it computed 75 GB spare and reported no immediate capacity benefit. Both changed requests ran through ANPM with zero teacher positions, taking 0.278 ms and 0.153 ms respectively. The disk teaching request and fourteen probes took 544.0 s wall time on the shared teacher. The two pathway checkpoints occupied 5,361 bytes on disk including evidence. Empty-to-two-entry store accounting increased from 408 to 1,225 bytes. [Disk teacher receipts](reasoned/disk-teaching.json) · [New installation examples](reasoned/disk-fresh.json) · [Scoring and storage](reasoned/scores.json)

On a separate 3,500-token run of the equality baseline, both ordinary teacher calls again exhausted the budget and produced no visible answer. The measured second bypass took 79.49 s wall, of which 70.08 s came from model prefill and decode. ANPM answered in a median 0.086 ms across thirty teacher-blocked requests. [High-budget control](equality-large-budget.json)

## Scope and prior failures

The parser assumes that a supplied total peak demand applies to the same resource and operating period. Installed physical RAM is an upper bound on usable RAM when hardware reservations apply. A positive nominal margin can shrink after reservations. A deficit indicates capacity pressure under the stated assumptions. It cannot establish how fast the real machine will run. Linux exposes separate measurements of the time tasks actually stall on memory, CPU and I/O. [Linux kernel pressure-stall accounting](https://docs.kernel.org/accounting/psi.html)

The first verifier frequently selected HELP even with substantial spare capacity. Its two nominations also disagreed about the physical mechanism. Neither resource was admitted. A second verifier grounded the arithmetic in words, but Inkling still made an invalid single-token choice at exact capacity. We retained these runs and added an independent ordinary reasoned response when an observed choice conflicts with capacity or with the frozen prediction. [First withheld lessons](first.log) · [Second qualification attempt](qualified.log) · [Probe diagnostics](probe-development.jsonl)

## Reproduce

From the WSL checkout, start the usual native teacher and run the frozen panel in a new output directory. This study isolates router background traffic and sleep scheduling. The public inference and admissions paths are the same as the desktop.

```bash
cd /home/david/projects/anpm
study=docs/experiments/2026-12-13-learned-capacity
trial=$(mktemp -d)
PYTHONPATH=scripts bash scripts/dev.sh run python "$study/study.py" "$trial/panel"
PYTHONPATH=scripts bash scripts/dev.sh run python "$study/compare.py" "$trial/timings.json" "$trial/panel/store"
PYTHONPATH=scripts:tests bash scripts/dev.sh run python -m unittest test_capacity_lesson
```

On the initial completed RAM qualification the teacher supplied the paging mechanism. In a repeat the 5 GB shortfall example correctly mentioned paging as a possible source of improvement. A Windows working set and the amount of virtual memory allocated by a process describe different quantities. The study assumes that the explicit demand is for concurrent resident data. The magnitude of a real speedup requires measurement. [Microsoft explanation of virtual memory and paging](https://learn.microsoft.com/en-us/troubleshoot/windows-server/performance/ram-virtual-memory-pagefile-management)

The eight ambiguity and unsupported-goal controls each reached the real teacher and returned a completed answer on the first full pass. After RAM had been admitted, a separate run intercepted the teacher boundary and confirmed that all eight still delegated. [Original full controls](first/controls.json) · [Post-learning delegation](reasoned/delegation-after-learning.json)

The current Python interpreter represents the record's instructions as ordered operation names in the existing ANPM checkpoint format. The RAM program measured 94 bytes of serialized instructions and 2,651 bytes for the entire checkpoint including compressed teacher evidence. For the RAM graph alone, the existing store reported 408 bytes with no resident entries and 928 bytes with one loaded entry, a 520-byte increment including Python index overhead. These are store accounting figures excluding process-wide RSS. Ordered operands follow these operations' fixed signatures. The confirmation probes reconstruct a bounded relationship from visible teacher behavior. They do not extract a transformer activation or synthesize an arbitrary rule from raw text.

## Learning a missed operand construction

The ordinary router looks for two compatible quantity spans requesting an upgrade to a resource that already has a verified comparison program. On a miss, Inkling first answers the actual user. ANPM then asks Inkling which of the two quantities denotes available capacity. Distinct role probes invert answer labels, perturb the inputs to opposite sides of the capacity threshold, remove quantities and introduce negation. The ordinary answer must independently support the chosen comparison. The teacher never receives the held-out numerical results as answers.

A verified wording checkpoint stores the learned role order and a digest for the construction with two typed quantity placeholders. It points to an independently admitted capacity program. New amounts and compatible unit scales bind without teaching again. Other words, entities and qualifying conditions retain their identity in the construction. An unfamiliar construction can request a new lesson. This narrow scope trades language coverage for checked role assignment.

The original independent language reserve selected one of its two eligible phrasings and correctly deferred the control. We added general affirmative existential constructions, then a separate untouched pair of eligible phrasings both deferred. These scores motivated the teacher-supervised wording learner and are retained as pre-change results. On its first live role lesson the fast teacher misidentified the first slot. A changed-input verification correctly distinguished the job footprint from the installed capacity, so ANPM withheld the construction. [Frozen phrasing and controls](role-panel.json) · [Initial withheld observation](role-first/ordinary.json)

On the ordinary retry Inkling assigned the first quantity to the job's demand and the second to the machine's installed RAM. The resulting wording checkpoint referenced the preexisting resource-fit graph by its full contract identity. Qualification required thirteen teacher observations and 4,273 additional prompt-plus-decode positions. The ordinary answer took 13.34 s and the complete cold request took 143.62 s on the shared server. No programmatic mapping from the words “fitted with” or “resident footprint comes to” assigns these roles. The normal public path learned their order from this conversation.

All three new number pairs used the learned role binding and zero teacher positions, in 0.324, 0.271 and 0.246 ms respectively. They produced a 12 GB spare margin, a 9,728 MiB shortage and exact fit. All four controls delegated to the teacher entry. The role learner stops when an opaque assertion omits the operands and their numeric difference. A different construction with the same meaning needs its own verification unless the existing general binder can handle it. [Admitted source and proof](role-crosschecked/ordinary.json) · [Changed values](role-crosschecked/changed.json) · [Delegation controls](role-crosschecked/guards.json)

To reproduce the role study, use an existing learned RAM capacity store as the source. The driver copies one immutable checkpoint into a fresh experimental store, then asks the original user question through the ordinary inference entry point. The resulting artifact is browsable in **Experiments → 22 · Teach concepts before application → When additional capacity actually helps**.

```bash
PYTHONPATH=scripts bash scripts/dev.sh run python "$study/role-study.py" "$trial/roles" "$trial/panel/store"
PYTHONPATH=scripts bash scripts/dev.sh run python "$study/sweep.py" "$trial/panel"
```

On the growing personal ANPM, the source construction had no prior admissions. The normal public teaching request admitted the demand-first assignment in 95.23 s, including the ordinary teacher's 12.69 s and thirteen verification calls. A new Python interpreter then opened the existing personal store and asked about 9 GB of job demand and 27 GB fitted, with teacher access blocked. ANPM reported **18 GB spare in 6.415 ms** on its first request in that process. Across this interval the store grew from 39 to 41 checkpoint files through independent admissions. Every one of the 39 preexisting files kept its SHA-256. [Personal ordinary request](personal-wording/ordinary.json) · [Reopened request](personal-wording/reopened.json) · [Checkpoint audit](personal-wording/recovery.json)
