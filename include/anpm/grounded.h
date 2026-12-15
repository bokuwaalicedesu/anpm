#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Thread-local last error string (empty string if no error). */
const char *anpm_grounded_last_error(void);

/* Free a heap buffer returned by any function in this header. */
void anpm_grounded_free(void *ptr);

/* Common return codes for functions below:
 *   1 = matched / succeeded / valid / admitted
 *   0 = no-match / abstained / deferred / guard rejection (detail JSON written if applicable)
 *  -1 = invalid arguments, malformed JSON, or internal/OS error (see anpm_grounded_last_error())
 */

/* 1. Grounded Ops, Evaluator & Compiler (src/grounded_ops.cpp) */
int anpm_grounded_bind(const char *prompt, const char *observations_json, char **json_out);
int anpm_grounded_contract(const char *spec_json, char **json_out);
int anpm_grounded_compile(const char *spec_json, const char *teacher_json, char **json_out);
int anpm_grounded_execute(const char *graph_json, const char *inputs_json, char **json_out);
int anpm_grounded_validate(const char *graph_json, const char *spec_json,
                           const char *teacher_json, char **evidence_json_out);

/* 2. Grounded Vision, Dendrites, Museum & Desktop Serving (src/grounded_vision.cpp) */
int anpm_grounded_vision_parse(const char *ocr_json, const char *prompt, char **json_out);
int anpm_grounded_dendrites_discover(const char *store_path, char **json_out);
int anpm_grounded_dendrites_resolve(const char *store_path, const char *req_json, char **json_out);
int anpm_grounded_handle(const char *store_path, const char *prompt,
                         const char *reference_iso, const char *image_json, char **json_out);
int anpm_museum_perceive(const char *ocr_json, char **json_out);

/* 3. Oven Composition & Scene Bridge/Memory/Edit Intent (src/oven_scene.cpp) */
int anpm_oven_compose(const char *store_path, const char *prompt,
                      const char *image_json, char **json_out);
int anpm_scene_edit_intent(const char *prompt, char **json_out);
int anpm_scene_memory_lookup(const char *store_path, const char *spec_json, char **json_out);
int anpm_scene_memory_admit(const char *store_path, const char *spec_json,
                            const char *program_json, const char *provenance_json,
                            char **json_out);
int anpm_scene_bridge_handle(const char *store_path, const char *scene_spec_json,
                             char **json_out);

#ifdef __cplusplus
}
#endif
