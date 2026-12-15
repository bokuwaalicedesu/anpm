#pragma once
#include "anpm/links.h"
#include "anpm/packed_index.h"
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct anpm_store anpm_store;

/* Per-thread monotonic directory probes through the four public lookup functions.
   No global synchronization or counting of loads performed by other indexes. */
uint64_t anpm_store_thread_lookups(void);

/* Optional fault-injection / I/O hooks (leave NULL for direct POSIX calls in production). */
typedef int (*anpm_io_fsync_fd)(void *ctx, int fd);
typedef int (*anpm_io_fsync_dir)(void *ctx, const char *dir_path);

typedef struct {
    anpm_commit_hook before_commit;
    anpm_commit_hook committed;
    anpm_io_fsync_fd fsync_fd;
    anpm_io_fsync_dir fsync_dir;
    void *ctx;
} anpm_store_hooks;

/* Open canonical growing C++ store for a checkpoint directory.
   `root_policies_json` and `op_policies_json` may be NULL or JSON objects mapping names to
   "always" | "batch" | "manual". */
anpm_store *anpm_store_open(const char *directory, uint64_t budget_bytes,
                            const char *sync_policy, uint32_t batch_size,
                            const char *root_policies_json,
                            const char *op_policies_json);
void anpm_store_set_hooks(anpm_store *store, const anpm_store_hooks *hooks);
void anpm_store_close(anpm_store *store);

/* Checkpoint and evidence primitives */
int anpm_store_evidence_pack(const char *evidence_json, uint8_t **out_bytes, size_t *out_len);
int anpm_store_evidence_unpack(const uint8_t *data, size_t len, char **out_json);
int anpm_store_numeric_qualified(const char *evidence_json);
int anpm_store_checkpoint_read(const char *file_path, const char *expected_hex_key,
                               char **out_json);
int anpm_store_checkpoint_serialize(const char *contract_json, const char *program_json,
                                    const char *evidence_json, const uint8_t *nodes,
                                    size_t nodes_len, const uint8_t *edges,
                                    size_t edges_len, uint8_t **out_bytes, size_t *out_len);

/* Core store operations.
   Return codes: 1 = found/success, 0 = not found, -1 = error (see anpm_store_last_error()).
   Errno-backed OS failures also populate `*out_errno` when provided or can be retrieved via
   `anpm_store_last_errno()`. */
int anpm_store_last_errno(void);

int anpm_store_admit(anpm_store *store, const char *contract_json,
                     const char *program_json, const char *evidence_json,
                     const char *graph_json_or_null, char **out_provenance_json);
int anpm_store_lookup(anpm_store *store, const char *contract_json, char **out_json);
int anpm_store_lookup_execution(anpm_store *store, const char *contract_json, char **out_json);
int anpm_store_lookup_id(anpm_store *store, const char *hex_digest, int include_evidence,
                         char **out_json);
int anpm_store_lookup_execution_id(anpm_store *store, const char *hex_digest, char **out_json);
int anpm_store_inspect_packed(anpm_store *store, const char *contract_json, char **out_json);
int anpm_store_metadata_residency(anpm_store *store, const char *contract_json,
                                  char **out_status);
int anpm_store_flush(anpm_store *store, const char *contract_json_or_null,
                     int *flushed_count_out);
int anpm_store_release_checkpointed(anpm_store *store, const char *hex_keys_json,
                                    int *released_count_out);
int anpm_store_records(anpm_store *store, int include_evidence, char **out_json);
int anpm_store_snapshot(anpm_store *store, int include_evidence, int scene_disk,
                        char **out_json);
int anpm_store_measure(anpm_store *store, int scene_disk, char **out_json);
int anpm_store_checkpoint_errors(anpm_store *store, char **out_json);
int anpm_store_record_error(anpm_store *store, const char *name, const char *message);
int anpm_store_recover_sessions(anpm_store *store);

/* Auxiliary byte cache sharing the store budget */
int anpm_store_aux_get(anpm_store *store, const char *category, const uint8_t id[32],
                       uint8_t **out_bytes, size_t *out_len);
int anpm_store_aux_put(anpm_store *store, const char *category, const uint8_t id[32],
                       const uint8_t *data, size_t len, int single_version);

/* Build an immutable C++ packed index directly from the store's current snapshot */
int anpm_store_build_packed_index(anpm_store *store, anpm_index **out_index);

/* Legacy SQLite compatibility (read-only import or direct lookup/admit) */
int anpm_store_import_sqlite(anpm_store *store, const char *sqlite_path,
                             int *imported_count_out);
int anpm_sqlite_lookup(const char *sqlite_path, const char *contract_json, char **out_json);
int anpm_sqlite_admit(const char *sqlite_path, const char *contract_json,
                      const char *program_json, const char *evidence_json,
                      char **out_provenance_json);
int anpm_sqlite_list_all(const char *sqlite_path, char **out_json);

#ifdef __cplusplus
}
#endif
