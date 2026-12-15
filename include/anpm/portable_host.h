#pragma once
#include "anpm/portable.h"

#ifdef __cplusplus
extern "C" {
#endif

/* The domain-aware host uses the normal loopback service and stop function.
   Clients embedding the base server may still supply their own callbacks. */
int anpm_portable_host_start(const char *store_path, const char *host, uint16_t port,
                             anpm_portable_server **out, uint16_t *bound_port_out);

/* Host-initiated lesson using the configured transport. Never exposed as an
   inbound proposal. The successful result is owned by anpm_portable_free. */
int anpm_portable_host_teach(const char *store_path, const char *capability,
                             const char *lesson_id, char **json_out);
#ifdef __cplusplus
}
#endif
