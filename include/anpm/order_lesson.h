#pragma once
#ifdef __cplusplus
extern "C" {
#endif
/* Verify a local curriculum's observed inputs against their source wording and
 * execute both permutations using the installed numerical pathways. Output is
 * a JSON array of candidate USD totals in lesson order. Free via anpm_retail_free.
 * Returns 1 on success or -1 with anpm_retail_last_error. */
int anpm_order_verify_inputs(const char *store_path, const char *lessons_json, char **json_out);
#ifdef __cplusplus
}
#endif
