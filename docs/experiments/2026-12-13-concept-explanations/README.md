# Learning the five Ws about a subject in conversation

On the persistent desktop store, asking “What is RAM?” made one ordinary Inkling request and two short verification requests. The admission scheduled four background lessons. Three passed on that first background cycle. The location lesson was withheld. A subsequent verified teacher answer supplied it. In a new process, “What is RAM?”, “Why is RAM like that?” and “Who benefits more from RAM?” each ran through ANPM with zero teacher calls. [First question](personal/auto.json) · [Background receipts](personal/default-worker.json) · [Location retry](personal/personal_where.json) · [Personal conversation](personal/personal.json)

## What ANPM learned

Each topic has a stable root and up to five basic relationships. Each verified answer has its own compact, numeric clause graph. Routing binds the topic and the requested relationship. “What is RAM, and who benefits from it?” followed two already learned links from the same root. ANPM assembled their outputs in the requested order. A new session with no referent asks which subject “it” refers to. [Composite trace](final/compose.json) · [Fresh conversation](final/conversation.json)

The binder has general English question constructions. Inkling supplies the subject matter, sentences and evidence. It provides an ordinary visible answer, then selects the supporting passage in a constrained comparison. A separate probe asks whether evidence that merely names the subject is sufficient. The graph stores source offsets, numeric clause and relationship IDs and compressed text. Full teacher evidence and verification receipts persist on SSD. A reply that omits the subject can use its explicitly named question and an already verified definition. The verifier checks the relationship, and serving it subsequently depends on that source remaining active. Sentence adjacency records discourse order. It confers no causal meaning by itself.

These checks measure teacher fidelity and scope. Inkling checking its own text can preserve an imprecise fact. The local graph reproduces supported clauses across matching questions. Additional topics, question relationships and new facts require their own evidence. The operational where/when facets concern use, a physical-location refinement concerns placement, and dates of invention have a different meaning.

## Measurements

The public WSL harness called the local frozen Inkling 2 Mini through the existing llama.cpp native endpoint. The isolated empty store and personal growing store are separate experiments. All measurements are request wall time outside the desktop paint cycle. In the isolated study the five training turns shared conversation history. Each turn generated a primary teacher answer and two checks. The five fresh wordings started a separate conversation and a new client process. The teacher was disabled for the fresh, pronoun, post-refinement and composite positive panels. The isolated benchmark used an unchanged learned store with scheduling disabled. These timings include routing, reads and text decoding in the normal public Python harness. [Frozen initial panel](panel.json) · [Ordinary teacher and verification receipts](final/teach.json) · [Fresh answers](final/fresh.json)

| Question relationship | First answer and admission | Fresh wording through ANPM | Teacher positions on the fresh wording |
|---|---:|---:|---:|
| Definition | 4,523 ms | 27.16 ms | 0 |
| Design rationale | 6,709 ms | 0.95 ms | 0 |
| Beneficiaries | 5,105 ms | 0.76 ms | 0 |
| Operating circumstances | 5,227 ms | 0.84 ms | 0 |
| Settings of use | 5,624 ms | 0.78 ms | 0 |

The five isolated lessons consumed 1,930 primary prompt and decode positions plus 1,830 verification positions. Positions are an auditable count of model work, not a direct matrix multiplication or FLOP measurement. The first fresh question paid process initialization. A separate round-robin run discarded five priming requests and measured 100 calls. Median wall time was 0.554 ms and p95 was 0.706 ms. All 100 used zero teacher positions. A cold process answered the two-path composite in 25.92 ms. Local times for the exact three personal questions were 23.03, 1.55 and 0.75 ms. The first personal request loaded the index in that process. After recovery all five personal facets also served changed wording in a process with the teacher disabled. The desktop coverage query reports each relationship as local. [Personal five-facet results](personal/fresh.json) · [Desktop coverage](personal/coverage.json) [Warm samples](final/warm-benchmark.json) · [Composite trace](final/compose.json) · [Personal results](personal/personal.json)

## What the independent tests found

Before the change, on an empty RAM-backed store, the definition went to Inkling and failed admission, the rationale admitted a legacy discourse graph, and the beneficiary question was unrecognized. The older SQLite diagnostic is also retained under its own filename. During development, freely decoded short verdicts failed the grammar of the verifier in all five cases. A constrained A/B/NEITHER verdict fixed formatting. A first negative-check formulation still missed one case. A separate SUPPORTED/INSUFFICIENT check achieved five qualifying decisions on the original panel. Four unrelated or unsupported controls deferred to Inkling. A fifth clarified an unresolved pronoun. [Baseline](before.json) · [Unconstrained judgments](development/teach.json) · [Intermediate verifier](trial/teach.json) · [Controls](final/guard.json)

An independently written five-question reserve remained sealed through the first integrated result. None of its three positive cases ran locally. Both negative cases correctly deferred. The initial binder treated “having more RAM” as a subject, missed physical placement, and missed a role in a particular setting. The original score remains **0/3 local positives and 2/2 appropriate deferrals**. [Reserve](reserve.json) · [First untouched result](final/reserve.json)

The next iteration added general binders for an increased quantity, physical location and purpose in a specified setting. Each scoped relationship has its own source and graph. Re-asking the three reserve positives called Inkling and acquired them. A separately registered panel then obtained three appropriate local pathways on changed wording. Four newly specified controls deferred, including a seller, a misplaced object, a court case and a comparison of two products. The checks measure recognition of these particular constructions. The binders are implemented in code. The teacher supplied the content for all three. [Refinement panel](refinement-panel.json) · [Three real acquisitions](final/scoped.json) · [Changed wording](final/refined.json) · [Negative cases](final/refine_guards.json)

| Manual factual grading | Assessment |
|---|---|
| Personal definition | Pass. Describes active working data, fast access and the volatility of conventional main memory. |
| Personal rationale | Pass for functional design. Distinguishes rapid addressable access, working capacity and persistent storage. It gives a high-level account of volatility. A question about DRAM charge leakage would require separate evidence. |
| Personal beneficiaries | Pass for the requested broad relationship. Identifies memory-heavy tasks, people who run them, and lower benefit for light tasks. |
| Increased quantity | Partial under the stricter preregistered criterion. Identifies heavy workloads, diminishing returns and other bottlenecks. It leaves the threshold implicit. The relevant threshold is whether the active working set fits in the already installed capacity. |
| Physical placement | Pass for typical placement. Identifies motherboard slots and integrated alternatives. A particular laptop’s soldered or removable design would need its model information. |
| Role in a computer | Pass. Identifies active instructions and data and rapid CPU access. |

The original broad location answer in the isolated study also loosely groups tablets and phones with memory slots, and the operating-circumstances answer equates reboot with loss of contents. Those claims require qualification. The personal location retry describes device classes and temporary storage. The stronger independent content grade on the three fresh refinements is **two passes and one partial**, alongside three correct pathway selections. [Definition and use of main memory](https://www.ibm.com/think/topics/primary-vs-secondary-storage) · [Module location and conventional RAM volatility](https://www.ibm.com/think/topics/dimm) · [Capacity and paging](https://www.ibm.com/think/topics/virtual-memory)

## Other topics and persistent learning

An empty CPU-cache definition pathway required Inkling once. A new definition phrasing then used ANPM. A barometer gave a separate non-computing test. Its definition trained normally. Inkling’s first beneficiary answer identified meteorologists and pressure-sensitive work but omitted the word “barometer”. The initial implementation withheld the graph, and the next “it” question clarified. The improved verifier used the already learned definition to ground “pressure”, the original explicit question and both teacher checks. ANPM then served “Who gains the most from it?” locally. A question about the date of invention still called Inkling. The original failures are preserved. [CPU cache](final/transfer.json) · [Barometer first test](final/independent-topic-first.json) · [Barometer after grounding](final/independent-topic.json)

The original personal background location receipt records a generic source-rejection reason and only 283 total positions. That evidence does not establish token-budget exhaustion. The retry preserved the first receipt and returned a completed verified lesson in 5.37 seconds at a 1,400-token budget. The background budget is now configurable with ANPM_FIVE_W_MAX_TOKENS. Source-span extraction retains abbreviations and list fragments, and new traces give the specific reason for a failed completion or unusable text.

## Reproduction

Start the existing native teacher service and run these commands from the Ubuntu checkout. Choose a new local output folder for a new study. The original five-way comparison and follow-up composition share that experiment store.

```sh
export PYTHONPATH=scripts
export ANPM_NATIVE_URL=http://127.0.0.1:18769
export ANPM_FIVE_W=off
study=docs/experiments/2026-12-13-concept-explanations
output=$(mktemp -d)
for phase in teach fresh conversation guard transfer reserve scoped refined refine_guards compose
do
    bash scripts/dev.sh run python "$study/run.py" "$phase" "$output"
done
bash scripts/dev.sh run python -m unittest discover -s tests -p test_concept_explanations.py
```

The benchmark script points to the persisted isolated study store. The personal automatic cycle used the desktop defaults with ANPM_FIVE_W enabled. Its four asynchronous teacher receipts and the single subsequent retry are retained separately from the benchmark. The saved results do not establish general conversational mastery or an independently verified factual knowledge base.
