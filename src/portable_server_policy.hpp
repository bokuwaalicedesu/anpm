#pragma once
#include "anpm/portable.h"

namespace anpm::portable_detail {
// Native discovery uses atomic files, a per-job lock and serialized writers.
// External ABI hooks retain their original single-mutex execution contract.
int start_server(const char *store_path, const char *host, uint16_t port,
                 const anpm_portable_server_hooks *hooks, anpm_portable_server **out,
                 uint16_t *bound_port_out, bool concurrent_reads);
}
