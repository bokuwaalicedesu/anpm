#pragma once
#include "anpm/store.h"
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Status codes returned by libanpm_sleep.so functions:
   > 0  : success / true / found
   == 0 : false / not found / retained / timed out
   < 0  : error (inspect anpm_sleep_last_error() and anpm_sleep_last_errno()) */
enum anpm_sleep_status {
    ANPM_SLEEP_OK = 1,
    ANPM_SLEEP_NONE = 0,
    ANPM_SLEEP_ERR = -1,
    ANPM_SLEEP_ERR_STALE = -2,
    ANPM_SLEEP_ERR_LOW_MEMORY = -3,
    ANPM_SLEEP_ERR_FOREGROUND = -4,
    ANPM_SLEEP_ERR_MISMATCH = -5,
    ANPM_SLEEP_ERR_RANGE = -6
};

/* Optional cooperative check hook invoked during long-running sleep operations.
   Return 0 to continue, or a negative anpm_sleep_status code to abort. */
typedef int (*anpm_sleep_check_fn)(void *ctx);

/* Thread-local diagnostics and heap deallocation for strings/buffers returned by this library. */
const char *anpm_sleep_last_error(void);
int anpm_sleep_last_errno(void);
void anpm_sleep_free(void *ptr);

/* ============================================================================
 * 1. Packed Layout Selection (moc_packed_selection)
 * ============================================================================ */
const char *anpm_sleep_selection_policy(void);

int anpm_packed_qualified_slot(const char *base, const char *source,
                               const char *baseline_head_json,
                               const char *runtime_hash, char **path_out);
int anpm_packed_ranked_challengers(const char *rows_json,
                                   const char *baseline_id, double limit,
                                   char **json_out);
int anpm_packed_select_layout(const char *rows_json, const char *baseline_id,
                              double limit, char **json_out);

/* ============================================================================
 * 2. Foreground Priority & Yield + Sleep Scan Priority (moc_sleep_priority)
 * ============================================================================ */
int anpm_sleep_priority_enter(const char *store_path, uint64_t *token_out);
int anpm_sleep_priority_leave(const char *store_path, uint64_t token);
int anpm_sleep_priority_busy(const char *store_path);
int anpm_sleep_priority_wait_idle(const char *store_path, double timeout_s);

int anpm_sleep_trace_uses(const char *store_path, int limit,
                          anpm_sleep_check_fn check, void *ctx,
                          char **json_out);
int anpm_sleep_plan_scan(const char *store_path, const char *roots_json_or_null,
                         const char *heat_json_or_null,
                         anpm_sleep_check_fn check, void *ctx,
                         char **json_out);

/* ============================================================================
 * 3. Sleep Generations & Dispatch (moc_sleep_generation + moc_sleep_dispatch)
 * ============================================================================ */
typedef struct anpm_sleep_lease anpm_sleep_lease;
typedef struct anpm_sleep_dispatch anpm_sleep_dispatch;

int anpm_sleep_source_identity(const char *store_path,
                               anpm_sleep_check_fn check, void *ctx,
                               char out_hex[65]);
int anpm_sleep_read_head(const char *store_path, char **head_json_out);
int anpm_sleep_incumbent_image(const char *store_path, const char *source_hex,
                               const char *expected_head_json,
                               anpm_sleep_check_fn check, void *ctx,
                               uint8_t **blob_out, size_t *len_out);
int anpm_sleep_benchmark_workspace_mark(const char *dir_path);
int anpm_sleep_stage_generation(const char *store_path, const uint8_t *arena,
                                size_t arena_len, const char *source_hex,
                                const char *expected_head_json,
                                const char *qualification_json,
                                anpm_sleep_check_fn check, void *ctx,
                                char out_key[65]);
int anpm_sleep_publish_generation(const char *store_path, const uint8_t *arena,
                                  size_t arena_len, const char *source_hex,
                                  const char *expected_head_json,
                                  const char *qualification_json,
                                  anpm_sleep_check_fn check, void *ctx,
                                  char out_key[65]);
int anpm_sleep_rollback_generation(const char *store_path,
                                   const char *expected_head_json,
                                   char **new_head_json_out);
int anpm_sleep_acquire_lease(const char *store_path,
                             anpm_sleep_lease **lease_out);
int anpm_sleep_lease_info(const anpm_sleep_lease *lease, char **json_out);
int anpm_sleep_lease_read(const anpm_sleep_lease *lease, uint8_t **bytes_out,
                          size_t *len_out);
void anpm_sleep_release_lease(anpm_sleep_lease *lease);
int anpm_sleep_prune_generations(const char *store_path,
                                 char **report_json_out);

int anpm_sleep_serving_image_for_store(anpm_store *canonical,
                                       const char *store_path,
                                       anpm_sleep_dispatch **dispatch_out);
void anpm_sleep_dispatch_close(anpm_sleep_dispatch *dispatch);
int anpm_sleep_dispatch_info(const anpm_sleep_dispatch *dispatch,
                             char **json_out);
int anpm_sleep_dispatch_lookup(const anpm_sleep_dispatch *dispatch,
                               const char *contract_json, char **out_json);
int anpm_sleep_dispatch_lookup_id(const anpm_sleep_dispatch *dispatch,
                                  const char *hex_digest, char **out_json);
int anpm_sleep_dispatch_execute(const anpm_sleep_dispatch *dispatch,
                                const char *parts_json,
                                const char *links_json_or_null,
                                char **out_json);

/* ============================================================================
 * 4. Direct Packed Helper Images & Offline Proposals (moc_sleep_direct + moc_sleep)
 * ============================================================================ */
typedef struct anpm_sleep_direct anpm_sleep_direct;

int anpm_sleep_direct_open(const uint8_t *blob, size_t len,
                           anpm_sleep_direct **out);
void anpm_sleep_direct_close(anpm_sleep_direct *image);
int anpm_sleep_direct_lookup(const anpm_sleep_direct *image,
                             const char *contract_json, char **out_json);
int anpm_sleep_direct_lookup_id(const anpm_sleep_direct *image,
                                const char *hex_digest, char **out_json);
int anpm_sleep_direct_stats(const anpm_sleep_direct *image, char **out_json);
int anpm_sleep_direct_ports(const anpm_sleep_direct *image,
                            const char *link_json,
                            const char *parent_contract_json,
                            const char *target_contract_json,
                            uint32_t *src_node_out, uint32_t *dst_node_out);
int anpm_sleep_direct_run(const anpm_sleep_direct *image,
                          const char *store_path, const char *parts_json,
                          const char *links_json_or_null, char **out_json);
int anpm_sleep_direct_clock(const anpm_sleep_direct *image,
                            const char *store_path, const char *parts_json,
                            const char *links_json_or_null,
                            uint32_t repetitions, uint64_t *elapsed_ns_out);

int anpm_sleep_discover(const char *store_path,
                        const char *priority_json_or_null,
                        anpm_sleep_check_fn check, void *ctx, char **out_json);
int anpm_sleep_pack(const char *store_path,
                    const char *helper_names_json_or_null, int nested,
                    const char *priority_json_or_null,
                    anpm_sleep_check_fn check, void *ctx, uint8_t **blob_out,
                    size_t *len_out, char **charges_json_out);
int anpm_sleep_scan(const char *store_path, anpm_sleep_check_fn check,
                    void *ctx, char **report_json_out);
int anpm_sleep_teacher_augmented_population(const char *group_names_json,
                                            const char *proposals_json,
                                            char **out_json);

/* ============================================================================
 * 5. Sleep Consolidation Cycle (moc_sleep_cycle)
 * ============================================================================ */
int anpm_sleep_runtime_identity(char out_hex[65]);
int anpm_sleep_tracked_deployment(const char *profiles_json);
int anpm_sleep_run_cycle(const char *store_path,
                         const char *options_json_or_null,
                         anpm_sleep_check_fn check, void *ctx,
                         char **result_json_out);

/* ============================================================================
 * 6. Auto-Sleep Background Scheduler & Learning Hooks (moc_auto_sleep + moc_learning_events)
 * ============================================================================ */
int anpm_auto_sleep_enabled(const char *store_path);
int anpm_auto_sleep_prepare(const char *store_path);
int anpm_auto_sleep_notify(const char *store_path, const char *reason,
                           const char *event_id_or_null);
int anpm_auto_sleep_resume(const char *store_path);
int anpm_auto_sleep_status(const char *store_path, char **json_out);
int anpm_auto_sleep_trigger(const char *store_path, char **json_out);
int anpm_auto_sleep_pause(const char *store_path, int paused);
int anpm_auto_sleep_set_policy(const char *store_path,
                               const char *policy_changes_json,
                               char **policy_json_out);
int anpm_auto_sleep_get_policy(const char *store_path, char **policy_json_out);
int anpm_auto_sleep_settle(const char *store_path, double timeout_s);
int anpm_auto_sleep_wait_idle(const char *store_path, double timeout_s);
int anpm_auto_sleep_shutdown(const char *store_path_or_null);

void anpm_learning_before_commit(const char *store_path);
void anpm_learning_committed(const char *store_path, const char *reason,
                             const char *checkpoint_path);
void anpm_learning_resume(const char *store_path);

/* ============================================================================
 * 7. Component Deduplication Sleep (moc_component_sleep)
 * ============================================================================ */
int anpm_component_consolidate(const char *store_path,
                               const char *expected_head_json_or_null,
                               const char *journal_path_or_null,
                               anpm_sleep_check_fn check, void *ctx,
                               char **result_json_out);
int anpm_component_commit(const char *store_path, const char *kind,
                          const char *candidate_program_json,
                          const char *expected_head_json_or_null,
                          const char *journal_path_or_null,
                          anpm_sleep_check_fn check, void *ctx,
                          char **backup_path_out);
int anpm_component_recover_intent(const char *journal_path,
                                  const char *store_path,
                                  char **decision_json_out);
int anpm_component_claim_status(const char *store_path, const char *domain,
                                const char *relation, const char *source_id,
                                char **json_out);
int anpm_component_record_trial(const char *store_path, const char *domain,
                                const char *relation, const char *source_id,
                                const char *teacher_id, const char *checks_json,
                                const char *evidence_json_or_null,
                                char **json_out);

/* ============================================================================
 * 8. Numeric Dendrites, Training Discovery & Handoff
 *    (moc_dendrite_numeric + moc_dendrite_training + moc_dendrite_handoff)
 * ============================================================================ */
int anpm_dendrite_analyze_numeric(const char *contract_json,
                                  const char *graph_json,
                                  char **ports_json_out);
int anpm_dendrite_numeric_ports(const char *link_json,
                                const char *parent_contract_json,
                                const char *parent_graph_json,
                                const char *target_contract_json,
                                const char *target_graph_json,
                                uint32_t *src_node_out,
                                uint32_t *dst_node_out);
int anpm_dendrite_discover_numeric(const char *store_path,
                                   anpm_sleep_check_fn check, void *ctx,
                                   char **report_json_out);
int anpm_dendrite_evaluate_numeric(const char *store_path,
                                   const char *requests_json,
                                   char **results_json_out);
int anpm_dendrite_discover(const char *store_path, anpm_sleep_check_fn check,
                           void *ctx, char **report_json_out);
int anpm_dendrite_handoff_enqueue(const char *store_path,
                                  const char *contract_json);
int anpm_dendrite_handoff_resume(const char *store_path);
int anpm_dendrite_handoff_wait(const char *store_path, double timeout_s);
void anpm_dendrite_handoff_shutdown(void);

#ifdef __cplusplus
}
#endif
