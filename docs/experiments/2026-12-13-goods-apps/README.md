# Can three separately taught concepts produce a working goods-tax app?

We taught Inkling’s student three independent components, closed the learner, and opened the resulting store in a new process with the teacher blocked. On the first attempt at all three frozen project briefs, ANPM assembled working Python command-line programs. An independent process executed each file and compared its output with a Decimal oracle. All 12 arithmetic checks and 15 invalid-input checks passed.

## The three lessons

| Root | Lesson Inkling actually received | Evidence that entered ANPM |
|---|---|---|
| Basic math | Extend one unit value by a count. Explain zero units. | Inkling’s integer expression for repeated units, checked on 15 positive and boundary pairs. [Ordinary receipt](final/lessons/math.json) |
| Basic economics | Compute an invented add-on levy on an exclusive base. Express the supplied rate in basis points and round once to cents, nearest with ties up. | Two teacher expressions for the levy and gross amount, checked against 22 independently calculated values, including zero, a half-cent and a one-and-a-half-cent tie. [Ordinary receipt](final/lessons/economics.json) |
| Python coding | Describe a generic command-line tool for an unrelated geometry calculation. | Six ordered instructions derived from the teacher’s numbered procedure. An independent geometry kernel checked argument count, invalid values, zero, calling the computation and labeled output. [Ordinary receipt](final/lessons/python.json) |

The experimental ABI supplies named inputs and outputs, a bounded integer expression language, six generic CLI operations and a narrow English application grammar. A demand-driven linker walks backward from the requested outputs. It connects matching ports on qualified components, then emits Python from their learned operations. There is no whole calculator in the lessons or saved programs. Compiling a general English request or inventing arbitrary Python concepts remains outside this experiment. The arithmetic emitter currently expands each output expression, so references shared by two output expressions can appear twice in emitted source. [Component IDs at the end of teaching](final/lesson-checkpoint.json) · [Frozen protocol and prompts](panel.json) · [Pre-teaching hash](panel.sha256)

## What the apps do

The cents convention makes rounding reproducible with integer inputs. These are fictional transaction policies. In all three apps the input order starts with unit price in cents and quantity. The plant app takes its rate in basis points as a third input. The distributed apps run with Python 3.8 or later, including Ubuntu 20.04’s system Python. All prices, counts and rates must be nonnegative integers. The experimentally verified rate interval is 0 to 10,000 basis points.

| Held-out specification | Example command and expected result | Local composition time |
|---|---|---:|
| [Notebook receipt](final/notebooks/assets/notebook-receipt.py), fixed 7.25% | `python3 notebook-receipt.py 125 4` gives 500 cents before tax, 36 cents of tax, 536 cents total, in the requested order. | 11.01 ms |
| [Button receipt](final/buttons/assets/button-receipt.py), fixed 12.5% | `python3 button-receipt.py 4 1` gives 5 cents total, then 1 cent tax. The exact tax is half a cent. | 0.77 ms |
| [Plant receipt](final/plants/assets/plant-receipt.py), variable rate | `python3 plant-receipt.py 135 3 475` gives 19 cents tax, then 424 cents total. | 1.02 ms |

The original blind run used the project’s Python 3.12. The shell’s default Python 3.8 exposed two newer CLI-library idioms in the emitter. We regenerated all three files using the same learned graphs and replaced those idioms with equivalent cross-version operations. All 27 checks then also passed on /usr/bin/python3. The traces retain the original source and timings. [Compatibility check with original and distributed source hashes](final/python38.json)

Each app used all three roots and zero Inkling positions. Timings include the public request harness and source production. Starting Python to run the produced app is timed separately from source production and is outside those figures. The notebook app was the first request after reopening the checkpoint. Each timing is a single observation. [Oracle grades, ordered port wires and timings](final/grade.json)

## Inkling-only comparison

Each original brief was also submitted directly to Inkling twice using the same visible-answer continuation, on the native single-slot service. The second call took **32.96 s** for notebooks (564 prompt and decode positions), **39.86 s** for buttons (585), and **17.48 s** for plants (587). All three completions reached end-of-sequence. The three locally composed files were executed by the oracle. Raw Inkling answers are saved as text and have no execution grade. These wall measurements include competition from concurrent study jobs and should not be used as uncontended speedup ratios. [Paired model measurements](final/bypass.json) · [Warmed notebook reply](final/notebooks/assets/inkling-warmed.txt) · [Warmed button reply](final/buttons/assets/inkling-warmed.txt) · [Warmed plant reply](final/plants/assets/inkling-warmed.txt) · [Hashes of all six assets](asset-hashes.sha256)

In the native desktop, open **Experiments → 22 · Teach concepts before application → Three lessons compose goods-tax apps**. The study has three timing pairs, ten cases, checkpoint evidence and links to the runnable files.

## Storage and training

### Negative controls and component ablations

Four unsupported app requests selected Inkling: an actual local tax rate, extracting included tax, category exemptions, and rounding per item instead of per line. In a separate necessity test, removing math, economics or coding **before reopening** the store made the same notebook brief defer in each case. The harness requested the teacher once and emitted no ANPM program. Removing the SSD file **after loading the copy into RAM** left the resident component usable, so that preliminary test did not ablate what the router actually served. [Four live deferrals](final/controls.json) · [Three cold component ablations with a teacher-call spy](final/ablation.json) · [Disk-only diagnostic](final/ablation-warm-ssd-only.json)

The three separate visible Inkling lessons consumed 153, 585, and 314 model positions respectively. Wall times were 34.25, 14.18, and 25.84 seconds. Other concurrent studies shared the GPU slot, so these include queueing. Decoded procedural instruction streams were 3, 24 and 6 bytes respectively. The existing legacy program field stores their hexadecimal forms alongside source IDs. Those three streams therefore occupy 66 hexadecimal characters in their persisted envelopes. The three executable checkpoint files occupied 1,080 bytes and their three scope indexes occupied 246 additional bytes. On restoration, the existing RAM admission-store meter reported 408 bytes empty and 1,517 bytes with all three records loaded. These scoped RAM values exclude the process and the separate scope-lookup cache. The teacher evidence remains on disk. [RAM and SSD counters](final/memory.json)

Two teaching failures occurred **before any project was submitted**. The first compiler handled fenced Python but missed an ordinary unfenced math function followed by prose. The constrained CLI proposal later placed the calculation ahead of the parsed inputs. Its verifier rejected it. The final compiler reads the actual order of an ordinary numbered teacher procedure. In development, two different dependency-preserving orders passed the geometry verifier. No positive app was used to train or repair these components. [Early outcomes](first-teach.log) · [Rejected projection](third-teach.log) · [Final clean training](final-teach.log) · [Five focused regression tests](unit.log)

## Reproduction

From the WSL checkout, use a new directory for each study. The public harness calls the pinned local Inkling native endpoint. `teach` only reads the three lesson prompts. `blind` opens the saved store in a new process, disables the teacher and executes the emitted artifacts. `controls` checks unsupported requests and removes each component in turn from copies. `bypass` calls Inkling twice for each original app brief and retains the second timing and its unmodified answer.

```bash
d=docs/experiments/2026-12-13-goods-apps
out=$(mktemp -d)
for phase in teach blind controls ablate bypass; do
    PYTHONPATH=scripts bash scripts/dev.sh run python "$d/study.py" "$phase" "$out"
done
```
