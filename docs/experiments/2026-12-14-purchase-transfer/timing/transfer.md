# Recombining the two learned purchase descriptions

**ANPM answered 8/8 changed purchases and deferred 8/8 paired controls with Inkling disconnected.** The questions use the language of two previous purchases, X5 and X6. This is a test of recombination on known wording. The result is separate from the independently authored language exams.

## What was measured

We froze the sixteen texts and expected outcomes before scoring. None occurs verbatim in generation 6's 73 qualified purchase sources or 31 saved adverse controls. We changed the items, counts, bill and unit price. For each bill we first priced one product, then assigned the same unit price to the other and changed the requested product. We used each bill with both ways of expressing the known price and target. All four combinations kept the arithmetic meaningful when the owner was reversed.

| Bill description | Unit price and question phrasing | Number of correct prices | Number of protected controls |
|---|---|---:|---:|
| X5, association spent an amount | X5, “At … for each …” | 2/2 | 2/2 |
| X5, association spent an amount | X6, “were … apiece” | 2/2 | 2/2 |
| X6, picked up items with a grand total | X6, “were … apiece” | 2/2 | 2/2 |
| X6, picked up items with a grand total | X5, “At … for each …” | 2/2 | 2/2 |

A bill of $44.25 covered seven caps and four flags. Pricing each flag at $2.75 gave **$4.75 per cap**. Pricing each cap at $2.75 instead gave **$6.25 per flag**. A bill of $40.80 covered six lamps and two trays. Pricing each tray at $3.60 gave **$5.60 per lamp**. Pricing each lamp at $3.60 instead gave **$9.60 per tray**. Both phrasings produced each of these results.

Four controls gave the price of the entire group. Four controls applied the individual price only with a voucher whose use was unspecified. ANPM made no unit-price claim on any of them. Each would require another route with the teacher connected.

## What the traces establish

For each answer, the grader checked the visible dollar amount, both counts, both monetary values, ownership of the known price, the requested item, and the underlying source offsets and text. The same signed calculation ran throughout. The traces for the X6 bill with the X5 price question cite both original source IDs. In the other direction the trace cites X5 and equivalent evidence from other signed examples without citing X6. This establishes reuse of learned phrasing across bill constructions. It does not establish that the two examples alone would have been sufficient, or that a new connection between neural model states was created.

The experiment used the normal conversation entry point with a fresh session per question and an isolated copy of the activated personal memory. The teacher and ordinary learning were disabled. There was no network access, teacher inference, new teaching or change to the active purchase checkpoint. The first two harness attempts stopped on the first control because the application returned a structured error for a blocked fallback. The grader now checks for precisely that diagnostic before classifying a deferral. We kept the frozen panel and serving code unchanged throughout.

[Inputs and expected roles](transfer-inputs.json) · [Complete response and deferral traces](transfer-traces.json) · [Input generator](freeze_transfer.py) · [Runner and grader](measure_transfer.py)

The frozen panel has SHA-256 9aa1e46189fc926f4b06474f7220f04a40a2877ba1ab2ae9096e82d94b793afa. To rerun without overwriting the evidence, copy both scripts to a fresh sibling directory under the same study. With the same checkpoint active, run the generator followed by the measurement script via the repository Python environment in WSL. The measurement process requires an isolated network namespace and refuses to overwrite prior results.
