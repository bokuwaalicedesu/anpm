# Choosing public percentage questions for Inkling

We used eight human-authored math questions from two publishers' training splits. Both supply a scalar reference independently of Inkling. GSM8K records the final number explicitly. DeepMind AQuA-RAT identifies the correct multiple-choice answer, from which the importer extracts a number. The prompt passed to the teacher consists of the exact original question. The associated label, answer choices, rationale, source name and sampling category belong to the acquisition record. [Frozen questions and independent references](../../../benchmarks/public-binding/train-v1.json) · [Importer](../../../scripts/prepare-public-binding.py)

| Publisher and data | Slice scanned | Input bytes consumed | Why it fits this experiment |
|---|---:|---:|---|
| OpenAI GSM8K | Entire train split, 7,473 rows | 4,166,206 | Short everyday stories with varied descriptions of quantities and a published final answer. |
| Google DeepMind AQuA-RAT | First 25,000 rows of the untokenized train split | 12,300,496 | Crowdsourced algebra wording, independent of the GSM8K collection. Percentage and price changes have numeric alternatives. |

GSM8K is pinned at revision `3101c7d5072418e28b9008a6636bde82a006892c`. Its repository carries the MIT license, copyright OpenAI 2021. DeepMind AQuA-RAT is pinned at `26b64ed1f22208c6742f47df547dfd65088ec30d`. Its repository carries the Apache License 2.0 notice, copyright Google Inc. 2017. Prompts retain original wording, including whitespace and source typos. Both publishers' notices and the Apache license are included with the fixture. [GSM8K publisher](https://github.com/openai/grade-school-math/tree/3101c7d5072418e28b9008a6636bde82a006892c) · [AQuA-RAT publisher](https://github.com/google-deepmind/AQuA/tree/26b64ed1f22208c6742f47df547dfd65088ec30d) · [License notices](../../../benchmarks/public-binding/licenses)

For broad expert exposure, the earlier SmolTalk sample supplied several task families. This experiment specifically needs forward arithmetic, an independently checkable source answer and a measurable result when the requested quantity changes. The original GSM8K and AQuA-RAT training files expose all three ingredients with distinct data provenance. MetaMathQA also includes rephrasings of GSM8K problems, which would make source-family independence harder to establish for this comparison. [Prior exposure study](../2026-12-07-public-curriculum/README.md) · [MetaMath publisher and data description](https://github.com/meta-math/MetaMath)

## How the eight were chosen

The goal was to give the two sources the same number of opportunities and the same broad vocabulary categories. The importer considers short questions with exactly two numeric mentions, one explicit percentage and a recognizable unit or currency. It excludes several overt multistep cues, and excludes the previously taught newspaper row 152 and subscription, newspaper and magazine wording. Four overlapping lexical screens look for price reductions, quantity reductions, additions and a question asking about the change amount. Within each screen it takes the shortest eligible question, breaking ties by source row number. A numeric-masked question skeleton prevents a repeated template from filling two places in the same source. Publisher grade availability is a filter. Source spelling, possible screens and common number formats were explored before freezing. Actual model success, external numeric value and holdout outcomes do not enter the ranking. Each source contributes four original prompts. A category is an acquisition hint and carries no per-question operand or result annotations.

| Lexical screen | Eligible GSM8K rows | Eligible AQuA-RAT rows |
|---|---:|---:|
| Price language | 9 | 4 |
| Quantity reduction | 2 | 4 |
| Addition language | 8 | 20 |
| Change amount question | 2 | 1 |

The small, intentionally selected pilot is biased toward brief, self-contained, currency-denominated English questions. Source families can share ordinary vocabulary and some generated counterfactual prompts can resemble each other. A winner on this panel would justify further testing with disjoint source templates and larger samples. AQuA-RAT's crowdsourcing produces repeated surface templates. Allowing an inverse discount problem and a 50% reduction whose erased and remaining portions are equal makes the panel capable of exposing a spurious match to a source scalar. These rows stay in the frozen sample.

## Reproduce the source fixture

In WSL, run the command from the checkout. It reads bounded slices from the pinned training URLs and checks both prefix SHA-256 digests. It verifies any existing fixture before returning its digest. Every kept question and original source line has a separate SHA-256, and rationales stay out of the fixture.

```bash
bash scripts/dev.sh run python scripts/with-training-ram.py -- python scripts/prepare-public-binding.py
sha256sum benchmarks/public-binding/train-v1.json
```

The frozen SHA-256 is `0f6fd89fd7997520bb0820aadf8502c59a6b1f325c53c84f2f0d4ba0061b3857`. A fresh upstream read reproduced it. A second check against raw row bytes and the indicated answer field or option independently recovered all eight references. [Physical RAM monitor](source-preparation-ram.json)
