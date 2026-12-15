# What the three goods pathways show in Memory

In the original desktop screenshots, Basic math, Basic economics and Python coding each appeared as a procedure followed by two mysterious nodes. Each admission exposes a two-string program field to the store reader. The first string fingerprints the Inkling lesson. The second encodes the instructions in hex. The old general-purpose viewer walked that list in storage order and drew an arrow between the two strings. That arrow had no computational meaning.

The corrected viewer decodes the selected component and draws each input, operation, output and relevant dependency. An input port or arrow can be inferred from the component's declared interface and instruction semantics. Counts in the drawing measure this decoded representation. The three underlying checkpoint files retained their original SHA-256 values across inspection. [Decoded data and file fingerprints](decoded.json)

| Stored component in the screenshots | Instruction payload | Internal view | What it does |
|---|---:|---:|---|
| Basic math, extend units | 3 bytes | 4 nodes, 3 arrows | Unit price and quantity feed multiplication. Its result is the subtotal. |
| Basic economics, exclusive transaction levy | 24 bytes | 15 nodes, 16 arrows | Scale subtotal by a supplied rate, round tax half up to whole cents, and return tax and total. The stored expression repeats the tax arithmetic inside the total expression. |
| Python coding, positional integer CLI | 6 bytes | 11 nodes, 15 arrows | Read command-line arguments, check field count, parse integers, check for nonnegative values, call the calculation and print the labeled results. The graph also shows the inputs and the output these steps need. |

The byte counts refer to the decoded instruction payload only. The record also retains its contract, source reference and other storage fields. The diagram includes the typed input and output ports supplied by the implementation. Looking at Basic math alone shows the specific arithmetic procedure taught in the study. The broader introductory explanation about arithmetic has separate lesson evidence.

The new **Goods-tax app components** context groups all three procedures for inspection. Generating a receipt selects components and binds ports for that request. For example, the candle build connected the Math subtotal to Economics and selected tax and total as outputs to print in Python. With that request selected, the Memory inspector identifies the connections observed during the build. Source generation and subsequent execution of the generated Python file occur at different times. [Actual candle build](../2026-12-13-concept-first-studies/personal-final/goods-1.json)

## Reproduction

From the WSL checkout:

```bash
d=docs/experiments/2026-12-13-semantic-memory-view
trace=docs/experiments/2026-12-13-concept-first-studies/personal-final/goods-1.json
PYTHONPATH=scripts bash scripts/dev.sh run python "$d/check.py" "$HOME/.local/state/anpm/pathways" "$trace" /tmp/anpm-goods-decoded.json
```

The three source fingerprints in the build trace must match the three records inspected. This prevents a later lesson from being highlighted as the source of an earlier application.

## Desktop verification

At 1280 × 825, the native Tk viewer loaded each of the three components from the persistent ANPM. The selected math edge showed “Unit price → Multiply” and “Left operand” in both 2D and 3D. The Python view identifies the linked calculation feeding the call instruction. The raw encodings remain available for auditing under Storage fields. [Native control and edge-click checks](native-check.json) · [Math in 3D](math-3d.png) · [Math in 2D](math-2d.png) · [Economics in 3D](economics-3d.png) · [Python in 3D](python-3d.png)

The overview uses fewer labels at low zoom; selecting a context or zooming in reveals more. In the native overview check the displayed labels had no overlapping rectangles. The 21 focused viewer tests exercised selection of control and data arrows with matching endpoints in both views. [Overview](overview.png) · [Viewer regression results](viewer-tests.log)
