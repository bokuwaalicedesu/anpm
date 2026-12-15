# How two observed equations become one answer

The experiment asks whether ANPM can connect two separately acquired computations in the order a new request specifies. A fixed handling fee and a percentage discount both accept a monetary balance and return a monetary balance. Either order satisfies those signatures. The end-to-end teaching examples contain only one adjustment apiece.

## What each participant supplies

* **Inkling** supplied two visible equations from actual completions. One was `64 + 7 = 71`. The other was `80 - 80 * 0.15 = 68`. The checkpoints retain the request ID, answer digest, equation and numerical graph. These are model outputs. This experiment collects no hidden transformer activations.
* **The curriculum author** supplied the two operation contracts, operand labels, exact mathematical reference functions, independent qualification values and supported language grammar. The unit of a flat fee is USD. A discount parameter is a number in percent. These restrictions allow mechanical checks and limit what the experiment establishes.
* **The compiler** reads the actual equation tree, tries to lift each literal into an operand or supported constant, and requires exact polynomial equality in the two independent variables. For example, the observed 0.15 may stand for the supplied rate divided by 100. The candidate also has to agree with the separate reference function at five changed inputs, including zero. Only then can the worker publish a packed checkpoint. A new teacher answer cannot overwrite an existing graph merely by using different algebraic notation.
* **The serving planner** binds the balance, adjustments and order from the whole request. It enumerates both possible orders for two different actions. Connectives such as “then” and “followed by” choose one. An unspecified order, missing operand, missing checkpoint or unsupported requested output defers to Inkling. The router recognizes a bounded grammar. Further language coverage requires a separate held-out study.

## Where the edges come from

A stored node contains an opcode, ordered operand references, and a constant payload when required. In the discount expression, subtraction uses the previous balance as operand zero and the computed deduction as operand one. Reversing them changes the meaning. A repeated reference to the balance reuses the same input node. New request values are bound at execution time. The resulting trace includes the actual producer ID, consumer ID, operand slot and numerical value. A persisted graph is addressed by the digest of the contract, followed by the node's local index.

In the held-out question the binder found a starting value of USD 120, a fee of USD 8 and a later discount of 25%. The first recovered graph returned 128. The planner connected that specific output to the balance input of the second recovered graph. It retained 128 as an exact value until the final USD presentation. The bridge is a per-request execution edge. Reversing the requested order creates a different bridge without growing or changing the two stored graphs.

```mermaid
flowchart LR
    A["Balance 120"] --> C["Add = 128"]
    B["Fee 8"] --> C
    C -->|"Balance for the next operation"| D["Balance 128"]
    E["Rate 25"] --> G["Divide = 0.25"]
    F["Constant 100"] --> G
    D --> H["Multiply = 32"]
    G --> H
    D --> I["Subtract = 96"]
    H --> I
```

The direct Inkling and ANPM answers and their separate request timings are in the [experiment record](run.json). The [nine-node trace](composition-trace.json) includes every operand, terminal value and contract identifier. The native Inference view uses the same executor and delivers an admission event for each recovered graph, followed by its node events.

## How much ambiguity did we introduce?

For each observed arithmetic tree we counted the finite neighborhood formed by replacing one binary operation, optionally reversing its operands, anywhere in that tree. These alternatives have scalar-compatible internal inputs. We have not enumerated every scalar expression. The count diagnoses how much evidence the teacher supplies beyond the scalar output type. The compiler itself admits a role assignment of the teacher's expression only when it meets the mathematical contract.

| Observed graph | Alternatives in this neighborhood | Match one teacher total | Also match five new inputs | Polynomially equivalent among survivors |
| --- | ---: | ---: | ---: | ---: |
| Fixed fee | 8 | 2 | 2 | 2 |
| Discount | 22 | 2 | 2 | 2 |

At the boundary between the two graphs there are exactly two candidate orders when each must run once. At USD 120 with a zero fee and 25% discount, both give USD 90. That observation cannot identify the order. Changing only the fee to USD 8 produces USD 96 fee-first and USD 98 discount-first. An unordered prompt abstained in both settings. This audit executed both permutations from the recovered checkpoints. Serving executes only the order explicitly licensed by the prompt. [Computed alternatives and checkpoint hashes](order-audit.json)

The held-out evaluation included both orders, the first order with changed values, and three abstention controls. It establishes a narrow separation between type compatibility, observed arithmetic and language-specified order. It leaves open whether ANPM can acquire operand bindings or ordering semantics from examples without an author-supplied grammar and oracle.
