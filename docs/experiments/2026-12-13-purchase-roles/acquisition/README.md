# Learning item ownership and price scope from Inkling

The earlier source 117 produced a seven-byte postfix program for the missing price of one product. Four separately written shopping questions still deferred. The program could compute all four reference answers if someone supplied the intended operands. This study treated those four questions as new training observations. Independent tests are reported separately.

Inkling supplied the source spans for the quoted amount, two quantities, known price, two product names and the requested item. An independent read supplied the corresponding clauses. The learner checks each span against the source, matches each named product at the quantity and price or goal, and binds the four numerical ports of the existing graph. When the quantities and the item that owns the rate change, the teacher must still give the independently computed price. Two additional interventions distinguish a unit price from a bundle price. Source tags that disagree with these interventions are retained in the receipts. A final positive/negative nomination reads the actual request, including an imperative ending in a period. Unrelated numerical fallback observations remain available to the other learners.

| Original observation | Outcome |
| --- | --- |
| Two packets of tea and three mugs | Signed for $9.00 per mug |
| Eight aprons and five towels | Signed for $8.00 per apron |
| Three lamps and two clocks | Signed for $19.75 per clock |
| Four binders, six notebooks and a delivery costing $58 | Asked whether the stated amount paid for the goods |

The first three each passed two changed transactions, exchanged item ownership, whole-bundle contrast and rate scalability. Inkling initially mislabeled the price basis or the requested item in several structured answers. A bare category vote did not qualify any source. The graph uses the original teacher's expression with its own physical operand order.

## The delivery question

The source says “A delivery cost $58.” In two independent complete readings Inkling treated that amount as a delivery charge and found the notebook price underdetermined. An independent reader found the fee reading positively supported. With only the grammatical subject changed to “The merchandise,” the same predicate “cost $58” yielded $5 per notebook. With an express shipping-only charge the missing merchandise total was independently confirmed. When the teacher was forced to return a decimal from the insufficient case, it exhausted two token budgets. These unfinished calls do not establish the missing-input result. A separate completed inquiry did.

The learner saved Inkling's clarification, “Is the $58 the total paid for all items?”, as a parameterized question. The resident record holds a reference to the existing price graph. An affirmative answer supplies the quoted amount as its total. A negative or an independently signed charge-only reply asks for the merchandise total. The next single monetary value fills that port. The other input values are rebound from the original question. A session reset or an unrelated turn clears the pending question.

The normal conversation entry was run with teacher calls disabled in six conversations. All 16 turns stayed local. The original affirmative led to $5.00. Changing the total to $64 led to $6.00. Confirming that $58 was for delivery and then giving $64 for the merchandise led to $6.00. Giving $58 for merchandise instead led to $5.00. Two additional conversations exercised Inkling's natural negative replies and changed item counts. Times in [offline-clarification.json](offline-clarification.json) include dispatch and conversation management and are single observations. These cases exercise source wording with changed values and do not constitute an independent language panel.

The production entry is the ordinary router teaching worker. The Python modules implement acquisition, qualification and conversation integration, using the existing resident unit-price bytecode for numerical inference. [Original native observations](work/) · [Direct numeric source records](.) · [Request ID and native position ledger](native-costs.json)

A clean replay exercised the ordinary worker with one existing price graph, the independently acquired native evidence and a new empty scope/reply index. All live teacher methods were disabled during that replay. The worker added the scope-question record and charge-reply record. The numeric dependency was the original graph. [Cold replay](cold-clarification.json)

## Post-score acquisition

The four subsequent questions authorized for coaching used the native reply from normal inference. Each admission binds both named items to their own counts. When an unconstrained teacher selected the wrong owner, the verifier marked the exact count in the original source and constrained the reader to the item spans following it before the next numeric occurrence. For abbreviated items, the verifier checks whether one named quantity is uniquely compatible, asks a same-head ambiguity question, and verifies the unchanged arithmetic after adding a modifier to the original declaration. When the teacher calls the unique head ambiguous, a further intervention prices each of the two named groups independently at different known rates. The first disagreement stays in the evidence. [Second coaching receipts](../second-round/work/)

The existing receipt program supplies the expected four port types, and the researcher supplied the classes of intervention. Inkling supplied source wording, proposed owners, references and answers. This experiment therefore measures automatic binding to a known numerical relation. Discovering the relation itself from examples was the earlier source-117 experiment.
