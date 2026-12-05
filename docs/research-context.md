# Research context and hypotheses

## What the first experiment can establish

The proposed fast path covers a bounded language of requests and typed operations. If a teacher selects a date procedure once and a stored program executes it on tomorrow's clock, the engine has reused a decision across different answers. A hand-written template dispatcher can also do this. Give both systems the same grammar, providers and context. Compare coverage, admission cost and memory as the workload changes. Be prepared to retain the simpler dispatcher if the graph adds no measured benefit.

A token ID identifies a vocabulary entry. Related IDs imply neither semantic proximity nor identical internal computation. Integers make a portable index possible if the tokenizer, special tokens and renderer are pinned. Vocabulary size, guard data, fan-out, indexing and allocation all affect total footprint. Comparing serialized node bytes to model parameter bytes establishes no equivalent capability. The model remains a cost on every unsupported request.

A complete model call bypass and a skipped internal computation need different counters. For a complete bypass, measure calls, tokens actually evaluated and elapsed time, including routing and admission. For an internal reuse claim, instrument the engine and compare logits, quality and executed operations against the same checkpoint. A cached final activation alone fails to reproduce state written for later autoregressive steps. Inkling's loop makes the distinction between shared weights and visit-specific state especially important. [Model-specific dependencies](engine-research.md)

## Existing approaches and their implications

| Work | What can be reused | Control or design consequence |
| --- | --- | --- |
| SGLang / RadixAttention | KV state on a common token prefix across requests | Keep prefix reuse enabled in at least one neural control. Attribute savings separately for prompt processing and decoding. [Zheng et al.](https://arxiv.org/abs/2312.07104) |
| CacheBlend | KV state for retrieved chunks plus selective recomputation to account for preceding context | Vary the surrounding prefix independently of the target text when testing hidden-state reuse. [Yao et al.](https://arxiv.org/abs/2405.16444) |
| kNN-LM | Neighbors of a computed model representation contribute to next-token prediction | Account for the representation and index lookup costs if embedding-based routing is introduced. [Khandelwal et al.](https://arxiv.org/abs/1911.00172) |
| Voyager | An accumulating library of executable skills | Reusable executable procedures already have precedent. Measure what bounded operations, validation and independent execution add on this workload. [Wang et al.](https://arxiv.org/abs/2305.16291) |
| A-MEM and Zep | Linked notes and temporally scoped knowledge | Use provenance and validity intervals for mutable facts. Keep session-specific bindings outside global reusable procedures. [Xu et al.](https://arxiv.org/abs/2502.12110) · [Rasmussen et al.](https://arxiv.org/abs/2501.13956) |

## Planned comparison

Use four controls on the same pinned, deterministic fixture workload: the unmodified model, a context-correct exact-answer cache, a direct typed template dispatcher, and ANPM. Fix the learning and held-out split before measuring. Include exact repetitions, changed slots, ambiguous requests and negations. For repeated paraphrases, identify whether their grammar was explicitly supplied by the engineer. Treat correctness against an independent oracle separately from agreement with the quantized teacher.

Report inclusive end-to-end latency and disaggregated routing, inference, admission and persistence timings. For a single pathway with one-time construction cost B, let D be the measured difference between the matched baseline cost and the full fast-path cost per use. If D is positive, the first reuse count that repays B is the smallest integer n satisfying nD ≥ B. Additional overhead on misses and invalidations increases the required count. Estimate it with observed workload frequencies before deciding which procedures to persist.

**First acceptance conditions.** Require zero incorrect fast hits on the specified negative controls, correct evaluation on held-out deterministic values, and at least one independently verified response after restart with zero teacher calls. These are finite test conditions. Report denominators, tail latencies, peak process RSS, GPU sampling method and on-disk bytes. A model-only smoke test provides an environment baseline for this work.
