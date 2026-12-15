#pragma once

#include "anpm/counting.h"
#include "anpm/domains_core.h"
#include "anpm/engine.h"
#include "anpm/goods_ir.h"
#include "anpm/graph_codec.h"
#include "anpm/grounded.h"
#include "anpm/induced.h"
#include "anpm/links.h"
#include "anpm/portable.h"
#include "anpm/purchase.h"
#include "anpm/ram_guard.h"
#include "anpm/relations.h"
#include "anpm/retail.h"
#include "anpm/science.h"
#include "anpm/sleep.h"
#include "anpm/store.h"
#include "anpm/teaching_claims.h"
#include "anpm/transport.h"

#include <nlohmann/json.hpp>

#include <array>
#include <chrono>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <map>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace anpm::eng {

using json = nlohmann::json;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;
using SysTp = std::chrono::system_clock::time_point;

/* ============================================================================
 * Error & Allocation Helpers
 * ============================================================================ */

void clear_error();
void set_error(const std::string &msg);
const char *last_error_cstr();
char *dup_string(std::string_view s);

struct NeedsTeacherError : public std::runtime_error {
    NeedsTeacherError() : std::runtime_error("NeedsTeacher") {}
};

struct TeacherBlockedError : public std::runtime_error {
    TeacherBlockedError()
        : std::runtime_error("The connected teacher is disabled during local qualification.") {}
};

/* ============================================================================
 * Thread-Local Contexts (ContextVar equivalents)
 * ============================================================================ */

bool is_router_probing();
struct ScopedRouterProbing {
    bool prev;
    explicit ScopedRouterProbing(bool v);
    ~ScopedRouterProbing();
    ScopedRouterProbing(const ScopedRouterProbing &) = delete;
    ScopedRouterProbing &operator=(const ScopedRouterProbing &) = delete;
};

bool is_teacher_blocked();
struct ScopedTeacherBlocked {
    bool prev;
    explicit ScopedTeacherBlocked(bool v);
    ~ScopedTeacherBlocked();
    ScopedTeacherBlocked(const ScopedTeacherBlocked &) = delete;
    ScopedTeacherBlocked &operator=(const ScopedTeacherBlocked &) = delete;
};

json active_teacher_messages(const std::string &prompt);
struct ScopedTeacherHistory {
    std::optional<std::pair<std::string, json>> prev;
    ScopedTeacherHistory(const std::string &prompt, json messages);
    ~ScopedTeacherHistory();
    ScopedTeacherHistory(const ScopedTeacherHistory &) = delete;
    ScopedTeacherHistory &operator=(const ScopedTeacherHistory &) = delete;
};

/* ============================================================================
 * Crypto, Hashing, Encoding & Canonical JSON
 * ============================================================================ */

Digest sha256_bytes(const void *data, size_t len);
std::string sha256_hex(const void *data, size_t len);
std::string sha256_hex(std::string_view sv);
Bytes blake2s_hash(const void *data, size_t len, size_t digest_size);
std::string to_hex(const uint8_t *data, size_t len);
std::string to_hex(const Digest &d);
bool from_hex(std::string_view hex, Bytes &out);
bool is_hex64(std::string_view s);
std::string base64_encode(const uint8_t *data, size_t len);
Bytes base64_decode_strict(std::string_view b64);
std::string canonical_json(const json &j);
std::string contract_id_cpp(const json &contract);
std::string uuid4_hex();

/* ============================================================================
 * String & UTF-8 Utilities
 * ============================================================================ */

inline char ascii_tolower_char(char c) {
    return (c >= 'A' && c <= 'Z') ? static_cast<char>(c - 'A' + 'a') : c;
}
inline bool is_ascii_alpha(char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}
inline bool is_ascii_digit(char c) { return c >= '0' && c <= '9'; }
inline bool is_ascii_alnum(char c) { return is_ascii_alpha(c) || is_ascii_digit(c); }
inline bool is_ascii_space(char c) {
    return c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == '\v' || c == '\f';
}

std::string ascii_lower(std::string_view s);
std::string trim_ws(std::string_view s);
std::string collapse_ws(std::string_view s);
std::string replace_all(std::string_view s, std::string_view from, std::string_view to);
std::vector<std::string> split_ws(std::string_view s);
std::string utf8_truncate_cp(std::string_view s, size_t max_cp);
size_t utf8_codepoint_len(std::string_view s);
std::string strip_chars(std::string_view s, std::string_view chars);
std::string rstrip_chars(std::string_view s, std::string_view chars);

/* ============================================================================
 * Exact Rational Arithmetic (__int128)
 * ============================================================================ */

struct Rat {
    __int128 num = 0;
    __int128 den = 1;

    Rat() = default;
    explicit Rat(__int128 n) : num(n), den(1) {}
    Rat(__int128 n, __int128 d);

    static std::optional<Rat> parse(std::string_view s);
    std::string to_decimal_str(int places) const;
    std::string to_compact_str() const;
    bool is_integer() const { return den == 1; }

    Rat operator+(const Rat &o) const;
    Rat operator-(const Rat &o) const;
    Rat operator*(const Rat &o) const;
    Rat operator/(const Rat &o) const;
    bool operator==(const Rat &o) const { return num == o.num && den == o.den; }
    bool operator!=(const Rat &o) const { return !(*this == o); }
    bool operator<(const Rat &o) const { return num * o.den < o.num * den; }
    bool operator<=(const Rat &o) const { return num * o.den <= o.num * den; }
    bool operator>(const Rat &o) const { return num * o.den > o.num * den; }
    bool operator>=(const Rat &o) const { return num * o.den >= o.num * den; }
};

/* ============================================================================
 * Time, Timezone & Durable Filesystem Helpers
 * ============================================================================ */

struct ParsedInstant {
    int64_t epoch_us = 0; /* microseconds since Unix epoch UTC */
    int offset_seconds = 0;
    std::string iso_utc();
};

ParsedInstant parse_clock_value(const std::optional<std::string> &iso_opt);
void validate_iana_zone(const std::string &zone_name);
std::string format_calendar_date_in_zone(const ParsedInstant &inst, const std::string &zone_name);
std::string format_local_now_iso_ms();
std::string format_utc_now_z();
int64_t perf_now_ns();
double round_n(double val, int decimals);

void ensure_dir(const std::filesystem::path &dir);
void fsync_dir(const std::filesystem::path &dir);
void write_durable_bytes(const std::filesystem::path &path, const void *data, size_t len);
void write_durable_json(const std::filesystem::path &path, const json &j, bool sort_keys = false);
Bytes read_file_bytes(const std::filesystem::path &path);
std::filesystem::path expand_resolve_path(const std::string &raw);
std::filesystem::path default_checkpoint_dir();
std::filesystem::path default_history_file();

class FileLock {
public:
    FileLock() = default;
    ~FileLock();
    FileLock(const FileLock &) = delete;
    FileLock &operator=(const FileLock &) = delete;
    bool acquire(const std::filesystem::path &lock_path, bool blocking = true);
    void release();

private:
    int fd_ = -1;
};

/* ============================================================================
 * RAII Store Wrapper
 * ============================================================================ */

class StoreHandle {
public:
    anpm_store *ptr = nullptr;
    std::filesystem::path path;

    explicit StoreHandle(const std::string &dir);
    ~StoreHandle();
    StoreHandle(const StoreHandle &) = delete;
    StoreHandle &operator=(const StoreHandle &) = delete;

    std::optional<json> lookup(const json &contract) const;
    std::optional<json> lookup_execution(const json &contract) const;
    std::optional<json> lookup_id(const std::string &hex_digest, bool include_evidence = false) const;
    std::optional<json> lookup_execution_id(const std::string &hex_digest) const;
    json admit(const json &contract, const json &program, const json &evidence,
               const json *graph = nullptr) const;
    json records(bool include_evidence = false) const;
    json snapshot(bool include_evidence = false) const;
};

/* ============================================================================
 * Shared Count/Transfer Linguistics (src/conversation.cpp)
 * ============================================================================ */

std::pair<std::string, std::string> unit_forms(std::string_view word);
std::string unit_key(std::string_view unit);
std::string count_phrase(int64_t count, std::string_view item);

struct CountFrameCpp {
    std::string text;
    json context;
    std::string unit;
    std::string explicit_op;
    int64_t base = 0;
    int64_t delta = 0;
    size_t base_start = 0, base_end = 0;
    size_t delta_start = 0, delta_end = 0;
    size_t unit_start = 0, unit_end = 0;
    bool has_second = false;
    size_t second_start = 0, second_end = 0;
    std::string second_text;

    std::string changed_prompt(int64_t new_base, int64_t new_delta) const;
    std::string format_answer(int64_t value) const;
};

std::optional<CountFrameCpp> bind_count_cpp(std::string_view prompt);
int64_t parse_count_claim_cpp(std::string_view answer, const CountFrameCpp &frame);

struct TransferFrameCpp {
    std::string text;
    int64_t base = 0;
    int64_t amount = 0;
    std::string item;
    std::string cue;
    std::string other;
    std::string link;
    std::string form;
    bool premises = false;
};

std::optional<TransferFrameCpp> bind_transfer_cpp(std::string_view prompt);

/* ============================================================================
 * Request Plan & Conditional Plan (src/conditional_plan.cpp)
 * ============================================================================ */

struct RequestStep {
    std::string name;
    std::string output;
    std::vector<std::pair<std::string, std::string>> inputs;
    std::optional<std::pair<std::string, bool>> when;
    std::optional<std::array<std::string, 3>> select;
};

struct PlanValue {
    bool is_unknown = true;
    json val = nullptr;

    static PlanValue unknown() { return PlanValue{true, nullptr}; }
    static PlanValue known(json v) { return PlanValue{false, std::move(v)}; }
};

std::vector<RequestStep> schedule_request_plan(
    const std::vector<RequestStep> &steps,
    const std::map<std::string, std::pair<std::string, PlanValue>> &seeds);

std::map<std::string, PlanValue> execute_request_plan(
    const std::vector<RequestStep> &steps,
    const std::map<std::string, std::pair<std::string, PlanValue>> &seeds,
    const std::function<PlanValue(const RequestStep &, const std::vector<json> &)> &exec_fn,
    const std::function<void(const RequestStep &, const std::string &, const PlanValue &)> &obs_fn = nullptr);

std::optional<std::string> oven_bind_cpp(std::string_view prompt);
bool conditional_compare_cpp(const std::string &op, const Rat &a, const Rat &b);
std::optional<std::pair<std::string, json>> conditional_plan_bind_cpp(std::string_view prompt);
json conditional_plan_resolve_port_cpp(const StoreHandle &store, json &trace);
bool conditional_plan_handle_cpp(const std::string &store_path, const std::string &prompt,
                                 const ParsedInstant &reference, const json &image_val,
                                 const std::string &next_concept_model, bool read_only,
                                 json &run,
                                 const std::function<void(const std::string &, const std::string &,
                                                          const std::string &, const json &)> &stage_fn,
                                 const std::function<void(const std::string &, const std::string &,
                                                          const std::string &, const json &)> &adm_fn,
                                 const std::function<json(const std::string &, const json &)> &native_fn,
                                 const std::function<json(const std::string &, const json &)> &ask_clause_fn);

/* ============================================================================
 * Next Concept (src/next_concept.cpp)
 * ============================================================================ */

struct ComparisonFrameResult {
    std::optional<json> binding;
    std::optional<std::string> cue;
    std::optional<std::string> error;
};

ComparisonFrameResult next_concept_comparison_frame(std::string_view prompt);
json next_concept_nominate(const std::string &prompt, const std::string &model_path_or_json);
json next_concept_fit(const json &examples);
std::string next_concept_model_file(const json &model_data);
const std::map<std::string, std::string> &next_concept_comparison_map();

/* ============================================================================
 * Phrase Memory & Phrase Learning (src/phrase_memory.cpp)
 * ============================================================================ */

bool phrase_learning_enabled();
std::optional<std::tuple<json, std::string, std::string>> phrase_learning_candidate(std::string_view prompt);
std::optional<std::string> phrase_memory_lookup_cpp(const std::filesystem::path &store_path,
                                                    const std::string &context_key,
                                                    const std::string &cue);
json phrase_memory_stats_cpp(const std::filesystem::path &store_path);
std::optional<std::pair<std::string, json>> phrase_learning_lookup_cpp(
    const std::string &prompt, const std::filesystem::path &store_path, json &run,
    const std::function<void(const std::string &, const std::string &, const std::string &,
                             const json &)> &stage_fn);
void phrase_learning_observe_fallback_cpp(
    const std::filesystem::path &store_path, json &run, const json &lines_json,
    const std::function<void(const std::string &, const std::string &, const std::string &,
                             const json &)> &stage_fn,
    anpm_engine_teacher_cb teacher_cb, void *teacher_ctx);

/* ============================================================================
 * Router Text & ARTR1 Binary Plist Reader (src/router_text.cpp)
 * ============================================================================ */

std::optional<std::pair<std::string, std::string>> router_text_frame_cpp(std::string_view prompt);
std::set<std::string> router_text_span_features(std::string_view clause);
std::vector<std::string> router_text_signatures(std::string_view text);
json router_text_load_active_model(const std::filesystem::path &store_path);
std::optional<json> router_text_nomination_cpp(const std::string &prompt, const json &rules);
std::optional<std::pair<json, json>> router_text_serve_cpp(
    const std::string &store_path, const json *override_model, const std::string &prompt,
    const ParsedInstant &reference, const std::string &default_zone);
bool router_text_enqueue_feedback(const std::filesystem::path &store_path,
                                  const std::string &prompt, const json &run, json &out_decision);

/* ============================================================================
 * Interval Induction & Binding (src/interval_induction.cpp)
 * ============================================================================ */

struct IntervalSlot {
    size_t start = 0;
    size_t end = 0;
    int64_t value = 0;
    std::string unit;
    bool implied = false;
    std::string tail;
    std::string phrase;
    size_t tail_end = 0;
};

struct IntervalShape {
    json key;
    std::vector<IntervalSlot> slots;
    std::pair<std::string, std::string> forms;
};

std::optional<IntervalShape> interval_frame_cpp(std::string_view q);
std::optional<IntervalShape> interval_shape_cpp(std::string_view q);
std::optional<json> interval_serve_cpp(const std::string &store_path, const std::string &prompt);

/* ============================================================================
 * Top-Level Request Engine (src/request_engine.cpp)
 * ============================================================================ */

json engine_ask_cpp(const std::string &store_path, const std::string &prompt,
                    const json &options, anpm_engine_teacher_cb teacher_cb, void *teacher_ctx,
                    anpm_engine_event_cb event_cb, void *event_ctx);

json engine_teacher_config_cpp(anpm_engine_teacher_cb teacher_cb, void *teacher_ctx);
json engine_teacher_request_cpp(const json &req, anpm_engine_teacher_cb teacher_cb,
                                void *teacher_ctx);

} // namespace anpm::eng
