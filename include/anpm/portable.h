#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Thread-local error diagnostics and heap-free helper for portable APIs. */
const char *anpm_portable_last_error(void);
int anpm_portable_last_errno(void);
void anpm_portable_free(void *ptr);

/* ---------- Custom capability plugin registration ---------- */

/* Compile callback: receives canonical proposal JSON string and context.
   Must allocate *out_bytes via malloc() (freed with free()) and set *out_len.
   Return 1 on success, <= 0 on failure (optional malloc'd *err_out message). */
typedef int (*anpm_portable_cap_compile_cb)(const char *proposal_json, void *ctx,
                                            uint8_t **out_bytes, size_t *out_len,
                                            char **err_out);

/* Check callback: receives compiled program bytes and context.
   Must allocate *checks_json_out via malloc() containing {"target":bool,"control":bool,...}.
   Return 1 on success, <= 0 on failure (optional malloc'd *err_out message). */
typedef int (*anpm_portable_cap_check_cb)(const uint8_t *blob, size_t blob_len,
                                          void *ctx, char **checks_json_out,
                                          char **err_out);

/* Optional diagnostic callback: receives proposal JSON string and context.
   Must allocate *text_out via malloc(). Return 1 if diagnostic produced, 0 if none, -1 on error. */
typedef int (*anpm_portable_cap_diagnose_cb)(const char *proposal_json, void *ctx,
                                             char **text_out);

typedef struct {
    const char *name;
    const char *version;
    const char *contract_json;         /* JSON object */
    const char *claim_domain;
    const char *inputs_json;           /* JSON array of strings */
    const char *outputs_json;          /* JSON array of strings */
    const char *instruction;
    const char *proposal_schema_json;  /* JSON object */
    const char *teaching_examples_json;/* optional JSON array of strings (NULL -> []) */
    const char *revision_schema_json;  /* optional JSON object (NULL -> none) */
    const char *revision_instruction;  /* optional string (NULL -> "") */
    anpm_portable_cap_compile_cb compile;
    anpm_portable_cap_check_cb check;
    anpm_portable_cap_diagnose_cb diagnose; /* optional */
    void *ctx;
} anpm_portable_capability_def;

/* Register/unregister a custom trusted capability verifier at runtime.
   Returns 1 on success, -1 on error. */
int anpm_portable_register_capability(const anpm_portable_capability_def *def);
int anpm_portable_unregister_capability(const char *name);

/* ---------- Capabilities ---------- */

/* Return JSON array describing all registered capabilities (line_subtotal,
   exclusive_tax, receipt_cli, plus any registered plugins). Returns 1 or -1. */
int anpm_portable_registry_json(char **json_out);

/* Compile a proposal JSON object for `capability` into bounded binary program bytes.
   Returns 1 on success, -1 on error. */
int anpm_portable_compile(const char *capability, const char *proposal_json,
                          uint8_t **out, size_t *out_len);

/* Run independent verifier checks on compiled program bytes for `capability`.
   Writes JSON {"target": bool, "control": bool, ...} to *json_out.
   Returns 1 on success, -1 on error. */
int anpm_portable_check(const char *capability, const uint8_t *blob,
                        size_t blob_len, char **json_out);

/* Produce syntax/contract diagnostics for a withheld proposal.
   Returns 1 if diagnostic text written to *text_out, 0 if capability has no diagnostic
   (*text_out set to NULL), -1 on error. */
int anpm_portable_diagnose(const char *capability, const char *proposal_json,
                           char **text_out);

/* ---------- Bundle export/import & credential screening ---------- */

/* Check that `json_str` contains no transport credential keys (case-insensitive,
   '-' normalized to '_'). Returns 1 if clean, -1 if secret key found or invalid JSON. */
int anpm_portable_no_transport_secrets(const char *json_str);

/* Export verified portable lessons, checkpoints, and scoped claim evidence from
   `store_path` to a deterministic ZIP-STORED archive at `archive_path`.
   Writes export receipt JSON to *receipt_json_out. Returns 1 on success, -1 on error. */
int anpm_portable_export_store(const char *store_path, const char *archive_path,
                               char **receipt_json_out);

/* Validate and atomically import a portable ZIP-STORED bundle from `archive_path`
   into canonical fresh directory `destination_dir` (idempotent if already installed).
   Writes import receipt JSON to *receipt_json_out. Returns 1 on success, -1 on error. */
int anpm_portable_import_store(const char *archive_path, const char *destination_dir,
                               char **receipt_json_out);

/* ---------- Portable teaching transactions ---------- */

/* Teacher callback used by `anpm_portable_teach_capability`.
   `messages_json`: JSON array of {role, content}.
   `schema_json`: JSON Schema object expected for the structured response.
   `max_tokens`: token budget (1536).
   Must allocate *receipt_json_out via malloc() (freed with free()).
   Returns 1 on success, <= 0 on error. */
typedef int (*anpm_portable_teacher_cb)(const char *messages_json,
                                        const char *schema_json,
                                        int max_tokens,
                                        void *ctx,
                                        char **receipt_json_out);

/* Describe store protocol, generation, capabilities (with installed status), and lessons.
   Also recovers any interrupted journaled installation. Returns 1 or -1. */
int anpm_portable_describe(const char *store_path, char **json_out);

/* Optional fault-injection hook for testing interrupted publication around record_trial.
   Return 0 to run normal C++ claims_record_trial, or positive errno (e.g. EIO) to fail with OSError. */
typedef int (*anpm_portable_trial_hook_cb)(void *ctx);
void anpm_portable_set_record_trial_hook(anpm_portable_trial_hook_cb hook, void *ctx);

/* Finish a journaled installation (`installing.json`) if present.
   Returns 1 if recovered (and writes result JSON to *json_out if non-NULL),
   0 if nothing pending, -1 on error. */
int anpm_portable_recover(const char *store_path, char **json_out);

/* Inspect lesson status ("admitted", "withheld", "observed", "pending", "unknown").
   Returns 1 on success, -1 on error. */
int anpm_portable_get_result(const char *store_path, const char *lesson_id,
                             char **json_out);

/* Recompile saved proposal and validate its exact checkpoint, witness, and serving claim.
   Returns 1 if verified, -1 on error. */
int anpm_portable_verify_installed(const char *store_path, const char *lesson_id);

/* Transactionally submit an externally attested proposal + receipt.
   `submit_json`: {"capability", "lesson_id", "proposal", "receipt", optional "expected_generation"}.
   Writes result JSON to *json_out. Returns 1 on success, -1 on error. */
int anpm_portable_submit_lesson(const char *store_path, const char *submit_json,
                                char **json_out);

/* Run bounded teacher revision loop (1..8 attempts, default 3) using `teacher_cb`.
   `req_json`: {"capability", "lesson_id", "teacher_identity",
                optional "expected_generation", optional "attempts", optional "revise"}.
   Writes {"status", "result", "attempts"} JSON to *json_out. Returns 1 or -1. */
int anpm_portable_teach_capability(const char *store_path, const char *req_json,
                                   anpm_portable_teacher_cb teacher_cb, void *ctx,
                                   char **json_out);

/* ---------- Offline purchase binding & execution ---------- */

/* Bind a single purchase prompt without invoking any model.
   Returns 1 and writes {"item","quantity","unit_price_cents","rate_bps","show_tax"}
   to *json_out if bound; 0 (*json_out = NULL) if unbound; -1 on error. */
int anpm_portable_bind_purchase(const char *prompt, char **json_out);

/* Answer a purchase prompt offline using verified store checkpoints and claims.
   Writes {"status","answer","outputs","pathways","connections","teacher_calls",...}
   to *json_out. Returns 1 on success, -1 on error. */
int anpm_portable_offline_answer(const char *store_path, const char *prompt,
                                 char **json_out);

/* ---------- Loopback-only HTTP/1.0 server ---------- */

typedef struct anpm_portable_server anpm_portable_server;

/* Optional hook for /v1/discover* endpoints.
   Returns 1 if handled (sets *status_code_out and malloc'd *response_json_out),
   0 if not handled, -1 on error. */
typedef int (*anpm_portable_discover_cb)(const char *store_path,
                                         const char *method,
                                         const char *path,
                                         const char *body_json,
                                         void *ctx,
                                         int *status_code_out,
                                         char **response_json_out);

/* Optional hook supplying learned concepts array JSON for GET /v1/describe.
   Returns 1 and sets malloc'd *concepts_json_out (JSON array), or 0 for []. */
typedef int (*anpm_portable_concepts_cb)(const char *store_path,
                                         void *ctx,
                                         char **concepts_json_out);

/* Optional fallback hook for GET /v1/lessons/<id> when portable result is "unknown".
   Returns 1 and sets malloc'd *result_json_out (JSON object), or 0 if unknown. */
typedef int (*anpm_portable_lesson_fallback_cb)(const char *store_path,
                                                const char *lesson_id,
                                                void *ctx,
                                                char **result_json_out);

typedef struct {
    anpm_portable_discover_cb on_discover;
    anpm_portable_concepts_cb on_describe_concepts;
    anpm_portable_lesson_fallback_cb on_lesson_fallback;
    void *ctx;
} anpm_portable_server_hooks;

/* Start the loopback-only HTTP/1.0 server on numeric loopback `host` (NULL -> "127.0.0.1")
   and `port` (0 for ephemeral port). Writes handle to *out and actual bound port to
   *bound_port_out (if non-NULL). Returns 1 on success, -1 on error. */
int anpm_portable_server_start(const char *store_path, const char *host,
                               uint16_t port,
                               const anpm_portable_server_hooks *hooks,
                               anpm_portable_server **out,
                               uint16_t *bound_port_out);

/* Gracefully stop the server, join all worker threads, and release resources. */
void anpm_portable_server_stop(anpm_portable_server *srv);

#ifdef __cplusplus
}
#endif
