#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ============================================================================
 * ANPM Layer 1A Transport C ABI (libanpm_transport.so)
 *
 * Conventions:
 *  - Return 1 on success / true / valid (unless otherwise noted below).
 *  - Return 0 on false / not-found / no-issue where documented.
 *  - Return -1 on error (see anpm_transport_last_error() and
 *    anpm_transport_last_errno()).
 *  - Return -2 from anpm_teacher_complete() specifically for an
 *    IncompleteStructuredResponse (filling *incomplete_receipt_out).
 *  - Every non-NULL heap string returned via `char **` out-parameters must be
 *    released with `anpm_transport_free()`.
 * ============================================================================ */

const char *anpm_transport_last_error(void);
int anpm_transport_last_errno(void);
void anpm_transport_free(void *ptr);

/* ----------------------------------------------------------------------------
 * 1. Strict JSON & HTTP(S) Teacher (moc_teacher_http.py parity)
 * ---------------------------------------------------------------------------- */

/* Strictly parse `raw[0..len)` according to RFC 8259:
 *  - rejects invalid UTF-8 and unpaired UTF-16 surrogates,
 *  - rejects duplicate object keys at every nesting depth,
 *  - rejects NaN/Infinity/-Infinity and out-of-range numbers,
 *  - enforces a strict recursion depth limit.
 * On success returns 1 and writes compact UTF-8 JSON into `*json_out`.
 * On error returns -1. */
int anpm_http_strict_json(const char *raw, size_t len, char **json_out);

/* Read and validate HTTP teacher configuration from environment variables:
 *   ANPM_TEACHER_URL, ANPM_TEACHER_MODEL, ANPM_TEACHER_TIMEOUT_S,
 *   ANPM_TEACHER_HTTP_STRUCTURED, ANPM_TEACHER_HTTP_GRAMMAR,
 *   ANPM_TEACHER_REVISION.
 * Enforces loopback-only for http://, rejects credentials/query/fragment/control
 * characters, and computes the exact `endpoint_sha256` identity.
 * On success returns 1 and writes JSON config object (including `identity`) to
 * `*json_out`. On error returns -1. */
int anpm_teacher_http_config(char **json_out);

/* Execute a bounded, non-streaming HTTP(S) chat completion POST without
 * redirects or proxies, bounded by a whole-operation deadline.
 * `req_json` is a JSON object with:
 *   - "messages": array of {"role": "...", "content": "..."} (required)
 *   - "max_tokens": integer (required)
 *   - "choices": optional array of strings
 *   - "grammar": optional string or null
 *   - "response_schema": optional JSON Schema object or null
 * On success returns 1 and writes the validated completion JSON to
 * `*resp_json_out`. On error returns -1. */
int anpm_teacher_http_complete(const char *req_json, char **resp_json_out);

/* ----------------------------------------------------------------------------
 * 2. Native Inkling Client (path_native_client.py parity)
 * ---------------------------------------------------------------------------- */

/* Callback invoked on the calling thread for each native-events.jsonl event
 * matching the active request_id during `anpm_native_ask()`. */
typedef void (*anpm_native_event_cb)(void *ctx, const char *event_json);

/* Load durable native runs from `history_path` under shared flock(LOCK_SH).
 * If `history_path` is NULL or empty, uses ANPM_HISTORY or
 * `${XDG_STATE_HOME:-$HOME/.local/state}/anpm/desktop-runs.jsonl`.
 * Returns 1 and writes a JSON array to `*json_out` ("[]" if file absent). */
int anpm_native_load_runs(const char *history_path, char **json_out);

/* Atomically append one run JSON line to `history_path` under flock(LOCK_EX)
 * followed by fsync(). Returns 1 on success, -1 on error. */
int anpm_native_save_run(const char *history_path, const char *run_json);

/* Query `/props`, `/apply-template`, and `/tokenize` on the native server to
 * compute `available = n_ctx - prompt_tokens - 8` and update `body["max_tokens"]`
 * and the budget receipt.
 * If `base_url` is NULL or empty, uses ANPM_NATIVE_URL or "http://127.0.0.1:18769".
 * If `receipt_json` is NULL or empty, defaults to `{"requested": null}`.
 * Returns 1 on success (populating `*body_out` and `*receipt_out` if non-NULL),
 * or -1 on error. */
int anpm_native_fit_budget(const char *base_url, const char *body_json,
                           const char *receipt_json, char **body_out,
                           char **receipt_out);

/* Full `path_native_client.ask()` implementation.
 * `req_json` is a JSON object with:
 *   - "prompt": nonempty string (required)
 *   - "namespace": optional string (default "default")
 *   - "mode": optional string (default "control")
 *   - "base_url": optional string or null
 *   - "messages": optional array or null
 *   - "save": optional bool (default true)
 *   - "pieces": optional bool (default true)
 *   - "chat_kwargs": optional object or null
 *   - "max_tokens": optional int or null (default 256; explicit null fits context)
 *   - "output_grammar": optional string or null
 *   - "fit_context": optional bool (default false)
 *   - "assistant_prefix": optional nonempty string (continue_visible_answer)
 *   - "budget_ceiling": optional positive int or null (fit_completion_to_context)
 *   - "events_path": optional string override for native-events.jsonl
 *   - "history_path": optional string override for desktop-runs.jsonl
 * When `on_event != NULL`, tails native-events.jsonl concurrently while the
 * HTTP request is in flight. Returns 1 on success, -1 on error. */
int anpm_native_ask(const char *req_json, anpm_native_event_cb on_event,
                    void *ctx, char **run_json_out);

/* ----------------------------------------------------------------------------
 * 3. Connected Teacher & Local JSON Schema Draft 2020-12 Validator
 *    (moc_connected_teacher.py parity)
 * ---------------------------------------------------------------------------- */

/* Callback for custom plugin teacher adapters (when ANPM_TEACHER_ADAPTER is
 * neither "native" nor "http").
 * `call_json` contains {"messages":..., "max_tokens":..., "choices":..., "grammar":...}.
 * Must return 1 on success with `*result_json_out` allocated via malloc/strdup,
 * or -1 on failure (optionally setting `*err_out` allocated via malloc/strdup). */
typedef int (*anpm_plugin_teacher_cb)(void *ctx, const char *adapter,
                                      const char *call_json,
                                      char **result_json_out, char **err_out);

/* Return public teacher identity JSON for current ANPM_TEACHER_ADAPTER. */
int anpm_teacher_configuration(char **json_out);

/* Return capability descriptor JSON for current ANPM_TEACHER_ADAPTER. */
int anpm_teacher_capabilities(char **json_out);

/* Verify teacher usage/position counts on a completion receipt JSON.
 * Returns 1 if valid, 0 if invalid, -1 on malformed JSON or NULL input. */
int anpm_teacher_valid_meter(const char *result_json);

/* Validate `value_json` against a local-only JSON Schema Draft 2020-12 object.
 * Rejects non-local `$ref`/`$dynamicRef`/`$id`, schemas > 32768 serialized
 * bytes, invalid metaschema definitions, and non-finite JSON values.
 * Returns:
 *   1 if value satisfies schema,
 *   0 if schema and JSON are valid but value fails schema validation
 *     (also sets anpm_transport_last_error()),
 *  -1 on invalid schema, disallowed reference, oversized schema, or invalid JSON. */
int anpm_teacher_validate_structured(const char *value_json,
                                     const char *schema_json);

/* Generate the native GBNF grammar for `schema_json` matching
 * `moc_connected_teacher._native_grammar()`.
 * If `gbnf_path` is NULL or empty, uses the built-in moc_teacher_json.gbnf.
 * Returns 1 on success, -1 on error. */
int anpm_teacher_native_grammar(const char *schema_json, const char *gbnf_path,
                                char **grammar_out);

/* Full `moc_connected_teacher._complete()` implementation.
 * `req_json` is a JSON object with:
 *   - "messages": array of {"role", "content"}
 *   - "max_tokens": optional int or null (default 512, must be 1..131072)
 *   - "choices": optional array of distinct nonempty strings
 *   - "grammar": optional string or null
 *   - "response_schema": optional JSON Schema object or null
 *   - "expected_teacher": optional [adapter, model] pair (LESSON_TEACHER check)
 *   - "require_messages": optional bool (true for request_teacher())
 *   - "gbnf_path": optional string path to moc_teacher_json.gbnf
 * Returns:
 *   1 on success (`*resp_json_out` populated),
 *  -2 on IncompleteStructuredResponse (`*incomplete_receipt_out` populated),
 *  -1 on error. */
int anpm_teacher_complete(const char *req_json,
                          anpm_plugin_teacher_cb plugin_cb, void *ctx,
                          char **resp_json_out, char **incomplete_receipt_out);

/* ----------------------------------------------------------------------------
 * 4. RAM-Guarded Training Supervisor (moc_training_supervisor.py parity)
 * ---------------------------------------------------------------------------- */

/* Optional headroom sampler callback for deterministic testing.
 * Matches `anpm_ram_require_headroom()` return codes:
 *   1 = headroom ok (`*out_json` = snapshot JSON, malloc'd),
 *   0 = headroom breached (`*out_json` = {"message":..., "snapshot":...}, malloc'd),
 *  -1 = measurement failure (optional `*out_json` = error text, malloc'd). */
typedef int (*anpm_headroom_sample_cb)(void *ctx, char **out_json);

/* Run command `argv[0..argc)` in its own session/process group while checking
 * physical RAM headroom (10% floor via libanpm_store's anpm_ram_require_headroom)
 * before launch and every `interval_s` seconds. On low memory, terminates the
 * process group (SIGTERM -> 2s -> SIGKILL), records exit code 75, and atomically
 * writes the JSON report if `report_path` is non-NULL and non-empty.
 * Returns 1 on completed supervision (inspect `*exit_code_out` for 0, child exit
 * code, or 75), or -1 on invalid arguments or OS launch/report failure. */
int anpm_supervise_command(const char *const *argv, size_t argc,
                           const char *report_path, double interval_s,
                           int *exit_code_out, char **report_json_out);

/* Extended supervisor entry point allowing explicit floor_percent, WSL host
 * probe flag, and optional test headroom sampler hook. */
int anpm_supervise_command_ex(const char *const *argv, size_t argc,
                              const char *report_path, double interval_s,
                              int floor_percent, int include_wsl_host,
                              anpm_headroom_sample_cb sample_cb, void *ctx,
                              int *exit_code_out, char **report_json_out);

/* ----------------------------------------------------------------------------
 * 5. Unanswered Diagnostics (moc_router_unanswered.py parity)
 * ---------------------------------------------------------------------------- */

/* Inspect a native/teacher completion receipt JSON.
 * Returns:
 *   0 if complete and valid (no issue; `*issue_out` set to NULL),
 *   1 if invalid (`*issue_out` populated with the diagnostic issue message),
 *  -1 on NULL pointer or unparseable JSON syntax. */
int anpm_unanswered_completion_issue(const char *native_json, char **issue_out);

/* Record a deduplicated unanswered fallback diagnostic under
 * `<store>/router-teaching-v1/unanswered/<sha256>.json` while holding
 * `mail.lock`, honoring the router teaching policy (ANPM_ROUTER_TEACHING).
 * `req_json` is a JSON object with:
 *   - "prompt": nonempty string
 *   - "request_id": nonempty string (<= 256 chars after strip)
 *   - "reason": optional string or null
 *   - "kind": optional "request" (default) or "scene"
 *   - "image_present": optional bool (default false)
 * Returns 1 on success (`*resp_json_out` contains decision JSON), -1 on error. */
int anpm_unanswered_enqueue(const char *store_path, const char *req_json,
                            char **resp_json_out);

#ifdef __cplusplus
}
#endif
