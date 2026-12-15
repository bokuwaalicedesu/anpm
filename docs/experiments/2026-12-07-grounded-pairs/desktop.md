# The growing ANPM in the native desktop

The earlier viewer had a deliberate empty-session demo. Its last launch selected a new private session directory. A previous run had already written a validated percentage pathway into a different directory. Opening that empty demo made earlier learning disappear from the screen.

Ordinary Inference and Memory now use the same RAM store. Each launch opens the same checkpoint directory. The default is `~/.local/state/anpm/pathways`. The first successful compatible checkpoint wins when importing old desktop sessions, and a conflicting or unreadable checkpoint produces a recovery entry. Original records and request traces remain in their session directories. **New isolated experiment** creates a dedicated store under `pathways-experiments` for a cold-start measurement. Select **Persistent ANPM** to return to the growing store.

The earlier 964-byte percentage checkpoint recovered into a 741-byte v2 record. A separate process read it and computed **70.5 kg** using a new 60 kg, 17.5% input. Both tasks used the default immediate checkpoint policy. Six validated grounded pathways were subsequently added to the same store. It held seven records, 5,478 B of measured pathway RAM and 2,911 B of checkpoint data before and after the following tests. [Additive import receipt](promotion.json)

## Six ordinary GUI requests

These six measurements used the native **Run prompt** button, the live clock and a fresh merchant request. Three image paths were explicitly selected through **Attach PNG**. The earlier paired benchmark's reproducible retail quote and fixed reference date have different timing and freshness conditions. Each time below covers request processing through serving, before the diagnostic history write, UI polling and rendering. Each row is a single observation. [Routes, answers, evidence and store measurements](desktop-persistent.json)

| Request | Answering route | Request time | Inkling positions |
| --- | --- | ---: | ---: |
| Subtotal for eight bags of oats | ANPM + live retailer quote | 243.956 ms | 0 |
| Read both oven scales | ANPM + OCR | 182.056 ms | 0 |
| Explain the 175 °C conversion | ANPM only | 0.347 ms | 0 |
| Build the tabbed museum page | ANPM + OCR | 192.785 ms | 0 |
| Generate the Seoul weekday ticket | ANPM + live clock | 0.622 ms | 0 |
| Read the radio and log the signed difference | ANPM + OCR | 222.948 ms | 0 |

A seventh request omitted the oven image. The stored contract still matched the words, but its first input required pixels. The desktop showed **ANPM → Inkling fallback**. With the native generation setting `max_tokens=-1` this call returned no visible text. The same request with an explicit 2,048-token ceiling completed in 8.060 s and 519 evaluated positions. Inkling identified the missing PNG. Both requests preserved all seven pathways. The ordinary native service can receive OCR text and geometry when an image is supplied on fallback. The offline paired study used a separate pixel-capable teacher server. [First control](desktop-missing-image.json) · [Completed fallback](desktop-missing-image-explicit-budget.json)

## Inspecting a node

Open **Memory**, select **Persistent ANPM**, focus **Log signed difference**, click the subtraction node, and open **Storage fields**. Node 5 uses opcode `0x18` and operand bytes `03 04`. The operation reads producer 3 first and producer 4 second. This encodes the signed subtraction in three bytes of graph payload. The graph header, enclosing contract, evidence and RAM index are measured separately. The human-readable operation name comes from the shared opcode vocabulary. [Native inspector screenshot](persistent-node.png)

## Reproduce

From the WSL checkout, run the following with a growing store that already contains the six admitted paths. The program opens the normal desktop, selects actual inputs and verifies the route and model positions. It isolates the diagnostic history and requires a new output file. The missing-image control also requires the ordinary Inkling service.

```bash
study=docs/experiments/2026-12-07-grounded-pairs
bash scripts/dev.sh run python scripts/check-growing-desktop.py --study "$study" --output /tmp/anpm-desktop-live-new.json
bash scripts/dev.sh run python scripts/check-growing-desktop.py --study "$study" --output /tmp/anpm-desktop-fallback-new.json --missing-image
```
