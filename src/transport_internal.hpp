#pragma once

#include "anpm/transport.h"

#include <nlohmann/json.hpp>

#include <cstdint>
#include <filesystem>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace anpm::transport_detail {

using json = nlohmann::json;
using ordered_json = nlohmann::ordered_json;

inline constexpr const char *INKLING_ALIAS = "anpm-inkling-2-mini";
inline constexpr const char *DEFAULT_NATIVE_URL = "http://127.0.0.1:18769";
inline constexpr size_t TEACHER_MAX_BODY = 2u * 1024u * 1024u;
inline constexpr size_t MAX_SCHEMA_BYTES = 32768u;
inline constexpr int MAX_JSON_DEPTH = 512;

struct TransportError : std::runtime_error {
    int err_no = 0;
    explicit TransportError(const std::string &msg, int e = 0)
        : std::runtime_error(msg), err_no(e) {}
};

struct IncompleteStructuredError : std::runtime_error {
    json receipt;
    explicit IncompleteStructuredError(json r)
        : std::runtime_error("Structured teacher response was empty or incomplete"),
          receipt(std::move(r)) {}
};

/* Thread-local error management & heap allocation */
void clear_error();
void set_error(const std::string &msg, int err = 0);
const char *last_error();
int last_errno();
char *dup_string(std::string_view s);

/* String, UTF-8, and JSON serialization utilities */
std::string trim_ws(std::string_view s);
bool is_blank(std::string_view s);
size_t utf8_codepoint_count(std::string_view s);
std::string utf8_truncate_codepoints(std::string_view s, size_t max_cps);
bool is_valid_utf8(std::string_view s);

std::string sha256_hex(const void *data, size_t len);
std::string sha256_hex(std::string_view s);
std::string random_uuid4_hex();
std::string iso_utc_now();
std::string iso_local_now_ms();

/* Python-parity JSON formatting helpers */
std::string dump_json_ascii_compact(const json &j);
std::string dump_json_py_default(const json &j, bool ensure_ascii);
void check_finite_json(const json &j);
json parse_strict_json(std::string_view raw);

/* Environment & filesystem helpers */
std::optional<std::string> get_env_opt(const char *name);
std::string get_env_default(const char *name, const char *fallback);
std::filesystem::path expand_user_path(const std::string &raw);
std::filesystem::path resolve_path_like_python(const std::filesystem::path &p);
std::filesystem::path default_state_dir();
void fsync_dir(const std::filesystem::path &dir);
void ensure_dir_synced(const std::filesystem::path &dir);
void save_report_atomic(const std::filesystem::path &path, const json &report,
                        bool fsync_parent);

/* Parsed URL & bounded HTTP/1.1 (+ OpenSSL TLS) client */
struct ParsedUrl {
    std::string scheme;
    std::string host;
    std::optional<uint16_t> explicit_port;
    std::string path;
    std::string query;
    std::string fragment;
    bool has_credentials = false;

    uint16_t effective_port() const {
        if (explicit_port.has_value()) return *explicit_port;
        return scheme == "https" ? 443 : 80;
    }
};

ParsedUrl parse_url_strict(std::string_view raw);
bool is_loopback_host(std::string_view host);

struct HttpRequest {
    std::string method; // "GET" or "POST"
    std::string scheme; // "http" or "https"
    std::string host;
    uint16_t port = 80;
    bool explicit_port_in_host = false;
    std::string path;
    std::vector<std::pair<std::string, std::string>> headers;
    std::string body;
    double timeout_s = 120.0;
    size_t max_response_bytes = TEACHER_MAX_BODY; // 0 = bounded to 64 MiB safety cap
    bool allow_non_200_body = false; // true for native client error snippet
    size_t error_body_limit = 1200;
};

struct HttpResponse {
    int status = 0;
    std::string body;
    bool body_overflow = false;
    double elapsed_ms = 0.0;
};

/* Executes an HTTP/1.1 or HTTPS request with NO redirects and NO proxies,
 * bounded by a whole-operation deadline. Throws TransportError on timeout,
 * connection/TLS failure, or malformed HTTP framing. */
HttpResponse http_exchange(const HttpRequest &req);

/* Internal C++ entry points shared across translation units */
struct TeacherHttpConfig {
    std::string scheme;
    std::string host;
    std::optional<uint16_t> port;
    std::string path;
    double timeout_s = 120.0;
    std::string structured;
    std::string grammar;
    json identity;
};

TeacherHttpConfig teacher_http_config_cpp();
json teacher_http_complete_cpp(const json &messages, int64_t max_tokens,
                               const std::vector<std::string> &choices,
                               const std::optional<std::string> &grammar,
                               const std::optional<json> &response_schema);

json native_load_runs_cpp(const std::optional<std::string> &history_path);
void native_save_run_cpp(const std::optional<std::string> &history_path,
                         const json &run);
void native_fit_budget_cpp(const std::string &base_url, json &body,
                           json &receipt);
json native_ask_cpp(const json &req, anpm_native_event_cb on_event, void *ctx);

bool valid_meter_cpp(const json &result);
void validate_schema_cpp(const json &schema);
bool validate_value_against_schema_cpp(const json &value, const json &schema);
std::string native_grammar_cpp(const std::string &schema_raw,
                               const std::optional<std::string> &gbnf_path);

/* Override hook for TLS CA bundle path during local self-signed HTTPS tests
 * (only honored via explicit env var ANPM_TEST_CA_FILE? No — we keep production
 * strict and allow a standard SSL_CTX_set_default_verify_paths + SSL_CERT_FILE
 * which OpenSSL natively reads when configured!). */

} // namespace anpm::transport_detail
