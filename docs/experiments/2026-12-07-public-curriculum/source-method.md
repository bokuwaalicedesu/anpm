# External prompts for the Inkling exposure pilot

SmolTalk is a released supervised fine-tuning mixture used to build the 1.7B SmolLM2-Instruct model. Its authors used a different subset for the smaller 135M and 360M variants. This experiment reuses released user prompts as stimuli for the local frozen Inkling teacher. Membership in this external dataset establishes no claim about membership in Inkling's original training data. [Pinned SmolTalk dataset card](https://huggingface.co/datasets/HuggingFaceTB/smoltalk/blob/5feaf2fd3ffca7c237fc38d1861bc30365d48ffa/README.md) · [SmolLM2-1.7B-Instruct model card](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct)

## Selection and attribution

Two training inputs were selected per source component in source row order. All six were frozen before obtaining Inkling's answers. For conversation and math we took rows 0 and 1. For code we took the first two self-contained arithmetic functions in a prefix of three rows. Row 1 asks about reading a pickled file and was outside this arithmetic stratum. Only the exact first user turn was supplied to Inkling. The two conversational inputs are short greetings. The sample measures one bounded pilot across three strata. It does not estimate population-level coverage or conversation skill.

| Component | Source train rows | Content | Upstream license metadata |
| --- | --- | --- | --- |
| everyday-conversations | 0, 1 | Two first-turn greetings | [Apache-2.0, Hugging Face TB source](https://huggingface.co/datasets/HuggingFaceTB/everyday-conversations-llama3.1-2k/blob/14f543216b9ba42b6b951dc5bd199460d193b162/README.md) |
| metamathqa-50k | 0, 1 | Integer constraints and distance/rate algebra | [MIT, MetaMathQA source](https://huggingface.co/datasets/meta-math/MetaMathQA/blob/aa4f34d3d2d3231299b5b03d9b3e5a20da45aa18/README.md) |
| self-oss-instruct | 0, 2 | A box-volume function and an even-number sum | [ODC-BY, BigCode source](https://huggingface.co/datasets/bigcode/self-oss-instruct-sc2-exec-filter-50k/blob/356bb069eee815daa6e23e9a282eeefe1490ad44/README.md) |

The SmolTalk publisher directs users of included public datasets to the upstream terms. The mixture's Apache-2.0 statement covers four specifically named new subsets. The license metadata above comes from the individual source cards.

The loader requested seven small rows and three shard metadata records. The HTTP bodies were 8,209 and 2,366 bytes respectively. Every row response reported the pinned release in its X-Revision header. The viewer returns whole conversations; the loader discards the source assistant turns and retains no reference answers. Upstream LFS hashes in the manifest identify the three Parquet shards. The full shards were never downloaded or locally hashed. The row index, first-turn index, exact prompt and SHA-256 of its UTF-8 text identify each retained input. [Six frozen prompts and provenance](../../../benchmarks/external-curriculum/smoltalk-pilot-v1.json)

## Independent answer checks

The rubric was frozen separately before examining Inkling's answers. For the two math questions the check inspects the final visible numeric answer. The bicycle problem is interpreted as three equal fifteen-minute intervals. Grading of code executes an allowlisted pure-function subset in an isolated, memory- and CPU-limited Python process. Each function is exercised on its declared arithmetic and edge cases, including changed dimensions for volume and an empty-list message for summation. Unsupported Python constructs are reported as ungraded. Greetings have no unique expected answer. [Probes and reference derivations](../../../benchmarks/external-curriculum/smoltalk-grading-v1.json)

## Reproduction in WSL

From the Linux project checkout, verify the on-disk manifest without downloading any data. A remote audit requests the pinned viewer slices again. The public viewer can temporarily rate-limit requests; the checked-in prompts remain sufficient to repeat the Inkling experiment offline.

```bash
bash scripts/dev.sh run python scripts/prepare-smoltalk-pilot.py
bash scripts/dev.sh run python scripts/prepare-smoltalk-pilot.py --verify-remote
bash scripts/dev.sh run python scripts/grade-smoltalk-pilot.py docs/experiments/2026-12-07-public-curriculum
```

## Observed teacher results

Inkling returned a complete response for all six prompts. Both final-number checks passed (9 and 16 mph under the stated interpretation). Its box-volume and even-sum functions each passed four behavioral cases. The two greetings were left ungraded. These results grade the teacher's output. ANPM requires a separate admission and transfer test before we count a reusable pathway. [Per-answer grades and function outputs](source-answer-grades.json)
