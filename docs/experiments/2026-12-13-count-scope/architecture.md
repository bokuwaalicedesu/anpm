# How ANPM decides whether to count or ask

For a code with three positions and five independently reusable alternatives at each position, the number of outcomes is 5 × 5 × 5. If an alternative can be used only once, the same operands give 5 × 4 × 3. If order is irrelevant, still other answers are possible. Identifying the numbers alone cannot distinguish those tasks. An explicit prohibition is a resolved requirement. A request that leaves the requirement undecided can justify a question.

```mermaid
flowchart TD
    P[Conversation turn] --> U{Answers a pending clarification?}
    U -- Yes --> B[Restore the question and bind the reply]
    U -- No --> S[Check roles and what assignments are allowed]
    B --> S
    S -->|All counting conditions established| G[Admitted numerical graph]
    S -->|Verified conflict or missing condition| Q[Ask the learned question]
    S -->|Unsupported or unclear scope| T[Ask the connected teacher]
    G --> R[Return computed count]
    Q --> N[Wait for the next conversation turn]
    T --> A[Return the teacher answer and record the encounter]
    A -. background .-> L[Teacher proposes source spans and contrasting readings]
    L --> V[Verify arithmetic, scope and counterexamples]
    V -->|Pass| M[Checkpoint routing or clarification evidence]
    V -->|Fail| W[Keep evidence and withhold the change]
    M -. later request .-> S
```

A negative example can teach ANPM where a graph stops. Learning an operation for the other interpretation requires a separately qualified graph. Learning a clarification requires a consequential distinction, verifiable evidence the question leaves that distinction unresolved, and a teacher-grounded way of asking for it. Previously known numerical roles survive when the user supplies the missing condition. [Frozen evaluation design](evaluation/README.md) · [Native contrast acquisition](guard-language/README.md)

The first blind panel caught a wrong count from weighted word similarity. The current policy allows that score to nominate a lesson for the teacher. The execution branch in the diagram requires a previously validated source with bound inputs or a complete composition of qualified clauses. A whole-clause check prevents an unfamiliar qualifier from silently disappearing. On a later turn, a reply identical to an offered option can supply a typed choice. Extra qualifications remain part of the conversation and go through ordinary routing. [Authority record](execution-authority.json) · [Clarification and continuation](clarification/README.md)
