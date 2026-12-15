# What persists when Inkling teaches a percentage change?

ANPM now uses one percentage-change concept with three typed contracts. They distinguish the amount lost, the remaining amount and the final amount after growth. The graph can execute new values and units. The English percentage binder is a revised deterministic grammar. The separately trained task observer continues to label the request. Its weights were held fixed for this experiment.

## From an answer to a numerical pathway

On an empty store the local Inkling 2 Mini 8GB GGUF answers through llama.cpp. In the growth primer it wrote the equation in the diagram. The compiler retains arithmetic operations and their operand order. It lifts numerical literals into roles: 200 identifies the starting quantity and 0.10 identifies the rate divided by 100. This lifting uses the task contract. The teacher did not spell out the division in that particular expression. A validator compares exact polynomial coefficients in two symbolic variables with an independent specification for the requested quantity. It also checks the number and units in the answer and evaluates the graph on the original binding. Inputs with unresolved roles or equations that cannot be proved are ineligible.

```mermaid
flowchart LR
    T["Inkling: 200 + 200 × 0.10 = 220 litres"] --> C["Lift literals and validate formula"]
    C --> P["Admit growth contract and checkpoint"]
    P --> G["Execute with new bindings"]
    G -.-> B["Base = 60 kg"]
    G -.-> R["Rate = 17.5"]
    R --> D["Divide = 0.175"]
    H["Constant 100"] --> D
    B --> M["Multiply = 10.5 kg"]
    D --> M
    B --> A["Add = 70.5 kg"]
    M --> A
```

The solid edges into divide, multiply and add are the stored operand relationships. The base fans out to two consumers. The runtime follows those edges and produces the answer on the CPU. Each procedure owns its graph. Node IDs are local to that graph. Sharing a concept or an operation across separate records does not yet intern their subgraphs. This describes compilation of a teacher-visible equation. Reusing an internal transformer result across phrasings requires separate evidence about compatible inputs and continuation state.

## What survives a process exit?

The active policies, per-concept and per-operation overrides, and screenshot are documented in the [storage guide](storage.md).

The teaching child started with a private empty RAM store. After each of three real Inkling answers, ANPM validated a graph and synchronously committed its checksummed record. The child called `os._exit(0)`, bypassing shutdown handlers and an explicit flush. A fresh process loaded the records and compared every contract, edge, opcode and evidence field before evaluating the 24 test requests. The evaluation checked that the learned records remained identical throughout. The desktop live store is an independent data source.

| After learning | Owned pathway RAM | Checkpoint file bytes |
| --- | ---: | ---: |
| Empty store | 408 B | 0 B |
| Amount lost | 1,821 B | 940 B |
| Remaining | 3,023 B | 1,893 B |
| Increased final | 4,236 B | 2,857 B |

Memory in the table sums the allocated sizes of the retained serialized fields, index keys, record containers, index and lock. The final store contained 18 nodes and 16 ordered operand edges. Compact graph payloads total 94 bytes before Python byte-buffer overhead and include the three output indices. The raw payload excludes contract keys and evidence. The GUI, router, model, transient objects, filesystem allocation and shared code have separate footprints. After teaching, the process RSS was 28,618,752 bytes. RSS includes other process allocations.

## Results and method

The known panel rose from 3/6 to 6/6 correct bindings. Both versions resolved the same 3/6 fresh eligible requests. All 12 unsupported or ambiguous controls were declined by both versions. A successful binding requires the intended operation, both input quantities and the unit. One fresh request deliberately exercised a familiar grammatical form with changed values. Removing it gives 2/5 on both versions. The binding experiment timed only the CPU matcher. The inference experiment timed whole requests on the same GPU with ordinary generation as the control. Those are different comparisons. [Binder comparison](binding-study.md) · [Live paired inference study](../2026-12-07-ram-inference/report.md) · [Saved graphs and evidence](learned-graph.json) · [Machine-readable trials](runtime.json)

## Reproduce in WSL

Run from the repository root. Supply a fresh output directory to preserve the published evidence.

```bash
bash scripts/launch-path-desktop.sh --server-only
bash scripts/dev.sh run python scripts/bench-ram-pathways.py --output /tmp/anpm-ram-trial-new
```

To reproduce the measured storage revision, stage a private copy of the experiment sources and substitute the two archived modules. The published runtime includes source and fixture hashes. The updated storage implementation reproduced all 24 serving decisions from the recovered snapshot in a CPU check using a stub at the neural fallback boundary. [Final-storage parity check](storage-parity.json)

```bash
trial_dir=$(mktemp -d)
cp -a scripts benchmarks docs pyproject.toml uv.lock .python-version "$trial_dir/"
cp benchmarks/frozen/ram-pathway-trial/*.py "$trial_dir/scripts/"
(cd "$trial_dir" && bash scripts/dev.sh run python scripts/bench-ram-pathways.py --output "$trial_dir/trial")
```

## Observation inside the model

A separate C++ diagnostic reprocessed the exact model-visible token prefix from the amount-lost primer. With the model consuming the visible answer token 20, it captured the two FP32 operand vectors and output of one residual addition from CUDA. All 2,304 output coordinates matched an independent sum rounded to FP32. The binary occupied 27,660 bytes, including its header. The local checksum, exact input IDs, tensor identities and next-token checks are archived. This diagnostic was outside the serving benchmark. The experiment has not yet established reuse of this tensor across different prompts. [Residual experiment](residual-study.md)

## Relationship to programmatic skill networks

Shi, Yuan and Liu describe a network of executable symbolic skills, trace-based fault attribution, and rollback-validated refactoring. ANPM can use that validation principle when merging subgraphs. This experiment stores ordered operands from an observable Inkling equation, checks a numerical identity and measures the resulting pathway. It does not establish discovery of equivalent hidden states or superiority over a library of symbolic programs. [Evolving Programmatic Skill Networks, v2](https://arxiv.org/html/2601.03509v2)
