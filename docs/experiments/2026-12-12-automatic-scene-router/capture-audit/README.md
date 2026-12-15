# Which fallback attempts enter router learning?

This audit drives the public request and scene-generation entry points against fresh temporary stores. The teacher transport is replaced with identified, deterministic receipts or deliberate errors. Router mode is manual. No personal admissions, GPU inference, worker scheduling or render timing enters these measurements.

| Public interaction | Expected durable outcome |
| --- | --- |
| Previously unseen text; attached image | One pending item per completed teacher request. The attachment flag follows the request. |
| Count lesson, with two internal changed-input probes | One item for the original question. The probes stay in the count lesson evidence. |
| Subsequent local count hit | No new training item. |
| Known subtraction that would imply negative inventory | The actual teacher fallback becomes a separate item. |
| One compound calendar question with a missing subtask | Only the missing child's own prompt and receipt are queued. |
| The missing child has a transport error | One unanswered diagnostic under the child. No parent duplicate. |
| Transport error, blank answer, or truncated text | One durable unanswered record for that request ID. It cannot trigger a teacher nomination. |
| An enabled scene fails before teacher completion | One unanswered scene record. |
| Teacher completes text, downstream composition rejects it | One item with an error outcome. The worker can record a domain nomination, then withholds all deployable rules. |
| Teacher completes scene code, renderer rejects it | One ordinary, unqualified scene observation. There is no executable graph in the queue. |
| Explicit source-only, enabled teacher generation | One unqualified scene observation. An output-directory collision cannot claim the first caller's receipt. |
| Local preview, ANPM-only miss, or Inkling-only bypass | No new training item. |

Three previously failing checks covered direct transport failure, a failed child, and a failed scene. After the capture hooks were updated, ten test methods passed. The final run also exercises a successful source-only generation, an exclusive-directory collision and a completed teacher response followed by a downstream failure. [Before](before.txt) · [After](after.txt) · [Test source](../../../../tests/test_router_capture_boundaries.py)

The journal distinguishes incomplete observations from evidence. Unanswered records include the original request ID, prompt, kind, attachment presence, and reason. They live outside the worker's pending queue. The first direct ordinary teacher attempt owns the foreground record; nested requests handle their own journal entry. Same-ID retries of an unanswered record are idempotent, including concurrent writers. Only an actual completed teacher receipt can proceed to learning, and the independent verification gate still controls rule promotion.

From the repository root:

```bash
bash scripts/dev.sh run python -m unittest discover -s tests -p test_router_capture_boundaries.py -v
```
