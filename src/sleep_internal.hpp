#pragma once
#include "anpm/arena.h"
#include "anpm/direct.h"
#include "anpm/goods_ir.h"
#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/packed_index.h"
#include "anpm/ram_guard.h"
#include "anpm/sleep.h"
#include "anpm/store.h"

#include <nlohmann/json.hpp>

#include <array>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace anpm::sleep_detail {

using json = nlohmann::json;
namespace fs = std::filesystem;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;
using CheckFn = std::function<void()>;

/* Constants matching Python reference modules */
inline constexpr const char *kGenerationDirectory = "consolidated-v1";
inline constexpr const char *kAutoSleepDirectory = "sleep-v1";
inline constexpr const char *kSelectionPolicy = "packed-graph-bytes-v1";
inline constexpr const char *kFixturePolicy = "isolated-benchmark-v1";
inline constexpr const char *kBenchmarkMarker = ".anpm-benchmark-workspace";
inline constexpr const char *kExprSchema = "anpm.expression-dag.v1";
inline constexpr const char *kExprPrefix = "expr.v1.";
inline constexpr const char *kForegroundProtocol = "enrolled-idle-v1";
inline constexpr int kRamFloorPercent = 10;
inline constexpr size_t kMaxCandidates = 24;
inline constexpr size_t kMaxGroups = 12;
inline constexpr size_t kMaxHelpers = 3;
inline constexpr uint32_t kNoNode = UINT32_MAX;

inline constexpr std::array<const char *, 12> kExprNames = {
    "base", "rate", "1", "100", "add", "subtract",
    "multiply", "divide", "parameter", "whole", "per_unit", "share"};

/* Typed domain exceptions mapped to anpm_sleep_status codes */
struct SleepError : std::runtime_error {
    int code;
    int err;
    SleepError(int c, const std::string &msg, int e = 0)
        : std::runtime_error(msg), code(c), err(e) {}
};

struct StaleGenerationError : SleepError {
    explicit StaleGenerationError(const std::string &msg)
        : SleepError(ANPM_SLEEP_ERR_STALE, msg) {}
};

struct LowMemorySleepError : SleepError {
    explicit LowMemorySleepError(const std::string &msg)
        : SleepError(ANPM_SLEEP_ERR_LOW_MEMORY, msg) {}
};

struct ForegroundPriorityError : SleepError {
    explicit ForegroundPriorityError(const std::string &msg)
        : SleepError(ANPM_SLEEP_ERR_FOREGROUND, msg) {}
};

struct CandidateMismatchError : SleepError {
    explicit CandidateMismatchError(const std::string &msg)
        : SleepError(ANPM_SLEEP_ERR_MISMATCH, msg) {}
};

struct NativeRangeSleepError : SleepError {
    explicit NativeRangeSleepError(const std::string &msg)
        : SleepError(ANPM_SLEEP_ERR_RANGE, msg) {}
};

struct OsSleepError : SleepError {
    OsSleepError(int e, const std::string &msg)
        : SleepError(ANPM_SLEEP_ERR, msg, e) {}
};

/* Error state & allocation helpers (defined in sleep_generation.cpp) */
void clear_error();
void set_error(const std::string &msg, int err = 0);
const char *last_error();
int last_errno();

char *dup_string(std::string_view s);
uint8_t *dup_bytes(const uint8_t *p, size_t n);

inline std::string take_store_string(char *p) {
    if (!p) return {};
    std::string s(p);
    anpm_store_free(p);
    return s;
}

inline Bytes take_store_bytes(uint8_t *p, size_t n) {
    if (!p) return {};
    Bytes b(p, p + n);
    anpm_store_free(p);
    return b;
}

[[noreturn]] void throw_store_error(const char *fallback = "Native store error");

template <typename Fn>
int wrap_c_api(Fn &&fn) {
    clear_error();
    try {
        return fn();
    } catch (const SleepError &e) {
        set_error(e.what(), e.err);
        return e.code;
    } catch (const std::exception &e) {
        set_error(e.what(), 0);
        return ANPM_SLEEP_ERR;
    } catch (...) {
        set_error("Unknown native sleep error", 0);
        return ANPM_SLEEP_ERR;
    }
}

CheckFn make_check(anpm_sleep_check_fn fn, void *ctx);

/* Crypto, hex, canonical JSON, binary encoding & filesystem helpers */
Digest sha256_bytes(const void *data, size_t len);
Digest sha256_sv(std::string_view sv);
uint32_t crc32_bytes(const uint8_t *data, size_t len);
std::string to_hex(const uint8_t *data, size_t len);
std::string to_hex(const Digest &d);
bool is_hex64(std::string_view s);
bool from_hex(std::string_view hex, Bytes &out);
bool from_hex_digest(std::string_view hex, Digest &out);
uint32_t read_u32le(const uint8_t *p);
void append_u32le(Bytes &dst, uint32_t v);

std::string canonical_json(const json &j);
std::string contract_id_hex(const json &contract);
bool is_strict_int(const json &j);
bool is_strict_number(const json &j);

fs::path resolve_store_path(const char *raw);
fs::path resolve_path(const fs::path &p);
bool path_is_relative_to(const fs::path &path, const fs::path &base);
std::vector<std::string> path_components(const fs::path &p);
Bytes read_entire_file(const fs::path &p);
void fsync_dir(const fs::path &p);
void ensure_dir_synced(const fs::path &p);
void atomic_write_file(const fs::path &dest, const uint8_t *data, size_t len,
                       const char *prefix = ".writing-");
void atomic_write_file(const fs::path &dest, const Bytes &data,
                       const char *prefix = ".writing-");
void atomic_write_file(const fs::path &dest, std::string_view data,
                       const char *prefix = ".writing-");

struct FileLock {
    int fd = -1;
    FileLock() = default;
    FileLock(const fs::path &lock_file, bool exclusive, bool create = true);
    FileLock(FileLock &&o) noexcept : fd(o.fd) { o.fd = -1; }
    FileLock &operator=(FileLock &&o) noexcept;
    FileLock(const FileLock &) = delete;
    FileLock &operator=(const FileLock &) = delete;
    ~FileLock();
    void release();
};

std::string random_uuid_hex();
uint64_t monotonic_ns();
double monotonic_sec();
double wall_epoch_sec();
bool is_wsl_host();
void require_ram_headroom_cpp();

/* ============================================================================
 * Arbitrary-precision signed BigInt and exact reduced rational BigRat
 * ============================================================================ */
struct BigInt {
    static constexpr uint32_t kBase = 1000000000u;
    bool neg = false;
    std::vector<uint32_t> limbs; /* little-endian base 1e9 */

    BigInt() = default;
    BigInt(int64_t v);
    static BigInt from_string(std::string_view s);

    void normalize();
    bool is_zero() const { return limbs.empty(); }
    std::string to_string() const;
    bool fits_i64(int64_t &out) const;

    static int cmp_abs(const BigInt &a, const BigInt &b);
    static int cmp(const BigInt &a, const BigInt &b);
    static BigInt add_abs(const BigInt &a, const BigInt &b);
    static BigInt sub_abs(const BigInt &a, const BigInt &b); /* assumes |a| >= |b| */
    static void divmod_abs(const BigInt &a, const BigInt &b, BigInt &q, BigInt &r);
    static BigInt gcd(BigInt a, BigInt b);

    BigInt operator-() const;
    BigInt operator+(const BigInt &o) const;
    BigInt operator-(const BigInt &o) const;
    BigInt operator*(const BigInt &o) const;
    BigInt operator/(const BigInt &o) const;
    BigInt operator%(const BigInt &o) const;

    bool operator==(const BigInt &o) const { return cmp(*this, o) == 0; }
    bool operator!=(const BigInt &o) const { return cmp(*this, o) != 0; }
    bool operator<(const BigInt &o) const { return cmp(*this, o) < 0; }
    bool operator<=(const BigInt &o) const { return cmp(*this, o) <= 0; }
    bool operator>(const BigInt &o) const { return cmp(*this, o) > 0; }
    bool operator>=(const BigInt &o) const { return cmp(*this, o) >= 0; }
};

struct BigRat {
    BigInt num;
    BigInt den{1};

    BigRat() = default;
    BigRat(int64_t n) : num(n), den(1) {}
    BigRat(int64_t n, int64_t d) : num(n), den(d) { reduce(); }
    BigRat(BigInt n, BigInt d) : num(std::move(n)), den(std::move(d)) { reduce(); }

    static BigRat from_string(std::string_view s);
    static BigRat from_json(const json &v);

    void reduce();
    bool is_zero() const { return num.is_zero(); }
    std::string to_string() const;
    bool to_anpm_ratio(anpm_ratio &out) const;

    BigRat operator+(const BigRat &o) const;
    BigRat operator-(const BigRat &o) const;
    BigRat operator*(const BigRat &o) const;
    BigRat operator/(const BigRat &o) const;
    bool operator==(const BigRat &o) const { return num == o.num && den == o.den; }
    bool operator!=(const BigRat &o) const { return !(*this == o); }
    bool operator<(const BigRat &o) const;
};

/* ============================================================================
 * Shared Domain Structures
 * ============================================================================ */
struct LinkRec {
    std::string parent;
    std::string target;
    std::string role;
    std::string input_type;
    std::string output_type;
    bool operator==(const LinkRec &) const = default;
};

json link_to_json(const LinkRec &l);
LinkRec link_from_json(const json &j);
std::pair<std::vector<LinkRec>, json> link_inventory_cpp(const fs::path &store_dir);
bool link_resolve_cpp(const fs::path &store_dir, const json &parent_contract,
                      const std::string &role, const json &target_contract,
                      const std::string &input_type, const std::string &output_type);
LinkRec link_remember_cpp(const fs::path &store_dir, const json &parent_contract,
                          const std::string &role, const json &target_contract,
                          const std::string &input_type, const std::string &output_type);
json link_publish_active_cpp(const fs::path &store_dir, const std::vector<LinkRec> &links);

struct NumericPort {
    std::string shape;
    std::set<std::string> roles;
    std::string kind;
    std::set<uint32_t> ancestors;
    uint32_t work = 0;
};

struct PatternStep {
    uint8_t op = 0;
    std::vector<uint8_t> inputs;
    bool operator==(const PatternStep &) const = default;
    bool operator<(const PatternStep &o) const {
        if (op != o.op) return op < o.op;
        return inputs < o.inputs;
    }
};
using Pattern = std::vector<PatternStep>;

struct PackedRec {
    Bytes contract;
    Bytes program;
    Bytes provenance;
    Bytes nodes;
    Bytes edges;
    bool numeric_qualified = false;

    Bytes serialize() const;
    json executable_fields() const;
    json to_public(bool include_evidence) const;
    size_t resident_weight() const;
    bool operator==(const PackedRec &o) const {
        return contract == o.contract && program == o.program &&
               provenance == o.provenance && nodes == o.nodes && edges == o.edges;
    }
};

PackedRec read_packed_checkpoint(const fs::path &file, const std::string &expected_hex);

struct RootRec {
    Digest key{};
    std::string key_hex;
    json contract;
    PackedRec record;
    int64_t changed_ns = 0;
    Pattern pattern;
};

struct GroupSite {
    size_t root_index = 0;
    size_t first = 0;
    size_t last = 0;
};

struct OverlapGroup {
    std::string name;
    Pattern pattern;
    std::vector<GroupSite> sites;
};

struct CandidateSpec {
    std::vector<std::string> names;
    bool nested = false;
    bool operator==(const CandidateSpec &) const = default;
};

struct DirectOwner {
    void *ptr = nullptr;
    size_t size = 0;
    DirectOwner(const uint8_t *blob, size_t len);
    ~DirectOwner();
    DirectOwner(const DirectOwner &) = delete;
    DirectOwner &operator=(const DirectOwner &) = delete;
};

struct DirectRunResult {
    json rows; /* array of {value, operations, reused, executed_nodes, node_values} */
    uint32_t helper_descents = 0;
    uint32_t operations = 0;
};

struct DirectImageCpp {
    std::shared_ptr<DirectOwner> owner;

    explicit DirectImageCpp(const uint8_t *blob, size_t len);
    void close() { owner.reset(); }
    bool is_open() const { return owner != nullptr; }

    std::optional<json> lookup_execution_id(const Digest &key) const;
    std::optional<json> lookup_execution(const json &contract) const;
    bool lookup_view(const Digest &key, anpm_direct_view &out) const;
    json stats() const;
    std::optional<std::pair<uint32_t, uint32_t>>
    ports(const LinkRec &link, const json &parent_contract,
          const json &target_contract) const;
    DirectRunResult run_direct(const fs::path &store_path, const json &parts,
                               const std::map<std::string, std::vector<LinkRec>> &by_target) const;
    uint64_t clock_direct(const fs::path &store_path, const json &parts,
                          const std::map<std::string, std::vector<LinkRec>> &by_target,
                          uint32_t repetitions) const;
};

struct ForegroundState {
    bool busy = false;
    uint64_t latest_ns = 0;
};

/* ============================================================================
 * Cross-TU Internal Functions
 * ============================================================================ */

/* dendrite_numeric.cpp */
std::string numeric_family(const json &contract);
std::string numeric_semantic_leaf(const std::string &op, const json &contract);
std::vector<NumericPort> analyze_numeric_graph(const json &contract, const json &graph);
std::vector<BigRat> eval_numeric_values(const json &graph, const json &contract,
                                        const BigRat &base, const BigRat &param);
LinkRec make_numeric_link(const json &parent_contract, uint32_t ai,
                          const json &target_contract, uint32_t bi,
                          const NumericPort &site);
std::optional<std::pair<uint32_t, uint32_t>>
check_numeric_ports(const LinkRec &link, const json &parent_contract,
                    const json &parent_graph, const json &target_contract,
                    const json &target_graph);
json run_native_arena_parts(const json &parts, const std::vector<LinkRec> &links);
json discover_numeric_cpp(const fs::path &store_path, const CheckFn &check);
json evaluate_numeric_request_cpp(const fs::path &store_path, const json &requests);
json discover_training_cpp(const fs::path &store_path, const CheckFn &check);

/* sleep_direct.cpp */
std::vector<RootRec> load_roots_cpp(const fs::path &store_path, const CheckFn &check);
std::vector<OverlapGroup> discover_groups_cpp(
    const std::vector<RootRec> &roots, const CheckFn &check,
    const std::map<std::string, size_t> *priority = nullptr);
std::vector<CandidateSpec> generate_candidates_cpp(const std::vector<OverlapGroup> &groups);
std::vector<CandidateSpec> teacher_augmented_population_cpp(
    const std::vector<std::string> &group_names, const json &proposals);
std::pair<Bytes, json> pack_roots_cpp(
    const std::vector<RootRec> &roots,
    const std::vector<OverlapGroup> &groups,
    const std::vector<std::string> &names,
    bool nested,
    const CheckFn &check = nullptr);
json describe_groups_cpp(const std::vector<RootRec> &roots,
                         const std::vector<OverlapGroup> &groups);
void verify_arena_cpp(const fs::path &store_path, const Bytes &arena,
                      const CheckFn &check);
json scan_store_cpp(const fs::path &store_path, const CheckFn &check);

/* sleep_generation.cpp */
std::vector<fs::path> source_files_cpp(const fs::path &store_path);
std::string source_identity_cpp(const fs::path &store_path, const CheckFn &check = nullptr);
json start_head_json();
json read_head_cpp(const fs::path &store_path);
json read_head_from_folder(const fs::path &folder);
void check_results_cpp(const json &q, const std::string &source, const std::string &checksum);
void check_qualification_cpp(const json &q, const std::string &source, const std::string &checksum);
Bytes incumbent_image_cpp(const fs::path &store_path, const std::string &source,
                          const json &expected_head, const CheckFn &check);
std::string publish_or_stage_cpp(const fs::path &store_path, const Bytes &arena,
                                 const std::string &source, const json &expected_head,
                                 const json &qualification, const CheckFn &check,
                                 bool staged);
json rollback_cpp(const fs::path &store_path, const json &expected_head);
json collect_cpp(const fs::path &store_path);
std::string qualified_slot_cpp(const std::string &base, const std::string &source,
                               const json &baseline_head, const std::string &runtime_hash);
json ranked_challengers_cpp(const json &rows, const std::string &baseline_id, double limit);
json select_layout_cpp(const json &rows, const std::string &baseline_id, double limit);
json trace_uses_cpp(const fs::path &store_path, int limit, const CheckFn &check);
json plan_scan_cpp(const std::vector<RootRec> &roots, const fs::path &store_path,
                   const json &heat);

fs::path volatile_dir_cpp(const fs::path &store_path);
bool inhibited_cpp(const fs::path &store_path);
ForegroundState foreground_status_cpp(const fs::path &store_path);
void close_local_markers_cpp(const fs::path *only_store = nullptr);

/* sleep_cycle.cpp */
fs::path arena_library_path_cpp();
fs::path reference_dir_cpp();
std::string runtime_identity_cpp();
bool tracked_deployment_cpp(const json &profiles);
double p95_cpp(const std::vector<double> &samples);
double median_cpp(std::vector<double> values);
json run_cycle_cpp(const fs::path &store_path, const json &options,
                   const CheckFn &check);

/* component_sleep.cpp */
json component_context_cpp(const std::string &kind);
std::string component_id_cpp(const std::string &kind);
json claim_status_cpp(const fs::path &store_path, const std::string &domain,
                      const std::string &relation, const std::string &source_id);
json record_trial_cpp(const fs::path &store_path, const std::string &domain,
                      const std::string &relation, const std::string &source_id,
                      const std::string &teacher_id, const json &checks,
                      const json &evidence);
std::optional<json> recover_component_intent_cpp(const fs::path &journal_path,
                                                 const fs::path &store_path);
std::string commit_component_cpp(const fs::path &store_path, const std::string &kind,
                                 const json &candidate_program,
                                 const std::optional<json> &expected_head,
                                 const std::optional<fs::path> &journal_path,
                                 const json *decision_for_journal,
                                 const CheckFn &check);
std::optional<json> consolidate_components_cpp(const fs::path &store_path,
                                               const CheckFn &check,
                                               const std::optional<json> &expected_head,
                                               const std::optional<fs::path> &journal_path);

/* auto_sleep.cpp */
bool auto_sleep_enabled_cpp(const fs::path &store_path);
void auto_sleep_prepare_cpp(const fs::path &store_path);
void auto_sleep_notify_cpp(const fs::path &store_path, const std::string &reason,
                           const std::optional<std::string> &event_id);
void auto_sleep_resume_cpp(const fs::path &store_path);

} // namespace anpm::sleep_detail
