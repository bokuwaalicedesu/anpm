### Phase 3 prompts 121–128

The training slice uses the eight original records at zero-based offset 120 in the prepared interleaved training partition. Before running the teacher or scoring the growing ANPM, we wrote one changed prompt and an explicit grading criterion for each. The exercise tests transfer to different people, quantities, topics, wording and output constraints. A refusal or disconnected fallback does not count as a correct local answer. Record a correct deferral separately if the task itself requires one.

All eight source tasks are eligible for this study. The passage about mice and keyboards contains quoted commercial webpage directions; its task is to identify a relationship supported by passage evidence. The Python source mentions status 200 in parentheses and then explicitly specifies the inclusive 200–299 range; its challenge resolves that ambiguity and grades the full range on local mock objects. The other sources concern message revision, summarization, arithmetic, organization and a statistical explanation.

[Corpus records](training.json) · [Frozen challenges and criteria](fresh.json) · [SHA-256 checksums](freeze.sha256)

Inkling returned complete answers on all eight original prompts, using 1,730 prompt positions and 2,668 decode positions. Median native response latency on those originals was 7.300 seconds. The teaching worker withheld all eight reviews. Seven nominations lacked an independently verified, applicable contract. The last request was classified as needing multiple verified tasks.

With the teacher disconnected in a network namespace, all eight changed prompts deferred both before and after this batch. The median times to deferral were 9.790 ms before and 9.915 ms afterward. Each arm used a disposable copy of the same growing personal store at its corresponding point in time; both reported zero network connection attempts. Each task requested an answer, so these deferrals yield zero correct local answers in both arms. The native and offline times measure different events on different prompts.

The missing connection is especially concrete in two examples. Inkling solved the jump-rope problem and the background reviewer proposed basic math, but it admitted no rule binding a first person's quantity, a fraction for the second, a multiplier for the third and the requested difference. Inkling also returned an inclusive status-range predicate. The reviewer proposed Python coding. Checking the exact syntax of its answer against an independent truth table verified all six boundary cases. That check grades the teacher; it does not install a reusable Python program in ANPM.

[Before and after grading](assessment.json) · [Completed teaching reviews](batch/results.json) · [Python source audit](source125-audit.json) · [Offline baseline](before.json) · [Offline after training](after.json)
