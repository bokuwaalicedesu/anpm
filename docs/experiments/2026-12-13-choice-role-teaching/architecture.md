# How language reaches the counting graph

The counting graph takes two ordered inputs. If four alternatives are available independently in each of three occupied positions, its operands are four and three. Reversing them changes the result from 64 to 81. The router also has to establish that the problem asks for ordered outcomes and permits reuse across positions. A question about probabilities can supply the same two numbers and require a different operation.

```mermaid
flowchart TD
    A[User's question] --> B{Can the router bind the complete request?}
    B -->|Previously verified wording| C[Read choice count and slot count from the current text]
    B -->|Unrecognized| T[Inkling answers through the normal fallback]
    C --> G{Applicable guards and counting graph present?}
    G -->|Yes| E[Raise choices per slot to the number of slots]
    G -->|No| T
    E --> U[Return the count and the source of each operand]
    T --> V[Return Inkling's answer to the user]
    T --> Q[Queue source and teacher receipt for background review]
    Q --> H[Inkling identifies the roles and the applicable counting conditions]
    H --> I[Change a quantity or a condition and check the resulting evidence]
    I -->|Verified| R[Persist a language binding linked to the existing counting graph]
    I -->|Insufficient or inconsistent| W[Withhold the binding and preserve the reason]
    R -. Later request .-> B
```

The numerical graph is shared. A learned wording record describes where its inputs come from. For a count spelled out in the request, the trace records the source characters and bound integer. For an explicit list of alternatives, it records the list supplying the count. A field pinned by another part of the sentence stays fixed. Decisions that widen the set of routable prompts require qualification.

The serving code consults a previously learned wording restriction before a broader language match. A matched form can bind successfully, veto execution because a fixed count changed, or have no binding on file. A veto defers to the ordinary teacher path. With no applicable complete form, the router can check a separately qualified clause family, splice its operand statement and applicability condition, and send their numerical values to the same graph. The closing question, number of clauses, clause order and the unmodified surrounding text limit which families can match. Separate independently learned clause alternatives are visible in the inference trace. [Recombined requests](clause-composition/README.md)

### When two learned routes cover the same wording

An independent review found a conflict between a complete prompt record and two other ways of binding the same sentence. A stored record said the prompt fixed the number of positions at four. After changing only that number to three, a broader clause family still accepted the request and computed 343. The original strict parser could override the same guard on its own source wording. On the unchanged source, the graph correctly returned 2,401.

The desktop entry point now asks whether the complete wording record is absent, usable, or present with a failed guard. An absent record allows the strict parser and clause families to try. A usable record supplies the two operands. A failed guard records the rule ID, the constrained role, and, for a numerical pin, the observed and required values. It sends the entire request to the teacher. A disconnected run defers. The same rule applies to both broader routes.

The learner checks dependence evidence and persists any new co-reference guard before exposing its source record. Previously, invalid initial dependence evidence could raise after publishing a usable record. The checks now cover reopening after invalid evidence and an interrupted write between the guard and its source. Replaying an earlier, broader lesson after the interruption preserves the guard.

The focused suite passed 21 tests. Both route conflicts were exercised through the desktop request function with a stub recording the exact fallback prompt. An independent reproduction confirmed that both revised prompts defer in a reopened store, the original still returns 2,401, and malformed initial evidence leaves no executable record. No teacher calls or personal memory writes were needed for this repair.

### A wording encountered before its arithmetic

A receipt can arrive before ANPM has a graph to attach its language to. A previous worker could mark the archive search complete even with no counting graph, then omit that first receipt forever. The worker now waits until the count graph qualifies and the batch's source receipts are durable, then reconsiders them in the background. A separate recovery marker handles existing profiles with the old empty marker. Per-source work IDs are stable across this migration, including an interruption after publishing a job. [Same-batch, upgrade and interruption regressions](../../../tests/test_choice_role_backfill.py)
