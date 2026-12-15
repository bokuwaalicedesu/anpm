# One foreground miss, one teacher job, one checked extension

**Question.** Can the existing native race reader acquire a pair of predicates from an observed miss, with an auditable path to a model training sample? This is an opened development case. It measures acquisition and retention on the observed native reader, separate from the semantic model's blind evaluation.

## What happened

I used a copy of the earlier 169-record race research store. The teacher was the local frozen Inkling 2 Mini on port 18769. The input was “Who was the winner? Dora finished in first place and Jules finished in second place.” The [first local attempt](before.json) deferred. The [connected request](foreground.json) returned Dora in 3,507.91 ms total, including a 3,355.54 ms ordinary call. The [durable observation](observation.json) recorded one teacher request. The light router initially nominated UNCLEAR. Its nomination did not prevent the independent race verifier from testing two observed predicates. No guessed synonyms were published.

| Work | Calls | Prompt positions | Decode positions | Recorded cumulative model time |
| --- | ---: | ---: | ---: | ---: |
| Foreground answer | 1 | 91 | 115 | 3.356 s ordinary call |
| Background nomination | 1 | 223 | 3 | 1.208 s |
| Background language probes | 11 | 2,289 | 154 | 12.019 s |
| Background total | 12 | 2,512 | 157 | 13.227 s |

The cost is 206 foreground and 2,669 background positions. The probe called foreground in the proof archive checks the meaning of the visible reply. It is one of the eleven background probes. The ledger sums observed model time, excluding worker scheduling, durable writes and downtime from recovery. No end-to-end speedup is claimed. A separate automatically queued inquiry was left pending and was excluded from these costs.

The verifier accepted “finished in first place” and “finished in second place” for the existing reader. Its packed index grew from 402,976 to 403,113 bytes, with payload growth from 396,208 to 396,305 bytes. The extension added one checkpoint and one typed link, taking the store to 170 records and 69 links. Their file sizes were 667 and 111 bytes. Separate disk evidence used 1,562 bytes for the [proof](proof.json), 91,232 bytes for its eleven [receipts](probes/) and 982 bytes for the [training sample](example.json), excluding the worker journal and filesystem overhead. [Full evidence audit](audit.json)

## Replay and negative controls

The [seven-case panel](panel.json) compares the earlier store and the augmented store in the same C++ native engine, using a private network namespace, read-only requests and teacher blocking. The observed source and three deliberately varied combinations went from 0/4 to 4/4. Swapping who finished first changed the answer. Reversing the order of the two clauses preserved the correct winner. Asking for second selected Mira. On the scope test ANPM reported a qualifying placement and explicitly left the final unknown. A hypothetical and a conflicting result both deferred. An offline error in this legacy harness represents an unanswered request when the teacher is blocked.

[Checks and per-request timings](checks.json) include one call per case per store. These single measurements include repeated setup and are unsuitable for estimating warm p95. The cases were authored before replay, following the lesson. They are development tests with overlapping wording. None demonstrate unrestricted paraphrase transfer.

The [separate retention test](retention.json) used the previous 10 opened panels directly through the C++ race store. All 211 prior outcomes and answers matched between the two snapshots. Of those, 60 also matched the previously archived answers byte for byte. All 18 original and later controls deferred. Among 12 evidence-basis and exception cases, there were 11 deferrals and one explicitly limited answer. No unsupported placing was asserted. Six previously missed free phrasings still deferred. The C++ reader was tested without the learned assistant influencing the prior-hit check.

## Failures, recovery and limits

1. A normal foreground observation stores a nullable curriculum marker. The old worker treated that value as a Boolean while scheduling an inquiry after [staging the admission](staged.json). The process [stopped](worker-first.log) before completing the job. Null-safe handling of the marker and variant now allows recovery. The first [network-isolated recovery](resumed.json) wrote the [done receipt](receipt.json). There were zero additional teacher calls.
2. That first worker summary only counted 226 nomination positions. It missed the eleven language verification calls. The final receipt summary counts those probes too. Reconstructing the interrupted queue in a disposable directory now reports all 2,669 background positions associated with the lesson. This is cumulative attribution. The recovery itself performed no neural work.
3. Two submissions of a simulated later receipt sharing a request ID produced one job. Reuse required matching teacher configuration, source, answer, contract, durable proof and successful unassisted execution with the extension in use. A changed scope attempted one fresh teacher call and was blocked. A deliberate receipt-ID mutation failed both the audit and export. The audit verifies the original proof digest, subordinate receipt identities and source binding. It cannot authenticate every byte of legacy probe files from their IDs alone. The included [SHA-256 manifest](evidence.sha256) fixes this experiment's archive for comparison.
4. The bounded exporter currently handles verified race language extensions. Its output describes actor and evidence spans in UTF-8 bytes, query roles, scope, measurement and contract IDs. Training must request a checked example via the worker ABI. The LSM implementation owns fitting and promotion. The worker does not promote weights. Other observations still depend on their existing domain-specific verifiers. A missing operation cannot become trusted on the strength of one correct natural-language answer.

## Reproduce in WSL

Use the project's Release build, the pinned local teacher configuration and isolated checkpoint copies. Set BEFORE to the 169-record eval-after snapshot and AFTER to a new copy before connected acquisition. The files in this folder contain only the synthetic trial. The stores and binaries remain outside Git. Set ANPM_EVENTS to the event log used by the local observer. The worker's normal ten percent reserve remains in force. A connected repeat spends model time and creates fresh job IDs, so capture that new run's matching observation and staged packet before using the recovery check.

~~~bash
export ANPM_CHECKPOINT_DIR="$AFTER" ANPM_AUTO_SLEEP=off ANPM_ROUTER_TEACHING=manual
export ANPM_TEACHER_ADAPTER=native
D=$PWD/docs/experiments/2026-12-15-semantic/teaching
B=$HOME/.cache/anpm/20a8e6a8079f/build-Release
P=$(cat "$D/source.txt")
unshare -Urn "$B/anpm-serve" --store "$BEFORE" --check-live --offline --json --prompt "$P"
flock /tmp/anpm-sem-inkling.lock "$B/anpm-serve" --store "$AFTER" --json --prompt "$P"
flock /tmp/anpm-sem-inkling.lock "$B/anpm-train" --store "$AFTER" --once
"$B/anpm-train" --store "$AFTER" --evidence-audit
~~~

For the recorded experiment, use AFTER containing the checkpoint and proof identified in this folder, or run retention independently with any compatible pair. The recovery check creates a temporary copy of the specific checkpoints, reconstructs the pending and staged journal from this trial, and injects a blocking model callback. The source stores remain untouched. The prior panels reside under the 2026-12-14 study.

~~~bash
T=$(mktemp -d)
for test in verify retention; do
    g++-13 -std=c++20 -Iinclude -I"$HOME/.local/share/anpm/src/llama.cpp/vendor" \
      -L"$B" -Wl,-rpath,"$B" "$D/$test.cpp" -lanpm_workers -lanpm_race -lanpm_engine -o "$T/$test"
done
unshare -Urn "$T/verify" "$BEFORE" "$AFTER" "$D"
unshare -Urn "$T/retention" "$BEFORE" "$AFTER" docs/experiments/2026-12-14-race-wording/evaluation
(cd "$D" && sha256sum -c evidence.sha256)
~~~

## Context and non-writing requests

The worker ingress drops offline, teacher-blocked and read-only observations before creating anything. A resumed turn marked requires_context or carrying graph.previous_turn is also skipped. For example, “Each pin.” answers an earlier question and has no safe standalone lesson. The C++ unit test checks that these cases create no queue directory. For eligible assist traces, only the diagnosis and an opaque digest enter the job alongside the existing foreground evidence. The full proposal graph and conversation history stay out of this journal. In shadow mode the original route owns any ordinary, independently eligible observation. The shadow model supplies no extra teaching evidence.
