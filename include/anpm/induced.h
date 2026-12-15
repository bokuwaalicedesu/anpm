#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ============================================================================
 * ANPM Layer 4B-1 Induced Programs & Choice Roles C ABI (libanpm_induced.so)
 *
 * Conventions:
 *  - Return  1 on success / match / true.
 *  - Return  0 on no-match / false / deferred (check *json_out where noted for
 *              structured veto or deferral payloads).
 *  - Return -1 on error (inspect anpm_induced_last_error() and
 *              anpm_induced_last_errno()).
 *  - Every non-NULL heap string returned via `char **` out-parameters must be
 *    released with `anpm_induced_free()`.
 * ============================================================================ */

/* Thread-local error diagnostics and heap-free helper. */
const char *anpm_induced_last_error(void);
int anpm_induced_last_errno(void);
void anpm_induced_free(void *ptr);

/* Teacher callback for induced discovery, choice clauses, choice role teaching,
 * and repeated-choices qualification.
 *  - `messages_json`: JSON array of {"role", "content"} objects.
 *  - `schema_json`:   JSON Schema object string, or NULL when unstructured.
 *  - `max_tokens`:    token budget.
 *  - Must allocate `*receipt_json_out` via malloc() (freed with free()).
 *  - Return codes (matching anpm_teacher_complete):
 *      1  = success (`*receipt_json_out` contains receipt JSON),
 *     -2  = IncompleteStructuredResponse (`*receipt_json_out` contains partial
 *           receipt JSON for budget-doubling retry in role probes),
 *      0 / -1 = error (optional `*receipt_json_out` error string).
 * When `teacher_cb == NULL`, libanpm_induced calls `anpm_teacher_complete()`
 * from libanpm_transport.so directly. */
typedef int (*anpm_induced_teacher_cb)(const char *messages_json,
                                       const char *schema_json,
                                       int max_tokens,
                                       void *ctx,
                                       char **receipt_json_out);

/* ----------------------------------------------------------------------------
 * 1. Induced Programs, Scope, Naming, Grounding & Routing
 *    (src/induced_programs.cpp: moc_induced_program, moc_induced_scope,
 *     moc_induced_naming, moc_induced_grounding, moc_induced_route)
 * ---------------------------------------------------------------------------- */

/* Return 1 if `item` contains any alias of an active quantity-output induced
 * record in `store_path`, 0 if not, -1 on error. */
int anpm_induced_contains_quantity_unit(const char *store_path, const char *item);

/* Bind quantity or item-priced purchase language (moc_induced_route.bind).
 * Returns 1 and writes {"count", "alias", "cents"} (cents is int or null)
 * to `*json_out`, 0 (`*json_out = NULL`) if unbound, -1 on error. */
int anpm_induced_bind(const char *prompt, char **json_out);

/* Bind standalone quantity-only question (moc_induced_route.count_mention).
 * Returns 1 and writes {"count", "alias"} to `*json_out`, 0 if unbound, -1 on error. */
int anpm_induced_count_mention(const char *prompt, char **json_out);

/* Route a bound CountRequest (JSON `{"count", "alias", "cents": int|null}`)
 * against active induced records and verified goods components in `store_path`.
 * Writes full answer/deferral JSON (`status`, `answer`, `outputs`, `pathways`,
 * `connections`, `teacher_calls`, optional `reason`) to `*json_out`.
 * Returns 1 if status == "answered", 0 if status == "deferred", -1 on error. */
int anpm_induced_route(const char *store_path, const char *request_json,
                       char **json_out);

/* Evaluate a packed induced program (moc_induced_program.evaluate) at `x`.
 * `program_json` may be a JSON hex string (`"12013f..."`), a JSON byte array
 * (`[18, 1, ...]`), a JSON `[source_id, hex]` pair, a JSON object containing
 * `"program"` / `"program_hex"`, or a raw hex string.
 * Writes `{"value": <int64>, "description": {...}}` to `*json_out`.
 * Returns 1 on success, -1 on error. */
int anpm_induced_eval_program(const char *program_json, int64_t x,
                              char **json_out);

/* Decode packed induced program metadata (moc_induced_program.describe).
 * Writes `{"operation", "minimum", "maximum", "factor", "offset"}` to `*json_out`.
 * Returns 1 on success, -1 on error. */
int anpm_induced_describe_program(const char *program_json, char **json_out);

/* Synthesize a bounded induced program (moc_induced_program.synthesize).
 * `req_json`: `{"demonstrations": [...], "challenges": [...], "minimum": int, "maximum": int}`.
 * On success returns 1 and writes `{"program_hex", "program": describe(...), "stats": {...}}`.
 * On InductionError returns 0 and writes `{"error": ..., "stats": {...}}` (and sets last_error).
 * On invalid request syntax returns -1. */
int anpm_induced_synthesize(const char *req_json, char **json_out);

/* Validate clause-local count scope (moc_induced_scope.validate_scope).
 * `once_per_order_quote` may be NULL or "" when absent.
 * Returns 1 if valid, 0 if rejected (reason in anpm_induced_last_error()), -1 on NULL args. */
int anpm_induced_validate_scope(const char *lesson, const char *per_unit_quote,
                                const char *once_per_order_quote);

/* Identify explicitly linguistic "one" spans (moc_induced_naming.naming_ones).
 * `req_json`: `{"source", "operational_quote", "order_quote", "singular", "aliases"}`.
 * Writes JSON array of span receipt objects to `*json_out`. Returns 1 or -1. */
int anpm_induced_naming_ones(const char *req_json, char **json_out);

/* Source-grounded verification (moc_induced_grounding.check_source).
 * `req_json`: `{"lesson", "audit": {"rule", "per_unit_quote", "once_per_order_quote"},
 *               "program": <hex|bytes>, "domain": [lo, hi],
 *               optional "singular": str|null, optional "aliases": [...]}`.
 * Returns 1 and writes check receipt JSON to `*json_out`, 0 on verification failure
 * (reason in anpm_induced_last_error()), -1 on malformed request. */
int anpm_induced_check_source(const char *req_json, char **json_out);

/* ----------------------------------------------------------------------------
 * 2. Induced Teaching & Offline Evidence Transfer
 *    (src/induced_teaching.cpp: moc_induced_teaching, moc_induced_transfer)
 * ---------------------------------------------------------------------------- */

/* List all active, verified induced records in `store_path` as a JSON array.
 * Each element includes `id`, `program` (hex string), `aliases`, `contract`,
 * `domain`, `source_id`, `code_sha256`, `input_port`, `output_port`, `lesson_id`,
 * `verification`. Returns 1 on success, -1 on error. */
int anpm_induced_active_records(const char *store_path, char **json_out);

/* Query discovery job status (`admitted`, `withheld`, `pending`, or `unknown`).
 * Writes status JSON to `*json_out`. Returns 1 on success, -1 on error. */
int anpm_induced_discovery_status(const char *store_path, const char *lesson_id,
                                  char **json_out);

/* Run full source-grounded example-induction discovery (moc_induced_teaching.discover).
 * `lesson_json` may be a JSON object `{"lesson": "...", optional "teacher_identity": {...}}`,
 * a JSON string `"..."`, or plain lesson text.
 * Writes result JSON (`status`: "admitted" | "withheld", ...) to `*json_out`.
 * Returns 1 on completed decision (admitted or withheld), -1 on error. */
int anpm_induced_discover(const char *store_path, const char *lesson_id,
                          const char *lesson_json,
                          anpm_induced_teacher_cb teacher_cb, void *ctx,
                          char **json_out);

/* Export verified evidence packet for an admitted discovery lesson
 * (moc_induced_transfer.export_evidence). Writes packet JSON to `*json_out`.
 * Returns 1 on success, -1 on error. */
int anpm_induced_export_evidence(const char *store_path, const char *lesson_id,
                                 char **json_out);

/* Independently verify and import an evidence packet into `store_path`
 * without calling any teacher (moc_induced_transfer.import_evidence).
 * Writes admitted result JSON to `*json_out`. Returns 1 on success, -1 on error. */
int anpm_induced_import_evidence(const char *store_path,
                                 const char *evidence_json, char **json_out);

/* ----------------------------------------------------------------------------
 * 3. Choice Clauses, Choice Role Forms, Choice Role Teaching & Repeated Choices
 *    (src/choice_roles.cpp: moc_choice_clauses, moc_choice_role_forms,
 *     moc_choice_role_teaching, moc_repeated_choices)
 * ---------------------------------------------------------------------------- */

/* Split and parse a 3-clause ordered-choice source shape (moc_choice_clauses.source_shape).
 * Returns 1 and writes `{"parts": [s0, s1, s2], "choices": int, "slots": int, "contract": {...}}`
 * to `*json_out` if the prompt has a valid separable source shape; 0 (`*json_out = NULL`)
 * if not; -1 on error. */
int anpm_choice_clauses_parse(const char *prompt, char **json_out);

/* Raw clause splitter (moc_choice_clauses.split). Writes JSON array of strings to `*json_out`.
 * Returns 1 on success, -1 on error. */
int anpm_choice_clauses_split(const char *prompt, char **json_out);

/* Compile clause family binary program (moc_choice_clauses.compile_family).
 * `req_json`: `{"parts": [...], "choices": int, "slots": int, "alternatives": {"0": "...", "1": "..."}}`.
 * Writes `{"format", "program_hex", "bytes"}` to `*json_out`. Returns 1 or -1. */
int anpm_choice_clauses_compile(const char *req_json, char **json_out);

/* Bind a prompt against admitted choice-clause families (moc_choice_clauses.bind_family).
 * Returns 1 and writes `{"choices": int, "slots": int, "binding": {...}}` on match,
 * 0 (`*json_out = NULL`) on no-match, -1 on error. */
int anpm_choice_clauses_bind(const char *store_path, const char *prompt,
                             char **json_out);

/* Teach verified clause alternatives (moc_choice_clauses.teach).
 * `item_json`: review item object (`prompt`, `teacher_id`, `teacher_finish`, `teacher_answer`, ...).
 * Writes decision JSON to `*json_out`. Returns 1 on success, -1 on error. */
int anpm_choice_clauses_teach(const char *store_path, const char *item_json,
                              anpm_induced_teacher_cb teacher_cb, void *ctx,
                              char **json_out);

/* Extract bounded cardinal spans with codepoint offsets (moc_choice_role_forms.number_spans).
 * Writes JSON array of `{"start", "end", "text", "value"}` to `*json_out`. Returns 1 or -1. */
int anpm_choice_role_number_spans(const char *prompt, char **json_out);

/* Admit a teacher-qualified choice-role form (moc_choice_role_forms.admit_form).
 * `req_json`: `{"prompt", "choices_span", "slots_span", "evidence"}`.
 * Writes admission receipt JSON to `*json_out`. Returns 1 on success, -1 on error. */
int anpm_choice_role_forms_admit(const char *store_path, const char *req_json,
                                 char **json_out);

/* Resolve a prompt against persisted choice-role forms (moc_choice_role_forms.resolve_form).
 * Return codes:
 *   1 = matched (`*json_out` = `{"matched": true, "choices": int, "slots": int, "binding": {...}}`),
 *   0 = vetoed (`*json_out` = `{"matched": false, "choice_role_veto": {...}}`)
 *       OR no matching form (`*json_out = NULL`),
 *  -1 = error. */
int anpm_choice_role_forms_match(const char *store_path, const char *prompt,
                                 char **json_out);

/* Run full choice-role teaching pipeline (moc_choice_role_teaching.teach).
 * `req_json`: either an item object directly, or `{"item": {...}, optional "guess": "basic_math"}`.
 * Writes decision JSON to `*json_out`, or returns 0 (`*json_out = NULL`) when ineligible/skipped.
 * Returns 1 on decision produced (admitted/verified/withheld), 0 when ineligible, -1 on error. */
int anpm_choice_role_teach(const char *store_path, const char *req_json,
                           anpm_induced_teacher_cb teacher_cb, void *ctx,
                           char **json_out);

/* Run structured worker probe with automatic 2x budget retry on incomplete
 * structured responses (moc_choice_role_teaching.complete_worker_probe).
 * `packet_json`: `{"messages": [...], "schema": {...}|null, "budget": int}`.
 * Writes probe result JSON to `*json_out`. Returns 1 on success, -1 on error. */
int anpm_choice_role_probe(const char *packet_json,
                           anpm_induced_teacher_cb teacher_cb, void *ctx,
                           char **json_out);

/* Check whether an observed item is compatible with choice-role teaching
 * (moc_choice_role_teaching.compatible). Returns 1 if compatible, 0 if not, -1 on error. */
int anpm_choice_role_compatible(const char *item_json);

/* Extract terse visible count from a teacher answer (moc_choice_role_teaching.visible_count).
 * Returns 1 and writes `{"value": "<decimal>"}` (plus `"int"` when fits uint64) to `*json_out`,
 * 0 (`*json_out = NULL`) if none, -1 on error. */
int anpm_choice_role_visible_count(const char *text, char **json_out);

/* Recover validated intervention values (`symbolic == 0`: recover_validated_values)
 * or symbolic variable-role scope (`symbolic != 0`: recover_symbolic_scope).
 * Returns 1 and writes recovery JSON to `*json_out`, 0 (`*json_out = NULL`) if nothing
 * to recover, -1 on error. */
int anpm_choice_role_recover(const char *store_path, const char *row_json,
                             int symbolic, anpm_induced_teacher_cb teacher_cb,
                             void *ctx, char **json_out);

/* Bind strict ordered-independent-choices prompt (moc_repeated_choices.bind).
 * Returns 1 and writes `{"choices": int, "slots": int}` to `*json_out`, 0 if unbound, -1 on error. */
int anpm_repeated_choices_bind(const char *prompt, char **json_out);

/* Extract unambiguous integer conclusion from a teacher answer (moc_repeated_choices.conclusion).
 * Returns 1 and writes `{"value": "<decimal>"}` to `*json_out`, 0 if none, -1 on error. */
int anpm_repeated_choices_conclusion(const char *answer, char **json_out);

/* Qualify and admit the ordered-independent-choices graph (moc_repeated_choices.qualify).
 * `req_json`: item object (or `{"item": {...}, optional "guess": "basic_math"}`).
 * Writes decision JSON to `*json_out`. Returns 1 on decision, 0 if inapplicable, -1 on error. */
int anpm_repeated_choices_qualify(const char *store_path, const char *req_json,
                                  anpm_induced_teacher_cb teacher_cb, void *ctx,
                                  char **json_out);

/* Serve a repeated-choices prompt (exact moc_repeated_choices.handle parity):
 * checks learned choice-role forms (with authoritative `choice_role_veto`
 * reporting), strict `bind()`, and learned choice clauses (`bind_family()`),
 * then executes the verified DAG.
 * Return codes:
 *   1 = answered (`*json_out` = full `run` object with `route: "moc"`, `accepted: true`,
 *       `answer`, `bindings`, `program`, `compiled_graph`, `contract_id`, `stages`,
 *       optional `router_binding`),
 *   0 = deferred/unmatched; if vetoed by a choice-role guard, `*json_out` is NON-NULL
 *       and contains `{"handled": false, "choice_role_veto": {...}, "stages": [...]}`;
 *       if plainly unmatched, `*json_out` is NULL,
 *  -1 = error. */
int anpm_repeated_choices_serve(const char *store_path, const char *prompt,
                                char **json_out);

#ifdef __cplusplus
}
#endif
