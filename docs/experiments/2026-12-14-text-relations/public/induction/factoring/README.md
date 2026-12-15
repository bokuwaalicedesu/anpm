# Recombining learned wording and quantities

This experiment is separate from the live inference path. The **standalone reader passed all four independently assembled combinations and declined all four changed-condition controls**. The implementation used existing signed evidence without any teacher calls or new admissions. It still declined all four freely worded stories that failed the previous test.

## What the reader factors out

Each motion record contains a complete statement about two rates and a final question about their common duration. The two readings of the original public source provide a useful natural contrast. Their final question stays fixed, and changing only the condition switches the numerical program. The proposed reader uses that signed pair as the basis for separate sets of statements, questions, conditions and units.

Numerator forms enter a set only when there is a demonstrated common question and denominator. Other statements must already contain one signed condition or have the same goal as the original. Changing the requested output is a different mechanism. For example, the two savings frames have different questions about the *same* facts. The standalone reader leaves them to their ordinary handlers. It cannot freely interchange a savings goal with a motion question.

At execution, every word of the statement and question must match learned fragments after normalizing the numerical inputs and the rate units. The signed condition can include an optional definite article. The program, input order, unit and descriptive roles must resolve uniquely. The diagnostic reports which statement, question and rate spelling supported each result.

## Results and limits

| Check | Outcome |
|---|---:|
| Independent recombinations of learned fragments | 4/4 correct |
| Independent restrictions on those combinations | 4/4 declined |
| Previously unseen, freely written L01–L04 stories | 0/4 answered |
| Paired earlier controls for both D and L panels | 8/8 declined |
| Developer product of 6 statements × 4 questions × 3 spellings | 72/72 correct |
| Same product, existing two handlers | 5/72 correct |
| Five additional restrictions on each product member | 360/360 declined |
| Earlier developer boundaries and withheld energy example | 33/33 declined |

Among the four free-form stories, all four had a supported unit spelling. All four had unfamiliar statements. Three also had unfamiliar final questions. L01 shares a familiar final question but the actor, place of departure and expression of a simultaneous start differ. Treating shared unit spellings as authority to answer it would ignore those differences. This explains why supplementing the unit parser alone did not fix the free-form score.

The synthetic product was authored after seeing the lesson fragments. It checks recombination within those learned fragments with rates 13 and 8 over seven intervals. D01's shared rate unit is written out twice in the product, preventing even that exact statement from matching its old complete binding. The 360 restrictions reuse five changes of premise or output format. They test rejection of added text rather than 360 independent semantic rules.

Changing the order or scope of a condition can invalidate an apparently familiar operation. A particularly risky future case has a shared question such as “What is the result?” across unrelated topics. Before wider deployment, require a common typed operation, compatibility of actors, measurement units and intended output, and evidence that swapping a question preserves the meaning. These tests are encouraging for compositional reuse within a bounded task. They do not justify unconstrained concept linking.

The compressed description of this one group occupied 931 bytes. This is a serialization measurement. We did not measure retained runtime RAM for a deployment. Median time in the experimental reader was 148.725 microseconds on the synthetic product, excluding group construction, the ordinary router and foreground request handling. The established complete-frame source and four independent natural-language results are unaffected by this pilot.

[Standalone candidate](candidate.py) · [Fragment inventory](clauses.json) · [Developer diagnostic](summary.json) · [Independent grading](../../../evaluation/distance-combine/direct.json)

To verify the standalone candidate against the archived alias release, use the checkout environment and a separate network namespace.

```sh
P=docs/experiments/2026-12-14-text-relations/public/induction/factoring
sha256sum -c "$P/candidate.sha256"
export PARENT_NET="$(readlink /proc/self/ns/net)"
PYTHONPATH=scripts bash scripts/dev.sh run unshare -Urn -- python "$P/check.py"
```

A [subsequent guarded implementation](live/README.md) now serves in the ordinary inference path. That experiment uses additional teacher checks and requires the statement, including its signed condition, to have been learned as a whole. The off-path pilot results above remain separate.
