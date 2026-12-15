#pragma once
#include "anpm/goods_ir.h"
#include "anpm/graph_codec.h"
#include "anpm/portable.h"
#include "anpm/ram_guard.h"
#include "anpm/store.h"
#include "anpm/teaching_claims.h"

#include <nlohmann/json.hpp>

#include <array>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace anpm::portable_detail {

using json = nlohmann::json;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;
namespace fs = std::filesystem;

inline constexpr const char *kPortableRoot = "portable-teaching-v1";
inline constexpr const char *kPortableCatalog = "portable-teaching-v1/catalog.json";
inline constexpr const char *kPortableMarker = "portable-teaching-v1/imported-bundle.json";
inline constexpr const char *kBundleFormat = "anpm.portable-bundle.v1";

struct OsError : std::runtime_error {
    int err;
    OsError(int e, const std::string &msg) : std::runtime_error(msg), err(e) {}
};

/* Error & allocation helpers (defined in portable_capabilities.cpp) */
void clear_error();
void set_error(const std::string &msg, int err = 0);
const char *last_error();
int last_errno();

char *dup_string(std::string_view s);
uint8_t *dup_bytes(const uint8_t *src, size_t n);

/* Hashing, hex & canonical JSON helpers */
Digest sha256_bytes(const void *data, size_t len);
Digest sha256_sv(std::string_view sv);
std::string to_hex(const uint8_t *data, size_t len);
std::string to_hex(const Digest &d);
bool is_hex64(std::string_view s);
bool from_hex(std::string_view hex, Bytes &out);
bool from_hex32(std::string_view hex, Digest &out);

uint32_t crc32_bytes(const uint8_t *data, size_t len);
void check_finite_json(const json &j);
std::string canonical_json(const json &j);
std::string id_of(const json &j);
size_t utf8_codepoints(std::string_view s);
bool has_non_space(std::string_view s);

/* Strict JSON parser rejecting duplicate keys, non-finite numbers, and excessive depth. */
json strict_json_parse(std::string_view input);

/* Local Draft 2020-12 JSON Schema validator (rejects external $ref/$dynamicRef/$id). */
void validate_json_schema(const json &value, const json &schema);

/* Transport secret screening. Throws std::invalid_argument if a credential key is present. */
void check_no_transport_secrets(const json &value);

/* Identifier regex validators */
bool is_valid_lesson_id(std::string_view s);
bool is_valid_capability_name(std::string_view s);

/* Filesystem & locking helpers */
fs::path expand_home(std::string_view raw);
fs::path expand_and_resolve(std::string_view raw);
void fsync_dir(const fs::path &dir);
void ensure_dir_synced(const fs::path &p);
void atomic_write_bytes(const fs::path &target, std::string_view prefix,
                        const uint8_t *data, size_t len);
void save_json_atomic(const fs::path &target, const json &obj);
Bytes read_file_bytes(const fs::path &p, bool &found);
json read_json_file(const fs::path &p);

struct FileLock {
    int fd = -1;
    explicit FileLock(const fs::path &lock_path);
    ~FileLock();
    FileLock(const FileLock &) = delete;
    FileLock &operator=(const FileLock &) = delete;
};

/* RAII wrapper around libanpm_store.so anpm_store* */
struct StoreGuard {
    anpm_store *handle = nullptr;
    fs::path dir;
    explicit StoreGuard(const fs::path &store_dir, uint64_t budget_bytes = 0);
    ~StoreGuard();
    StoreGuard(const StoreGuard &) = delete;
    StoreGuard &operator=(const StoreGuard &) = delete;
};

/* C++ wrappers around libanpm_store.so and teaching_claims */
std::optional<json> store_lookup_cpp(anpm_store *store, const json &contract);
std::optional<json> store_lookup_execution_cpp(anpm_store *store, const json &contract);
std::optional<json> store_lookup_id_cpp(anpm_store *store, const std::string &hex_id,
                                        bool include_evidence);
std::optional<json> store_lookup_execution_id_cpp(anpm_store *store, const std::string &hex_id);
json store_admit_cpp(anpm_store *store, const json &contract, const json &program,
                     const json &evidence);
void store_flush_cpp(anpm_store *store, const json &contract);

std::pair<std::string, fs::path> claims_where_cpp(const fs::path &store_dir,
                                                  const std::string &domain,
                                                  const std::string &relation);
Digest claims_source_hash_cpp(const std::string &source_id);
json claims_status_cpp(const fs::path &store_dir, const std::string &domain,
                       const std::string &relation, const std::string &source_id);
json claims_record_trial_cpp(const fs::path &store_dir, const json &trial);

/* Goods component contracts */
json goods_context_cpp(std::string_view kind);
std::string goods_identifier_cpp(std::string_view kind);

/* Capabilities internal API */
struct CapabilityInfo {
    std::string name;
    std::string version;
    json contract;
    std::string graph_id;
    std::string claim_domain;
    std::vector<std::string> inputs;
    std::vector<std::string> outputs;
    std::string instruction;
    json proposal_schema;
    std::vector<std::string> teaching_examples;
    std::optional<json> revision_schema;
    std::string revision_instruction;
    bool has_diagnose = false;

    std::function<Bytes(const json &)> compile_fn;
    std::function<json(const Bytes &)> check_fn;
    std::function<std::string(const json &)> diagnose_fn;

    json accepted_schema() const;
    json description() const;
};

std::vector<CapabilityInfo> get_registry_ordered();
CapabilityInfo require_capability(std::string_view name);
std::optional<CapabilityInfo> find_capability(std::string_view name);

/* Teaching internal API */
json describe_cpp(const fs::path &store_dir);
std::optional<json> recover_cpp(const fs::path &store_dir);
json get_result_cpp(const fs::path &store_dir, const std::string &lesson_id);
bool verify_installed_cpp(const fs::path &store_dir, const std::string &lesson_id);
json submit_lesson_cpp(const fs::path &store_dir, const json &submit_obj);
json teach_capability_cpp(const fs::path &store_dir, const json &req_obj,
                          anpm_portable_teacher_cb teacher_cb, void *ctx);

/* Answers internal API */
struct BoundPurchase {
    std::string item;
    int64_t quantity = 0;
    int64_t unit_price_cents = 0;
    int64_t rate_bps = 0;
    bool show_tax = false;
};

std::optional<BoundPurchase> bind_purchase_cpp(std::string_view prompt);
json offline_answer_cpp(const fs::path &store_dir, std::string_view prompt);

/* Bundle internal API */
bool allowed_bundle_path(std::string_view name);
json export_store_cpp(const fs::path &store_dir, const fs::path &archive_path);
json import_store_cpp(const fs::path &archive_path, const fs::path &destination_dir);

} // namespace anpm::portable_detail
