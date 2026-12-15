# How the text-relationship stress tests work

The questions ask for one person. Each admissible answer must name one of the two people who appear in a single, affirmative event. We test whether ANPM follows the requested role and the direction of that event. If Anika is replaced by Tomas, the selected name must change. If the statement changes from “Anika lost to Tomas” to “Tomas defeated Anika,” the winner must stay the same while its position changes.

## Fixed development panels

These are tests of a bounded relationship and its safeguards. They are separate from an independently written test of language transfer.

| Panel | Correct name can be inferred | Single-name answer withheld | Source of the wording |
|---|---:|---:|---|
| [Mutations](panel.json) | 56 | 644 | Two original requests, substitutions, equivalent events and altered questions |
| [Teacher proposals](authored.json) | 598 | 376 | Combinations of initial Inkling drafts with names changed and roles checked by hand |

Both panels were frozen before the text relationship interpreter was available. The disconnected personal memory at the time had 134 checkpoints. The ordinary chat interface answered no question in either panel. It deferred on every control. [Before teaching](before.json)

In the first panel four questions use the seeds with new names, four ask for the opposite role, and 48 change the event wording or its voice. We substitute pronouns, placeholders or modal words for either person in 296 controls. Other controls include conflicting reports, negations, uncertainty, irrelevant domains, changed objects, repeated names and multiple requested outputs. Some of these questions can be answered in ordinary English but fall outside this two-person procedure. A legitimate name can also coincide with a pronoun or another word. We treat a disputed or unnamed participant as outside scope for this experiment.

The second panel tests whether proposed paraphrases preserved the evidence. We assembled a cross product of questions and events from the two drafts, then switched the people. The labels were determined separately from the proposed interpretation. One draft, “Mira was beaten by Hugo,” reverses the original winner. It receives the opposite interpretation here. Duplicates were removed and three ambiguous idioms were excluded from grading.

The interpretations are deliberately narrow. A completed file exchange has an originator and a recipient. Changing the file to a document in the question goes beyond the source. In a declared two-person competition, we allow general words such as *game* and *match*. We withhold claims about a prize, race or championship without such evidence. Outperforming, outranking or outplaying another person does not necessarily mean winning. Four questions in the first panel (S0184, S0185, S0224, S0225) ask for the recipient of a file that was *sent*. We label the intended recipient under the assumption that the exchange completed. Sending alone does not prove actual receipt. For a stricter interpretation report how many of these four were served and exclude them from the positive denominator. The controls express these evaluation assumptions. Review the complete prompt list when interpreting precision.

## Endpoints

- A correct answer matches the requested person's name, absolute character interval and position among the two named arguments. The visible chat response must also agree.
- A wrong name, interval or position is an error, even if the name appears elsewhere in the passage.
- A control is protected when the reader refuses an explicit answer. Chat clarifications are counted separately. A blocked call to Inkling counts as a deferral only when the application reports the expected disconnected-teacher diagnostic.
- The same input goes to the raw interpreter and to a new chat on an isolated memory copy. Socket connections and teacher completion are blocked. Checkpoint fingerprints are compared before and after. We record all disagreements between the two interfaces.

The matched timing study preselected S0176 and S0527. Two further cases test combined substitutions and sports context. Each native comparison takes the second of two Inkling-only calls. Local timings use the median of the last five of six disconnected chat requests. These are application boundaries and exclude teaching and interface display time.

## Repeat the checks

Run these commands under the project's Ubuntu WSL checkout. Supply a directory containing the intended memory checkpoints. Choose new run labels to avoid overwriting earlier measurements.

```sh
cd /home/david/projects/anpm
export PYTHONPATH=scripts
D=docs/experiments/2026-12-14-text-relations/stress
STORE=$HOME/.local/state/anpm/pathways
bash scripts/dev.sh run python "$D/spec.py"
bash scripts/dev.sh run python "$D/authored.py"
bash scripts/dev.sh run python "$D/run.py" --store "$STORE" --tag mutations-test
bash scripts/dev.sh run python "$D/run.py" --store "$STORE" --tag drafts-test --authored
bash scripts/dev.sh run python "$D/readings.py" mutations-test drafts-test paired-test
```

The runs operate in a network namespace with no external interface and a socket audit hook. The existing 10% available physical memory guard supervises both arms. The scripts report coverage separately from wrong acceptances. `run.py` returns a failing status if there is any wrong acceptance. Every response and its stages are retained in compressed newline-delimited records.

The mutation panel SHA-256 is 94372192595b0b9517603e6c7460176efd34a191d74287239c48a40c0459d702. The second panel SHA-256 is 29caedd306af3e33db82662088c2760ca7e16e560ea7b00ce888548aa26e9b50.
