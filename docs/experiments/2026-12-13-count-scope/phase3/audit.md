# Four retained Phase 3 teacher answers

| Source row | Finding | Independent check |
| --- | --- | --- |
| 97 · Number file lines | Correct for ordinary UTF-8 text files | The complete syntax tree matches a reviewed two-stream procedure. Checked its semantics on four in-memory fixtures including empty input, Unicode, missing final newline, blank lines and a 1,000th line. |
| 99 · Snail in a well | 18 days | Simulated each daytime climb, stopping at the top before the nightly slip. |
| 103 · Two fences | 150 yards | Added the lengths of all eight segments. The answer identifies both individual perimeters and the unit. |
| 104 · Sort 2D points | Incomplete | Inkling spotted the conflict between the prose and the default sample order. Generation ended at its limit inside an indexing expression. Python cannot parse the answer. No function passed the supplied tests. The examples have no tied y-values and cannot establish tie behavior. |

These observations grade the visible teacher answers only. The audit runs without a teacher connection and never executes generated code. Each row's output digest, request ID, completion reason and measured latency are in [audit.json](audit.json).

The subsequent native retry reached EOS. Inkling asked which interpretation to follow and supplied a one-line function for each. The sample-compatible function passed both published order assertions in the AST-checked independent evaluator. The prose-compatible function passed both independently checked ordering and reversed-order comparisons with tied y-values. The entire answer contains explanatory prose and two alternatives, so a caller still has to choose which function to use. [Retry verification](audit-retry.json)
