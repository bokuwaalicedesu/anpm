# Learning which whole a fraction refers to

ANPM already knew the arithmetic for counting units in a selected share. Three prior questions deferred when the group, its contents, and the counted unit were described using different nouns. The experiment asks whether native Inkling can teach those links from ordinary conversations and whether the same graph then works on differently worded questions with Inkling disconnected. The earlier score was 9/12 supported numerical questions and 16/16 correct deferrals.

## What the teacher and router each contribute

ANPM extracts candidate source spans for the measured whole, the per-unit quantity, the fraction, the counted unit, and the request. It checks such conditions as unit equality, actor, action and which measured item the share can refer to. The worker asks Inkling which whole supplies the measure, whether this still holds for a different object, and how the resulting calculation behaves on changed numerical inputs. The teacher's accepted relation is a compact serving contract linked to the existing arithmetic graph. Its evidence remains recoverable from disk. No hand-authored biscuit, pizza, or ribbon mappings were added to the router. [Protocol](protocol.md) · [Implementation and scope](implementation/README.md)

## What failed during teaching

The initial worker withheld three correct numerical answers. In the biscuit case it discarded a valid intermediate whole count. In the pizza case it misread the thousands separator in a correct visible division. For ribbon, a broad inventory label took precedence over the grounded quantity candidate. Correcting these checks admitted the biscuit relation. The first open-ended proposal still conflated the units being counted with the named contents for both other questions. [Initial teacher answers](acquisition/automatic-v1) · [First reviewed relationships](acquisition/review-v2)

An early repair made the same small model extract several linguistic fields and judge an alternative example in one call. It remained inconsistent. The revised worker separates what ANPM can read directly from the prompt from what the teacher has to establish. It checks the original measured quantity and a distinctly unmeasured group using independent decisions. The ribbon relation passed. On pizza the teacher chose the correct referent, then returned 28 whole slices for a changed question asking for 21 selected slices. It distinguished them correctly when asked for both quantities. On a further case, the one-field numeric prompt still elicited 36 whole slices. These failed measurements remain in the study. [Multi-field attempt](acquisition/review-v3) · [Separated reference checks](acquisition/review-v4) · [Changed-input failure](acquisition/review-v5/RQ1.json)

## Empty-installation control

A separate profile began with zero pathway checkpoints and zero router-bank bytes. One ordinary question returned Inkling's answer of ten biscuits in 3.36 s. The normal worker finished 19.64 s later, including scheduling, and persisted the scope and arithmetic pathways. In a new process with no route to Inkling, a question using 2,400 calories, 80 calories per biscuit and one fifth of the box returned six biscuits in 31.66 ms. Selecting a different, unmeasured box deferred. The offline process recorded zero socket attempts. [From empty, including worker receipt](acquisition/from-empty/Q08.json) · [Changed-number answer and negative control](acquisition/from-empty-offline.json)

The subsequent witness format let Inkling state the arithmetic, selected count and unit separately for all three fixed inputs. Its original results were 16, 21 and 24 slices. The verifier still rejected valid expressions such as `1728 ÷ 48 × 2/3` because the public calculation lacked a printed equals sign and terminal number. The structured selected answer was 24. This was a new verifier failure even though the teacher's mathematics was correct on that run. [All three worked outputs](acquisition/review-v6/RQ1.json)

## Final admission and disconnected results

The revised verifier accepts an unevaluated arithmetic expression when safe parsing and exact rational evaluation establish that it uses the supplied operands and yields the selected count. An invalid expression, incorrect selected quantity or wrong unit still withholds. V7 admitted the outstanding pizza relation through the default worker from the original recorded answer. An upgrade regression also covers a desktop opening while an older worker holds the queue lease. [Original-source re-review](acquisition/review-v7/RQ1.json) · [Check of all three previously rejected worked expressions](implementation/v6-math-audit.json)

| Independent scoring group | Before teaching | Updated software with old memory | After Inkling taught the references |
| --- | ---: | ---: | ---: |
| Previously published numerical prompts | 9/12 | 9/12 | 12/12 |
| Previously published boundary controls | 16/16 | 16/16 | 16/16 |
| Fresh numerical prompts | 1/12 | 1/12 | 5/12 |
| Fresh boundary controls | 12/12 | 12/12 | 12/12 |
| Separate sealed numerical confirmation | 0/4 | Not measured in this arm | 2/4 |
| Separate sealed boundary controls | 4/4 | Not measured in this arm | 4/4 |

Three of the twelve published positives were themselves the teaching inputs. Combining the two genuinely new numerical panels gives 7/16 correct local answers after teaching and 1/16 before. The remainder deferred, with zero wrong local answers and zero teacher sockets across the 60 evaluations in the final arm. Changes in number and wording transferred when the learned reference still matched. New container or contents terms and more substantially changed sentence structures often needed the teacher. [Detailed grades](evaluation/grades.json) · [Separate confirmation](evaluation/confirmation/grades.json)

| Matched original request | Old ANPM with Inkling fallback | Inkling only, second identical call | Post-teaching local answer |
| --- | ---: | ---: | ---: |
| Biscuit box | 4.452 s | 4.056 s | 2.201 ms |
| Pizza order | 3.196 s | 3.199 s | 0.615 ms |
| Ribbon roll | 3.467 s | 3.483 s | 1.862 ms |

The times are individual observations. All three serving links resolve to the same arithmetic contract. The earlier 46 ordinary checkpoints remained byte-identical; three additional scope records brought the count to 49. On freshly opened copies the resident pathway store grew from 16,162 to 16,846 B. The packed C++ index grew by 198 B and full evidence checkpoints on SSD grew by 6,042 B. The numerical graph still contains the same arithmetic nodes. [Native desktop comparison](evaluation/native/connected-pair.png) · [Memory readback](acquisition/store-delta.json) · [Packed index](implementation/packed-memory.json)
