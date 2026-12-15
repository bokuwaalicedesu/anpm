#pragma once
#ifdef __cplusplus
extern "C" {
#endif

/* Return 1 to open the renderer, 0 for an ordinary engine request.
 * Compatibility with the existing desktop's explicit image command surface.
 * This does not admit or run a scene. */
int anpm_desktop_scene_requested(const char *store_path, const char *prompt);

#ifdef __cplusplus
}
#endif
