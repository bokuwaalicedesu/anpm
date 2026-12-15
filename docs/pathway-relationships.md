# What an ANPM connection means

The executable relationship is a data dependency. A node names an operation. Its first, second and later operand positions refer to specific earlier nodes in the same procedure. On a hit, the executor reads each producer’s output into the corresponding input position of the consumer. The request's numbers, image pixels, clock and intermediate results belong to that execution. The checkpoint retains the instructions and the wiring.

## From a question to a graph

1. A binder recognizes a whole supported request and extracts its arguments. For example, it can bind a number of bags while leaving the current unit price to a quote provider. The contract identifies the domain, requested operation, output and policy version. Different values can resolve to the same contract. A missing input or uncertain interpretation can prevent execution even when that contract is present. The earlier trained task observer provides descriptive task labels. The grounded six-case binder uses bounded grammars and evidence checks.
2. For the six grounded tasks an empty store calls Inkling for the actual answer. The study independently grades the answer, including delivered artifacts. A second, constrained Inkling call sees the request, the visible answer, a table of approved operation signatures and the requested output type. It proposes ordered nodes and operand references. This call is measured as acquisition. The code implementing each primitive, the available output types, the binder and artifact renderers are written in advance.
3. ANPM checks the proposed graph. Each operation must exist. Each input must reference an earlier producer, match the required type, and appear in the prescribed argument position. The grounded validator rejects dead and duplicate instructions and demands the contracted final output type. It executes the candidate on the supplied evidence and checks its agreement with the teacher and independent expectations. An incorrect proposal can be rejected even when Inkling's user-facing answer is right.
4. After admission, a new request supplies new arguments and evidence. The runtime traverses the saved graph in evaluation order. It can compute a different answer or artifact. The evidence receipt, validation events and execution values are available for inspection. A recorded edge describes a specific dependency in this executable program. Attention weights and hidden activations would require different instrumentation.

### Example with two uses of the same quantity

In the percentage experiment the compiler starts from the arithmetic expression in Inkling's answer. It parses a restricted expression tree, tries plausible assignments of literals to input slots, and verifies the resulting symbolic expression against an exact polynomial in the base and rate. Identical subexpressions share a node. Here the addition and the multiplication both need the same base. That fact creates two outgoing edges from one input.

```mermaid
flowchart LR
    B["0 • Base"] -->|"first operand"| M["4 • Multiply"]
    R["1 • Rate"] -->|"numerator"| D["3 • Divide"]
    H["2 • Constant 100"] -->|"denominator"| D
    D -->|"second operand"| M
    B -->|"first operand"| A["5 • Add"]
    M -->|"second operand"| A
    A --> O["Result with bound unit"]
```

At 60 kg and 17.5%, divide yields 0.175, multiply yields 10.5, and add yields 70.5. Under subtraction or division the order changes the result. The radio pathway gives a particularly informative check. Its two readings share a frequency type, so type checking alone can accept reversed wires. The implementation also checks the signed difference and which marked reading supplies the minuend. Changing both readings tests whether the stored computation still works.

## What the other connections show

| What the desktop displays | Source of the relationship |
| --- | --- |
| Concept → procedure | The procedures have the same canonical domain. One concept can own several output contracts. |
| Procedure → input | This node supplies an entry value or constant to that procedure. |
| Producer → consumer, labeled Operand 1, Operand 2, etc. | The consumer explicitly references the producer at that argument position. |
| Next step in an older sequence | The older format supplies execution order. An explicit data dependency cannot be inferred from this line alone. |
| Two highlighted occurrences of the same operation | The inspector has located uses of the same operation in its grouping. They retain separate procedure-local IDs. |

The 3D coordinates are a layout for inspecting those relationships. Distance, depth and the angle of a line carry no learned probability. The current training signal for an edge is a proposed dependency that survives validation. There is no co-occurrence counter, attention score or reinforcement weight per edge. We counted all rooted expressions that can produce each requested type from the 26 supplied primitives. The count keeps operand order, allows shared results and ignores independent topological reorderings. For retail, oven, conversion, museum and ticket, the type signatures allow **one** expression apiece. For radio they allow **four**: first minus second, second minus first, and each reading minus itself. This is a concrete measure of how much of the apparent learning is already encoded in the vocabulary. [Reproduce the wiring count](../scripts/audit-grounded-wiring.py) The experiment can test valid execution and transfer to new values and fixtures. Broader discovery would require multiple genuinely competing compositions and a separately frozen test panel.

## What occupies memory

The packer assigns each node its position in a procedure-local array. New records encode one byte per opcode. Ordered operand indices occupy one byte each for up to 256 nodes, two bytes up to 65,536, and four bytes for larger graphs. A one-byte dialect/width tag and one output index apply to the entire graph. Each opcode's signature determines its arity. A binary-operation node in a small graph therefore costs three bytes across the two arrays. Outgoing connections in the viewer are reconstructed from consumers' operand references.

The contract, program provenance and checksum belong to the record as a whole. Stable contract serialization retains lookup compatibility. The encoder compresses validation evidence when that saves space. Names, types, pretty-printed fields and per-request values seen in the inspector are decoded views or traces. The Python evaluator materializes temporary objects when it runs. The shared primitive code, OCR, renderer, RAM index and Python allocator have costs beyond the packed graph bytes. The current CPython measurement reports 7,082 bytes separately for distinct objects reachable from the two opcode signature tables and the expression-name tuple. This shared cost is paid once per process.

Checkpoints identify their format and retain the original contract digest. The loader validates the checksum and converts v1 graph fields to the current RAM representation while leaving the original v1 file readable. A new admission writes the v2 form. With the default durability policy the file and its directory are synced before the admission returns.

On the three published percentage graphs, the same 18 opcodes and 16 operands take **40 bytes** across the three graphs in v2, **94 bytes** in the original layout, and **751 bytes** as minified graph JSON. Rebuilding the complete store with the same contracts and provenance took **3,592 bytes of owned RAM** and **2,213 checkpoint bytes**. The earlier published store reported 4,236 and 2,857 bytes, respectively. The compression applies to the record's evidence as well as the narrower operand indices.

[Percent graph and evidence](experiments/2026-12-07-ram-pathways/learned-graph.json) · [Representation comparison script](../scripts/measure-graph-encoding.py) · [Grounded opcode signatures](../scripts/moc_grounded_ops.py) · [Binary encoder](../scripts/moc_graph_codec.py)

### Reading the oven pathway in the Memory inspector

On 2026-12-12 the personal WSL store contained a 355-byte `ANPMram2` checkpoint for **Explain dual scale**. Its graph occupied nine bytes. The two streams below are the actual hexadecimal bytes read from that checkpoint. Read the opcodes left to right. The opcode table supplies the operation names and arities.

| Bytes | Meaning |
| --- | --- |
| `81 03` | Grounded graph with one-byte operand indices. Node 3 supplies the output. |
| `05 06 07 08` | Four operations in order. Load the source PNG, read OCR, extract the oven reading, produce the equivalent scales. |
| `00 01 02` | OCR consumes node 0, the oven reading consumes node 1, and the final operation consumes node 2. |

The rest of the file consists of a 28-byte header, a 102-byte canonical JSON contract, 184 bytes of compressed JSON teacher evidence including its compression marker, and a 32-byte SHA-256 checksum. The field for a separate list of operation names is empty. The viewer expands the opcodes into names. The contract and evidence are each stored once for this pathway. A legacy admission without a compiled graph can still carry an explicit program list.

The three bytes of wiring above are local operands. A dendrite connects *two different pathways* and needs enough information for recovery and validation. On this date the six active binary `.acl` certificates totalled 857 bytes (111–168 bytes each). Each holds two 32-byte endpoint IDs, a format tag, lengths, UTF-8 role and type fields, and a CRC. A separate 132-byte manifest picked the active numerical certificates. The numerical C++ executor resolves eligible links into a prepared plan. Its five-byte arena instructions and in-process port pointers have a different lifetime from the oven's durable bytecode. The grounded oven operations use their grounded executor.

The byte counts in the table are serialized lengths. The Python desktop keeps a decoded projection to draw the graph. In-memory objects, the native arena's reserved capacity and filesystem block allocation have their own costs. [Checkpoint codec](../scripts/moc_ram.py) · [Dendrite certificate](../scripts/moc_context_links.py) · [C++ execution layout](../src/arena.cpp)

### Contract identity and teacher evidence after checkpointing

The resident index uses the SHA-256 digest of the canonical contract, stored as 32 binary bytes. The 64 hex characters in the inspector are a display representation. Dendrites and checkpoint filenames already address the same digest, so the compact index can recover from the existing files. On admission or full recovery ANPM derives the numerical qualification flag from the validated receipt. The graph retains its local opcode and operand indices. A warm request supplies its contract, resolves the digest and executes the graph in RAM. A user inspecting the receipt can retrieve its full contents from the checkpoint.

The metadata of a newly learned manual or batched admission remains owned by the store until a successful sync. This preserves the configured durability boundary. A cold start, a miss following eviction, an audit, and loading the graph catalogue for display have different I/O costs from an already resident hit. The OS can retain filesystem pages independently of ANPM's Python heap.

In the 12-pathway WSL fixture the index fell from 10,188 B to 4,195 B. This comparison includes the digest and Python containers in both arms. The 12 digest payloads total 384 B. Independent verification on the saved oven photograph recovered 145 °C and used the oven-to-temperature dendrite to produce 293 °F, with zero pathway checkpoint opens during the warm call. [Measurement method and per-pathway results](experiments/2026-12-12-cold-evidence/README.md)

### Where the oven's remaining 171 bytes went

On 64-bit CPython 3.12.16 the committed oven entry owns three nonempty byte strings. The raw ID uses 32 B inside a 65 B object, the 6 B instruction stream occupies 39 B, and the 3 B operand stream occupies 36 B. Each object therefore adds 33 B (a 32 B bytes header and one trailing NUL). A four-field `Resident` tuple occupies another 72 B, including its four references, tuple header and GC bookkeeping. The legacy-program field points to the shared empty byte string and the qualification field points to a shared boolean. Adding 65 + 39 + 36 + 72 gives 212 B. The index's shared container and lock are accounted for separately.

In the C++ experiment one directory entry holds the 32-byte digest and two four-byte fields. These locate the start of the payload and encode the node-stream length and qualification bit. The next entry's offset (or the end of the allocation) determines the operand extent. The oven therefore contributes 49 B across the 40 B fixed entry and the 9 B executable graph. The snapshot's header and owning Python bridge are shared by all 12 pathways. [Warm lookup study](experiments/2026-12-12-packed-index/README.md)


## Language nomination and executable connections

The frozen conditional planner can optionally learn that a phrase requires a strict or inclusive comparison. A nomination fills the comparison slot only after the request binds. It carries no new cross-root edge or authority to reuse a previous value. The comparison returns a Boolean, the selected branch supplies a fresh count and the separate planner-to-retail dendrite reaches the admitted subtotal port. The default configuration keeps the established binder. [Measured qualifications and limits](experiments/2026-12-12-next-concept/README.md) · [Pipeline drawing](experiments/2026-12-12-prompt-flow/conditional-router.svg)

### A dendrite inside a receipt program

One contract can have several output ports. The deployed receipt contract returns tax and total. Both outputs consume the same product of subtotal and rate. Its second use is encoded as a one-byte backward reference to the earlier operation. The compiler reads the ordered operands from that producer, binds the product to a local value once, and uses it in both branches. Each branch still performs its own half-up rounding. In Memory the shared operand connects two instructions inside the same contract. The link from the mathematics contract's subtotal output into the economics contract is a separate, cross-contract connection. [Graph of the deployed layout](experiments/2026-12-13-tax-consolidation/deployed.png)
