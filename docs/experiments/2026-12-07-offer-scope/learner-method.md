# What the offer-scope model learns

The price and discount rate can be numerically identical across two questions while the correct decision changes. This study learns whether a verified discount event authorizes execution of the existing remaining-price pathway. The learner observes which item is being priced, which item an advertised rate names, whether the priced item is explicitly included or excluded and whether a required credential is known to be held.

## From source text to relation evidence

The CPU reader consumes one priced-item assertion, one discount event, optional eligibility assertions and one complete price question. It handles regular singular and plural spellings. Item mentions can be multiword and must resolve consistently. It records a local subject for a pronoun only within the supported referent structure. Both operands must be explicit and the price must have a currency unit. Unsupported assertions, conflicting credential states, a missing offer target, mismatched requested and priced items, or a second requested computation cause deferral. The parser is a hand-written, bounded English grammar. Its range of accepted wording is part of the measured capability. It has no learned linguistic encoder.

Each accepted reading emits named edges. For the cabinet with a required voucher, the price points to the cabinet, the advertised rate points to the cabinet, the question asks for the cabinet's price and the offer requires a voucher. A separate edge records whether the buyer possesses, lacks or has unconfirmed possession of that voucher. Advertising an offer for an item is evidence about its target. Whether that particular buyer may use it requires the complete context.

## From Inkling to the decision table

The source fixture contains two counterfactual families derived from publicly sourced starting numbers. Each family contains seven locally authored questions. Within a family the base, rate and priced item stay fixed. Matched cases edit the target item, an inclusion/exclusion statement, or the status of a required voucher. The published fixture's reference object stays in the validator. Only the question and the common reporting policy reach the local frozen Inkling.

Inkling proposes the two entity names, applicability and the amount payable or an unresolved price. The independent validator requires a completed native request, quoted source grounding for both item roles, agreement with the generated scene, and exact rational arithmetic for the proposed price. A family contributes an observed relation signature only if another independently answered example changes one relational axis and changes applicability. The label comes from Inkling. No positive default or unseen-state interpolation is supplied.

Fourteen native answers qualified: seven cabinet observations and seven jacket observations. Together they produced seven distinct signatures with two distinct question digests each. A new item or new numbers may share one of these signatures if all observed relationships bind.

| Priced item and offer target | Item status | Credential status | Teacher label | Serving action |
|---|---|---|---|---|
| Same | Unspecified | Unconditional | Yes | Run the remaining-price graph |
| Different | Unspecified | Unconditional | No | Defer |
| Same | Included | Unconditional | Yes | Run the remaining-price graph |
| Same | Excluded | Unconditional | No | Defer |
| Same | Unspecified | Required, possession unknown | Unknown | Defer |
| Same | Unspecified | Required, held | Yes | Run the remaining-price graph |
| Same | Unspecified | Required, absent | No | Defer |

Any other combination defers until it has its own evidence. Contradictory teacher labels for one signature also cause deferral. Even when Inkling correctly reports an unchanged full price, the study serves only the positive, already-verified discounted-price calculation. A decision to defer measures gate behavior. An actual fallback call is needed to measure final response quality.

## Persistent representation and limits

The binary table is 487 bytes for the 14 observations. Each 34-byte entry contains the relation-signature index, one applicability label and a 32-byte source-question digest. The header, entry count and checksum occupy 11 bytes. The stable order makes independent reconstruction reproducible. Source evidence merges idempotently under a file lock, and updates fsync the atomically replaced file and parent directory. The Tk viewer can display the typed edges of a request separately from the arithmetic graph's operand edges.

The main research boundary is attribution. The model learns the mapping from grounded relation states to applicability. The roles, grammatical projections and set of possible decisions were specified in the implementation. Both training families cover the same semantic contrasts, and all their prices are fixed within family. Transfer to new wording, entities and values must be measured separately. A compile-time lexical rule failing to recognize an otherwise valid condition reduces coverage.

The learner was sealed before evaluating the held-out panel. Its source digest is `485bddbc051f2c23b795d9c1c207718750f39e635088e3e0123c2bcc0764be01`. Five focused regression tests cover single-axis counterfactual admission, input grounding, unknown and unmet conditions, unseen entities and prices, conflict deferral and checkpoint recovery. [Learning code](../../../scripts/moc_offer_scope.py) · [Focused tests](../../../tests/test_offer_scope.py) · [Training fixture](../../../benchmarks/offer-scope/train-v1.json) · [Actual qualifications](qualification.json) · [Portable model](scope.bin)
