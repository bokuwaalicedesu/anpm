#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ============================================================================
 * ANPM Layer 3A — Request Engine, Conversation, Planning, Text Router,
 * Phrase Memory/Learning, Next Concept & Interval Induction C ABI
 * (libanpm_engine.so)
 *
 * Conventions:
 *  - Return  1 on ok / matched / served / accepted / decision produced.
 *  - Return  0 on no-match / abstained / deferred / inapplicable.
 *  - Return -1 on error (inspect thread-local `anpm_engine_last_error()`).
 *  - Every non-NULL heap string returned via `char **` out-parameters must be
 *    released with `anpm_engine_free()`. Out-parameters are initialized to
 *    NULL on entry when non-NULL.
 * ============================================================================ */

const char *anpm_engine_last_error(void);
void anpm_engine_free(void *ptr);

/* Optional teacher / dispatch callback.
 *
 * `req_json` is a JSON object describing the request:
 *   - "kind": "native_control" | "teacher_complete" | "structured" | "worked"
 *             | "phrase_probe" | "teacher_config" | "dispatch"
 *   - "prompt": string
 *   - "messages": array of {"role", "content"} (when applicable)
 *   - "max_tokens": integer or null
 *   - "choices": array of strings or null
 *   - "grammar": string or null
 *   - "response_schema": JSON Schema object or null
 *   - "grounded_evidence": object or null
 *   - "reference": ISO-8601 string or null
 *   - "default_zone": IANA timezone string
 *   - "live_calendar": bool
 *   - "calendar_format": string or null
 *   - "general_text": bool
 *   - "clarification_choice": bool
 *   - "fit_context": bool
 *   - "assistant_prefix": string or null
 *
 * Must return:
 *   1 on success (allocating `*resp_json_out` with malloc/strdup),
 *   0 if unhandled (falls back to built-in C++ transport where applicable),
 *  -1 on error (optionally allocating `*err_out` with malloc/strdup).
 */
typedef int (*anpm_engine_teacher_cb)(void *ctx, const char *req_json,
                                      char **resp_json_out, char **err_out);

/* Optional stage/streaming event callback invoked during `anpm_engine_ask`. */
typedef void (*anpm_engine_event_cb)(void *ctx, const char *event_json);

/* Pluggable request waterfall handler callback registered via
 * `anpm_engine_register_handler`.
 *
 * `req_json` contains:
 *   - "prompt": string
 *   - "reference": ISO-8601 UTC string
 *   - "default_zone": IANA timezone string
 *   - "image": string, object, array, or null
 *   - "grounded": bool
 *   - "general_max_tokens": int or null
 *   - "read_only": bool
 *   - "teacher_blocked": bool
 *   - "run": current partial run JSON object
 *
 * Return codes:
 *   1 = handled (`*run_patch_json_out` contains run fields / stages / admission
 *       to merge and return immediately),
 *   0 = not handled (optional `*run_patch_json_out` may carry diagnostic fields
 *       such as `choice_role_veto` or partial stages),
 *  -1 = handler error (aborts or reports error).
 */
typedef int (*anpm_engine_handler_cb)(void *ctx, const char *store_path,
                                      const char *req_json,
                                      char **run_patch_json_out);

/* Canonical waterfall priority slots matching `moc_client.py:_ask_resident`.
 * External domain libraries (purchase, counting, science) can register at
 * their exact slots without modifying `libanpm_engine.so`. */
enum anpm_engine_priority {
    ANPM_PRIO_RECEIPT_ROLE_CLARIFICATION = 100,
    ANPM_PRIO_MISSING_SLOT               = 110,
    ANPM_PRIO_COUNT_CLARIFICATION_HANDOFF = 120,
    ANPM_PRIO_COUNT_CLARIFICATION        = 130,
    ANPM_PRIO_REPEATED_CHOICES           = 140,
    ANPM_PRIO_PORTABLE_PURCHASE          = 150,
    ANPM_PRIO_LINEAR_FACTOR              = 160,
    ANPM_PRIO_RECEIPT_EQUATION           = 170,
    ANPM_PRIO_PURCHASE_ROLES             = 180,
    ANPM_PRIO_DISCRETE_RELATION          = 190,
    ANPM_PRIO_TWO_PORT_FRAMES            = 200,
    ANPM_PRIO_FIXED_PRICE                = 210,
    ANPM_PRIO_INTERVAL_INDUCTION         = 220,
    ANPM_PRIO_THREE_PORT_INDUCTION       = 230,
    ANPM_PRIO_RATE_ALIAS                 = 240,
    ANPM_PRIO_RATE_COMPOSITION           = 250,
    ANPM_PRIO_EVENT_SCOPE                = 260,
    ANPM_PRIO_ROLE_PROJECTION            = 270,
    ANPM_PRIO_SCALAR_RELATION            = 280,
    ANPM_PRIO_CAPACITY_LESSON            = 290,
    ANPM_PRIO_FOOD_SCIENCE               = 300,
    ANPM_PRIO_GOODS_APPS                 = 310,
    ANPM_PRIO_PART_QUANTITY_RUNTIME      = 320,
    ANPM_PRIO_COUNT_LESSON               = 330,
    ANPM_PRIO_TRANSFER_INFERENCE         = 340,
    ANPM_PRIO_CONDITIONAL_PLAN           = 400,
    ANPM_PRIO_CALENDAR_COMPOUND          = 410,
    ANPM_PRIO_NUMERIC_DESKTOP            = 420,
    ANPM_PRIO_MONEY_COMPOSITION          = 430,
    ANPM_PRIO_RETAIL_LIVE                = 440,
    ANPM_PRIO_GROUNDED_DESKTOP           = 450,
    ANPM_PRIO_CONCEPT_EXPLANATION        = 500
};

/* ----------------------------------------------------------------------------
 * 1. Conversation State, Attachments & Execution Route Classification
 *    (src/conversation.cpp: moc_conversation, moc_attachment,
 *     moc_execution_routes)
 * ---------------------------------------------------------------------------- */

/* Return bounded conversation history messages for `prompt` (JSON array of
 * {"role", "content"}). If `state_json` is NULL or empty, returns the active
 * thread-local foreground history bound strictly to exact `prompt` (matching
 * `moc_conversation.teacher_messages(prompt)`). If `state_json` is provided,
 * formats `_history_for_teacher()` directly from that serialized state.
 * Returns 1 on success, -1 on error. */
int anpm_conversation_teacher_messages(const char *state_json, const char *prompt,
                                       char **json_out);

/* Resolve one conversation turn against serialized `state_json` (NULL or "{}"
 * starts a new conversation), planning declarations/reads/transfers, checking
 * peer-balance and uncertainty guards, rolling back unverified compound steps,
 * and committing verified holdings (`moc_conversation.InventoryConversation.ask`).
 * `options_json` may be NULL or a JSON object with optional fields:
 *   - "attached": bool (default false)
 *   - "save": bool (default false)
 *   - "store_path": string (used if dispatch_cb == NULL)
 *   - "reference": ISO-8601 string or null
 *   - "default_zone": IANA timezone string
 *   - "reset": bool (resets state before turn)
 *   - "action": optional helper ("plan" | "snapshot" | "scene_context" | "remember_render")
 * Returns 1 on success, -1 on error. */
int anpm_conversation_resolve(const char *state_json, const char *prompt,
                              const char *options_json,
                              anpm_engine_teacher_cb dispatch_cb, void *dispatch_ctx,
                              char **result_json_out, char **new_state_json_out);

/* Inspect and validate an attachment file (PNG signature, IHDR dimensions,
 * bounded size, SHA-256 hash, and truncated UI display label matching
 * `moc_attachment.PngAttachment`).
 * Returns 1 if file exists and is a valid PNG, 0 if missing or invalid PNG
 * (diagnostic JSON still written to `*json_out`), -1 on invalid argument. */
int anpm_attachment_inspect(const char *path, char **json_out);

/* Classify execution routes, timing scopes, traces, paired observations,
 * percentage archive recovery, primers, and route groups
 * (`moc_execution_routes.py`).
 * `input_json` may be:
 *   - {"action": "route_label" | "timing_scope" | "trace_label" | "observation"
 *               | "recover_percentage_pairs" | "pair_observations"
 *               | "primers" | "route_groups", ...}
 *   - or a direct arm/trace JSON object (returns {"route_label", "timing_scope",
 *     "trace_label"}).
 * Returns 1 on success, -1 on validation or JSON error. */
int anpm_execution_route_classify(const char *input_json, char **json_out);

/* ----------------------------------------------------------------------------
 * 2. Request Plan, Conditional Plan & Plan Inspector
 *    (src/conditional_plan.cpp: moc_request_plan, moc_conditional_plan,
 *     moc_plan_inspector)
 * ---------------------------------------------------------------------------- */

/* Validate, topologically schedule, and optionally execute a typed acyclic
 * request-local plan (`moc_request_plan.py`).
 * `plan_json`: {"steps": [...], "seeds": {"name": [type, value]},
 *               optional "execute": bool, optional "step_outputs": {...}}.
 * Sentinel `{"__unknown__": true}` represents `UNKNOWN`.
 * Returns 1 on valid plan (writes scheduled order, dependencies, and optional
 * execution values/events to `*json_out`), -1 on cycle/type/duplicate error. */
int anpm_request_plan_parse(const char *plan_json, char **json_out);

/* Bind and execute a bounded read-only oven/shopping conditional or independent
 * two-clause plan (`moc_conditional_plan.handle`).
 * `options_json` may be NULL or a JSON object with:
 *   - "reference": ISO-8601 string or null
 *   - "default_zone": IANA timezone string (default "Asia/Tokyo")
 *   - "image": path string, OCR lines array, or image object (or null)
 *   - "next_concept_model": optional model path override
 *   - "read_only": bool (default false)
 *   - "action": optional helper ("bind" | "resolve_port")
 * Returns 1 if handled (served, clarification, hybrid, fallback, or error),
 * 0 if prompt does not bind to a conditional/independent plan (`*json_out = NULL`),
 * -1 on invalid arguments or error. */
int anpm_conditional_plan_handle(const char *store_path, const char *prompt,
                                 const char *options_json,
                                 anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                                 char **json_out);

/* Project measured request planner or sleep-selection reports/rows/steps into
 * structured inspection views (`moc_plan_inspector.py`).
 * `input_json`: {"action": "planner_row" | "planner_step_fields" | "step_result"
 *                          | "load_planner" | "load_sleep" | "pretty_value", ...}
 *               or a direct planner report / row object.
 * Returns 1 on success, -1 on error. */
int anpm_plan_inspect(const char *input_json, char **json_out);

/* ----------------------------------------------------------------------------
 * 3. Learned Text Router (src/router_text.cpp: moc_router_text + ARTR1 reader)
 * ---------------------------------------------------------------------------- */

/* Split an introductory polite framing prefix from an inner request
 * (`moc_router_text.frame`).
 * Returns 1 with {"prefix": <lowercased>, "core": <inner>}, 0 if unframed
 * (`*json_out = NULL`), -1 on error. */
int anpm_router_text_frame(const char *prompt, char **json_out);

/* Serve a framed request using a verified `intro` rule from the store's active
 * `ARTR1` binary plist router bank (`router-teaching-v1/model.bin`) and a
 * read-only teacher-blocked local preview (`moc_router_text.serve`).
 * `store_path` may be a store directory path or a JSON object
 * `{"store": "...", "model": {...}}` for explicit rule sets.
 * Returns 1 with {"run": {...}, "proof": {...}}, 0 if not served (`*json_out = NULL`),
 * -1 on error. */
int anpm_router_text_serve(const char *store_path, const char *prompt,
                           const char *reference_iso, const char *default_zone,
                           char **json_out);

/* Score a prompt against verified `nomination` rules using bounded two-token
 * shingle Jaccard similarity (`moc_router_text.nomination`).
 * `rules_or_store_json` may be a JSON array of rule objects, a model object
 * `{"rules": [...]}`, or a store directory path string.
 * Returns 1 with {"domain", "score", "authority": "candidate only"},
 * 0 if abstained (`*json_out = NULL`), -1 on error. */
int anpm_router_text_nomination(const char *prompt, const char *rules_or_store_json,
                                char **json_out);

/* ----------------------------------------------------------------------------
 * 4. Phrase Memory, Phrase Learning & Phrase Probing
 *    (src/phrase_memory.cpp: moc_phrase_memory, moc_phrase_learning,
 *     moc_phrase_probe)
 * ---------------------------------------------------------------------------- */

/* Look up `(context_key, cue)` in `<store>/phrase-lessons-v1/bindings.bin`
 * without creating directories or opening audit receipts
 * (`moc_phrase_memory.lookup`).
 * Returns 1 if admitted (`*json_out` = {"matched": true, "label", "comparison",
 * "key", "status": "known"}), 0 if rejected/unseen/corrupt (`*json_out` =
 * {"matched": false, "label": null, "key", "status": "rejected"|"unseen"}),
 * -1 on invalid arguments. */
int anpm_phrase_memory_match(const char *store_path, const char *context_key,
                             const char *cue, char **json_out);

/* Durably save, enqueue, or query phrase-memory records and stats under
 * `index.lock` with atomic `bindings.bin` publication (`ANPMphr1`) and SHA-256
 * receipt proofs (`moc_phrase_memory.py`).
 * `req_json` supports:
 *   - "action": "publish" (default) | "enqueue" | "receipt" | "stats"
 *   - "context", "cue", "label" ("GT"|"GE"|"LT"|"LE"|null), "observation",
 *     "qualification".
 * Returns 1 on success, 0 if receipt not found, -1 on conflict/validation/IO error. */
int anpm_phrase_memory_save(const char *store_path, const char *req_json,
                            char **json_out);

/* Run phrase-learning candidate matching, store lookup, visible branch-witness
 * verification, boundary probe-panel generation/parsing, or full qualification
 * (`moc_phrase_learning.py`).
 * `req_json` supports "action": "candidate" | "lookup" | "branch_witness"
 *   | "probe_rows" | "parse_probe" | "qualify" | "observe_fallback".
 * Returns 1 on match/decision/success, 0 on no-match/abstention, -1 on error. */
int anpm_phrase_learn(const char *store_path, const char *req_json,
                      anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                      char **json_out);

/* Execute one phrase qualification control probe via `teacher_cb` (when
 * non-NULL) or `anpm_native_ask` (`libanpm_transport.so`) with RAM headroom
 * checks (`moc_phrase_probe.ask_control`).
 * Returns 1 on success with native completion JSON in `*json_out`, -1 on error. */
int anpm_phrase_probe(const char *prompt, const char *system_prompt,
                      anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                      char **json_out);

/* ----------------------------------------------------------------------------
 * 5. Next-Concept Comparison Scorer & Ridge Learner
 *    (src/next_concept.cpp: moc_next_concept, pure C++20, zero numpy)
 * ---------------------------------------------------------------------------- */

/* Score, nominate, frame-bind, or fit a quantized int8 comparison-cue model
 * (`anpm-comparison-cues-v1`, RFC 7693 BLAKE2s-4 feature hashing, dual ridge
 * least squares in pure C++20).
 * `req_json` supports:
 *   - Default / "action": "nominate": {"prompt": "...", "model_path": "..." | "model": {...}}
 *     Returns 1 if accepted, 0 if abstained (full nomination JSON always written).
 *   - "action": "fit": {"examples": [...]}
 *     Returns 1 with {"model": {...}, "model_file": "<canonical json>\n"}.
 *   - "action": "frame": {"prompt": "..."}
 *     Returns 1 with {"binding": {...}, "cue": "..."}, 0 if unbound.
 *   - "action": "score": {"cue": "...", "model_path": "..." | "model": {...}}
 *     Returns 1 with {"normalized_cue", "strict", "scores", "label", "margin"}.
 * Returns -1 on invalid request or error. */
int anpm_next_concept_rank(const char *req_json, char **json_out);

/* ----------------------------------------------------------------------------
 * 6. Interval Binding & Duration Induction
 *    (src/interval_induction.cpp: moc_interval_binding, moc_interval_induction)
 * ---------------------------------------------------------------------------- */

/* Serve a three-duration remainder prompt via admitted `duration_roles` and
 * `two_period_remainder` checkpoints (`moc_interval_induction.handle`).
 * Returns 1 with served run JSON, 0 if unmatched or unadmitted (`*json_out = NULL`),
 * -1 on error. */
int anpm_interval_serve(const char *store_path, const char *prompt, char **json_out);

/* Qualify and admit a new complete or elliptical-unit duration binding to an
 * existing `two_period_remainder` numerical graph (`moc_interval_binding.reuse`
 * + `same_unit_proof`).
 * `req_json`: item object (or {"item": {...}, "guess": "..."}).
 * Returns 1 with decision JSON ("admitted"|"withheld"), 0 if inapplicable
 * (`*json_out = NULL`), -1 on error. */
int anpm_interval_bind_qualify(const char *store_path, const char *req_json,
                               anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                               char **json_out);

/* Qualify and admit a lifted teacher additive duration equation and optional
 * verified phrasing variants (`moc_interval_induction.qualify`), delegating
 * automatically to `moc_interval_binding.reuse` when the shared numerical graph
 * is already admitted.
 * Also supports helper actions via `req_json["action"]`: "frame", "shape",
 * "literal", "substitute", "apply", "supported_code", "worked".
 * Returns 1 with decision/result JSON, 0 if inapplicable, -1 on error. */
int anpm_interval_induction_qualify(const char *store_path, const char *req_json,
                                    anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                                    char **json_out);

/* ----------------------------------------------------------------------------
 * 7. Top-Level Request Engine & Plugin Handler Registration
 *    (src/request_engine.cpp: moc_client.py full waterfall)
 * ---------------------------------------------------------------------------- */

/* Register (or replace) a plugin request handler in the `_ask_resident`
 * waterfall ordered by ascending `priority` (see `anpm_engine_priority`).
 * Pass `cb == NULL` to unregister `name`.
 * Returns 1 on registration/removal, 0 if unregistering an absent name,
 * -1 on invalid arguments. */
int anpm_engine_register_handler(const char *name, int priority,
                                 anpm_engine_handler_cb cb, void *ctx);

/* Execute the complete ANPM request waterfall (`moc_client.ask_moc` +
 * `_ask_resident` + `native_control` + stage/admission recording + teacher
 * fallback + offline/read-only controls).
 * `options_json` may be NULL or a JSON object with optional fields:
 *   - "instant": ISO-8601 string with timezone offset (or null)
 *   - "desktop_clock": ISO-8601 string with timezone offset (or null)
 *   - "default_zone": IANA timezone string (default "Asia/Tokyo")
 *   - "save": bool (default false)
 *   - "history_path": optional override for moc-runs.jsonl
 *   - "grounded": bool (default false)
 *   - "image": path string, OCR array, image object, or null
 *   - "general_max_tokens": positive int or null
 *   - "scene_spec": scene specification object or null
 *   - "conversation": serialized conversation state object or null
 *   - "teacher_blocked": bool (default false; blocks any teacher call)
 *   - "offline": bool (alias for teacher_blocked)
 *   - "read_only": bool (default false; never mutates store or history)
 *   - "sqlite_path": optional legacy SQLite admissions path
 *   - "next_concept_model": optional path override
 *   - "no_sleep_generations": bool (default false)
 * Returns 1 on completed request (inspect `run["route"]` / `run["accepted"]`),
 * -1 on invalid input (invalid prompt, timezone, conflicting clocks, etc.). */
int anpm_engine_ask(const char *store_path, const char *prompt,
                    const char *options_json,
                    anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                    anpm_engine_event_cb event_cb, void *event_ctx,
                    char **run_json_out);

#ifdef __cplusplus
}
#endif
