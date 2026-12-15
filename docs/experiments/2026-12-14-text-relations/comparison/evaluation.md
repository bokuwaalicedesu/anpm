# Does an empty ANPM learn a new two-person comparison automatically?

**Yes, within a limited set of phrasings.** Starting with an empty store, the first ordinary chat answered through Inkling. The background worker proposed two opposite roles, checked examples and built a selector. ANPM subsequently answered four of six independently constructed height questions without the teacher and withheld a name on all six controls. Later testing revealed unsound wording in the first approved vocabulary. Tightening admission preserved the four answers and eliminated all 72 observed incorrect admissions on the additional controls.

## What the teacher was given

The single initial prompt was “Who is taller?” followed by “Ivy is taller than Leon.” The first foreground answer from Inkling took 2.428 s at the application boundary. With automatic teaching enabled the system submitted the observation to its ordinary background worker. Building and testing this lesson required 28 further calls after the foreground answer. The 29 calls together evaluated 12,174 model positions. The recorded elapsed time to the worker decision, including the foreground, was 75.892 s.

## How the relationship works

The teacher supplied the two questions and comparative forms. The reader assigns a bit to which role is asked for and a bit to the ordering of the two people in the statement. A four-entry binary selector returns the index of the named person. The index selects a source interval in the current text. For the original question the taller person is at position zero. Changing either the question to ask for the shorter person or the statement to say the first person is shorter selects the other position. Changing both retains the first position. The compiled selector value is 6. The learner uses a small pre-existing two-role representation and learns how the wording maps to it.

## First independent result

An evaluator who had only the seed prepared the six changed requests and six controls. The panel was frozen while the worker was running, before inspecting the teacher proposals or any learner decision. The evaluation used two new names, Talia and Casper. Neither appeared in the archived lesson. The grader compared the answer, actor position and absolute character span. Both the direct interpreter and a fresh ordinary chat used isolated memory copies with the teacher disabled and no external network.

| Change to the request | First disconnected result |
|---|---|
| Different names in the original relation | Correct |
| Ask for the shorter person | Correct |
| Say who is shorter and ask who is taller | Correct |
| Change the question prefix and the direction | Correct |
| Replace “is taller” with “stands taller” | Deferred |
| Ask for “the taller of the two” | Deferred |

A tie, a negated comparison, an uncertain comparison, an age question, a spatial relation without height information, and a request for an unstated height difference all deferred. The empty-memory reference deferred on all 12 questions. The final review produced the same decisions on these 12 examples. The two unsupported phrasings remained untrained.

## Why the four correct answers were insufficient

The first teacher proposals also authorized *smaller* as an equivalent of *shorter*. Size does not establish a person's height. They also included malformed prompts such as “Who is was taller?” We wrote a second diagnostic after observing these issues. It uses both directions, two people in both orders, and the two supported question prefixes. The size-only examples have an answer about relative size, but that answer should not be claimed by a procedure restricted to height.

| Behavior | Initial | Restricted |
|---|---:|---:|
| Correct height, role and source span | 24/24 | 24/24 |
| Refuse to infer height from size | 0/12 | 12/12 |
| Refuse to infer size from height | 0/8 | 8/8 |
| Leave size-only questions outside the height procedure | 0/4 | 4/4 |
| Refuse an invalid auxiliary sequence | 12/60 | 60/60 |

The restricted admission process limits a comparative relationship to its two anchored adjectives and checks auxiliary grammar. It reduced the accepted set from ten questions and three event forms to five and two. It reused the same teaching evidence and retained the same selector. The second panel is a regression test prompted by known errors. It should not be reported as an independent estimate of language coverage.

[Original worker](worker.json) · [Call costs](cost.json) · [Independent panel](panel.json) · [Prelesson](prelesson/scores.json) · [First result](first/scores.json) · [Restricted result](rescore-checked/scores.json) · [Scope checks](scope.json) · [Original errors](scope-first/scores.json) · [Corrected checks](scope-checked/scores.json) · [Restricted nomination](nomination.json)

## Repeat the disconnected test

Use the repository Python environment in WSL. Choose a fresh output tag for each run. The scripts verify the panel hashes and never train the supplied memory.

```sh
cd /home/david/projects/anpm
export PYTHONPATH=scripts
D=docs/experiments/2026-12-14-text-relations/comparison
STORE=$HOME/.cache/anpm/study/2026-12-14-text-relations/comparison-checked
bash scripts/dev.sh run python "$D/scope_grade.py" retest-first "$STORE" panel
bash scripts/dev.sh run python "$D/scope_grade.py" retest-scope "$STORE" scope
```
