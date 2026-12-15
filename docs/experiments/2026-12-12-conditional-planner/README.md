# Can ANPM resolve the next operation in a mixed request?

The earlier dispatcher could solve the oven and shopping questions separately. It sent the complete conditional question to Inkling before running either graph. The current desktop entry point builds a typed request plan for a bounded family of oven/retail questions, follows the applicable branch, and gathers the requested results. The frozen 11-case WSL panel passed all route and output checks. The reference service was the local 8GB Inkling 2 Mini GGUF running on an RTX 4070. [Earlier cross-root probe](../2026-12-12-oven-retail-probe/README.md) · [Exact inputs and image identities](panel.json) · [Environment, individual traces and grades](results.json)

## Follow one request

> Read the oven temperature in Fahrenheit. If it is above 400 °F, I need seven bags of oats. Otherwise I need three. At $6.55 per bag, what is the temperature, bag count and subtotal?

```mermaid
flowchart TD
    A[Attached oven photo] --> B[Read the setting and convert to 401 °F]
    B --> C{Above 400 °F?}
    C -->|Yes| D[Select 7 bags]
    C -->|No| E[Select 3 bags]
    D --> F[Selected count]
    E --> F
    P[Supplied USD 6.55 per bag] --> G[Validated retail subtotal port]
    F --> G
    B --> H[Gather the three requested outputs]
    F --> H
    G --> H
```

Only one branch executes. An unavailable predicate blocks both. The source of the price matters. The conditional binds the quote in the prompt. The independent shopping question requests a current price, which uses the retailer's live quote. Audit hooks counted HTTP requests made from Python and by the curl-based retail adapter. In the pilot the independent question fetched its quote and answered correctly, but the HTTP observer missed the curl subprocess and failed that check. The final capture recorded the curl feed and no external request on the supplied-price cases. [Pilot](pilot.json) · [Public-dispatch harness](study.py)

| Observed request | Route | Answer or action | Wall time | Inkling evaluated positions |
|---|---|---|---:|---:|
| Same prompt and photo, scored second bypass | Inkling with OCR | 401 °F, 7 bags, $45.85 | 6,323.03 ms | 222 + 285 |
| First visit, existing roots and no planner link | ANPM with OCR and port discovery | 401 °F, 7 bags, $45.85 | 158.91 ms | 0 |
| Fresh interpreter, changed wording, comparison, counts and price | ANPM with OCR and durable dendrite | 401 °F, 4 bags, $13.00 | 156.93 ms | 0 |
| 399 °F, strictly above 400 | ANPM with OCR | 3 bags, $19.65 | 131.94 ms | 0 |
| 400 °F, strictly above 400 | ANPM with OCR | 3 bags, $19.65 | 128.71 ms | 0 |
| 400 °F, at least 400 | ANPM with OCR | 7 bags, $45.85 | 130.08 ms | 0 |
| No photo / unreadable labelled setting | ANPM clarification / ANPM clarification with OCR | Ask for a photo / clearer reading | 6.62 / 172.35 ms | 0 |
| Independent oven and market-price questions | ANPM with OCR and live retail quote | 401 °F and $45.85 for seven bags | 332.88 ms | 0 |
| Ambiguous reference / additional unbound request | ANPM fallback to Inkling with OCR | Deferred both full prompts | 31,051.87 / 16,845.26 ms | 253 + 1,595 / 256 + 828 |
| Empty store | Inkling fallback with measured OCR evidence | 401 °F, 7 bags, $45.85 | 7,024.38 ms | 335 + 295 |
| Retail recipient removed, oven still admitted | ANPM plus Inkling on the missing subtotal | 401 °F, 7 bags, $45.85 | 5,136.44 ms | 105 + 234 |

The scored bypass used the same question and pixel-derived OCR observations, temperature 0, one unscored primer and cache disabled. Wall time includes OCR and request delivery on both sides. The control and the study cases in the table each have one scored observation. Cases used fresh interpreters reading the same growing *experimental* checkpoint; the empty control used a separate empty directory. The independently requested live quote was USD 6.55 when fetched. The deferral checks grade ANPM's decision to hand off a request. Inkling itself assumed the oven was intended on the ambiguous reference. [Control and excluded primer](control.json) · [Scoped fallback and warm repeats](transfer.json)

Over 30 repeated, resident executions of the complete conditional, public request time was **155.63 ms p50 / 214.65 ms p95**. The OCR node alone measured **154.94 ms p50 / 213.82 ms p95**. Each repeat used the certified port and zero Inkling positions. When the retail recipient was removed from a temporary store, Inkling received only **“At USD 6.55 per bag, what is the subtotal for 7 bags of oats before tax?”** ANPM retained the observed temperature and chosen quantity.

## What ANPM learned

The existing oven and retail programs came from earlier teacher-validated admissions. The conditional wording, comparisons and branch semantics in this milestone are supplied by the implementation. The executor validates dependencies and units, and the binder associates “it” with the temperature. On the first valid call the runtime scans the learned roots’ contracts and graphs, locates an eligible subtotal operation, checks its ordered inputs and output, and tests the price/count adaptation against integer cents. It stores a durable typed reference. A later request resolves and rechecks the qualified endpoint. Each request supplies fresh values. The established canonical hit uses its resident bytecode. The first lookup is a scan of the current records. This study does not establish how that search scales to a large store. [Typed scheduler](../../../scripts/moc_request_plan.py) · [Supported grammar, validation and execution](../../../scripts/moc_conditional_plan.py)

The normal growing store also ran the first question and a subsequent changed prompt in two fresh processes. The pathway count stayed at 15, with 4,915 bytes in the existing resident-record accounting. The certified dendrite count went from six to seven. The added certificate occupies 147 serialized bytes. OS pages, cached Python link-index objects, OCR scratch and directory metadata are outside that 4,915-byte figure. No physical purge was performed. [Personal admission run](personal-first.json) · [Fresh process with new bindings](personal-restart.json)

## Reproduce and inspect

In the desktop **Inference → Examples**, choose the conditional oven and oats example. The sample attaches the 205 °C photo. **Experiments** includes the scored request comparison and lets you select a row to inspect its actual comparison, selected/skipped branch and target port. [Conditional plan trace](desktop-plan.png) · [Comparison including the bypass](desktop-comparison.png) · [Saved dendrite in the 3D view](desktop-memory-3d.png)

Run these commands from the WSL checkout with the existing native inference service available. The panel includes two labelled boundary PNGs. Their pixel hashes are pinned. The optional image generator uses Pillow. Local, model and store observations are written to separate output files. The study embeds the scored bypass already recorded alongside the panel. The first command also produces a fresh bypass in the output directory for an independent comparison.

```bash
d=docs/experiments/2026-12-12-conditional-planner
out=$(mktemp -d)
bash scripts/dev.sh run python "$d/control.py" --output "$out/control.json"
bash scripts/dev.sh run python "$d/study.py" --output "$out/results.json"
bash scripts/dev.sh run python "$d/transfer.py" --output "$out/transfer.json"
```

The supported grammar covers the explicit two-arm condition and the two independent questions in this study. The trained task observer has six descriptive facets. This original experiment used the supplied conditional binder. A subsequent study trained and froze an opt-in comparison nominator while preserving this baseline. [Subsequent architecture decision and measured limits](../2026-12-12-next-concept/README.md)
