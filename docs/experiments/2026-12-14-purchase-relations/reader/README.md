# Receipt reader and constituent experiment

The original price reader declined eight independently written questions. Inkling has now seen those eight and independently solved changed versions. All post-teaching answers to those exact questions are **coaching results**. This part of the experiment asks whether the same arithmetic graph can use relationships found in those examples. The separately frozen evaluation measures independent transfer.

## What changed

A price can attach to two separate mentions. In “Paint was $9 a tin”, **Paint** identifies the contents and **tin** specifies the unit. The reader now matches both against **tins of paint**. It requires both to agree in the purchase. It can reuse the relationship for “bottles of milk”, “Milk” and “a bottle”. Replacing the last term with “a gallon” or replacing the content with a different product blocks execution.

The currency reader can assign a scale to a verified unit. When Inkling proposes major and minor USD names, the teacher must solve three numerical controls for each. The student checks each numerical result independently, including a distinction between the price of a pack and an individual price. Both word forms passed. “Sixty cents” supplies 0.60 dollars to the arithmetic graph and retains the original words and character offsets in the trace. An earlier shared utility stopped at thirty-nine. The reader now uses ANPM's existing cardinal vocabulary through ninety-nine.

Two numerically equal counts remain separate source spans. A lexical exception such as *loaves* and *loaf* requires independently checked inflection evidence. The student keeps the exception specific to the witnessed product. It does not infer that every noun with the same ending has the same singular form.

The purchaser can be a person or a short organization name. Inkling proposes buyer spans and substitutes two different named people. Both receipts must produce the same price. The student then permits a witnessed buyer to vary independently of the materials purchased. If a name repeats in a payment statement, it must identify the same customer. The worker now loads all previous buyer evidence, including entries beyond the previous six-source cutoff. It probes at most eight uncached buyer references per pass.

The chart can recognize a conditional individual price followed by a separately learned request. To permit this split, a complete signed purchase must contain both roles. Removing its opening word from the price clause must produce a unit-price assertion independently witnessed in a second example. In subsequent requests, both halves must bind separately and fully to these roles. Every executed price still uses the original numerical graph.

## Evidence and results

Inkling supplied the purchaser and denomination evidence through the local connector. The 20 buyer calls evaluated 3,224 prompt positions and 1,715 decode positions. Six of the eight questions had a verified buyer reference. The seven denomination calls evaluated 1,252 prompt positions and 96 decode positions. Summed native request latency was 74.24 s and 33.42 s respectively. These costs cover only the additional reference and currency checks. A memory supervisor with a ten percent reserve ran throughout each job. Host memory availability stayed above 33 percent.

The reader preflight used 54 earlier purchases and eight newly verified examples. With semantic proposals disabled, the candidate executed all 62 with the correct named references, quoted monetary values and source offsets. Two further role-conflict conditions bring this check to 20 distinct controls, alongside two altered amounts and three altered scopes per positive source. The candidate passed 392 checks.

A researcher specified 12 cross-sentence combinations and their 12 scope opposites in advance of the changes. The numerical oracle uses cents and fractional arithmetic. There is one timed reader-only call per case with the teacher disconnected. Corpus digest is fdd8d55449ec0a927fd012608ba027aeb114ac7a236e27bfd11efec9bc1db3c7.

| Reader on the developer panel | Correct prices | Correct deferrals |
|---|---:|---:|
| Previous packed generation | 1 / 12 | 12 / 12 |
| Eight new teacher-signed receipts, buyers and currency notation | 7 / 12 | 12 / 12 |
| Same reader with ordinary number words through ninety-nine | 9 / 12 | 12 / 12 |
| Same reader with the independently witnessed price-condition split | 12 / 12 | 12 / 12 |

The development prompts were assembled around signed forms to identify individual failure mechanisms. Independent training and release controls are evaluated separately.

[Development cases](development-cases.json) · [Original and coached arms](engineering-before.json) · [Extended numbers](engineering-units.json) · [Condition and request split](engineering-subclauses.json) · [Preflight](preflight.json) · [Native checks and timings](additional-evidence.json)

## Reproduction

The teaching commands below resume cached calls in the personal evidence store. They inspect signed records from the acquisition study. The replay calculates the prices without a teacher and writes a separately named result.

```sh
cd /home/david/projects/anpm
export PYTHONPATH=scripts
D=docs/experiments/2026-12-14-purchase-relations/reader
bash scripts/dev.sh run python "$D/denominations.py"
bash scripts/dev.sh run python "$D/buyers.py"
bash scripts/dev.sh run python "$D/evidence.py"
bash scripts/dev.sh run python "$D/replay.py" replicated --semantics
```

## Wrong acceptances exposed by changing price basis

The next development diagnostic deliberately varied the wording across six purchase statements, four price statements and three individual goals. Twenty-four combinations ask for the price of a vest. They share a single numerical example. The 289 opposite or invalid forms replace the price basis, change the product, introduce an unknown adjustment or ask for a different result.

Both the earlier generation and the newly coached chart deferred on every positive in this grid. The proposed semantic reader initially solved 20 of 24 but also issued 11 invalid prices. “The coats together were $4 in one purchase” and “The cost per order of coats was $4” expose the same error. The signal of individuality modified a purchase or order. It supplied no individual price for a coat. A further false acceptance treated an incomplete list of goods as the entire bill.

The corrected student requires a price-basis term to attach to its own product or an independently learned price construction. A term expressing an additional purchase blocks interpreting it as an exhaustive bill. On the repeated engineering grid all 24 eligible requests and 289 deferrals passed. This is a regression result after examining errors. A second set of 64 developer checks covered a known price of $3 and 63 changes to bill completeness, basis, currency or requested output. All passed at that check.

[Grid](contrasts.json) · [Initial candidate with 11 false acceptances](contrast-candidate.json) · [After scope and basis checks](contrast-attached.json) · [Additional cases](pressure-inputs.json) · [Additional results and software fingerprint](pressure-initial.json)

Run the checks against a nominated generation using its recorded store path. The command verifies the source and payload hashes before loading the production lookup path.

```sh
bash scripts/dev.sh run python "$D/verify_release.py" RELEASE_LABEL
```

## Sealed reader check

Reading the sealed packed generation in a new WSL process reproduced all 401 development outcomes. It computed 37 prices and deferred on 364 modified requests. Thirteen answers came through the original constructions and extended chart. All 24 further answers came through the new semantic interpretation branch. Each issued price included its named-item spans, numeric source spans and the original computation's contract ID. No teacher was called.

The compressed reader image occupied 8,747 bytes. Its packed-payload digest was 9e4cc8b5e895df715ea1e868aa4acd28337126a98eef509a9eeb271480dc6db2. Single-observation median lookup times were 0.660 ms for chart answers, 1.877 ms for semantic answers, and 1.782 ms for deferrals. The three subsets have different prompts. This timing ends at the price or deferral decision and excludes any subsequent teacher inference.

These developer panels contain related sentences and repeated numerals. The independently authored evaluation in the parent study measures transfer.

[Sealed generation and study source hashes](sealed-production.json) · [Individual offline results](audit-sealed.json)
