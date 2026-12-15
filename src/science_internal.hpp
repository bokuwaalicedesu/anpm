#pragma once

#include "anpm/arena.h"
#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/ram_guard.h"
#include "anpm/science.h"
#include "anpm/store.h"
#include "anpm/teaching_claims.h"
#include "anpm/transport.h"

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
#include <tuple>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace anpm::science_detail {

using json = nlohmann::json;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;
namespace fs = std::filesystem;

/* ============================================================================
 * Error handling, memory & teacher hook
 * ============================================================================ */

void clear_error();
void set_error(const std::string &msg);
const char *last_error();
char *dup_string(std::string_view sv);
int emit_json(const json &j, char **out);
int emit_string(std::string_view sv, char **out);

struct TeacherHookState {
    anpm_science_teacher_cb cb = nullptr;
    void *ctx = nullptr;
};
TeacherHookState &teacher_hook();

/* ============================================================================
 * String / UTF-8 / English count-noun utilities
 * ============================================================================ */

bool is_ascii_alpha_ch(char c);
bool is_ascii_digit_ch(char c);
bool is_ascii_alnum_ch(char c);
bool is_ascii_space_ch(char c);
bool is_ascii_word_ch(char c);

std::string ascii_lower(std::string_view s);
std::string ascii_upper(std::string_view s);
std::string trim_ws(std::string_view s);
std::string ltrim_ws(std::string_view s);
std::string rtrim_ws(std::string_view s);
std::string collapse_ws(std::string_view s);
std::string strip_chars(std::string_view s, std::string_view chars);
std::string lstrip_chars(std::string_view s, std::string_view chars);
std::string rstrip_chars(std::string_view s, std::string_view chars);
std::string capitalize_first(std::string_view s);
std::vector<std::string> split_ws(std::string_view s);
std::string join_vec(const std::vector<std::string> &v, std::string_view sep);
std::string replace_all(std::string_view s, std::string_view from, std::string_view to);
bool starts_with_icase(std::string_view s, std::string_view prefix);
bool ends_with_icase(std::string_view s, std::string_view suffix);
bool equals_icase(std::string_view a, std::string_view b);
bool is_all_ascii_lower(std::string_view s);
bool is_all_ascii_upper(std::string_view s);
bool is_all_ascii_alpha(std::string_view s);
bool is_all_ascii_digits(std::string_view s);

/* UTF-8 codepoint helpers (Python str span parity) */
std::vector<size_t> utf8_cp_offsets(std::string_view s);
int utf8_cp_len(std::string_view s);
int byte_to_cp(const std::vector<size_t> &offsets, size_t byte_pos);
std::string cp_slice(std::string_view s, const std::vector<size_t> &offsets,
                     int cp_start, int cp_end);
/* Normalize smart apostrophes/minus signs (UTF-8 ’ -> ', − -> -) */
std::string normalize_smart_quotes(std::string_view s);
std::string normalize_unicode_minus(std::string_view s);

/* Exact port of moc_count_lesson.unit_forms(word) */
std::pair<std::string, std::string> unit_forms(std::string_view word);

/* Whole-word case-insensitive substring search (ASCII word boundaries) */
bool contains_word_icase(std::string_view text, std::string_view word);
bool contains_phrase_icase(std::string_view text, std::string_view phrase);

/* ============================================================================
 * Exact Rational Arithmetic (__int128 matching Python Fraction & Decimal)
 * ============================================================================ */

struct Rat {
    __int128 num = 0;
    __int128 den = 1;

    Rat() = default;
    Rat(int64_t n) : num(n), den(1) {}
    Rat(__int128 n, __int128 d);

    static Rat parse(std::string_view s);
    static Rat from_json(const json &v);

    void normalize();
    bool is_zero() const { return num == 0; }
    bool is_neg() const { return num < 0; }
    bool is_pos() const { return num > 0; }
    bool is_int() const { return den == 1; }
    int64_t to_int64() const;
    std::string to_string() const;
    /* Exact decimal expansion (for denominators of form 2^a * 5^b, prec <= 80) */
    std::string to_decimal_string(int prec = 80) const;

    Rat abs_val() const { return Rat(num < 0 ? -num : num, den); }
    Rat operator-() const { return Rat(-num, den); }
    Rat operator+(const Rat &o) const;
    Rat operator-(const Rat &o) const;
    Rat operator*(const Rat &o) const;
    Rat operator/(const Rat &o) const;
    bool operator==(const Rat &o) const { return num == o.num && den == o.den; }
    bool operator!=(const Rat &o) const { return !(*this == o); }
    bool operator<(const Rat &o) const;
    bool operator<=(const Rat &o) const { return *this < o || *this == o; }
    bool operator>(const Rat &o) const { return o < *this; }
    bool operator>=(const Rat &o) const { return o <= *this; }
};

std::string i128_to_string(__int128 v);
uint64_t mod_pow_u64(uint64_t base, uint64_t exp, uint64_t mod);

/* ============================================================================
 * Hashing, Canonical JSON, Base85 (RFC 1924 / Python b85), Zlib, CRC32
 * ============================================================================ */

Digest sha256_bytes(const void *data, size_t len);
std::string sha256_hex(std::string_view sv);
std::string sha256_hex_bytes(const Bytes &b);
std::string to_hex(const uint8_t *data, size_t len);
bool from_hex(std::string_view hex, Bytes &out);
bool is_hex64(std::string_view s);
uint32_t crc32_calc(const uint8_t *data, size_t len);

/* Canonical JSON matching moc_ram.encode / anpm_canonical_json */
std::string canonical_json(const json &j);
/* Python json.dumps(obj, sort_keys=True) with standard ", " / ": " separators */
std::string py_json_dumps_sorted(const json &j);
std::string contract_id_cpp(const json &contract);

std::string b85_encode(const uint8_t *data, size_t len);
Bytes b85_decode(std::string_view s);

Bytes zlib_compress_9(const uint8_t *data, size_t len);
Bytes zlib_decompress_exact(const uint8_t *data, size_t len, size_t max_len);

/* ============================================================================
 * Apple Binary Plist (bplist00) & ARTR1 router bank reader
 * ============================================================================ */

json parse_bplist(const uint8_t *data, size_t len);
json load_router_active_model(const fs::path &store_dir);

/* ============================================================================
 * Filesystem, Locking, Store Wrapper, Teaching Claims & Teacher Transport
 * ============================================================================ */

fs::path expand_and_resolve(std::string_view raw);
fs::path repo_root_path();
void ensure_dir(const fs::path &dir);
void fsync_dir(const fs::path &dir);
void atomic_write_bytes(const fs::path &target, const uint8_t *data, size_t len);
void publish_crc_bytes(const fs::path &target, const Bytes &payload);
void save_json_atomic(const fs::path &target, const json &obj);
Bytes read_file_bytes(const fs::path &p, bool &found);
json read_json_file(const fs::path &p);

struct FileLock {
    int fd = -1;
    bool locked = false;
    explicit FileLock(const fs::path &lock_path, bool blocking = true);
    ~FileLock();
    FileLock(const FileLock &) = delete;
    FileLock &operator=(const FileLock &) = delete;
};

struct StoreHandle {
    fs::path dir;
    anpm_store *raw = nullptr;

    explicit StoreHandle(const fs::path &directory);
    ~StoreHandle();
    StoreHandle(const StoreHandle &) = delete;
    StoreHandle &operator=(const StoreHandle &) = delete;

    std::optional<json> lookup(const json &contract);
    std::optional<json> lookup_execution(const json &contract);
    std::optional<json> lookup_execution_id(const std::string &hex_digest);
    json admit(const json &contract, const json &program, const json &evidence,
               const std::optional<json> &graph = std::nullopt);
    bool aux_get(const std::string &category, const Digest &id, Bytes &out);
    void aux_put(const std::string &category, const Digest &id, const Bytes &data,
                 bool single_version = true);
    void remember_link(const json &parent_contract, const std::string &role,
                       const json &target_contract, const std::string &input_type,
                       const std::string &output_type);
};

/* Wrappers for libanpm_portable.so teaching_claims */
json claims_status(const fs::path &store_dir, const std::string &domain,
                   const std::string &relation, const std::string &source_id);
std::string claims_freeze_challenge(const fs::path &store_dir,
                                    const std::string &domain,
                                    const std::string &relation,
                                    const std::string &source_id,
                                    const json &prediction);
json claims_record_trial(const fs::path &store_dir, const std::string &domain,
                         const std::string &relation,
                         const std::string &source_id,
                         const std::string &teacher_id, const json &checks,
                         const std::optional<std::string> &challenge = std::nullopt,
                         const std::optional<json> &evidence = std::nullopt);

/* Wrappers for libanpm_transport.so & RAM headroom */
void require_ram_headroom(int floor_percent = 10);
bool teacher_valid_meter(const json &receipt);
std::optional<std::string> check_completion_issue(const json &receipt);
json teacher_config();
json teacher_request_complete(const json &messages, int max_tokens,
                              const std::optional<json> &response_schema = std::nullopt,
                              const std::vector<std::string> &choices = {},
                              const std::string &kind = "text",
                              const std::string &name = "",
                              const std::string &folder = "");
/* Cached structured/text call matching moc_count_guard_language.call / moc_three_port_teacher.call */
std::pair<std::string, json> cached_guard_call(const fs::path &folder,
                                               const std::string &name,
                                               const std::string &instruction,
                                               const std::string &prompt,
                                               const json &schema,
                                               int max_tokens = 410);

/* ============================================================================
 * Cross-TU hooks (used between explanations.cpp and capacity_food.cpp)
 * ============================================================================ */

struct CapacityFrame {
    std::string resource;
    Rat capacity;
    Rat demand;
    std::string unit;
    std::string basis = "available";

    std::string label() const;
    json contract() const;
    std::string contract_id() const;
    int rank() const;
    std::string show(const Rat &value) const;
};

std::optional<CapacityFrame> capacity_bind_prompt(const std::string &prompt);
struct CapacityEvalResult {
    std::string state;
    std::string delta;
    std::string answer;
};
CapacityEvalResult capacity_evaluate_frame(const CapacityFrame &frame,
                                           const std::vector<std::string> &program);

/* Exact postfix rational evaluator matching moc_receipt_algebra.run */
Rat eval_postfix_rat(const Bytes &code, const std::vector<Rat> &values);

/* JSON schema helper matching moc_count_guard_language.obj */
json schema_obj(const std::vector<std::pair<std::string, json>> &props);

/* Shared regex/check helper for DEFER_CLAIM (moc_explanation_lesson.py) */
bool matches_defer_claim(std::string_view text);

} // namespace anpm::science_detail
