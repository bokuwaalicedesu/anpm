# How the desktop groups pathway memory

Open **Memory** and choose **All contexts**. The 3D overview places related concept roots on a labeled shelf. Click a shelf heading or choose a context from the selector to see its pathways. Select a root to see its context memberships and the stored operations it shares with other roots. Select an operation to inspect its individual inputs and its other occurrences. The same controls work in the zoomable 2D view.

## Reading the current memory

| Context in the overview | Primary roots observed | Additional evidence visible on selection |
| --- | --- | --- |
| Prices & quantities | Percentage change, Purchase adjustment, Retail | Percentage change and Purchase adjustment both contain the compiled operations `add`, `base`, `constant 100`, `divide`, `multiply` and `subtract`. Retail joins the shelf through its declared domain. |
| Image interpretation | Museum, Oven, Radio | Each admitted program contains `read_ocr`. Oven also contains `equivalent_scales` and Radio contains `subtract_mhz`. |
| Measurement & units | Temperature | Selecting the layer also brings in Oven and Radio through their measurement operations. A click selects the same occurrence under either grouping. |
| Dates & time | Calendar | The primary group follows the calendar admission domain. |

The overview uses each record's primary context once so the user can count pathways accurately. The viewer derives these group names from an explicit table mapping admission domains to contexts. Secondary memberships follow the typed operations in the recorded grounded DAG. A domain missing from the table gets its own named shelf. The groups are a researcher-defined view of admitted records. This experiment measures neither learned clustering nor Inkling's internal representations.

Operand arrows follow the ordered input IDs in the admitted program. Root-to-procedure membership reflects the stored domain field. Selecting a compiled operation highlights occurrences with an equal graph schema, opcode and literal value. Equal signatures identify a common operation definition. Operand bindings, execution order, inputs and results can still differ. Each occurrence and its trace retain their original IDs. The viewer does not add execution edges or merge operand state.

## What was verified

The persistent checkpoint in this session contained **10 procedures and 52 operation occurrences across eight roots**. The view derived four primary contexts. It showed 50 ordered operand edges alongside 20 input-ownership and 10 domain-membership links. The checkpoint hash stayed constant across inspection. The header's 8,168 bytes measures retained pathway RAM in this snapshot. It excludes viewer metadata, Tk allocations and model memory.

All four context titles and eight roots were checked for overlapping or clipped text with the native app at 1280 × 825, 970 × 725 and its minimum 910 × 700. The verification contains the caption boxes, graph counts, membership lists and snapshot checks. [Verification](context-view-verification.json)

![Four context layers in the native 3D overview](desktop-context-layers.png)

![Purchase adjustment selected with shared compiled operations in the inspector](desktop-prices-layer.png)

![Measurement membership in the zoomable 2D view](desktop-measurement-2d.png)

The regression tests cover identity across layers, click-through navigation, opcode matching and operand preservation. Run the focused suite from the WSL checkout with `bash scripts/dev.sh run python -m unittest discover -s tests -p test_context_layers.py`.
