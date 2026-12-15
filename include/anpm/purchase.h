#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ============================================================================
 * ANPM Layer 4A-2 — Purchase Roles, Lexicon, Semantics, Fact Chart, Wording,
 * Curriculum & Receipt Engine C ABI (libanpm_purchase.so)
 *
 * Conventions:
 *  - Return  1 on success / matched / qualified / served.
 *  - Return  0 on no-match / abstained / inapplicable (sets out-pointer to NULL
 *            unless explicitly documented otherwise).
 *  - Return -1 on error (see thread-local `anpm_purchase_last_error()`).
 *  - Every non-NULL heap string returned via `char **` out-parameters must be
 *    released with `anpm_purchase_free()`. Out-parameters are initialized to
 *    NULL on entry when the pointer is non-NULL.
 * ============================================================================ */

const char *anpm_purchase_last_error(void);
void anpm_purchase_free(void *ptr);

/* Optional pluggable teacher callback for offline/test or custom teacher flows.
 * When NULL, teaching APIs fall back to `anpm_teacher_complete` /
 * `anpm_teacher_configuration` from libanpm_transport.so.
 *
 * `req_json` is a JSON object:
 *   - "kind": "structured" | "worked" | "text" | "config"
 *   - "folder": string (evidence folder path)
 *   - "name": string (observation tag name)
 *   - "messages": array of {"role", "content"}
 *   - "max_tokens": integer
 *   - "response_schema": JSON Schema object or null
 *
 * Must return 1 on success with `*resp_json_out` allocated via malloc/strdup,
 * or <= 0 on failure (optionally setting `*err_out` allocated via malloc/strdup).
 */
typedef int (*anpm_purchase_teacher_cb)(void *ctx, const char *req_json,
                                        char **resp_json_out, char **err_out);

/* ----------------------------------------------------------------------------
 * 1. Receipt Algebra, Equation, Language, Observations, Ports & Clarification
 *    (src/receipt_engine.cpp)
 *    Parity with: moc_receipt_algebra.py, moc_receipt_equation.py,
 *                 moc_receipt_language.py, moc_receipt_observations.py,
 *                 moc_receipt_ports.py, moc_receipt_role_clarification.py,
 *                 moc_receipt_role_teacher.py
 * ---------------------------------------------------------------------------- */

/* Exact integer/rational postfix evaluation matching `moc_receipt_algebra.run`.
 * `postfix_json`: either a JSON hex string (e.g. `"03000222210123"`), a bare
 *   even-length hex string, or a JSON array of byte integers `[3,0,2,34,33,1,35]`.
 * `values_json`: JSON array of numbers or exact decimal/fraction strings
 *   (e.g. `[4, 4, "3.50", 40]` or `["147/2", 2, 5, 3]`).
 * Returns 1 with JSON `{"value": "...", "numerator": "...", "denominator": "...",
 *   "cents": <int or null>}`, or -1 on error / division by zero / invalid bytecode. */
int anpm_receipt_eval_postfix(const char *postfix_json, const char *values_json,
                              char **json_out);

/* Port of `moc_receipt_algebra.alternatives` + `quantities` + `equations` + `encode`.
 * Returns 1 with JSON `{"quantities": [...], "equations": [...],
 *   "alternatives": [{"tree": ..., "postfix_hex": "..."}, ...]}`,
 * or -1 on error. */
int anpm_receipt_algebra_alternatives(const char *answer, const char *prompt,
                                      const char *unknown_symbol, char **json_out);

/* Port of `moc_receipt_algebra.rebind(source, values)`.
 * `values_json`: JSON array of numbers/strings matching quantity count in `source`.
 * Returns 1 with rewritten string in `*out_str`, -1 on error. */
int anpm_receipt_algebra_rebind(const char *source, const char *values_json,
                                char **out_str);

/* Port of `moc_receipt_ports.compile_frame(prompt, ground, program, symbol)`.
 * Returns 1 with frame JSON, 0 if frame cannot be compiled, -1 on error. */
int anpm_receipt_ports_compile(const char *prompt, const char *ground_json,
                               const char *program_hex, const char *symbol,
                               char **json_out);

/* Port of `moc_receipt_ports.interpret(frame, prompt)`.
 * Returns 1 with `{"cents": <int>}`, 0 if unmatched/infeasible, -1 on error. */
int anpm_receipt_ports_interpret(const char *frame_json, const char *prompt,
                                 char **json_out);

/* Port of `moc_receipt_observations.money(folder, name, question)`.
 * Returns 1 with `{"id": <str|null>, "cents": <int|null>}`, -1 on error. */
int anpm_receipt_observations_money(const char *folder, const char *name,
                                    const char *question,
                                    anpm_purchase_teacher_cb teacher_cb,
                                    void *ctx, char **json_out);

/* Port of `moc_receipt_language.qualify_frame(folder, source, frame, slots)`.
 * Returns 1 with `{"frame": {...}, "receipts": [...]}`, 0 if rejected, -1 error. */
int anpm_receipt_language_qualify(const char *folder, const char *source,
                                  const char *frame_json, const char *slots_json,
                                  anpm_purchase_teacher_cb teacher_cb,
                                  void *ctx, char **json_out);

/* Port of `moc_receipt_equation.handle(q, store, run, stage, decision)`.
 * Returns 1 with served run JSON, 0 if no match / unadmitted, -1 on error. */
int anpm_receipt_equation_serve(const char *store_path, const char *prompt,
                                char **json_out);

/* Port of `moc_receipt_equation.qualify(item, store, vote)`.
 * `req_json`: `{"item": {...}, "vote": "...", "teacher_identity": {...}(optional)}`.
 * Returns 1 with decision JSON (`"admitted"` | `"withheld"`), 0 if inapplicable
 * or already admitted, -1 on error. */
int anpm_receipt_equation_qualify(const char *store_path, const char *req_json,
                                  anpm_purchase_teacher_cb teacher_cb,
                                  void *ctx, char **json_out);

/* Port of `moc_receipt_role_clarification.handle(prompt, store, ...)`.
 * Returns 1 with served/clarification run JSON, 0 if no match, -1 on error. */
int anpm_receipt_role_clarification_serve(const char *store_path,
                                          const char *prompt, char **json_out);

/* Extended clarification serving accepting optional `selected_json` from
 * `anpm_receipt_role_clarification_selected_reply` for multi-turn resumption.
 * Returns 1 if handled, 0 if no match, -1 on error. */
int anpm_receipt_role_clarification_serve_ex(const char *store_path,
                                             const char *prompt,
                                             const char *selected_json_or_null,
                                             char **json_out);

/* Clarification helpers (`moc_receipt_role_clarification.frame`, `selected_reply`,
 * `generic_followup`, `acquire`). */
int anpm_receipt_role_clarification_frame(const char *prompt, char **json_out);
int anpm_receipt_role_clarification_selected_reply(const char *pending_json,
                                                   const char *answer,
                                                   char **json_out);
int anpm_receipt_role_clarification_generic_followup(const char *question,
                                                     char **out_str);
int anpm_receipt_role_clarification_acquire(const char *store_path,
                                            const char *req_json,
                                            anpm_purchase_teacher_cb teacher_cb,
                                            void *ctx, char **json_out);

/* Port of `moc_receipt_role_teacher.py` (`qualify`, `applicable`,
 * `foreground_agrees`, `nominated`, `observation`, `ground`,
 * `repair_item_ownership`, `check_relationships`, `finalize`, `dissent`,
 * `matching_heads`, `literal_referent`, `noun`, `quoted`, `sentence`).
 * `req_json` supports optional `"action"` (defaults to `"qualify"`).
 * For `"qualify"`: `{"item": {...}, "guess": "...", "teacher_identity": {...}(opt)}`.
 * Returns 1 with result/decision JSON, 0 if inapplicable/not nominated, -1 error. */
int anpm_receipt_role_teach(const char *store_path, const char *req_json,
                            anpm_purchase_teacher_cb teacher_cb, void *ctx,
                            char **json_out);

/* ----------------------------------------------------------------------------
 * 2. Purchase Roles, Semantics, Fact Chart, Wording, Lexicon & Curriculum
 *    (src/purchase_lexicon.cpp + src/purchase_semantics.cpp)
 *    Parity with: moc_purchase_actors.py, moc_purchase_denominations.py,
 *                 moc_purchase_selectors.py, moc_purchase_types.py,
 *                 moc_purchase_units.py, moc_purchase_utterances.py,
 *                 moc_purchase_variation.py, moc_purchase_local_facts.py,
 *                 moc_purchase_fact_chart.py, moc_purchase_semantics.py,
 *                 moc_purchase_relationships.py, moc_purchase_roles.py,
 *                 moc_purchase_wording.py, moc_purchase_wording_teach.py,
 *                 moc_purchase_operator_lessons.py,
 *                 moc_purchase_relation_teacher.py, moc_purchase_curriculum.py
 * ---------------------------------------------------------------------------- */

/* Exact port of `moc_purchase_roles.lookup(store, prompt)`.
 * Returns 1 with `{"cents": <int>, "binding": {...}}`, 0 if no match or
 * invalid/missing checkpoint, -1 on error (e.g. NULL pointers). */
int anpm_purchase_roles_lookup(const char *store_path, const char *prompt,
                               char **json_out);

/* Evaluate `Reader(model).read(prompt)` directly from a JSON model object or
 * base85-zlib encoded purchase-role payload (exact `decode` validation when
 * given a payload string or `{"payload": "..."}`).
 * Returns 1 with `{"cents": <int>, "binding": {...}}`, 0 if no match, -1 error. */
int anpm_purchase_roles_read_model(const char *model_json_or_b85,
                                   const char *prompt, char **json_out);

/* Exact port of `moc_purchase_roles.publish(store, rows, controls, graph_key=...)`
 * including `compile_model`, `select`, `_validate`, and atomic qualification files.
 * `req_json`: `{"rows": [...], "controls": [...], "graph_key": {...}(optional)}`.
 * Returns 1 with decision JSON (`"admitted"` | `"verified"` | `"withheld"`),
 * -1 on error. */
int anpm_purchase_roles_publish(const char *store_path, const char *req_json,
                                char **json_out);

/* Exact port of `moc_purchase_wording.learned_binding(store, prompt)`.
 * Returns 1 with `{"request": {"count": <int>, "alias": <str>, "cents": <int>},
 *   "evidence": {"method": <str>, "teaching_evidence": [...]}}`,
 * 0 if no match, -1 on error. */
int anpm_purchase_wording_learned_binding(const char *store_path,
                                          const char *prompt, char **json_out);

/* Wording helpers (`signature`, `build_patterns`, `matches`). */
int anpm_purchase_wording_signature(const char *prompt,
                                    const char *aliases_json, char **json_out);
int anpm_purchase_wording_build_patterns(const char *rows_json, char **json_out);
int anpm_purchase_wording_match(const char *segments_json,
                                const char *patterns_json, char **json_out);

/* Exact port of `moc_purchase_wording_teach.teach` (and `replay` when
 * `"replay_evidence"` is set) — used by `/v1/discover/wording`.
 * `req_json`: `{"lesson_id": "...", "graph_id": "<hex64>", "prompts": [...],
 *   "curriculum": "paraphrases"|"roles"|"scaffold" (optional)}`.
 * Returns 1 with result JSON (`"qualified"` | `"withheld"`), -1 on error. */
int anpm_purchase_wording_teach(const char *store_path, const char *req_json,
                                char **json_out);

/* Extended wording teaching accepting an optional pluggable teacher callback. */
int anpm_purchase_wording_teach_ex(const char *store_path, const char *req_json,
                                   anpm_purchase_teacher_cb teacher_cb,
                                   void *ctx, char **json_out);

/* Port of `moc_purchase_semantics` parsing/proposal.
 * `prompt` may be either:
 *   - plain prompt text (returns tokenization, chunks, measures, item spans,
 *     and semantic lexical classification), OR
 *   - JSON object `{"prompt": "...", "model": {...}}` or
 *     `{"prompt": "...", "store_path": "..."}` to run `propose(reader, vocab, prompt)`.
 * Returns 1 with JSON result, 0 if model-backed propose yields no unique match,
 * -1 on error. */
int anpm_purchase_semantics_parse(const char *prompt, char **json_out);

/* Port of `moc_purchase_fact_chart` (`facts`, `localize`, `fragments`, `Goal`,
 * `LocalFacts`, `Chart.parse`).
 * `prompt` may be either:
 *   - plain prompt text (returns normalized tokens, chunks, goal skeleton,
 *     local measures), OR
 *   - JSON object `{"prompt": "...", "model": {...}}` / `{"model": {...}}` /
 *     `{"prompt": "...", "store_path": "..."}` to compile and run `Chart`.
 * Returns 1 with JSON result, 0 if no chart parse matches, -1 on error. */
int anpm_purchase_fact_chart(const char *prompt, char **json_out);

/* Port of `moc_purchase_relation_teacher.acquire` (plus `scene_words` / `predicate_words`).
 * `req_json` may be NULL/empty or `{"teacher_identity": {...}}`.
 * Returns 1 with compiled semantics JSON, -1 on error. */
int anpm_purchase_relation_teach(const char *store_path, const char *req_json,
                                 anpm_purchase_teacher_cb teacher_cb,
                                 void *ctx, char **json_out);

/* Port of `moc_purchase_operator_lessons` (`acquire`, `author`, `check`).
 * `req_json` may be NULL/empty or `{"action": "acquire"|"author"|"check", ...}`.
 * Returns 1 with result JSON, -1 on error. */
int anpm_purchase_operator_lesson_run(const char *store_path,
                                      const char *req_json,
                                      anpm_purchase_teacher_cb teacher_cb,
                                      void *ctx, char **json_out);

/* Port of `moc_purchase_curriculum` (`training_rows`, `acquire`, `paraphrases`,
 * `ground`, `change`, `example`) plus auxiliary lexicon acquisition
 * (`actors`, `utterances`, `variation`, `denominations`, `selectors`, `types`).
 * `req_json`: `{"action": "training_rows"|"acquire"|"paraphrases"|"ground"|
 *   "change"|"example"|"actors"|"utterances"|"variation"|"denominations"|
 *   "selectors"|"types", ...}`.
 * Returns 1 with result JSON, 0 if grounding returns null, -1 on error. */
int anpm_purchase_curriculum_run(const char *store_path, const char *req_json,
                                 anpm_purchase_teacher_cb teacher_cb,
                                 void *ctx, char **json_out);

/* Direct lexicon/unit/type/relationship evaluation helpers for fine-grained
 * testing and callers (`moc_purchase_units`, `moc_purchase_types`,
 * `moc_purchase_relationships`). */
int anpm_purchase_units_eval(const char *req_json, char **json_out);
int anpm_purchase_types_learn(const char *req_json, char **json_out);
int anpm_purchase_relationships_eval(const char *req_json,
                                     anpm_purchase_teacher_cb teacher_cb,
                                     void *ctx, char **json_out);

#ifdef __cplusplus
}
#endif
