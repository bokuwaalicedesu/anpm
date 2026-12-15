#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

int anpm_ram_cgroup_limits(const char *proc_dir, const char *cgroup_mount,
                           char **out_json);
int anpm_ram_host_memory(uint64_t *available_bytes, uint64_t *total_bytes);
int anpm_ram_snapshot(int include_wsl_host, char **out_json);
/* Returns 1 if headroom >= floor_percent, 0 if breached (out_error_json has message+snapshot), -1 on error */
int anpm_ram_require_headroom(int floor_percent, int include_wsl_host,
                              char **out_json);

#ifdef __cplusplus
}
#endif
