#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ============================================================================
 * ANPM Layer 4B-2 — Complete Counting Domain C ABI (libanpm_counting.so)
 *
 * Ports all 41 `scripts/moc_count_*.py` modules into genuine C++20 with zero
 * Python runtime dependency.
 *
 * Conventions:
 *  - Return  1 on ok / matched / served / admitted / true.
 *  - Return  0 on no-match / abstained / inapplicable / false (sets *json_out
 *            to NULL unless a diagnostic object is explicitly documented).
 *  - Return -1 on error (sets thread-local `anpm_counting_last_error()`).
 *  - Every non-NULL heap string written to `char **` out-parameters must be
 *    released with `anpm_counting_free()`. Out-parameters are initialized to
 *    NULL on entry when the pointer parameter is non-NULL.
 * ============================================================================ */

const char *anpm_counting_last_error(void);
void anpm_counting_free(void *ptr);

/* Optional pluggable teacher callback for offline/test or custom teacher flows.
 * When NULL, teaching APIs fall back to `anpm_teacher_complete` /
 * `anpm_teacher_configuration` / `anpm_native_ask` from libanpm_transport.so.
 *
 * `req_json` is a JSON object:
 *   - "kind": "structured" | "role_probe" | "native" | "config"
 *   - "folder": string (evidence folder path, when applicable)
 *   - "name": string (observation tag name, when applicable)
 *   - "prompt": string (for "native" / raw prompts)
 *   - "messages": array of {"role", "content"}
 *   - "max_tokens": integer
 *   - "response_schema": JSON Schema object or null
 *   - "item": optional context item object
 *
 * Must return 1 on success with `*resp_json_out` allocated via malloc/strdup,
 * or <= 0 on failure (optionally setting `*err_out` allocated via malloc/strdup).
 */
typedef int (*anpm_count_teacher_cb)(void *ctx, const char *req_json,
                                     char **resp_json_out, char **err_out);

/* ----------------------------------------------------------------------------
 * 1. Counting Clarification & Integer Count Lesson (src/count_clarification.cpp)
 *    Parity with: moc_count_clarification.py, moc_count_lesson.py
 * ---------------------------------------------------------------------------- */

/* Exact port of `moc_count_clarification.numerical_handoff`.
 * `prompt` may be either:
 *   - the plain resolved prompt string (using thread-local SELECTED state set
 *     by `anpm_count_clarification_set_selected`), OR
 *   - a JSON object `{"prompt": "...", "selected": {...}}`.
 * Returns 1 with served run JSON, 0 if not applicable / unmatched, -1 on error. */
int anpm_count_numerical_handoff(const char *store_path, const char *prompt,
                                 char **json_out);

/* Exact port of `moc_count_clarification.handle` (checks `ask_count_rule`, then
 * falls back to `moc_count_equivalence.handle` and `moc_count_correspondence.handle`).
 * `prompt` may be a plain prompt string or `{"prompt": "...", "selected": {...}}`.
 * Returns 1 with clarification run JSON, 0 if no match, -1 on error. */
int anpm_count_clarification_serve(const char *store_path, const char *prompt,
                                   char **json_out);

/* Set or clear thread-local SELECTED state matching `moc_count_clarification.SELECTED`.
 * Pass NULL or empty string to clear. Returns 1 on success, -1 on invalid JSON. */
int anpm_count_clarification_set_selected(const char *selected_json_or_null);

/* Exact port of `moc_count_clarification.resolve_reply(pending, reply)`.
 * `pending_json`: null or `{"source": "...", "binding": {...}}` (or 2-element array
 * `[source, binding]`).
 * Returns 1 with `{"resolved": <str|null>, "handoff": <obj|null>}`, 0 if unresolved
 * (both null), -1 on error. */
int anpm_count_clarification_resolve_reply(const char *pending_json,
                                           const char *reply, char **json_out);

/* Exact port of `moc_count_clarification.qualify(item, store, guess)`.
 * `req_json`: `{"item": {...}, "guess": "basic_math"}`.
 * Returns 1 with decision JSON, 0 if inapplicable (None), -1 on error. */
int anpm_count_clarification_qualify(const char *store_path,
                                     const char *req_json,
                                     anpm_count_teacher_cb teacher_cb,
                                     void *ctx, char **json_out);

/* Exact port of `moc_count_lesson` resident serving path.
 * Binds `prompt`, looks up the admitted graph (including legacy singular unit
 * key fallback), evaluates it, and formats the answer (with zero teacher calls).
 * Returns 1 with served run JSON, 0 if unbound / unadmitted / negative inventory,
 * -1 on invalid arguments or corrupt stored graph. */
int anpm_count_lesson_serve(const char *store_path, const char *prompt,
                            char **json_out);

/* Exact port of `moc_count_lesson` teaching/admission & utility paths.
 * `req_json`:
 *   - Default (`"action"` omitted or `"admit"`): `{"prompt": "...", "teacher": {...}}`
 *     -> exact `admit_observation(store, prompt, teacher, call)`.
 *   - `"action": "handle"`: `{"prompt": "...", "budget": 256}`
 *     -> exact `moc_count_lesson.handle(...)` (resident hit or teacher + probes).
 *   - `"action": "bind"`: `{"prompt": "..."}` -> bound frame details or 0.
 *   - `"action": "observed_value"`: `{"prompt": "...", "native": {...}}`.
 *   - `"action": "value_of"`: `{"prompt": "...", "record": {...}}`.
 *   - `"action": "changed_prompt"`: `{"prompt": "...", "base": int, "delta": int}`.
 *   - `"action": "format_answer"`: `{"prompt": "...", "value": int}`.
 * Returns 1 on success, 0 on no-match (bind), -1 on error / ValueError. */
int anpm_count_lesson_teach(const char *store_path, const char *req_json,
                            anpm_count_teacher_cb teacher_cb, void *ctx,
                            char **json_out);

/* ----------------------------------------------------------------------------
 * 2. Scope, Classifier, Recheck, Teacher & Predicate / Relational Stores
 *    (src/count_scope.cpp)
 *    Parity with: moc_count_scope.py, moc_count_scope_classifier.py,
 *                 moc_count_scope_recheck.py, moc_count_scope_teacher.py,
 *                 moc_count_relational_scope.py, moc_count_relational_store.py,
 *                 moc_count_predicate_store.py, moc_count_predicate_contrast.py
 * ---------------------------------------------------------------------------- */

/* Scope parsing, inspection, binding, model building, publication & recheck.
 * `req_json` may be a plain prompt string (runs `bind_scope(store, prompt)`),
 * or a JSON object with `"action"`:
 *   - "bind_scope" (default if prompt present)
 *   - "inspect_scope"
 *   - "compile_model" (`{"rows": [...]}`)
 *   - "predict" (`{"model": {...}, "prompt": "..."}`)
 *   - "permits_new_reading" (`{"model": {...}, "prompt": "..."}`)
 *   - "publish" (`{"rows": [...], "validation": [...], "hints": [...], "role_records": [...], "cardinals": [...]}`)
 *   - "enforce_asserted_scope" (`{"row": {...}}`)
 *   - "formula_matches" (`{"expression": "...", "choices": c, "slots": s}`)
 *   - "recheck" (`{"item": {...}, "event": {...}}`, optional teacher_cb not needed when unasserted)
 *   - "enqueue_scope" (`{"item": {...}, "decision": {...}}`)
 *   - "number_spans" (`{"prompt": "..."}`)
 *   - "repeated_choices_handle" (`{"prompt": "..."}`)
 * Returns 1 on match/success, 0 on no-match/false, -1 on error. */
int anpm_count_scope_parse(const char *store_path, const char *req_json,
                           char **json_out);

/* LexicalScope classifier (`moc_count_scope_classifier.py`).
 * `req_json`: `{"action": "build"|"predict"|"lexical_qualification"|"literals", ...}`.
 * Returns 1 on match/success, 0 on no-match, -1 on error. */
int anpm_count_scope_classify(const char *req_json, char **json_out);

/* Predicate store (`moc_count_predicate_store.py` & `moc_count_predicate_contrast.py`).
 * `req_json`: `{"action": "lookup"|"compile_model"|"read"|"grade"|"prepare"|"publish"|"update"|"contrasts_acquire", ...}`.
 * Returns 1 on match/success, 0 on no-match, -1 on error. */
int anpm_count_predicate_store_query(const char *store_path,
                                     const char *req_json,
                                     anpm_count_teacher_cb teacher_cb,
                                     void *ctx, char **json_out);

/* Relational scope & store (`moc_count_relational_scope.py` & `moc_count_relational_store.py`).
 * `req_json`: `{"action": "lookup"|"learn"|"read"|"compile_data"|"prepare"|"publish", ...}`.
 * Returns 1 on match/success, 0 on no-match, -1 on error. */
int anpm_count_relational_scope_eval(const char *store_path,
                                     const char *req_json,
                                     anpm_count_teacher_cb teacher_cb,
                                     void *ctx, char **json_out);

/* ----------------------------------------------------------------------------
 * 3. Lexicon, Tiles, Set Language, Character Sets & Math Language
 *    (src/count_lexicon.cpp)
 *    Parity with: moc_count_actions.py, moc_count_assertion_operators.py,
 *                 moc_count_character_sets.py, moc_count_concepts.py,
 *                 moc_count_goal_verbs.py, moc_count_guard_language.py,
 *                 moc_count_math_language.py, moc_count_modal_words.py,
 *                 moc_count_modal_recheck.py, moc_count_result_types.py,
 *                 moc_count_set_language.py, moc_count_typed_width.py,
 *                 moc_count_tiles.py
 * ---------------------------------------------------------------------------- */

/* Assertion tiles (`moc_count_tiles.py`).
 * `req_json`: `{"action": "lookup"|"read"|"from_sources"|"persist"|"refresh"|"acquire"|"template"|"tokens", ...}`.
 * Returns 1 on match/success, 0 on no-match, -1 on error. */
int anpm_count_tiles_eval(const char *store_path, const char *req_json,
                          anpm_count_teacher_cb teacher_cb, void *ctx,
                          char **json_out);

/* Set language, character sets & finite math language
 * (`moc_count_set_language.py`, `moc_count_character_sets.py`, `moc_count_math_language.py`).
 * `req_json`: `{"action": "lookup"|"read"|"math_lookup"|"math_read"|"atoms"|"population"|"teach"|"teach_system"|"math_refresh"|"acquire_notation"|"arities"|"coordinate_types"|"typed_letters"|"number_systems", ...}`.
 * Returns 1 on match/success, 0 on no-match, -1 on error. */
int anpm_count_set_language_parse(const char *store_path, const char *req_json,
                                  anpm_count_teacher_cb teacher_cb, void *ctx,
                                  char **json_out);

/* ----------------------------------------------------------------------------
 * 4. Meaning, Correspondence, Equivalence, Constructors, Code Domain,
 *    Finite Relations, Narratives & Sequences (src/count_meaning.cpp)
 * ---------------------------------------------------------------------------- */

/* Meaning predicates, words, examples & curriculum
 * (`moc_count_meaning.py`, `moc_count_meaning_words.py`,
 *  `moc_count_meaning_examples.py`, `moc_count_meaning_curriculum.py`).
 * `req_json`: `{"action": "build"|"inspect"|"stem"|"tokenize"|"curriculum_qualification"|"curriculum_acquire"|"words_acquire"|"words_countercheck"|"examples_train", ...}`. */
int anpm_count_meaning_eval(const char *req_json,
                            anpm_count_teacher_cb teacher_cb, void *ctx,
                            char **json_out);

/* Bounded credential domain (`moc_count_code_domain.py`).
 * `req_json`: `{"action": "lookup"|"read"|"set_population"|"refresh"|"acquire"|"additional_types"|"scope_memberships"|"resolve_width_probe", ...}`. */
int anpm_count_code_domain_eval(const char *store_path, const char *req_json,
                                anpm_count_teacher_cb teacher_cb, void *ctx,
                                char **json_out);

/* Position correspondence clarification (`moc_count_correspondence.py`).
 * `req_json`: `{"action": "contract"|"lookup"|"handle"|"reply"|"missing"|"teach", ...}`. */
int anpm_count_correspondence_check(const char *store_path,
                                    const char *req_json,
                                    anpm_count_teacher_cb teacher_cb,
                                    void *ctx, char **json_out);

/* Distinguishable equivalence classes (`moc_count_equivalence.py`).
 * `req_json`: `{"action": "key"|"lookup"|"handle"|"reply"|"teach", ...}`. */
int anpm_count_equivalence_check(const char *store_path, const char *req_json,
                                 anpm_count_teacher_cb teacher_cb, void *ctx,
                                 char **json_out);

/* Typed sequence assignments (`moc_count_sequence.py`, `moc_count_sequence_teacher.py`).
 * `req_json`: `{"action": "lookup"|"read"|"teach", ...}`. */
int anpm_count_sequence_eval(const char *store_path, const char *req_json,
                             anpm_count_teacher_cb teacher_cb, void *ctx,
                             char **json_out);

/* Finite assignment relations (`moc_count_finite_relations.py`, `moc_count_finite_teacher.py`).
 * `req_json`: `{"action": "lookup"|"build"|"match"|"admit"|"grade_interventions"|"teach", ...}`. */
int anpm_count_finite_relation_eval(const char *store_path,
                                    const char *req_json,
                                    anpm_count_teacher_cb teacher_cb,
                                    void *ctx, char **json_out);

/* Narrated count clauses (`moc_count_narratives.py`, `moc_count_narrative_teacher.py`).
 * `req_json`: `{"action": "lookup"|"compile_model"|"read"|"admit"|"variants"|"atom_patterns"|"reverse_permission"|"teach", ...}`. */
int anpm_count_narrative_eval(const char *store_path, const char *req_json,
                              anpm_count_teacher_cb teacher_cb, void *ctx,
                              char **json_out);

/* Constructors & lexicon acquisition utilities
 * (`moc_count_constructors.py`, `moc_count_actions.py`, `moc_count_assertion_operators.py`,
 *  `moc_count_concepts.py`, `moc_count_goal_verbs.py`, `moc_count_guard_language.py`,
 *  `moc_count_modal_words.py`, `moc_count_modal_recheck.py`, `moc_count_result_types.py`,
 *  `moc_count_typed_width.py`).
 * `req_json`: `{"action": "acquire"|"load"|"verified_types"|"mathematical_types"|"actions_acquire"|"assertion_operators_acquire"|"concepts_acquire"|"goal_verbs_acquire"|"goal_verbs_confirm"|"guard_acquire"|"modal_words_acquire"|"modal_recheck_acquire"|"result_types_propose"|"result_types_acquire"|"typed_width_acquire", ...}`. */
int anpm_count_constructors_eval(const char *store_path, const char *req_json,
                                 anpm_count_teacher_cb teacher_cb, void *ctx,
                                 char **json_out);

/* ----------------------------------------------------------------------------
 * 5. Operands, Anchors & Slot Interventions (src/count_operands.cpp)
 *    Parity with: moc_count_operand_context.py, moc_count_operand_lessons.py,
 *                 moc_count_operand_relations.py, moc_count_slot_interventions.py
 * ---------------------------------------------------------------------------- */

/* Operand context linear classifier, local/entity ranker, anchor learner & lessons.
 * `req_json`: `{"action": "train"|"rank"|"learn_anchors"|"anchored"|"context_build"|"context_predict"|"lessons_acquire", ...}`. */
int anpm_count_operand_relations(const char *req_json,
                                 anpm_count_teacher_cb teacher_cb, void *ctx,
                                 char **json_out);

/* Functional & referent slot interventions (`moc_count_slot_interventions.py`).
 * `req_json`: `{"action": "acquire"|"confirm_identity", "rows": [...]}`. */
int anpm_count_slot_interventions(const char *store_path, const char *req_json,
                                  anpm_count_teacher_cb teacher_cb, void *ctx,
                                  char **json_out);

#ifdef __cplusplus
}
#endif
