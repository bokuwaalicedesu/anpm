# Which prompts may use the learned calculation?

A stored arithmetic graph also needs evidence that each operand has the intended meaning in the current request. This audit concentrates on wrong acceptances at that boundary. A purpose-built set of 16 cases was frozen before running it against the first binding implementation. Thirteen should defer and three have exact numerical answers. These are development diagnostics. The separate confirmation panel remained sealed during repairs. [Frozen cases](controls.json) · [Source and test identities](manifest.sha256)

## What went wrong

The first binder accepted six of the 13 negative cases. It treated “Mg” and “mg” as the same measurement, discarded conflicting possessives, allowed “she” to refer back to “it”, and treated a question about a future event as a request about a past one. Two further queries introduced a previously ungrounded object or a different requested quantity through the final noun phrase. Correct binding of numbers and even correct symbolic arithmetic cannot resolve those errors. [First binder results](results-v1.json)

The revised parser preserves measurement-symbol case, compares owners, checks personal references, and grounds the requested entity in the fact clauses. Every remaining clause must match a supported whole measurement, per-unit measurement, share or request. A question about a future action defers. A request for the quantity left, a different person's portion, a second task, incompatible measurement units or a zero per-unit amount also defers.

The already public F03 regression exposed a separate language construction. Its source says that a whole object “supplies 2,400 calories” and one slice “supplies 300.” The second clause omits the unit. The revised binder can inherit the sole stated measurement unit across the same explicit predicate and compatible referents. A changed predicate or conflicting explicit unit prevents this inference. The source spans of 2,400, 300 and the share are retained. A regression test also presents a per-segment measurement before its whole-reel counterpart.

## Results through the inference window’s request handler

With the candidate graph loaded from disk and Inkling disconnected, all 13 negative controls deferred and all three positive controls ran locally. The exact answers were 2,323/656 servings for decimal operands, six segments for a verbal fraction and 13/4 slices for a fractional count. No teacher socket connection was attempted. Nine binder regression groups passed, including 24 permutations of the four required clauses. [Revised desktop traces](results-v2.json) · [Test output](unit-v2.log)

A supplied type contract and a controlled English grammar perform role binding. The connected teacher supplies the expression, and an independent verifier checks it before execution becomes available. This study does not claim that the router learned unrestricted natural-language arithmetic or that common nouns alone identify interchangeable objects. [Isolated replay entry point](score.py)
