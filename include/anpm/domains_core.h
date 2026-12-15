#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ============================================================================
 * ANPM Layer 3B — Core Domains C ABI (libanpm_domains_core.so)
 *
 * Conventions:
 * - Return codes:
 *     1  = success / matched / accepted / qualified
 *     0  = no match / abstained / rejected (for validation/learning)
 *    -1  = error (invalid arguments, malformed JSON, I/O or internal failure)
 * - Error reporting: thread-local `anpm_domains_core_last_error()`.
 * - Memory ownership: all non-NULL `char **` outputs must be released with
 *   `anpm_domains_core_free()`. Outputs are initialized to NULL on entry when
 *   the pointer parameter is non-NULL.
 * ============================================================================ */

const char *anpm_domains_core_last_error(void);
void anpm_domains_core_free(void *ptr);

/* ----------------------------------------------------------------------------
 * 1. Calendar, Core Engine, Live/Task Router & Compound Calendar
 *    (src/calendar_domain.cpp)
 * ---------------------------------------------------------------------------- */

/* Port of moc_task_router.describe_task(prompt).
 * Returns 1 with JSON result, -1 on error. */
int anpm_task_describe(const char *prompt, char **json_out);

/* Port of moc_admission.contract(bank, bindings).
 * Returns 1 with contract JSON, -1 on error. */
int anpm_calendar_contract(const char *fingerprint, const char *bindings_json,
                           char **json_out);

/* Port of moc_core._compose(bindings, primitives).
 * `primitives_json` may be NULL to use the default 5 calendar primitives.
 * Returns 1 with non-empty JSON array of op names, 0 if no compatible program
 * exists, -1 on error. */
int anpm_calendar_compose(const char *bindings_json, const char *primitives_json,
                          char **json_out);

/* Port of moc_admission.execute(program, bindings, instant, observe).
 * `trace_json_out` is optional (may be NULL).
 * Returns 1 on success, -1 on error. */
int anpm_calendar_execute(const char *program_json, const char *bindings_json,
                          const char *reference_iso, char **answer_out,
                          char **trace_json_out);

/* Port of moc_admission.validate(program, bindings, instant, teacher, observe).
 * Returns 1 with evidence JSON if valid, 0 if teacher/candidate rejected
 * (reason in anpm_domains_core_last_error()), -1 on malformed input / error. */
int anpm_calendar_validate(const char *candidate_json, const char *bindings_json,
                           const char *reference_iso, const char *ordinary_json,
                           char **evidence_json_out);

/* Port of moc_live_router.load_live_router().run(prompt, instant, default_zone).
 * `reference_iso` may be NULL/empty for current UTC time; `default_zone` may be
 * NULL/empty for "Asia/Tokyo".
 * Returns 1 if accepted (with full run JSON), 0 if abstained (still populates
 * `*json_out` with full diagnostic run JSON including `reason` and `stages`),
 * -1 on invalid input / error. */
int anpm_live_router_bind(const char *prompt, const char *reference_iso,
                          const char *default_zone, char **json_out);

/* Direct CalendarMoC.run() supporting variants "compose", "whole", "direct", "rules".
 * Returns 1 if accepted, 0 if abstained (populates `*json_out`), -1 on error. */
int anpm_calendar_core_run(const char *prompt, const char *reference_iso,
                           const char *default_zone, const char *variant,
                           char **json_out);

/* Port of moc_live_router.default_calendar_request(prompt).
 * Returns 1 with rewritten prompt, 0 if not a default relative-day question, -1 on error. */
int anpm_live_router_default_request(const char *prompt, char **prompt_out);

/* Returns the SHA-256 fingerprint of the active live calendar router bank. */
int anpm_live_router_fingerprint(char **fingerprint_out);

/* Port of moc_calendar_compound.independent_questions(prompt).
 * Returns 1 with spec JSON (`questions`, `clauses`), 0 if not a compound
 * calendar request, -1 on error. */
int anpm_calendar_compound_parse(const char *prompt, char **json_out);

/* Format clause answers according to `spec_json` from `anpm_calendar_compound_parse`.
 * `clause_answers_json` may be a JSON array of strings or subtask objects.
 * Returns 1 if all clauses have non-empty answers, 0 if incomplete, -1 on error. */
int anpm_calendar_compound_format(const char *spec_json,
                                  const char *clause_answers_json,
                                  char **answer_out);

/* ----------------------------------------------------------------------------
 * 2. Temperature Conversion Domain (src/temperature_domain.cpp)
 * ---------------------------------------------------------------------------- */

/* Port of moc_temperature.bind(prompt). Returns 1 on match, 0 no-match, -1 error. */
int anpm_temp_bind(const char *prompt, char **json_out);

/* Port of moc_temperature.contract(bindings). Returns 1 ok, -1 error. */
int anpm_temp_contract(const char *skill_json, char **json_out);

/* Port of moc_temperature.compose(bindings). Returns 1 ok, -1 error. */
int anpm_temp_compose(const char *skill_json, char **json_out);

/* Port of moc_temperature.execute(program, bindings, observe).
 * Returns 1 with {"answer","value","numerator","denominator","trace"}, -1 error. */
int anpm_temp_execute(const char *program_json, const char *skill_json,
                      char **json_out);

/* Port of moc_temperature.validate(program, bindings, teacher, observe).
 * Returns 1 with evidence JSON, 0 if rejected, -1 on malformed input / error. */
int anpm_temp_validate(const char *candidate_json, const char *skill_json,
                       const char *ordinary_json, char **evidence_json_out);

/* ----------------------------------------------------------------------------
 * 3. Percentage & Teacher Graph Domain (src/percentage_domain.cpp)
 * ---------------------------------------------------------------------------- */

/* Port of moc_percentage_policy.RATE_MENTION.search(prompt).
 * Returns 1 if prompt mentions a rate/percent, 0 otherwise, -1 if prompt==NULL. */
int anpm_pct_has_rate_mention(const char *prompt);

/* Port of moc_percentage.bind(prompt). Returns 1 on match, 0 no-match, -1 error. */
int anpm_pct_bind(const char *prompt, char **json_out);

/* Port of moc_percentage.bind_part(prompt). Returns 1 on match, 0 no-match, -1 error. */
int anpm_pct_bind_part(const char *prompt, char **json_out);

/* Port of moc_percentage.contract(bindings). Returns 1 ok, -1 error. */
int anpm_pct_contract(const char *skill_json, char **json_out);

/* Port of moc_percentage.compose(bindings). Returns 1 ok, -1 error. */
int anpm_pct_compose(const char *skill_json, char **json_out);

/* Port of moc_percentage.execute(program, bindings, observe).
 * Returns 1 with {"answer","value","numerator","denominator","trace"}, -1 error. */
int anpm_pct_execute(const char *program_json, const char *skill_json,
                     char **json_out);

/* Port of moc_percentage.validate(program, bindings, teacher, observe).
 * Returns 1 with evidence JSON, 0 if rejected, -1 on malformed input / error. */
int anpm_pct_validate(const char *candidate_json, const char *skill_json,
                      const char *ordinary_json, char **evidence_json_out);

/* Port of moc_teacher_graph.compile_teacher(teacher, bindings, observe).
 * Returns 1 with {"graph","evidence","program","trace"}, 0 if rejected, -1 error. */
int anpm_teacher_graph_compile(const char *ordinary_json, const char *skill_json,
                               char **json_out);

/* Port of moc_teacher_graph.execute(graph, bindings, observe).
 * Uses libanpm_arena.so with automatic exact arbitrary-precision fallback.
 * Returns 1 with {"answer","value","numerator","denominator","trace"}, -1 error. */
int anpm_teacher_graph_execute(const char *graph_json, const char *skill_json,
                               char **json_out);

/* ----------------------------------------------------------------------------
 * 4. Public Binding & Runtime (src/public_binding.cpp)
 * ---------------------------------------------------------------------------- */

/* Port of moc_public_binding_runtime.admitted_binding(store, prompt).
 * Returns 1 with bindings JSON, 0 if absent/unmatched/unadmitted, -1 error. */
int anpm_public_binding_admitted(const char *store_path, const char *prompt,
                                 char **json_out);

/* Port of moc_public_binding slot/scope/feature/lexical_features extraction.
 * Returns 1 if features or lexical cues are present, 0 if out of scope
 * (still populates `*json_out` with diagnostic fields), -1 on error. */
int anpm_public_binding_normalize(const char *prompt, char **json_out);

/* Port of moc_public_binding.Router.bind(prompt).
 * `model_json` may be a JSON model object (`{"rules":[...]}` or `{"path":"..."}`)
 * or a direct filesystem path to an `APBR\x02` binary checkpoint.
 * Returns 1 with bindings JSON, 0 if abstained/no-match, -1 error. */
int anpm_public_binding_match(const char *model_json, const char *prompt,
                              char **json_out);

/* Full moc_public_binding.py parity functions: */
int anpm_public_binding_proposal(const char *prompt, const char *public_scalar,
                                 const char *native_run_json, char **json_out);
int anpm_public_binding_challenges(const char *prompt, const char *proposed_json,
                                   char **json_out);
int anpm_public_binding_check_equation(const char *run_json,
                                       const char *bindings_json,
                                       char **json_out);
int anpm_public_binding_qualify(const char *prompt, const char *proposed_json,
                                const char *challenges_json,
                                const char *check_runs_json, char **json_out);
int anpm_public_binding_router_load(const char *bin_path, char **model_json_out);
int anpm_public_binding_router_dump(const char *model_json, const char *bin_path);
int anpm_public_binding_router_learn(const char *model_json,
                                     const char *qualified_json,
                                     char **model_json_out);

/* ----------------------------------------------------------------------------
 * 5. Numeric Desktop Serving, Missing Slot & Clarification
 *    (src/numeric_handler.cpp)
 * ---------------------------------------------------------------------------- */

/* Port of moc_missing_slot.handle / parts / contract.
 * `anpm_missing_slot_handle` returns 1 if served, 0 if no match/not admitted, -1 error. */
int anpm_missing_slot_handle(const char *store_path, const char *prompt,
                             char **json_out);
int anpm_missing_slot_parts(const char *prompt, char **json_out);
int anpm_missing_slot_contract(const char *frame, char **json_out);

/* Port of moc_clarification.percentage_observation / oven_observation /
 * absent_image_reply / try_serve / learn. */
int anpm_clarification_percentage_obs(const char *prompt, char **json_out);
int anpm_clarification_oven_obs(const char *target, const char *image_or_null,
                                const char *lines_json_or_null, char **json_out);
int anpm_clarification_absent_image_reply(const char *answer);
int anpm_clarification_try_serve(const char *store_path, const char *obs_json,
                                 char **json_out);
int anpm_clarification_learn(const char *store_path, const char *obs_json,
                             const char *ordinary_json, char **json_out);

/* Port of moc_numeric_desktop.py & moc_dendrite_numeric.py:
 * `anpm_numeric_bind_and_serve` binds multi-question percentage requests,
 * schedules and evaluates known pathways via libanpm_arena.so (with exact
 * rational fallback), and returns 1 on full/partial serve, 0 if not a numeric
 * pair request or deferred to fallback (populates `*json_out` with reason when
 * deferred), -1 on error. `reference_iso` is optional (may be NULL). */
int anpm_numeric_bind_and_serve(const char *store_path, const char *prompt,
                                const char *reference_iso, char **json_out);
int anpm_numeric_sections(const char *prompt, char **json_out);
int anpm_numeric_bind_parts(const char *store_path, const char *questions_json,
                            char **json_out);
int anpm_numeric_schedule(const char *store_path, const char *parts_json,
                          char **json_out);
int anpm_numeric_evaluate(const char *store_path, const char *questions_json,
                          const char *backend, char **json_out);
int anpm_numeric_evaluate_known(const char *store_path,
                                const char *questions_json,
                                const char *parts_json,
                                const char *numbers_json,
                                const char *backend, char **json_out);
int anpm_numeric_discover_links(const char *store_path, char **json_out);

#ifdef __cplusplus
}
#endif
