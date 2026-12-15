#pragma once
#ifdef __cplusplus
extern "C" {
#endif
/* One long-lived owner per resolved store. The caller owns the returned handle.
 * Start returns 1 for an owner, 0 if disabled or already owned, -1 on error.
 * Options are optional JSON {"poll_ms":1000} (range 25..60000).
 * Existing ANPM_AUTO_SLEEP, sleep policy and ANPM_ROUTER_TEACHING settings
 * remain authoritative. No detached processes, signal handlers or queue copies.
 * Stop waits for in-flight work. Do not call status concurrently with stop. */
int anpm_maintenance_start(const char *store, const char *options_json, void **handle);
struct anpm_store;
/* Replace Python notification hooks on the desktop RAM store. */
void anpm_maintenance_attach_store(struct anpm_store *store);
void anpm_attach_learning_thread(void);
int anpm_learning_status(const char *store, char **json_out);
int anpm_learning_step(const char *store, char **json_out);
int anpm_maintenance_status(void *handle, char **json_out);
void anpm_maintenance_stop(void *handle);
void anpm_maintenance_free(void *p);
const char *anpm_maintenance_error(void);
#ifdef __cplusplus
}
#endif
