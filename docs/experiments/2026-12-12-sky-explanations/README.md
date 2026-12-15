# Can ANPM learn an explanation directly from an ordinary answer?

The ordinary teacher path automatically admitted two previously unknown topics on the final live run. Inkling answered the sky question and the materials question first. After a process restart, ANPM answered both locally from the same growing store. The teaching code used the same parser for both. It contains no sky or spoon vocabulary, topic registrations or manually specified per-topic connections.

**Coverage on fresh wording was lower than coverage on repeats.** Four of eight questions intended for local service used ANPM in the final panel. Three of those four local answers fully addressed the question. Six of six prompts intended for deferral went to Inkling. The first blind run scored three local hits out of eight. Later runs used the same exposed panel and have no independent-test status. [First live results](live-v1/panel-results.json) · [Final live results](live-v3/panel-results.json) · [Manual content grades](grade.json)

## The two original answers in the personal store

The two originally unrecognized desktop requests produced identical visible text and distinct native request IDs. We verified both ordinary teacher records against the desktop journal and passed them through the teaching interface. The second encounter kept one topic, one graph and one archived answer. Both observed request IDs are in the admission log; the store deduplicates the proof for identical content. No new teacher inference was needed to recover that historical evidence. [Admission receipts](personal-admission.jsonl) · [Natural requests and independent paragraph traversal](personal-replay.json)

| What the user asked for | Learned nodes actually emitted | Actual result |
|---|---|---|
| Why is the sky blue at noon? | 1–5 | Noon geometry, selective scattering and blue light reaching the observer |
| Why do sunsets look red? | 6–12 | Longer path, depleted blue light and continued red/orange transmission |
| Briefly compare the blue sky at midday and red sunsets. | 13 | Only the teacher’s concise comparison |
| Can dust and haze make a sunset redder? | 14 | Only the conditional modifier |
| Original full question | 1–5, then 6–12, then 13–14 | Three paragraphs assembled in source order |

The labels and numbers above describe this particular teacher answer. The four internal groups correspond to the two explanations, the recap and its optional qualifier. The original prompt selected all four in three paragraphs. Each paragraph could also be selected independently and yielded exactly the corresponding paragraph in the composed answer. The five public calls in this verification all took the ordinary ANPM lookup path with zero Inkling positions. The first full request took 16.73 ms and the next four local requests took 0.69–0.83 ms in the already initialized process. These single observations cover different request shapes.

The original teacher prose was **1,068 UTF-8 bytes**. Its content-addressed lossless archive occupied **516 bytes**, and decoding reproduced all 1,068 source bytes. The ordinary inference answer preserves clause content while changing punctuation and connectives. Exact archival recovery and normal graph execution are separate tests. The serving graph occupied **599 bytes**, including 14 nodes, 15 typed edges and the clause bank. With **759 bytes** of routing data and **48 bytes** of topic directory, its packed serving total was **1,406 bytes**. The full graph with routing is larger than the raw text on this sample. [Byte-exact original](verbatim-original.txt) · [Binary format, RAM and SSD accounting](binary-format.md)

## What was learned

1. The harness observes ordinary Inkling inference on a previously unsupported explanatory request. The compiler requires a completed visible answer for that same request. It extracts bounded source spans, assigns numerical IDs and retains the teacher request ID and source spans.
2. Generic discourse markers supply candidate relationships. For example, a later clause after “so” is an effect. “Because” can put the cause second. A shared phrase across paragraphs creates a reference, which is weaker evidence than an explicit causal connective. Paragraph boundaries, bullet labels, summary markers and conditional wording determine which groups can be selected.
3. The router derives compact lexical descriptors from that actual lesson. Generic English morphology and optional reciprocal WordNet synonyms help with paraphrases. A new question must bind to a compatible topic and supported goals. The executor follows applicable dependencies and assembles selected clauses in user-requested groups. Reference and qualifier links remain inspectable without automatically expanding an entire earlier paragraph.
4. The validator checks provenance, supported text, graph operations and the scope of the requested output. It does not establish scientific truth or reconstruct a transformer's internal activations. The spoon study demonstrates how an unsupported teacher assertion can survive extraction. No semantic templates or domain-specific answers were supplied.

The optional Ubuntu 20.04 package was `wordnet-base=1:3.0-36`, SHA-256 `ef9cac3bbb354f118f75c469e9d05225912b6ac21a7b5c26bb88c4081289ae0c`. Its shared dictionary files are used at teaching time. Persisted descriptors serve without them. The general compiler tests also cover two authored topics with the dictionary unavailable.

## Cold, restarted and fresh requests

| Run and topic | First request | After restart | Visible result |
|---|---:|---:|---|
| V1 sky | 13,095.70 ms Inkling + learning | 15.55 ms ANPM | Correct core mechanism |
| V1 spoons | 6,325.21 ms Inkling + learning | 16.16 ms ANPM | Captured the main comparison; one isolated phrase was grammatically broken |
| V2 sky | 14,509.74 ms Inkling + learning | 18.00 ms ANPM | Correct core mechanism |
| V2 spoons | 6,781.24 ms Inkling; lesson withheld | 6,778.19 ms Inkling again | Parser preserved the noun phrase but failed to recognize the causal discourse marker |
| V3 sky | 13,240.33 ms Inkling + learning | 23.74 ms ANPM | Three reconstructed paragraphs |
| V3 spoons | 8,886.35 ms Inkling + learning | 20.59 ms ANPM | Coherent reconstruction of the teacher’s comparison, including its scientific limitations |

The V3 cold requests used 78 prompt + 745 decode positions for sky and 89 + 351 for spoons. Restarted local requests used zero. Completion included teaching on the first call. These are single end-to-end observations on a shared WSL RTX 4070 host. They do not isolate router time, teacher jitter or admission cost and do not measure FLOPs. The recorded limits and methods are in the [protocol](protocol.md). The [format correction](format-correction.md) was written before V3.

| Frozen probe | V1 local? | V3 local? | V3 content assessment |
|---|---|---|---|
| Daytime blue at noon | No | No | Inkling gave the scattering mechanism |
| Sky turning orange at sunset | No | No | Inkling explained longer atmospheric path and wavelength-dependent attenuation |
| Brief sky comparison | Yes | Yes | Complete concise comparison |
| Distance through atmosphere at noon versus sunset | Yes | Yes | Correct two path-length groups |
| Dust and haze | Yes | Yes | Appropriate conditional effect |
| Metal spoon, alone | No | No | Teacher contradicted its own statement on the direction of heat flow |
| Wooden spoon, alone | No | No | Teacher explained the insulating effect |
| Brief spoon comparison | No | Yes | Local summary named insulation but left the direction of heat flow implicit |

The four domain-adjacent sky controls and two spoon controls all deferred on every run. Deferral did not guarantee a good final answer. The Tokyo time response was empty. The mixed request explained sky color but omitted the requested sunset time. The teacher’s Mars answer incorrectly described the ordinary blue sky on Earth as ozone-driven; air molecules preferentially scatter shorter wavelengths, whereas Martian dust produces a blue halo near the setting Sun. The frozen-spoon answer correctly explained heat flowing from warmer skin into the colder material. The training answer’s additional claims about low thermal mass and slickness are unsupported by the prompt. [NASA on Earth's sky](https://spaceplace.nasa.gov/blue-sky/en/) · [NASA on the Martian sunset](https://science.nasa.gov/photojournal/the-sun-sets-on-mars/) · [APS on touching different materials](https://www.aps.org/learning-resources/getting-warmer-colder)

### Admission correction after the panel

The V3 worker deferred the mixed sky/Tokyo request, then incorrectly admitted its incomplete teacher response as an explanation. The revised gate checks the existing task observer, explicit independent non-explanation deliverables, evidence for text subrequests and admission of missing information in the visible teacher answer. Replaying **the identical recorded native output** on a private store withheld this response and the unspecified mass answer. Both complete training answers still produced two admitted topics. This was an isolated gate replay with zero new teacher calls. The archived V3 results show the original behavior. Another formula, action or requested fact omitted by the teacher can still evade these finite linguistic checks; the gate is conservative and heuristic. [Before/after admission replay](scope-replay.json) · [Replay program](check-scope.py) · [Regression tests](test-explanation-final.log)

## Reproduction

From the WSL checkout, with the ordinary teacher service running, choose an unused output directory. Each held-out probe gets its own copy of the same trained two-topic snapshot, so learning from an earlier probe cannot improve a later score.

```bash
p=docs/experiments/2026-12-12-sky-explanations
bash scripts/dev.sh run python "$p/exercise.py" --out /tmp/anpm-explanation-rerun
bash scripts/dev.sh run python "$p/check-scope.py"
bash scripts/dev.sh run python "$p/replay-personal.py"
```

The personal replay requires the two archived desktop history records and an admitted personal graph. It calls the public local lookup with the teacher blocked, preventing a miss from being scored as a hit. The isolated exercise starts with a fresh store. [Frozen wording](panel.json) · [Second topic and prompts](transfer.json) · [V1](live-v1.log) · [V2](live-v2.log) · [V3](live-v3.log)
