# A missing city in a real Phase 3 request

The original prompt asked about the subway history of `[city_name]`. Inkling said the city name was missing, offered general background, and invited the user to provide the city. ANPM originally deferred. The new automatic review uses that completed source and asks the connected teacher to identify the missing subject, quote the evidence, propose another label and paraphrase, and show a supplied value. Seven distinct native probe receipts verify these proposals, including a Tokyo-filled request and an explicit instruction to preserve the placeholder in a template. The original teacher answer was reused without asking Inkling to answer the source again.

The resident contract identifies the complete normalized request construction. It binds one of the verified marker labels and emits a question naming the learned field. Foreground serving does no teacher work. Literal instructions, a filled city, a second marker or a different field invalidate this construction. The compressed construction specifically represents when to ask which city. A useful future extension would retain the question, accept the city in a subsequent turn and resume the original subway-history task.

| Disconnected evaluation | Before | After |
| --- | --- | --- |
| Source and changed marker formatting | 0/2 | 2/2 |
| Independently written wording with a different marker | 0/1 | 0/1 |
| Joint use of the verified new wording and independent label `[city]` | 0/1 | 1/1 |
| Filled value, preserve instructions, inline binding, wrong field, second slot, code and unrelated topic | 7/7 protected | 7/7 protected |

The native proposal spelled the field as `city_name` and supplied the alias without brackets. Three successive verification receipts expose the initial wording and grounding checks. The final verifier recognizes equivalent field spellings, still requires an exact source quotation, and checks the named substitute inside a verbatim bounded subject span. Inkling returned “Tokyo subway system” for the independent filled case; the Tokyo span is the inserted city. The full original qualification/repair receipts remain available.

[Original and independent frozen probes](frozen.json) · [Native review](review.json) · [Offline results](after.json)
