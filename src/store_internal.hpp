#pragma once
#include <nlohmann/json.hpp>
#include <array>
#include <cstdint>
#include <filesystem>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace anpm::store_detail {

using json = nlohmann::json;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;

struct OsError : std::runtime_error {
    int err;
    OsError(int e, const std::string &msg) : std::runtime_error(msg), err(e) {}
};

void clear_error();
void set_error(const std::string &msg, int err = 0);
const char *last_error();
int last_errno();

char *dup_string(std::string_view s);
uint8_t *dup_bytes(const uint8_t *p, size_t n);

Digest sha256_bytes(const void *data, size_t len);
Digest sha256_sv(std::string_view sv);
std::string to_hex(const uint8_t *data, size_t len);
std::string to_hex(const Digest &d);
bool from_hex(std::string_view hex, Bytes &out);
bool from_hex_digest(std::string_view hex, Digest &out);

std::string canonical_json(const json &j);
std::string canonical_json_str(std::string_view raw);
Digest contract_digest(const json &contract);
std::string contract_id_hex(const json &contract);

uint32_t read_u32le(const uint8_t *p);
void append_u32le(Bytes &dst, uint32_t v);
uint32_t crc32_bytes(const uint8_t *data, size_t len);

Bytes zlib_compress_level1(const uint8_t *data, size_t len);
Bytes zlib_decompress_bounded(const uint8_t *data, size_t len, size_t max_bytes = 64u << 20);
Bytes pack_evidence_json(const json &ev);
json unpack_evidence_bytes(const uint8_t *data, size_t len);
bool is_numeric_qualified(const json &ev);

Bytes read_entire_file(const std::filesystem::path &p);
void fsync_directory(const std::filesystem::path &p);
void ensure_directory_synced(const std::filesystem::path &p);

/* Internal C++ helpers for graph codec */
std::pair<Bytes, Bytes> pack_graph_cpp(const json &graph, const json &program);
json unpack_graph_cpp(const uint8_t *codes, size_t codes_len, const uint8_t *edges, size_t edges_len);
json read_v1_graph_cpp(const uint8_t *codes, size_t codes_len, const uint8_t *edges, size_t edges_len);
void layout_graph_cpp(const uint8_t *codes, size_t codes_len, const uint8_t *edges, size_t edges_len,
                      uint32_t &width, uint32_t &node_count, uint32_t &edge_count);

/* Internal C++ helper for goods_ir program equivalence */
bool goods_verify_program_cpp(const json &contract, const json &before, const json &after);

} // namespace anpm::store_detail
