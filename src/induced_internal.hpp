#pragma once
#include "anpm/goods_ir.h"
#include "anpm/graph_codec.h"
#include "anpm/induced.h"
#include "anpm/links.h"
#include "anpm/ram_guard.h"
#include "anpm/store.h"
#include "anpm/teaching_claims.h"
#include "anpm/transport.h"

#include <nlohmann/json.hpp>

#include <array>
#include <cstdint>
#include <filesystem>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace anpm::induced_detail {

using json = nlohmann::json;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;
using u128 = unsigned __int128;
namespace fs = std::filesystem;

/* ---------- Exception types ---------- */

struct OsError : std::runtime_error {
    int err;
    OsError(int e, const std::string &msg) : std::runtime_error(msg), err(e) {}
};

struct InductionError : std::invalid_argument {
    json stats;
    InductionError(const std::string &reason, json st = json::object())
        : std::invalid_argument(reason), stats(std::move(st)) {}
};

struct IncompleteProbeError : std::runtime_error {
    json receipt;
    IncompleteProbeError(const std::string &msg, json r)
        : std::runtime_error(msg), receipt(std::move(r)) {}
};

struct UnfinishedRoleProbeError : std::invalid_argument {
    explicit UnfinishedRoleProbeError(const std::string &msg)
        : std::invalid_argument(msg) {}
};

/* ---------- Error & allocation helpers (defined in induced_programs.cpp) ---------- */

void clear_error();
void set_error(const std::string &msg, int err = 0);
const char *last_error();
int last_errno();
char *dup_string(std::string_view s);

/* ---------- UTF-8 / Unicode indexing & helpers ---------- */

struct Utf8View {
    std::string raw;
    std::vector<char32_t> cps;
    std::vector<size_t> byte_pos; // size == cps.size() + 1

    explicit Utf8View(std::string_view s);
    size_t len() const { return cps.size(); }
    std::string slice(size_t cp_start, size_t cp_end) const;
    size_t byte_to_cp(size_t byte_idx) const;
};

size_t utf8_codepoints(std::string_view s);
bool is_ascii_str(std::string_view s);
bool is_unicode_word_cp(char32_t cp);
bool is_unicode_alpha_cp(char32_t cp);
bool is_unicode_digit_cp(char32_t cp);
bool is_unicode_space_cp(char32_t cp);
bool is_unicode_printable_str(std::string_view s);
char32_t unicode_casefold_cp(char32_t cp);
std::string unicode_casefold(std::string_view s);
std::string ascii_lower(std::string_view s);
std::string collapse_ws(std::string_view s);
std::string trim_ws(std::string_view s);
bool has_non_space(std::string_view s);

/* ---------- 128-bit unsigned arithmetic ---------- */

u128 u128_pow(uint64_t base, uint64_t exp);
std::string u128_to_string(u128 v);
std::optional<u128> parse_u128(std::string_view s);

/* ---------- Hashing, hex & JSON helpers ---------- */

Digest sha256_bytes(const void *data, size_t len);
Digest sha256_sv(std::string_view sv);
std::string to_hex(const uint8_t *data, size_t len);
std::string to_hex(const Digest &d);
std::string to_hex(const Bytes &b);
bool is_hex64(std::string_view s);
bool from_hex(std::string_view hex, Bytes &out);

void check_finite_json(const json &j);
std::string canonical_json(const json &j);
std::string json_digest(const json &j);
bool json_same(const json &a, const json &b);
json strict_json_parse(std::string_view raw);

/* Python-exact json.dumps helpers (preserving `, ` and `: ` separators and key order). */
std::string py_json_escape(std::string_view s, bool ensure_ascii = true);
std::string py_json_dumps(const json &j, bool sort_keys = false, bool ensure_ascii = true);
std::string py_json_dumps_ordered_obj(
    const std::vector<std::pair<std::string, json>> &fields, bool ensure_ascii = true);
std::string py_repr_str(std::string_view s);

bool is_strict_int(const json &v);
bool is_strict_int64(const json &v, int64_t &out);

/* ---------- Filesystem, locking & RAM guard ---------- */

fs::path expand_and_resolve(std::string_view raw);
void fsync_dir(const fs::path &dir);
void ensure_dir_synced(const fs::path &p);
void save_json_atomic(const fs::path &target, const json &obj);
json read_json_file(const fs::path &p);
void check_ram_headroom(int floor_percent = 10);

struct FileLock {
    int fd = -1;
    explicit FileLock(const fs::path &lock_path);
    ~FileLock();
    FileLock(const FileLock &) = delete;
    FileLock &operator=(const FileLock &) = delete;
};

struct StoreGuard {
    anpm_store *handle = nullptr;
    fs::path dir;
    explicit StoreGuard(const fs::path &store_dir, uint64_t budget_bytes = 0);
    ~StoreGuard();
    StoreGuard(const StoreGuard &) = delete;
    StoreGuard &operator=(const StoreGuard &) = delete;
};

/* ---------- C++ wrappers around libanpm_store / portable / transport ---------- */

std::string contract_id_cpp(const json &contract);
std::optional<json> store_lookup_cpp(anpm_store *store, const json &contract);
std::optional<json> store_lookup_execution_cpp(anpm_store *store, const json &contract);
std::optional<json> store_lookup_execution_id_cpp(anpm_store *store, const std::string &hex_id);
json store_admit_cpp(anpm_store *store, const json &contract, const json &program,
                     const json &evidence, const json *graph = nullptr);
void store_flush_cpp(anpm_store *store, const json &contract);
void link_remember_cpp(const fs::path &store_dir, const json &parent_contract,
                       const std::string &role, const json &target_contract,
                       const std::string &input_type, const std::string &output_type);

std::pair<std::string, fs::path> claims_where_cpp(const fs::path &store_dir,
                                                  const std::string &domain,
                                                  const std::string &relation);
json claims_status_cpp(const fs::path &store_dir, const std::string &domain,
                       const std::string &relation, const std::string &source_id);
json claims_record_trial_cpp(const fs::path &store_dir, const json &trial);

struct LoadedGoodsComponent {
    Bytes blob;
    json receipt;
};

std::optional<LoadedGoodsComponent> load_goods_component(const fs::path &store_dir,
                                                         anpm_store *store,
                                                         const std::string &kind);
std::vector<int64_t> eval_goods_integer(const Bytes &blob, int64_t a0, int64_t a1,
                                        uint32_t output_count);

json teacher_configuration_cpp();
bool teacher_valid_meter_cpp(const json &receipt);
void teacher_validate_structured_cpp(const json &value, const json &schema);
json call_teacher_cpp(const json &messages, const json *schema, int max_tokens,
                      anpm_induced_teacher_cb cb, void *ctx);

/* ---------- Induced programs / scope / naming / grounding / route ---------- */

constexpr int64_t kProgramLimit = (1LL << 31) - 1;
constexpr int64_t kProgramMaxParam = 32;
constexpr int64_t kProgramMaxDomain = 4096;
constexpr size_t kProgramMaxSamples = 256;

bool is_container_head(std::string_view lower_word);

json describe_program_cpp(const Bytes &program);
int64_t evaluate_program_cpp(const Bytes &program, int64_t value);
std::pair<Bytes, json> synthesize_program_cpp(const json &demonstrations,
                                              const json &challenges,
                                              int64_t minimum, int64_t maximum);
Bytes parse_program_arg(std::string_view program_json);

void validate_scope_cpp(std::string_view lesson, std::string_view per_unit_quote,
                        std::string_view once_per_order_quote);
json naming_ones_cpp(std::string_view source, std::string_view operational_quote,
                     std::string_view order_quote, const std::optional<std::string> &singular,
                     const std::vector<std::string> &aliases);
std::pair<json, json> audit_request_cpp(std::string_view lesson);
json check_source_cpp(std::string_view lesson, const json &audit, const Bytes &program,
                      std::pair<int64_t, int64_t> domain,
                      const std::optional<std::string> &singular = std::nullopt,
                      const std::vector<std::string> &aliases = {});

struct CountRequest {
    int64_t count = 0;
    std::string alias;
    std::optional<int64_t> cents;
};

std::optional<CountRequest> bind_route_cpp(std::string_view prompt);
std::optional<std::pair<int64_t, std::string>> count_mention_cpp(std::string_view prompt);
bool contains_quantity_unit_cpp(const fs::path &store_dir, std::string_view item);
json route_cpp(const fs::path &store_dir, const CountRequest &req);

/* ---------- Induced teaching & transfer ---------- */

struct ActiveInducedRecord {
    json meta;
    std::string id;
    Bytes program;
};

std::vector<ActiveInducedRecord> active_records_cpp(const fs::path &store_dir);
json discovery_status_cpp(const fs::path &store_dir, std::string_view lesson_id);
json discover_cpp(const fs::path &store_dir, std::string_view lesson_id,
                  std::string_view lesson,
                  const std::optional<json> &active_identity_override,
                  anpm_induced_teacher_cb teacher_cb, void *ctx);
json export_evidence_cpp(const fs::path &store_dir, std::string_view lesson_id);
json import_evidence_cpp(const fs::path &store_dir, std::string_view evidence_json);

/* ---------- Repeated choices / role forms / clauses / role teaching ---------- */

struct ChoiceDimensions {
    int choices = 0;
    int slots = 0;
    ChoiceDimensions() = default;
    ChoiceDimensions(int c, int s);
    bool operator==(const ChoiceDimensions &) const = default;
};

struct NumberSpan {
    size_t start = 0; // codepoint index
    size_t end = 0;   // codepoint index
    std::string text;
    int value = 0;
    json to_json() const {
        return json{{"start", start}, {"end", end}, {"text", text}, {"value", value}};
    }
};

json repeated_choices_contract();
json repeated_choices_graph();
std::optional<ChoiceDimensions> repeated_choices_bind_cpp(std::string_view prompt);
std::optional<u128> repeated_choices_conclusion_cpp(std::string_view answer);
u128 repeated_choices_execute_cpp(const json &graph_obj, const ChoiceDimensions &dims,
                                  json *stages_out = nullptr);

std::vector<NumberSpan> number_spans_cpp(std::string_view prompt);

struct FormResolution {
    bool found = false;
    std::optional<ChoiceDimensions> dims;
    json details; // binding when dims.has_value(), veto when found && !dims.has_value()
};

FormResolution resolve_form_cpp(anpm_store *store, std::string_view prompt);
json admit_form_cpp(const fs::path &store_dir, anpm_store *store, std::string_view prompt,
                    const json &choices_span, const json &slots_span, const json &evidence);

std::vector<std::string> split_clauses_cpp(std::string_view prompt);
struct ClauseShape {
    std::vector<std::string> parts;
    ChoiceDimensions dims;
    json contract;
};
std::optional<ClauseShape> source_shape_cpp(std::string_view prompt);
Bytes compile_family_cpp(const std::vector<std::string> &parts, const ChoiceDimensions &dims,
                         const std::map<int, std::string> &alternatives);
std::optional<std::pair<ChoiceDimensions, json>> bind_family_cpp(anpm_store *store,
                                                                 std::string_view prompt);
json teach_clauses_cpp(const fs::path &store_dir, const json &item,
                       anpm_induced_teacher_cb teacher_cb, void *ctx);

std::optional<u128> visible_count_cpp(std::string_view text);
bool choice_role_compatible_cpp(const json &item);
json complete_worker_probe_cpp(const json &packet, anpm_induced_teacher_cb teacher_cb, void *ctx);
std::optional<json> teach_choice_roles_cpp(const fs::path &store_dir, const json &item,
                                           std::string_view guess,
                                           anpm_induced_teacher_cb teacher_cb, void *ctx);
std::optional<json> recover_validated_values_cpp(const fs::path &store_dir, const json &row);
std::optional<json> recover_symbolic_scope_cpp(const fs::path &store_dir, const json &row,
                                               anpm_induced_teacher_cb teacher_cb, void *ctx);
std::optional<json> qualify_repeated_choices_cpp(const fs::path &store_dir, const json &item,
                                                 std::string_view guess,
                                                 anpm_induced_teacher_cb teacher_cb, void *ctx);
struct ServeResult {
    bool handled = false;
    bool vetoed = false;
    json run;
};
ServeResult serve_repeated_choices_cpp(const fs::path &store_dir, std::string_view prompt);

} // namespace anpm::induced_detail
