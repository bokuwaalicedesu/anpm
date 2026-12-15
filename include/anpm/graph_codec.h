#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

int anpm_graph_pack(const char *graph_json, const char *program_json,
                    uint8_t **codes_out, size_t *codes_len,
                    uint8_t **edges_out, size_t *edges_len);
int anpm_graph_unpack(const uint8_t *codes, size_t codes_len,
                      const uint8_t *edges, size_t edges_len,
                      char **graph_json_out);
int anpm_graph_read_v1(const uint8_t *codes, size_t codes_len,
                       const uint8_t *edges, size_t edges_len,
                       char **graph_json_out);
int anpm_graph_layout(const uint8_t *codes, size_t codes_len,
                      const uint8_t *edges, size_t edges_len,
                      uint32_t *width_out, uint32_t *nodes_out,
                      uint32_t *edges_out);
int anpm_graph_node_encoding(const char *graph_json, uint32_t index,
                             char **json_out);
int anpm_graph_registry_json(const char *schema, char **json_out);
const char *anpm_store_last_error(void);
void anpm_store_free(void *ptr);

#ifdef __cplusplus
}
#endif
