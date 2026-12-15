#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Thread-local error diagnostics and heap-free helper for teaching_claims APIs. */
const char *anpm_claims_last_error(void);
int anpm_claims_last_errno(void);
void anpm_claims_free(void *ptr);

/* Compute the 64-char hex claim_id and the resolved claim directory
   (<store>/teaching-v1/claims/<claim_id>) for (domain, relation).
   Either output pointer may be NULL. Returns 1 on success, -1 on error. */
int anpm_claims_where(const char *store_path, const char *domain,
                      const char *relation, char **claim_id_out,
                      char **dir_out);

/* Compute the exact 32-byte source digest: SHA-256 of canonical JSON string(source_id).
   Returns 1 on success, -1 on error. */
int anpm_claims_source_hash(const char *source_id, uint8_t out32[32]);

/* Compute the 64-char hex witness ID: SHA-256 of canonical JSON(proof_json).
   Returns 1 on success, -1 on error. */
int anpm_claims_witness_id(const char *proof_json, char **hex_out);

/* Query scoped serving claim status for (domain, relation, source_id).
   Writes JSON {claim_id, scope, active, local_count, generalization, evidence_id}.
   Returns 1 on success, -1 on error. */
int anpm_claims_status(const char *store_path, const char *domain,
                       const char *relation, const char *source_id,
                       char **json_out);

/* Freeze a concrete transfer prediction for an unseen source before grading it.
   Writes the 64-char hex challenge_id to *challenge_id_out.
   Returns 1 on success, -1 on error. */
int anpm_claims_freeze_challenge(const char *store_path, const char *domain,
                                 const char *relation, const char *source_id,
                                 const char *prediction_json,
                                 char **challenge_id_out);

/* Record a verified trial under flock + atomic fsync/rename into
   <store>/teaching-v1/claims/<claim_id>/{<witness>.json, index.bin}.
   `trial_json` must be a JSON object with:
     domain, relation, source_id, teacher_id, checks ({target: bool, control: bool, ...}),
     and optional challenge (string|null) and evidence (object|null).
   Writes the resulting claim status JSON to *json_out.
   Returns 1 on success, -1 on error. */
int anpm_claims_record_trial(const char *store_path, const char *trial_json,
                             char **json_out);

/* List up to `limit` most recently modified claims as a JSON array of
   {domain, relation, sources, active, scope}.
   Returns 1 on success, -1 on error. */
int anpm_claims_recent(const char *store_path, size_t limit, char **json_out);

#ifdef __cplusplus
}
#endif
