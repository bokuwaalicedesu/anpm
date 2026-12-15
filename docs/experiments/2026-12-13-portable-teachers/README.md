# Two teachers, one offline purchase total

**The transferred ANPM answered four new purchases and deferred all five unsupported requests.** Microsoft Phi-4-mini taught the subtotal, and Inkling 2 Mini taught the tax calculation. The original experiment assigned the roles the other way around. Phi failed to teach the rounded tax calculation in six attempts. Reversing the assignments required another change as well. Phi proposed the right multiplication, but three submissions encoded it as invalid Python. A separately registered fourth request asked Phi for a single expression in a typed JSON field. It submitted its own new response over HTTP and passed the same arithmetic verifier. [Original frozen panel](panel.json) · [Reversed assignment](reverse/precommit.json) · [Precommitted expression follow-up](reverse/format-followup.json)

## The learning evidence

| Store and phase | Teacher and capability | Result | Measured effort |
|---|---|---|---|
| Original | Inkling, line subtotal | Admitted on the first attempt | 329 native positions, 2.41 s |
| Original | Qwen2.5 1.5B, line tax | Five withheld. No pathway contributed. Service stopped and excluded. | 2,808 provider tokens, 20.00 s |
| Continued original | Phi-4-mini, line tax | Six withheld. Last proposal compiled but failed both arithmetic checks. | 3,823 provider tokens, 56.05 s |
| New reversed store | Inkling, line tax | Admitted on the first attempt | 461 native positions, 3.49 s |
| Same reversed store | Phi-4-mini, subtotal as Python | Three withheld. Assignment and return ran together on one line. | 1,113 provider tokens, 12.64 s |
| Same reversed store | Phi-4-mini, subtotal as one expression | Fourth new proposal admitted | 443 provider tokens, 5.30 s |

The original store’s single native graph was transferred into a clean successor before the original Phi attempts. Its 493-byte checkpoint was byte-identical and remained at generation 1. The reversed experiment started with a different, empty store. Both accepted lessons in the final exported curriculum came from that reversed store. The named variables, types, permitted operations and independent verifier were supplied. The teacher provided the arithmetic. Each failed proposal, its diagnostic, and the accepted proposal can be read in the evidence archive. [Original transfer](native-lineage/verified.json) · [All proposals and costs](acquisition-costs.json) · [Successful native lesson](reverse/inkling.json) · [Phi’s three failed text submissions](reverse/phi.json) · [Admitted fourth request](reverse/phi-format.json)

For five folders at $2.10, Phi's three-byte program receives `unit_price_cents=210` and `quantity=5`. Its single output is 1,050 cents. That exact number passes to Inkling's 24-byte program as `subtotal_cents` with `rate_bps=500`. The expected 52.5-cent tax rounds up to 53 cents and the final total is $11.03. Both graph IDs, admitted proposal sources, ordered inputs, outputs, and the directed subtotal edge appear in the public trace. [Actual execution](runs/relocated.json) · [Worked example from the trace](assets/cases/folders/anpm/execution.png)

## Frozen results

All four prices, quantities and rates were unseen by the teachers. All numeric and refusal oracles were frozen at 14:46 JST before acquisition. The reversed assignment was preregistered at 15:05 after the original assignment had failed. Its one-format follow-up was registered at 15:06 after the three failed Python proposals. Neither change altered the question panel, item values, rounding policy or oracle. The binding grammar recognizes two predefined English constructions. The experiment tests composition and provider portability on a limited domain, not general tax or English-language competence. [Freeze digest](panel.sha256) · [Independent decimal oracle](grade.py)

| Configuration | Purchases served correctly | Unsupported prompts deferred |
|---|---:|---:|
| Empty ANPM | 0/4 | 5/5 |
| Only Inkling tax admitted | 0/4 | 5/5 |
| Both teachers’ learned programs | 4/4 | 5/5 |
| Reopened from portable bundle, both endpoints unreachable | 4/4 | 5/5 |
| Remove only Phi subtotal | 0/4 | 5/5 |
| Remove only Inkling tax | 0/4 | 5/5 |

Each program removal was made in its own disposable copy of the relocated store and left the lesson history intact. All six rows were checked through both the public desktop request function and the explicit offline interface. All four answers required the actual subtotal edge. Each evaluator ran in a new Linux network namespace. Both model ports were unreachable and the request loops attempted zero TCP connections. The Phi server also stopped on the host. In the public route a miss reached the disabled-teacher stage; the explicit offline interface returned a typed deferral and reason. [Moved checkpoints and hashes](transfer/comparison.json) · [Physical shutdown](phi/stopped.json) · [Remove Phi](runs/without-extend.json) · [Remove Inkling](runs/without-levy.json)

## Paired latency, correctness and memory

Both engines received one prime and a second timed call for each prompt. The native model ran its ordinary bypass at temperature zero with the standard 1,024-position general-response budget. Both the prime and timed receipt are archived. The offline timer surrounded the public request through binding, graph evaluation and answer formatting. The graph checked the same current purchase inputs as the control. [Warmed native receipts](bypass/scores.json) · [Warmed public ANPM receipts](warmed-local/scores.json)

| Purchase | Warm Inkling bypass | Inkling result | Warm offline ANPM | ANPM answer |
|---|---:|---|---:|---|
| Six pencils | 16.60 s | Returned $8.15625 without rounding to cents | 0.325 ms | $8.16 |
| Five folders | 19.27 s | Completion limit, no visible answer | 0.254 ms | $0.53 tax, $11.03 total |
| Four rulers | 9.00 s | Correct | 0.256 ms | $3.52 |
| Three markers | 18.90 s | Completion limit, no visible answer | 0.245 ms | $1.16 tax, $15.26 total |

The medians were 17.75 s and 0.255 ms across four different purchases. Only the rulers case produced correct visible answers on both arms. The bypass evaluated 4,085 native positions across the four timed calls, including 638 on the rulers case. ANPM evaluated zero teacher positions. This measures model use on the tested requests; hardware FLOP counts were not collected.

The two `.apm` checkpoint totals were 0 → 554 → 1,092 B as Inkling and then Phi were admitted. The estimated resident store holdings were 408 → 1,213 → 1,528 B. These numbers include the owned RAM index and resident records, excluding the model and Python process RSS. The accepted transfer bundle was 16,389 B including evidence. Teacher repair attempts remain in the local research store. [Acquisition memory](reverse/phi-format.json) · [Bundle evidence](transfer/comparison.json)

## Reproduction and desktop

Run `bash docs/experiments/2026-12-13-portable-teachers/reproduce.sh /absolute/path/to/new-study` from the WSL checkout with Inkling running. The script opens a new store and runs the reversed assignment in the recorded teacher order. It calls the actual Phi service with its pinned local GGUF, stops it and runs disconnected evaluation. A new teacher response can succeed earlier or be withheld. Every invocation has its own receipts. [Reproduction script](reproduce.sh) · [Phi release and pinned file](phi/provenance.json) · [Renderer-independent numeric results](panel.json)

In **Experiments → 23 · Portable teacher interface → Two teachers, one offline purchase total**, **Paired timings** compares actual answers and **Assets** shows paths and intermediate values for each purchase. The initial test harness mistakenly supplied a directory to the legacy SQLite-path argument. The published comparisons pass the actual RAM store instance through the public API. The first error receipts remain in the archive. Every file in the restored first generation matched its acquisition digest. [Verifier correction evidence](legacy-path-diagnostic/relocated.json) · [First-generation checksums](reverse/first-generation-verified.json) · [Native desktop verification](native/verified.json)

A third external caller subsequently contributed a receipt CLI over ANPM’s inbound HTTP teaching API using the verified two-program bundle. That separate experiment identifies the caller, shows the actual proposal and runs the generated application. [Externally submitted third capability](api-lesson/README.md)
