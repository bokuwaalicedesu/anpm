#pragma once
#include "anpm/store.h"
#ifdef __cplusplus
extern "C" {
#endif

/* Check the observed teacher and native ASG1 reconstruction before admitting a scene.
   prepare and validate are read-only. admit rechecks both artifacts and uses the
   caller's existing store, hooks and checkpoint policy. Return 1, 0 (withheld) or
   -1 (invalid arguments/internal error). Free out via anpm_grounded_free. */
int anpm_scene_qualify(anpm_store *store, const char *store_path,
                      const char *request_json, char **out);

#ifdef __cplusplus
}
#endif
