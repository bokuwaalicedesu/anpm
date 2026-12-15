#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ============================================================================
 * ANPM Layer 4C-2 — Science, Multi-Port/Rates/Intervals, Part-Quantity &
 * Transfer, Concept & General Explanations, Capacity & Food Science C ABI
 * (libanpm_science.so)
 *
 * Conventions:
 *  - Return  1 on success / matched / served / admitted / valid.
 *  - Return  0 on no-match / abstained / inapplicable / ineligible (sets out
 *            pointer to NULL unless explicitly documented otherwise).
 *  - Return -1 on error (sets thread-local `anpm_science_last_error()`).
 *  - Every non-NULL heap string returned via `char **` out-parameters must be
 *    released with `anpm_science_free()`. Out-parameters are initialized to
 *    NULL on entry when non-NULL.
 * ============================================================================ */

const char *anpm_science_last_error(void);
void anpm_science_free(void *ptr);

/* Optional thread-local teacher hook for deterministic offline testing.
 * When NULL (production default), teaching paths invoke libanpm_transport.so
 * (`anpm_teacher_complete` / `anpm_teacher_configuration` / `anpm_native_ask`).
 *
 * `req_json` is a JSON object describing the request:
 *   - "kind": "config" | "structured" | "worked" | "text" | "choice" | "nominate"
 *   - "messages": [{"role":..., "content":...}, ...] (for structured/worked/text)
 *   - "prompt": string (for choice/nominate/text)
 *   - "choices": [string, ...] (optional)
 *   - "response_schema": JSON Schema object or null
 *   - "max_tokens": integer
 *   - "name": optional observation tag
 *   - "folder": optional evidence folder path
 *
 * Must return 1 on success with `*resp_json_out` allocated via malloc/strdup,
 * or <= 0 on error (optionally allocating `*err_out` via malloc/strdup). */
typedef int (*anpm_science_teacher_cb)(void *ctx, const char *req_json,
                                       char **resp_json_out, char **err_out);

void anpm_science_set_teacher_hook(anpm_science_teacher_cb cb, void *ctx);

/* ----------------------------------------------------------------------------
 * 1. Multi-Port Frames, Three-Port Induction/Calculus, Rate Alias/Composition
 *    & Interval Binding/Induction (src/multi_port_rates.cpp)
 *    Parity with: moc_two_port_frames.py, moc_two_port_teacher.py,
 *                 moc_three_port_calculus.py, moc_three_port_induction.py,
 *                 moc_three_port_teacher.py, moc_rate_alias.py,
 *                 moc_rate_composition.py, moc_interval_binding.py,
 *                 moc_interval_induction.py
 * ---------------------------------------------------------------------------- */

/* Serve a two-port frame prompt (moc_two_port_frames.handle).
 * Returns 1 with served run JSON, 0 if no match or unadmitted, -1 on error. */
int anpm_two_port_serve(const char *store_path, const char *prompt,
                        char **json_out);

/* Qualify and admit a two-port wording guard (moc_two_port_teacher.qualify).
 * `req_json`: {"item": {...}, "guess": "...", optional "action": "qualify"|"parse"|"claim"|"replace"|"inputs"}.
 * Returns 1 with decision/result JSON, 0 if ineligible/no-match, -1 on error. */
int anpm_two_port_teach(const char *store_path, const char *req_json,
                        char **json_out);

/* Serve a three-port prompt (moc_three_port_induction.handle).
 * Returns 1 with served run JSON, 0 if no match or unadmitted, -1 on error. */
int anpm_three_port_serve(const char *store_path, const char *prompt,
                          char **json_out);

/* Qualify and admit a three-port minimal-pair lesson (moc_three_port_induction.qualify).
 * `req_json`: {"item": {...}, "guess": "...", optional "action": "qualify"|"polarity"|"solve"|"foreground"}.
 * Returns 1 with decision/result JSON, 0 if ineligible/no-match, -1 on error. */
int anpm_three_port_teach(const char *store_path, const char *req_json,
                          char **json_out);

/* Evaluate three-port calculus primitives (moc_three_port_calculus.py).
 * `req_json`: {"action": "parse"|"substitute"|"programs"|"supported_code"|"graph"|"evaluate"|"infer", ...}
 *   or shorthand {"code": "<hex>", "ports": [...]} / {"prompt": "..."}.
 * Returns 1 with JSON result, 0 if parse returns no match, -1 on error. */
int anpm_three_port_calculus_eval(const char *req_json, char **json_out);

/* Serve a common-rate-alias prompt (moc_rate_alias.handle).
 * Returns 1 with served run JSON, 0 if no match or unadmitted, -1 on error. */
int anpm_rate_alias_serve(const char *store_path, const char *prompt,
                          char **json_out);

/* Qualify and admit a rate-alias wording (moc_rate_alias.qualify) or run
 * helper actions ("shape"|"change"|"explicit_question"|"qualify").
 * Returns 1 with result JSON, 0 if ineligible/no-match, -1 on error. */
int anpm_rate_alias_teach(const char *store_path, const char *req_json,
                          char **json_out);

/* Serve a composed rate-clause prompt (moc_rate_composition.handle).
 * Returns 1 with served run JSON, 0 if no match or unadmitted, -1 on error. */
int anpm_rate_composition_serve(const char *store_path, const char *prompt,
                                char **json_out);

/* Publish or inspect rate-composition certificates (moc_rate_composition.py).
 * `req_json`: {"action": "publish"|"extend"|"pieces"|"encode"|"decode"|"validate"|"match", ...}.
 * Returns 1 with result JSON, 0 if no match, -1 on error. */
int anpm_rate_composition_publish(const char *store_path, const char *req_json,
                                  char **json_out);

/* Bind an interval/duration prompt (moc_interval_binding.shape / moc_interval_induction.frame).
 * Returns 1 with {"contract", "slots", "forms", "elliptical"} JSON, 0 if unbound, -1 on error. */
int anpm_interval_bind(const char *prompt, char **json_out);

/* Serve a duration-remainder prompt (moc_interval_induction.handle).
 * Returns 1 with served run JSON, 0 if no match or unadmitted, -1 on error. */
int anpm_interval_serve(const char *store_path, const char *prompt,
                        char **json_out);

/* Qualify and admit a duration remainder or elliptical binding
 * (moc_interval_induction.qualify / moc_interval_binding.reuse).
 * `req_json`: {"item": {...}, "guess": "...", optional "action": "qualify"|"literal"|"substitute"|"apply"|"supported_code"|"worked"|"same_unit_proof"}.
 * Returns 1 with decision/result JSON, 0 if ineligible/no-match, -1 on error. */
int anpm_interval_teach(const char *store_path, const char *req_json,
                        char **json_out);

/* ----------------------------------------------------------------------------
 * 2. Part-Quantity & Transfer Learning/Inference (src/part_transfer.cpp)
 *    Parity with: moc_part_quantity.py, moc_part_quantity_runtime.py,
 *                 moc_part_quantity_teaching.py, moc_transfer_inference.py,
 *                 moc_transfer_learning.py
 * ---------------------------------------------------------------------------- */

/* Serve a part-quantity prompt (moc_part_quantity_runtime.handle).
 * Returns 1 with served run JSON, 0 if prompt is not a part-quantity frame or
 * graph/scope is unadmitted (still populates `*json_out` with miss diagnostic
 * when frame matched but unadmitted), -1 on error. */
int anpm_part_quantity_serve(const char *store_path, const char *prompt,
                             char **json_out);

/* Qualify/admit a part-quantity graph & optional scope relation
 * (moc_part_quantity_teaching.qualify / moc_part_quantity_runtime.review),
 * or run helpers via "action": "qualify"|"review"|"inspect"|"bind"|
 * "changed_prompt"|"expression_graph"|"evaluate"|"visible_claim"|"verified_work".
 * Returns 1 with result JSON, 0 if no-match/false, -1 on error. */
int anpm_part_quantity_teach(const char *store_path, const char *req_json,
                             char **json_out);

/* Serve a speaker-peer inventory transfer prompt (moc_transfer_learning.serve /
 * moc_transfer_inference.handle).
 * Returns 1 with served run JSON, 0 if unbound or unadmitted (populates miss
 * diagnostic JSON when bound but unadmitted), -1 on error. */
int anpm_transfer_serve(const char *store_path, const char *prompt,
                        char **json_out);

/* Teach/admit a speaker-peer transfer direction (moc_transfer_learning.learn)
 * or run helpers via "action": "learn"|"bind"|"retail_premises"|"portable_context"|"visible_value".
 * Returns 1 with result JSON, 0 if unbound/false, -1 on error. */
int anpm_transfer_teach(const char *store_path, const char *req_json,
                        char **json_out);

/* ----------------------------------------------------------------------------
 * 3. Concept & General Explanations (src/explanations.cpp)
 *    Parity with: moc_concept_explanation.py, moc_explanation_inference.py,
 *                 moc_explanation_lesson.py, moc_explanation_memory.py
 * ---------------------------------------------------------------------------- */

/* Parse a concept-facet question (moc_concept_explanation.parse).
 * `prompt` may be a plain prompt string or JSON `{"prompt": "...", "context": "..."}`.
 * Returns 1 with {"subject","facet","refinement","setting","key","root_id","relation","graph_id"} JSON,
 * 0 if unmatched, -1 on error. */
int anpm_concept_explanation_parse(const char *prompt, char **json_out);

/* Parse (and optionally serve when given JSON `{"store_path":"...","prompt":"..."}`)
 * a compound concept explanation prompt (moc_concept_explanation.compound).
 * Returns 1 with compound plan / assembled run JSON, 0 if not a compound
 * concept prompt, -1 on error. */
int anpm_concept_explanation_compound(const char *prompt, char **json_out);

/* Serve a verified concept explanation facet from explanation memory +
 * teaching_claims + optional explanation_boundary capacity examples
 * (moc_concept_explanation.handle read path).
 * Returns 1 with served run JSON, 0 if not a concept prompt or unadmitted
 * (populates miss trace JSON when parsed with subject), -1 on error. */
int anpm_concept_explanation_serve(const char *store_path, const char *prompt,
                                   char **json_out);

/* Teach/confirm/admit a concept explanation facet (moc_concept_explanation.handle write path).
 * `req_json`: {"prompt": "...", "primary": {...}, optional "reference": "..."}.
 * Returns 1 with run/decision JSON, 0 if not a concept prompt, -1 on error. */
int anpm_concept_explanation_teach(const char *store_path, const char *req_json,
                                   char **json_out);

/* Look up and compose a general explanation graph from RAM/SSD checkpoint
 * (moc_explanation_inference.lookup).
 * Returns 1 with hit run JSON, 0 if not an explanation request or miss
 * (populates miss/unavailable run JSON when explanation request), -1 on error. */
int anpm_explanation_lookup(const char *store_path, const char *prompt,
                            char **json_out);

/* Compile and admit a completed ordinary teacher explanation observation
 * (moc_explanation_inference.admit_observation / learn).
 * Returns 1 with admission receipt JSON, 0 if withheld/rejected (error detail
 * in `anpm_science_last_error()`), -1 on invalid arguments / I/O error. */
int anpm_explanation_learn(const char *store_path, const char *prompt,
                           const char *ordinary_json, char **json_out);

/* Read explanation memory catalog and size measurements
 * (moc_explanation_memory.catalog + measure).
 * Returns 1 with {"catalog": [...], "measure": {...}} JSON, -1 on error. */
int anpm_explanation_memory_read(const char *store_path, char **json_out);

/* Compile, bind, explain, admit, or read teacher answers in explanation memory /
 * explanation lesson (moc_explanation_lesson.py + moc_explanation_memory.py).
 * `req_json`: {"action": "compile_answer"|"bind"|"is_explanation_request"|
 *              "admit"|"explain"|"read_teacher_answer"|"measure"|"catalog"|"learn", ...}.
 * Returns 1 with result JSON, 0 if no match / false, -1 on error. */
int anpm_explanation_lesson_teach(const char *store_path, const char *req_json,
                                  char **json_out);

/* ----------------------------------------------------------------------------
 * 4. Capacity Comparison/Followup/Wording & Food Science/Wording/Feedback
 *    (src/capacity_food.cpp)
 *    Parity with: moc_capacity_followup.py, moc_capacity_lesson.py,
 *                 moc_capacity_wording.py, moc_food_router_feedback.py,
 *                 moc_food_science.py, moc_food_wording.py
 * ---------------------------------------------------------------------------- */

/* Check and bind a capacity follow-up prompt against prior conversation history
 * (moc_capacity_followup.observed + bind).
 * `history_json`: either a single prior run object, a Demand object
 *   `{"resource","quantity","basis","source_turn"}`, or an array of prior runs.
 * Returns 1 with bound frame + `demand_source_turn` JSON, 0 if no follow-up match,
 * -1 on error. */
int anpm_capacity_followup_check(const char *prompt, const char *history_json,
                                 char **json_out);

/* Parse a capacity-wording candidate construction (moc_capacity_wording.candidate).
 * Returns 1 with candidate JSON (`prompt`, `shape`, `resource`, `amounts`,
 * `spans`, `nominal`, `contract`), 0 if unmatched, -1 on error. */
int anpm_capacity_wording_parse(const char *prompt, char **json_out);

/* Serve a capacity comparison prompt (handling direct `bind`, optional
 * `capacity_wording` learned role order, or `history_json` when `prompt` is a
 * JSON object `{"prompt": "...", "history": ...}`).
 * Returns 1 with served run JSON, 0 if unmatched or unadmitted (populates miss
 * diagnostic JSON when bound), -1 on error. */
int anpm_capacity_serve(const char *store_path, const char *prompt,
                        char **json_out);

/* Teach/admit a capacity comparison or capacity wording construction
 * (moc_capacity_lesson.learn / moc_capacity_wording.learn_roles / handle),
 * or run helpers via "action": "learn"|"learn_roles"|"bind"|"evaluate"|"handle".
 * Returns 1 with result JSON, 0 if unmatched/withheld, -1 on error. */
int anpm_capacity_teach(const char *store_path, const char *req_json,
                        char **json_out);

/* Parse a food-science wording question (moc_food_wording.bind + moc_food_science._bind).
 * Returns 1 with {"label", "foods", "endpoint", "vocab", "source"} JSON,
 * 0 if unmatched, -1 on error. */
int anpm_food_wording_parse(const char *prompt, char **json_out);

/* Serve a verified food-science prompt using AFS1 checkpoints, teaching claims,
 * promoted food_wording claims, and verified router-teaching food role rules
 * (moc_food_science.handle read path).
 * Returns 1 with served run JSON, 0 if unmatched or unadmitted, -1 on error. */
int anpm_food_serve(const char *store_path, const char *prompt,
                    char **json_out);

/* Teach food-science root courses or food-wording claims
 * (moc_food_science._teach / moc_food_wording.teach / helpers).
 * `req_json`: {"action": "teach_course"|"teach_wording"|"edges"|"paths"|"render"|"status", ...}.
 * Returns 1 with result JSON, 0 if inapplicable/already-taught, -1 on error. */
int anpm_food_teach(const char *store_path, const char *req_json,
                    char **json_out);

/* Run food router feedback candidate extraction, qualification, or serving
 * (moc_food_router_feedback._candidate / _answer_supports / teach / serve).
 * `req_json`: {"action": "teach"|"serve"|"candidate"|"answer_supports", ...}.
 * Returns 1 with result JSON, 0 if no-match/inapplicable, -1 on error. */
int anpm_food_router_feedback(const char *store_path, const char *req_json,
                              char **json_out);

#ifdef __cplusplus
}
#endif
