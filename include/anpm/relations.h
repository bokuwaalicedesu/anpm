#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ============================================================================
 * ANPM Layer 4C-1 — Role Projection/Bridge/Language/Isolation/Teacher,
 * Event Scope/Count/Updates/Paraphrases/Teachers/Report Admission,
 * Discrete Relations & Teacher, and Scalar Relations C ABI
 * (libanpm_relations.so)
 *
 * Conventions:
 *  - Return  1 on ok / matched / served / decision produced.
 *  - Return  0 on no-match / inapplicable / abstained (sets `*json_out = NULL`).
 *  - Return -1 on error (see thread-local `anpm_relations_last_error()`).
 *  - Every non-NULL heap string returned via `char **` out-parameters must be
 *    released with `anpm_relations_free()`. Out-parameters are initialized to
 *    NULL on entry when non-NULL.
 * ============================================================================ */

const char *anpm_relations_last_error(void);
void anpm_relations_free(void *ptr);

/* Optional pluggable teacher callback for offline/test or custom teacher flows.
 * When NULL, teaching APIs fall back to `anpm_teacher_complete` /
 * `anpm_teacher_configuration` from libanpm_transport.so (with RAM headroom
 * guard via `anpm_ram_require_headroom` from libanpm_store.so).
 *
 * `req_json` is a JSON object:
 *   - "kind": "structured" | "nominate" | "worked_probe" | "split_probe" | "config"
 *   - "folder": string (evidence folder path, when applicable)
 *   - "name": string (observation tag / filename stem, when applicable)
 *   - "system": string (for structured calls)
 *   - "user": string (for structured calls)
 *   - "messages": array of {"role", "content"} (when applicable)
 *   - "max_tokens": integer
 *   - "response_schema": JSON Schema object or null
 *   - "choices": array of strings or null (for nominate)
 *   - "prompt": string (for nominate / worked_probe / split_probe)
 *   - "mode": string ("number" | "ordinary", for worked_probe)
 *
 * Must return 1 on success with `*resp_json_out` allocated via malloc/strdup,
 * 0 if unhandled (e.g., for "config" to fall back to default teacher config),
 * or -1 on failure (optionally setting `*err_out` allocated via malloc/strdup).
 */
typedef int (*anpm_relations_teacher_cb)(void *ctx, const char *req_json,
                                         char **resp_json_out, char **err_out);

/* ----------------------------------------------------------------------------
 * 1. Role Projection, Language, Bridge, Isolation & Teacher
 *    (src/role_projection.cpp)
 *    Parity with: moc_role_projection.py, moc_role_language.py,
 *                 moc_role_bridge.py, moc_role_isolation.py,
 *                 moc_role_teacher.py
 * ---------------------------------------------------------------------------- */

/* Serve a binary two-actor relation prompt via admitted `text_relation`
 * checkpoints (`moc_role_projection.handle` / `infer`).
 * `store_path` may be a checkpoint store directory or inline JSON model/records.
 * Returns 1 with served run JSON, 0 on no-match / fail-closed, -1 on error. */
int anpm_role_projection_serve(const char *store_path, const char *prompt,
                               char **json_out);

/* Resolve which base role reader in `store_path` aligns to `prompt` via
 * `moc_role_bridge.align` + candidate context/exercise generation.
 * Returns 1 with alignment JSON, 0 if unparseable or no candidate matches,
 * -1 on bridge guard violation or multiple conflicting candidates. */
int anpm_role_bridge_resolve(const char *store_path, const char *prompt,
                             char **json_out);

/* Parse a role projection prompt or execute explicit `moc_role_language`
 * operations (`root`, `entails`, `collect`, `induce_aliases`, `sound_question`,
 * `typed_contrasts` when `prompt` is a JSON object with `"op"`).
 * Returns 1 with JSON result, 0 if plain prompt does not parse, -1 on error. */
int anpm_role_language_parse(const char *prompt, char **json_out);

/* Check isolated single-question event correspondence and/or run
 * `moc_role_isolation.equivalents` / `examine`.
 * `req_json` is a JSON object containing `"data"` and optional `"disputed"`,
 * `"observations"`, or `"folder"`.
 * Returns 1 with JSON result, -1 on error. */
int anpm_role_isolation_check(const char *req_json, char **json_out);

/* Qualify and admit a binary actor-projection lesson or bridge extension
 * (`moc_role_teacher.qualify`, integrating `moc_role_bridge.bridge`,
 * `moc_role_isolation.examine`, and `moc_role_language`).
 * `req_json` accepts `{"item": {...}, "guess": "..."}` (or flat item fields),
 * or an explicit `"action"` helper (`"infer_table"`, `"assign"`, `"named_answer"`,
 * `"pack"`, `"unpack"`, `"read_field"`).
 * Returns 1 with decision/result JSON, 0 if inapplicable, -1 on error. */
int anpm_role_teach(const char *store_path, const char *req_json,
                    anpm_relations_teacher_cb teacher_cb, void *ctx,
                    char **json_out);

/* ----------------------------------------------------------------------------
 * 2. Events, Count Clarification, Scope, Updates, Paraphrases & Teachers
 *    (src/event_relations.cpp)
 *    Parity with: moc_event_count.py, moc_event_scope.py, moc_event_updates.py,
 *                 moc_event_paraphrases.py, moc_event_teacher.py,
 *                 moc_event_update_teacher.py, moc_event_report.py,
 *                 moc_event_report_teacher.py, moc_native_report_admission.py
 * ---------------------------------------------------------------------------- */

/* Bind a daily equal-addition problem with a missing event count using C++20
 * `<chrono>` `locate_zone` (`moc_event_count.bind`).
 * `default_zone` defaults to `"Asia/Tokyo"` when NULL or empty.
 * Returns 1 with binding/contract/value JSON, 0 if unbound, -1 on error. */
int anpm_event_count_bind(const char *prompt, const char *reference_iso,
                          const char *default_zone, char **json_out);

/* Serve a stage-scoped event ordering prompt (`moc_event_scope.handle`),
 * delegating checkpoint serving directly to `libanpm_race.so`
 * (`anpm_race_store_open` / `anpm_race_store_ask`, or `anpm_race_preview` /
 * pure evaluator when `store_path` is an inline model JSON object).
 * Returns 1 with served run JSON, 0 on no-match, -1 on error. */
int anpm_event_scope_serve(const char *store_path, const char *prompt,
                           char **json_out);

/* Parse an event update prompt (`segments` / `parse_training`), normalize or
 * merge a delta JSON object, or unpack a packed `event-language.v1` delta.
 * Returns 1 with parsed/normalized/merged JSON, 0 if plain prompt does not
 * parse, -1 on validation error. */
int anpm_event_updates_parse(const char *prompt, char **json_out);

/* Apply or evaluate event language updates on `store_path` (`admit_delta`,
 * `load_model`, `try_extensions`, `missing` from `moc_event_updates.py`).
 * When `prompt` is a JSON object with `"delta"` and `"evidence"`, runs atomic
 * `admit_delta`; when `prompt` is plain text, evaluates `try_extensions`.
 * Returns 1 with JSON result, 0 on no-match, -1 on error/conflict. */
int anpm_event_updates_apply(const char *store_path, const char *prompt,
                             char **json_out);

/* Match event paraphrases and compositional stage-joined questions against
 * `store_path` (`moc_event_paraphrases.py` + `_bind_question` / `try_extensions`),
 * or run explicit paraphrase helpers (`ordinal_pair`, `joined_questions`,
 * `new_predicates`, `rank_entailment`, `short_stages`) when `prompt` is JSON.
 * Returns 1 on match/result, 0 on no-match, -1 on error. */
int anpm_event_paraphrases_match(const char *store_path, const char *prompt,
                                 char **json_out);

/* Qualify and admit an initial stage-scoped event reader (`moc_event_teacher.qualify`),
 * routing automatically to report/update teaching if the base reader already exists.
 * Also supports `"action": "event_count_qualify"` / `"result_claims"` for
 * `moc_event_count.qualify` and unit sub-actions.
 * Returns 1 with decision JSON, 0 if inapplicable, -1 on error. */
int anpm_event_teach(const char *store_path, const char *req_json,
                     anpm_relations_teacher_cb teacher_cb, void *ctx,
                     char **json_out);

/* Qualify and admit additive language updates to an existing event reader
 * (`moc_event_update_teacher.qualify`, including `segments`, `missing`,
 * `role_witness`, `complete`, `recover`, and `admit_delta`).
 * Returns 1 with decision JSON, 0 if inapplicable, -1 on error. */
int anpm_event_update_teach(const char *store_path, const char *req_json,
                            anpm_relations_teacher_cb teacher_cb, void *ctx,
                            char **json_out);

/* Run native two-fragment event report teaching (`libanpm_report_teacher.so`
 * `anpm_race_teach_report` when `expand == 0`, `anpm_race_research_report` when
 * `expand != 0`) and atomic admission (`libanpm_race.so` `anpm_race_publish_lesson`),
 * with full proof persistence and retry recovery (`moc_event_report_teacher.py`
 * + `moc_native_report_admission.py`).
 * Returns 1 with decision JSON, 0 if inapplicable, -1 on error. */
int anpm_event_report_teach_and_admit(const char *store_path,
                                      const char *req_json,
                                      anpm_relations_teacher_cb teacher_cb,
                                      void *ctx, int expand, char **json_out);

/* ----------------------------------------------------------------------------
 * 3. Discrete & Scalar Relations and Teachers
 *    (src/discrete_scalar.cpp)
 *    Parity with: moc_discrete_relation.py, moc_discrete_teacher.py,
 *                 moc_scalar_relation.py
 * ---------------------------------------------------------------------------- */

/* Serve a bounded two-input integer relation prompt (`multiple` or `power_digit`)
 * from admitted `integer_expression` checkpoints (`moc_discrete_relation.handle`).
 * Returns 1 with served run JSON, 0 on no-match, -1 on error. */
int anpm_discrete_relation_serve(const char *store_path, const char *prompt,
                                 char **json_out);

/* Qualify and admit a discrete two-input integer relation (`moc_discrete_teacher.qualify`),
 * plus optional `"action"` helpers (`"compile_terms"`, `"outcomes"`, `"evaluate"`,
 * `"bind"`, `"pack"`, `"unpack"`).
 * Returns 1 with decision/result JSON, 0 if inapplicable, -1 on error. */
int anpm_discrete_relation_teach(const char *store_path, const char *req_json,
                                 anpm_relations_teacher_cb teacher_cb,
                                 void *ctx, char **json_out);

/* Serve a real Euclidean self dot-product prompt via the admitted `basic_math`
 * scalar DAG checkpoint (`moc_scalar_relation.handle`), or evaluate `"action"`
 * helpers (`"bind"`, `"source_claim"`) when `prompt` is a JSON object.
 * Returns 1 with served run/result JSON, 0 on no-match, -1 on error. */
int anpm_scalar_relation_serve(const char *store_path, const char *prompt,
                               char **json_out);

/* Qualify and admit the Euclidean self dot-product scalar relation DAG
 * (`moc_scalar_relation.teach`).
 * Returns 1 with decision JSON (`"admitted"` | `"verified"` | `"withheld"`),
 * 0 if inapplicable, -1 on error. */
int anpm_scalar_relation_teach(const char *store_path, const char *req_json,
                               anpm_relations_teacher_cb teacher_cb, void *ctx,
                               char **json_out);

#ifdef __cplusplus
}
#endif
