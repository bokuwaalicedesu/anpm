#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef void (*anpm_commit_hook)(void *ctx, const char *store_dir,
                                 const char *reason, const char *path);

int anpm_canonical_json(const char *raw_json, char **out_json);
int anpm_contract_id(const char *contract_json, char out_hex[65]);

int anpm_link_pack(const char *parent_hex, const char *target_hex,
                   const char *role, const char *input_type,
                   const char *output_type, uint8_t **out_bytes,
                   size_t *out_len);
int anpm_link_unpack(const uint8_t *data, size_t len, char **out_json);

int anpm_link_remember(const char *store_dir, const char *parent_contract_json,
                       const char *role, const char *target_contract_json,
                       const char *input_type, const char *output_type,
                       anpm_commit_hook before_hook, anpm_commit_hook after_hook,
                       void *hook_ctx, char **out_link_json);
int anpm_link_resolve(const char *store_dir, const char *parent_contract_json,
                      const char *role, const char *target_contract_json,
                      const char *input_type, const char *output_type);
int anpm_link_inventory(const char *store_dir, char **out_json);
int anpm_link_matching_targets(const char *store_dir,
                               const char *parent_contract_json,
                               const char *role, const char *input_type,
                               const char *output_type, char **out_json);
int anpm_link_active_set(const char *store_dir, char **out_json);
int anpm_link_publish_active(const char *store_dir, const char *links_json,
                             anpm_commit_hook before_hook,
                             anpm_commit_hook after_hook, void *hook_ctx,
                             char **out_retired_json);

#ifdef __cplusplus
}
#endif
