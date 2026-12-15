#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ============================================================================
 * ANPM Layer 5 — Durable Workers, Teaching Agenda, Curricula & Evidence Audit
 * (libanpm_workers.so + standalone anpm-train CLI)
 *
 * Conventions:
 *  - Return  1 on success / matched / valid / completed.
 *  - Return  0 on no-match / not-found / inapplicable / tamper-detected (as
 *            documented per function).
 *  - Return -1 on error (inspect anpm_workers_last_error() and
 *            anpm_workers_last_errno()).
 *  - Every non-NULL heap string returned via `char **` out-parameters must be
 *    released with `anpm_workers_free()`. Out-parameters are initialized to
 *    NULL on entry when non-NULL.
 * ============================================================================ */

const char *anpm_workers_last_error(void);
int anpm_workers_last_errno(void);
void anpm_workers_free(void *ptr);

/* ----------------------------------------------------------------------------
 * Pluggable Teacher, RAM Check, and Domain Qualifier Callbacks
 * ---------------------------------------------------------------------------- */

/* Pluggable teacher callback.
 *  - `query`: prompt text (or structured JSON request when called by structured
 *    adapters).
 *  - `labels_json_or_null`: JSON array of allowed choice strings (e.g.
 *    `["A","B"]`), a JSON object of call metadata (for curriculum/facet calls),
 *    or NULL for free/3-line completion.
 *  - Must allocate `*resp_json_out` via malloc()/strdup() containing a native
 *    or teacher receipt JSON object (`{id, answer, finish_reason, route,
 *    prompt_rows, decode_rows, ...}`).
 *  - Return 1 on success, <= 0 on failure (optionally setting `*resp_json_out`
 *    to an error string).
 * When NULL, libanpm_workers calls `anpm_teacher_complete()` /
 * `anpm_native_ask()` directly via libanpm_transport.so. */
typedef int (*anpm_worker_teacher_cb)(const char *query,
                                      const char *labels_json_or_null,
                                      void *ctx,
                                      char **resp_json_out);

/* Optional RAM headroom check callback for deterministic testing.
 * Return 1 if headroom is ok, 0 if headroom breached (optionally setting
 * malloc'd `*err_out`), or -1 on measurement error. */
typedef int (*anpm_worker_ram_check_cb)(void *ctx, char **err_out);

/* Pluggable domain qualifier callback registered via
 * `anpm_workers_register_qualifier()`.
 *  - `store_path`: resolved checkpoint store directory.
 *  - `item_json`: queued review item JSON object.
 *  - `guess`: teacher-nominated domain label (may be NULL for override verifiers).
 *  - `teacher_cb` / `teacher_ctx`: active teacher callback (NULL for live transport).
 *  - `qualifier_ctx`: user context passed at registration.
 *  - Return:
 *      1 = qualifier handled this item and populated malloc'd `*decision_json_out`
 *          (`{"decision": "verified"|"admitted"|"withheld"|"proposed", "rules": [...], ...}`),
 *      0 = inapplicable to this qualifier (continue dispatch chain),
 *     -1 = error (optional malloc'd `*decision_json_out` error message). */
typedef int (*anpm_worker_qualifier_cb)(const char *store_path,
                                        const char *item_json,
                                        const char *guess,
                                        anpm_worker_teacher_cb teacher_cb,
                                        void *teacher_ctx,
                                        void *qualifier_ctx,
                                        char **decision_json_out);

/* Register or update a named qualifier in the router worker dispatch table.
 * Names prefixed with "override:" can be selected directly via run_once
 * `options_json` `{"verifier": "override:..."}`. Returns 1 on success, -1 on error. */
int anpm_workers_register_qualifier(const char *name,
                                    anpm_worker_qualifier_cb cb,
                                    void *ctx);

/* Unregister a previously registered qualifier. Returns 1 if removed, 0 if absent, -1 on error. */
int anpm_workers_unregister_qualifier(const char *name);

/* List registered qualifier names as a JSON array. Returns 1 or -1. */
int anpm_workers_list_qualifiers(char **json_out);

/* This thread may have a native semantic trainer attached by the application.
 * It runs before a real observation is consumed. Callback returns 0 on busy.
 * An empty id after a batch signals that specialist evidence may have changed. */
typedef int (*anpm_semantic_trainer_cb)(const char *store,const char *id);
void anpm_router_attach_trainer(anpm_semantic_trainer_cb cb);

/* Optional process-wide RAM check hook override (pass NULL to restore default
 * libanpm_store anpm_ram_snapshot guard). */
void anpm_router_cycle_set_ram_check_hook(anpm_worker_ram_check_cb cb, void *ctx);

/* ----------------------------------------------------------------------------
 * 1. Router Teaching Cycle (src/router_cycle.cpp)
 *    Parity with: scripts/moc_router_cycle.py, scripts/moc_router_text.py
 * ---------------------------------------------------------------------------- */

/* Enqueue a completed text fallback observation into `<store>/router-teaching-v1/pending/`.
 * `run_json` is the run receipt JSON object containing `native`, `route`, `mode`, etc.
 * Returns 1 with decision JSON (`{"decision": "queued"|"duplicate"|"skipped"|"disabled", ...}`),
 * or -1 on error (e.g. conflicting fallback observation or missing prompt). */
int anpm_router_cycle_enqueue_text(const char *store_path,
                                   const char *prompt,
                                   const char *run_json,
                                   int kick,
                                   char **json_out);

/* Enqueue a scene fallback observation (`moc_router_cycle.enqueue_scene` parity).
 * `req_json`: `{"prompt", "inference", optional "learning", optional "teacher_program_b64",
 *               optional "candidate_ids", optional "parent_scene"}`.
 * Returns 1 with decision JSON, -1 on error. */
int anpm_router_cycle_enqueue_scene(const char *store_path,
                                    const char *req_json,
                                    int kick,
                                    char **json_out);

/* Recheck an admitted language example against the teacher receipt, durable proof,
 * live reader and source offsets. example_id is the 64-hex sidecar stem. No
 * connection or write. Returns 1 with checked data including prompt or -1. */
int anpm_router_cycle_verified_example(const char *store_path,
                                       const char *example_id,
                                       char **json_out);

/* Load active verified router bank `<store>/router-teaching-v1/model.bin` (ARTR1 binary plist).
 * Returns empty generation 0 if disabled or absent; on corruption returns empty generation 0
 * with `"error"` field set (fail-closed deferral). Returns 1 on success, -1 on invalid args. */
int anpm_router_cycle_active_model(const char *store_path, char **json_out);

/* Query durable queue status or a specific work item receipt by 64-hex `work_id`.
 * Read-only: never creates `router-teaching-v1/` if absent.
 * When `work_id_or_null` is non-NULL: returns 1 if found, 0 if invalid/not found, -1 on error.
 * When `work_id_or_null` is NULL: returns 1 with summary JSON, -1 on error. */
int anpm_router_cycle_status(const char *store_path,
                             const char *work_id_or_null,
                             char **json_out);

/* Execute one bounded router-teaching batch under non-blocking `cycle.lock`.
 * `options_json_or_null`: optional JSON object:
 *   - "force": bool (default true)
 *   - "skip_ram_check": bool (default false)
 *   - "reserve": number (override reserve percent, floored at 10)
 *   - "verifier": string (optional registered qualifier name to invoke directly)
 *   - "enqueue_followups": bool (default true when teacher_cb == NULL and default verifier)
 * Returns 1 with batch report JSON (`decision`: "finished"|"idle"|"busy"|"retry"|"paused"),
 * or -1 on corrupt model.bin / unrecoverable error. */
int anpm_router_cycle_run_once(const char *store_path,
                               const char *options_json_or_null,
                               anpm_worker_teacher_cb teacher_cb,
                               void *teacher_ctx,
                               char **json_out);

/* Run the continuous router worker loop with `service.lock`, heartbeat file
 * (`worker-heartbeat.json`), stale claim recovery, archive revisits, and
 * SIGINT/SIGTERM clean shutdown.
 * `options_json_or_null`: optional JSON object:
 *   - "max_cycles": int (0 = run until idle/signal; >0 = cap batch iterations)
 *   - "exit_when_idle": bool (default true when max_cycles == 0)
 *   - "poll_interval_ms": int (default 200)
 *   - "stale_claim_s": number (default 300)
 *   - "revisit_on_start": bool (default true)
 *   - "force": bool (default false)
 *   - "skip_ram_check": bool (default false)
 * Returns 1 with worker summary JSON, -1 on error. */
int anpm_router_cycle_run_worker(const char *store_path,
                                 const char *options_json_or_null,
                                 anpm_worker_teacher_cb teacher_cb,
                                 void *teacher_ctx,
                                 char **json_out);

/* Run archive review revisit(s) once per verifier version stamp.
 * `version_or_null`: specific version string (e.g. "explanation-review-scoped-v2",
 * "ordered-repeated-choice-review-v1", "scalar-worked-review-v2",
 * "integer-linear-factor-review-v6", "missing-equal-daily-events-v3",
 * "choice-clause-equivalence-v1", "choice-role-after-counting-admission-v1",
 * "choice-role-complete-interventions-v1", "choice-role-symbolic-permission-v1",
 * "named-slot-source-clarification-v5", "part-quantity-review-v1",
 * "part-quantity-scoped-review-v7", "count-clarification-membership-witness-v6")
 * or NULL / "" / "all" to run all archive review revisits.
 * Returns 1 with revisit summary JSON, -1 on error. */
int anpm_router_cycle_revisit(const char *store_path,
                              const char *version_or_null,
                              char **json_out);

/* Execute or reuse a cached router nomination probe (`moc_router_cycle._nomination` parity).
 * Persists receipt under `<store>/router-teaching-v1/probes/<item_id>/<digest>.json`,
 * supports archival `reuse_probe_review`, enforces teacher provider & identity guards,
 * and appends to the active batch item's probes when invoked during `run_once`.
 * Returns 1 with probe receipt JSON (`label`, `request_id`, `prompt_positions`, ...), -1 on error. */
int anpm_router_cycle_nomination(const char *store_path,
                                 const char *item_json,
                                 const char *query,
                                 const char *labels_json_or_null,
                                 anpm_worker_teacher_cb teacher_cb,
                                 void *teacher_ctx,
                                 char **receipt_json_out);

/* Score a prompt against learned `router-text.v1` nomination rules (`moc_router_text.nomination`).
 * Returns 1 with `{"domain", "score", "authority": "candidate only"}`, 0 if none, -1 on error. */
int anpm_router_text_nomination(const char *prompt,
                                const char *rules_json,
                                char **json_out);

/* Serve a wrapped prompt using verified `router-text.v1` intro rules (`moc_router_text.serve`).
 * Returns 1 with `{"run", "meta"}`, 0 if unmatched/unadmitted, -1 on error. */
int anpm_router_text_serve(const char *store_path,
                           const char *prompt,
                           const char *reference_iso,
                           const char *default_zone,
                           char **json_out);

/* ----------------------------------------------------------------------------
 * 2. Teaching Agenda (src/teaching_agenda.cpp)
 *    Parity with: scripts/moc_teaching_agenda.py
 * ---------------------------------------------------------------------------- */

/* Thread-local BACKGROUND agenda flag (`moc_teaching_agenda.BACKGROUND` ContextVar parity). */
int anpm_agenda_background_get(void);
void anpm_agenda_background_set(int active);

/* Schedule remaining Five-W facets (`moc_teaching_agenda.enqueue` parity).
 * Returns 1 with `{"decision", "queued", optional "question_ids"}`, -1 on error. */
int anpm_agenda_enqueue_facets(const char *store_path,
                               const char *subject,
                               const char *facet,
                               const char *root_id,
                               const char *teacher_id,
                               char **json_out);

/* Enqueue an advisory Five-W inquiry for a completed fallback (`moc_teaching_agenda.enqueue_inquiry`).
 * Returns 1 with enqueue decision JSON (or `{"decision": "disabled"}` if ANPM_FIVE_W=off), -1 on error. */
int anpm_agenda_enqueue_inquiry(const char *store_path,
                                const char *item_json,
                                const char *result_json,
                                char **json_out);

/* Classify teaching issue label for a review item & result (`moc_teaching_agenda.review_issue`).
 * Returns 1 with issue string in `*issue_out`, -1 on error. */
int anpm_agenda_review_issue(const char *item_json,
                             const char *result_json,
                             char **issue_out);

/* Run Five-W inquiry study (`moc_teaching_agenda.study_inquiry`).
 * Returns 1 with decision JSON (`"proposed"` or `"withheld"`, always `rules: []`), -1 on error. */
int anpm_agenda_study_inquiry(const char *item_json,
                              anpm_worker_teacher_cb teacher_cb,
                              void *teacher_ctx,
                              char **json_out);

/* Run Five-W facet acquisition study (`moc_teaching_agenda.study_facet`).
 * Returns 1 with decision JSON (`"verified"` or `"withheld"`), -1 on error. */
int anpm_agenda_study_facet(const char *store_path,
                            const char *item_json,
                            anpm_worker_teacher_cb teacher_cb,
                            void *teacher_ctx,
                            char **json_out);

/* Verify concept explanation wording against a contrast facet (`moc_teaching_agenda.teach_concept_wording`).
 * Returns 1 with decision JSON (`"verified"` or `"withheld"`), 0 if inapplicable/source mismatch
 * (`*json_out = NULL`), -1 on error. */
int anpm_agenda_teach_concept_wording(const char *store_path,
                                      const char *item_json,
                                      anpm_worker_teacher_cb teacher_cb,
                                      void *teacher_ctx,
                                      char **json_out);

/* Inspect agenda queues and explanation Five-W topic coverage (`moc_teaching_agenda.coverage` + queue state).
 * Returns 1 with status JSON, -1 on error. */
int anpm_agenda_status(const char *store_path, char **json_out);

/* ----------------------------------------------------------------------------
 * 3. Curricula & Phase 3 Batch Driver (src/curriculum_worker.cpp)
 *    Parity with: scripts/moc_curriculum.py, moc_curriculum_teacher.py,
 *                 moc_curriculum_numeric.py, moc_component_curriculum.py,
 *                 moc_boundary_curriculum.py, run-phase3-batch.py
 * ---------------------------------------------------------------------------- */

/* Durably write JSON string to `path` via atomic temp file + fsync + rename + fsync_dir.
 * Rejects invalid JSON or non-finite numbers. Returns 1 on success, -1 on error. */
int anpm_curriculum_write_durable(const char *path, const char *json_str);

/* Load and validate an `anpm.curriculum.v1` manifest file.
 * Returns 1 with validated manifest JSON in `*json_out`, -1 on validation or I/O error. */
int anpm_curriculum_load_manifest(const char *manifest_path, char **json_out);

/* Execute a durable, checkpointed, multi-threaded curriculum training run
 * (`CurriculumTrainer` + `moc_curriculum_numeric` + `moc_curriculum_teacher`).
 * `manifest_path_or_json`: path to an `anpm.curriculum.v1` file OR inline JSON object.
 * `options_json_or_null`: optional `{"journal": str, "endpoint": str, "retry_failed": bool,
 *   "max_examples": int, "skip_ram_check": bool, "timeout_s": number, "sync_policy": str}`.
 * Returns 1 with full curriculum run report JSON, -1 on error. */
int anpm_curriculum_run(const char *store_path,
                        const char *manifest_path_or_json,
                        const char *options_json_or_null,
                        anpm_worker_teacher_cb teacher_cb,
                        void *teacher_ctx,
                        char **json_out);

/* Schedule specialist applied component curriculum from a verified definition
 * (`moc_component_curriculum.connect`).
 * `req_json`: `{"subject", "facet", optional "refinement", "source_id"}`.
 * Returns 1 with scheduling decision JSON, 0 if ineligible/opted-out, -1 on error. */
int anpm_component_curriculum_connect(const char *store_path,
                                      const char *req_json,
                                      char **json_out);

/* Execute applied component curriculum study (`moc_component_curriculum.study`).
 * Returns 1 with decision JSON (`"verified"` or `"withheld"`), -1 on error (e.g. paused/offline). */
int anpm_component_curriculum_study(const char *store_path,
                                    const char *item_json,
                                    anpm_worker_teacher_cb teacher_cb,
                                    void *teacher_ctx,
                                    char **json_out);

/* Connect a verified benefit explanation to a learned capacity boundary or schedule study
 * (`moc_boundary_curriculum.connect`).
 * `req_json`: `{"subject", "facet", optional "refinement", optional "setting",
 *               "source_id", "run": {...}}`.
 * Returns 1 with updated `run` JSON (or scheduling info), 0 if inapplicable, -1 on error. */
int anpm_boundary_curriculum_connect(const char *store_path,
                                     const char *req_json,
                                     char **json_out);

/* Execute boundary curriculum study (`moc_boundary_curriculum.study`).
 * Runs 3 applicability probes, verifies/acquires capacity program, admits boundary link.
 * Returns 1 with decision JSON (`"verified"` or `"withheld"`), -1 on error. */
int anpm_boundary_curriculum_study(const char *store_path,
                                   const char *item_json,
                                   anpm_worker_teacher_cb teacher_cb,
                                   void *teacher_ctx,
                                   char **json_out);

/* Execute resumable Phase 3 external-stimuli training batch (`run-phase3-batch.py` parity).
 * `batch_path_or_json`: path to `anpm.external-stimuli.v1` train batch file OR inline JSON.
 * `out_dir`: directory for `acquisition.lock`, `manifest.json`, `row-<N>.json`, `results.json`.
 * `options_json_or_null`: optional `{"review_timeout_s": int, "skip_ram_check": bool,
 *   "require_supervisor": bool, "allow_manual": bool, "drain_inline": bool}`.
 * Returns 1 with results JSON, -1 on error. */
int anpm_phase3_batch_run(const char *store_path,
                          const char *batch_path_or_json,
                          const char *out_dir,
                          const char *options_json_or_null,
                          anpm_worker_teacher_cb teacher_cb,
                          void *teacher_ctx,
                          char **json_out);

/* ----------------------------------------------------------------------------
 * 4. Evidence Verification & Provenance Audit (src/evidence_audit.cpp)
 *    Parity with: scripts/moc_evidence.py + cryptographic store tamper audit
 * ---------------------------------------------------------------------------- */

/* Run a read-only cryptographic & provenance audit of an entire ANPM store
 * (checkpoints `.apm`, `router-teaching-v1/`, `teaching-v1/claims/`,
 * `explanations-v1/`, `portable-v1/`, `links/`, and optional desktop study archive).
 * Never modifies `store_path`.
 * `options_json_or_null`: optional `{"archive_dir": str, "include_records": bool}`.
 * Returns 1 with audit summary report JSON (`valid`, `tamper_detected`, `summary`,
 * `domains`, `issues`, `studies`), -1 on invalid arguments / nonexistent path. */
int anpm_evidence_audit_store(const char *store_path,
                              const char *options_json_or_null,
                              char **json_out);

/* Verify an individual store record, artifact file, or desktop study manifest.
 * `record_or_path_json` may be:
 *   - a filesystem path to a `.apm`, `model.bin`, `index.bin`, witness `.json`,
 *     router receipt `.json`, `state.bin`, or `desktop-study.json`,
 *   - a 64-hex checkpoint contract ID (resolved inside `store_path`), or
 *   - a JSON object `{"kind": ..., "path": ..., ...}` or inline desktop-study JSON.
 * Returns:
 *   1 if verified authentic (`valid: true`),
 *   0 if tampered or invalid (`valid: false`, `tampered: true`, details in `*json_out`),
 *  -1 on invalid arguments / OS failure. */
int anpm_evidence_verify_record(const char *store_path,
                                const char *record_or_path_json,
                                char **json_out);

#ifdef __cplusplus
}
#endif
