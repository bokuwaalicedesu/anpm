#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Returns 1 if `before_json` and `after_json` are exact integer-IR equivalents for `contract_json`,
   0 if not equivalent (or unknown contract), -1 on internal error. */
int anpm_goods_verify_program(const char *contract_json,
                              const char *before_json,
                              const char *after_json);
int anpm_goods_decode_integer(const uint8_t *blob, size_t blob_len,
                              uint32_t output_count, char **json_out);
int anpm_goods_eval_integer(const uint8_t *blob, size_t blob_len,
                            int64_t arg0, int64_t arg1,
                            uint32_t output_count, char **json_out);
int anpm_goods_eval_symbolic(const uint8_t *blob, size_t blob_len,
                             const char *arg0, const char *arg1,
                             uint32_t output_count, char **json_out);
int anpm_goods_source_assignments(const uint8_t *blob, size_t blob_len,
                                  const char *arg0, const char *arg1,
                                  const char *output_names_json,
                                  char **json_out);
int anpm_goods_iter_candidates(const char *contract_json,
                               const char *program_json,
                               char **json_out);
int anpm_goods_describe_program(const char *contract_json,
                                const char *program_json,
                                char **json_out);
int anpm_goods_check_math(const char *kind, const uint8_t *blob,
                          size_t blob_len, char **json_out);
int anpm_goods_order_for_ports(const char *requested_json,
                               const char *bound_json,
                               const char *interfaces_json,
                               char **json_out);
int anpm_goods_compile_function(const char *kind, const char *answer,
                                uint8_t **out, size_t *out_len);
int anpm_goods_extract_actions(const char *answer, uint8_t **out, size_t *out_len);
int anpm_goods_compile_actions(const char *answer, uint8_t **out, size_t *out_len);
int anpm_goods_action_names(const uint8_t *blob, size_t blob_len, char **json_out);
int anpm_goods_cli_lines(const uint8_t *blob, size_t blob_len, char **json_out);

#ifdef __cplusplus
}
#endif
