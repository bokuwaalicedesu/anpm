#include "portable_internal.hpp"
#include "portable_server_policy.hpp"

#include <openssl/crypto.h>

#include <arpa/inet.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <cctype>
#include <cerrno>
#include <chrono>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <map>
#include <memory>
#include <mutex>
#include <set>
#include <sstream>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>

struct anpm_portable_server {
    int listen_fd = -1;
    int wake_pipe[2] = {-1, -1};
    uint16_t bound_port = 0;
    std::filesystem::path store_dir;
    std::string token;
    std::vector<std::string> secrets;
    std::unordered_set<std::string> allowed_hosts;
    anpm_portable_server_hooks hooks{};
    bool has_hooks = false;

    std::atomic<bool> stopping{false};
    std::mutex state_lock;
    std::mutex discovery_lock;
    bool concurrent_reads = false;

    std::mutex worker_mu;
    size_t active_workers = 0;
    struct WorkerEntry {
        std::thread th;
        std::shared_ptr<std::atomic<bool>> finished;
    };
    std::vector<WorkerEntry> workers;
    std::thread accept_thread;
};

namespace {

using namespace anpm::portable_detail;

constexpr size_t kMaxBodyBytes = 192u * 1024u;
constexpr size_t kMaxHeaderBytes = 64u * 1024u;
constexpr size_t kMaxHeaders = 128;
constexpr size_t kMaxWorkers = 8;
constexpr int kReadDeadlineSeconds = 15;

struct RequestError : std::runtime_error {
    int status;
    RequestError(int st, const std::string &msg) : std::runtime_error(msg), status(st) {}
};

struct TimeoutError : std::runtime_error {
    TimeoutError() : std::runtime_error("Request timed out") {}
};

std::string to_lower_ascii(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    for (unsigned char c : s) out.push_back(static_cast<char>(std::tolower(c)));
    return out;
}

std::string trim_ows(std::string_view s) {
    size_t a = 0;
    while (a < s.size() && (s[a] == ' ' || s[a] == '\t')) ++a;
    size_t b = s.size();
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t')) --b;
    return std::string(s.substr(a, b - a));
}

bool const_time_equals(std::string_view a, std::string_view b) {
    if (a.size() != b.size()) return false;
    if (a.empty()) return true;
    return CRYPTO_memcmp(a.data(), b.data(), a.size()) == 0;
}

const char *http_reason(int code) {
    switch (code) {
        case 200: return "OK";
        case 400: return "Bad Request";
        case 401: return "Unauthorized";
        case 403: return "Forbidden";
        case 404: return "Not Found";
        case 408: return "Request Timeout";
        case 409: return "Conflict";
        case 411: return "Length Required";
        case 413: return "Payload Too Large";
        case 415: return "Unsupported Media Type";
        case 500: return "Internal Server Error";
        case 501: return "Not Implemented";
        case 503: return "Service Unavailable";
        default: return "Error";
    }
}

void send_all(int fd, const char *data, size_t len) {
    size_t sent = 0;
    while (sent < len) {
        ssize_t n = ::send(fd, data + sent, len - sent, MSG_NOSIGNAL);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return;
        sent += static_cast<size_t>(n);
    }
}

void send_json_reply(int fd, const anpm_portable_server *srv, int code, const json &payload) {
    std::string body;
    try {
        check_finite_json(payload);
        body = payload.dump(-1, ' ', false);
    } catch (...) {
        code = 500;
        body = R"({"error":"Internal serialization error"})";
    }
    for (const auto &sec : srv->secrets) {
        if (!sec.empty() && body.find(sec) != std::string::npos) {
            code = 500;
            body = R"({"error":"Sensitive response suppressed"})";
            break;
        }
    }
    std::ostringstream hdr;
    hdr << "HTTP/1.0 " << code << ' ' << http_reason(code) << "\r\n"
        << "Server: ANPM-local-teaching/1\r\n"
        << "Content-Type: application/json; charset=utf-8\r\n"
        << "Content-Length: " << body.size() << "\r\n"
        << "Cache-Control: no-store\r\n"
        << "X-Content-Type-Options: nosniff\r\n"
        << "Content-Security-Policy: default-src 'none'; frame-ancestors 'none'\r\n"
        << "\r\n";
    std::string hstr = hdr.str();
    send_all(fd, hstr.data(), hstr.size());
    send_all(fd, body.data(), body.size());
}

ssize_t recv_with_deadline(int client_fd, int wake_fd, void *buf, size_t len,
                           std::chrono::steady_clock::time_point deadline,
                           const std::atomic<bool> &stopping) {
    while (true) {
        if (stopping.load(std::memory_order_relaxed)) throw TimeoutError();
        auto now = std::chrono::steady_clock::now();
        if (now >= deadline) throw TimeoutError();
        auto rem = std::chrono::duration_cast<std::chrono::milliseconds>(deadline - now).count();
        int timeout_ms = static_cast<int>(std::min<long long>(rem, 60000));
        if (timeout_ms <= 0) timeout_ms = 1;

        struct pollfd fds[2];
        fds[0].fd = client_fd;
        fds[0].events = POLLIN;
        fds[0].revents = 0;
        fds[1].fd = wake_fd;
        fds[1].events = POLLIN;
        fds[1].revents = 0;

        int rc = ::poll(fds, 2, timeout_ms);
        if (rc < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        if (rc == 0) {
            if (std::chrono::steady_clock::now() >= deadline) throw TimeoutError();
            continue;
        }
        if (fds[1].revents & POLLIN) throw TimeoutError();
        if (fds[0].revents & (POLLIN | POLLHUP | POLLERR)) {
            ssize_t n = ::recv(client_fd, buf, len, 0);
            if (n < 0 && errno == EINTR) continue;
            return n;
        }
    }
}

struct HttpRequest {
    std::string method;
    std::string path;
    std::map<std::string, std::vector<std::string>> headers;
    std::string initial_body;
};

bool read_http_head(int client_fd, int wake_fd, std::chrono::steady_clock::time_point deadline,
                    const std::atomic<bool> &stopping, HttpRequest &req, int &malformed_code) {
    std::string buf;
    buf.reserve(4096);
    size_t header_end = std::string::npos;
    size_t delim_len = 0;

    while (header_end == std::string::npos) {
        if (buf.size() >= kMaxHeaderBytes) {
            malformed_code = 400;
            return false;
        }
        char tmp[4096];
        size_t want = std::min<size_t>(sizeof(tmp), kMaxHeaderBytes - buf.size());
        ssize_t n = recv_with_deadline(client_fd, wake_fd, tmp, want, deadline, stopping);
        if (n <= 0) {
            malformed_code = (buf.empty() && n == 0) ? 0 : 400;
            return false;
        }
        buf.append(tmp, static_cast<size_t>(n));
        size_t pos = buf.find("\r\n\r\n");
        if (pos != std::string::npos) {
            header_end = pos;
            delim_len = 4;
        } else {
            size_t pos2 = buf.find("\n\n");
            if (pos2 != std::string::npos) {
                header_end = pos2;
                delim_len = 2;
            }
        }
    }

    req.initial_body = buf.substr(header_end + delim_len);
    std::string head = buf.substr(0, header_end);

    std::vector<std::string> lines;
    {
        size_t start = 0;
        while (start <= head.size()) {
            size_t nl = head.find('\n', start);
            std::string line = (nl == std::string::npos) ? head.substr(start)
                                                         : head.substr(start, nl - start);
            if (!line.empty() && line.back() == '\r') line.pop_back();
            lines.push_back(std::move(line));
            if (nl == std::string::npos) break;
            start = nl + 1;
        }
    }

    if (lines.empty() || lines.size() > kMaxHeaders + 1) {
        malformed_code = 400;
        return false;
    }

    // Request line: METHOD SP PATH SP HTTP/1.x
    const std::string &rl = lines[0];
    size_t sp1 = rl.find(' ');
    size_t sp2 = (sp1 == std::string::npos) ? std::string::npos : rl.find(' ', sp1 + 1);
    if (sp1 == std::string::npos || sp2 == std::string::npos || rl.find(' ', sp2 + 1) != std::string::npos) {
        malformed_code = 400;
        return false;
    }
    req.method = rl.substr(0, sp1);
    req.path = rl.substr(sp1 + 1, sp2 - sp1 - 1);
    std::string ver = rl.substr(sp2 + 1);
    if (req.method.empty() || req.path.empty() || (ver != "HTTP/1.0" && ver != "HTTP/1.1")) {
        malformed_code = 400;
        return false;
    }
    for (unsigned char c : req.method) {
        if (c < 'A' || c > 'Z') { malformed_code = 400; return false; }
    }
    for (unsigned char c : req.path) {
        if (c <= 0x20 || c >= 0x7f) { malformed_code = 400; return false; }
    }

    for (size_t i = 1; i < lines.size(); ++i) {
        const std::string &line = lines[i];
        if (line.empty()) continue;
        size_t colon = line.find(':');
        if (colon == std::string::npos || colon == 0) {
            malformed_code = 400;
            return false;
        }
        std::string name = line.substr(0, colon);
        for (unsigned char c : name) {
            if (c <= 0x20 || c >= 0x7f || c == ':') { malformed_code = 400; return false; }
        }
        std::string val = trim_ows(std::string_view(line).substr(colon + 1));
        req.headers[to_lower_ascii(name)].push_back(std::move(val));
    }

    if (req.method != "GET" && req.method != "POST") {
        malformed_code = 501;
        return false;
    }
    return true;
}

const std::vector<std::string> &get_all_headers(const HttpRequest &req, const char *lower_name) {
    static const std::vector<std::string> kEmpty;
    auto it = req.headers.find(std::string(lower_name));
    return (it == req.headers.end()) ? kEmpty : it->second;
}

void authorize_request(const anpm_portable_server *srv, const HttpRequest &req) {
    const auto &hosts = get_all_headers(req, "host");
    if (hosts.size() != 1 || srv->allowed_hosts.count(to_lower_ascii(hosts[0])) == 0)
        throw RequestError(403, "Unknown local authority");

    const auto &origins = get_all_headers(req, "origin");
    if (!origins.empty()) {
        std::string expected = "http://" + to_lower_ascii(hosts[0]);
        if (origins.size() != 1 || to_lower_ascii(origins[0]) != expected)
            throw RequestError(403, "Foreign browser origin denied");
    }

    const auto &sites = get_all_headers(req, "sec-fetch-site");
    if (!sites.empty()) {
        if (sites.size() != 1 || (sites[0] != "none" && sites[0] != "same-origin"))
            throw RequestError(403, "Cross-site browser request denied");
    }

    if (!srv->token.empty()) {
        const auto &auths = get_all_headers(req, "authorization");
        std::string expected = "Bearer " + srv->token;
        if (auths.size() != 1 || !const_time_equals(auths[0], expected))
            throw RequestError(401, "Bearer credential required");
    }
}

json read_request_body(const anpm_portable_server *srv, const HttpRequest &req, int client_fd,
                       std::chrono::steady_clock::time_point deadline) {
    if (!get_all_headers(req, "transfer-encoding").empty() ||
        !get_all_headers(req, "content-encoding").empty()) {
        throw RequestError(400, "Submit one unencoded JSON body with Content-Length");
    }

    const auto &cts = get_all_headers(req, "content-type");
    if (cts.size() != 1)
        throw RequestError(415, "Expected application/json");
    std::string_view ct_view(cts[0]);
    size_t semi = ct_view.find(';');
    std::string media = to_lower_ascii(trim_ows(semi == std::string_view::npos ? ct_view
                                                                               : ct_view.substr(0, semi)));
    if (media != "application/json")
        throw RequestError(415, "Expected application/json");

    const auto &cls = get_all_headers(req, "content-length");
    if (cls.size() != 1 || cls[0].empty() || cls[0].size() > 9)
        throw RequestError(411, "A single bounded Content-Length is required");
    for (char c : cls[0]) {
        if (c < '0' || c > '9')
            throw RequestError(411, "A single bounded Content-Length is required");
    }
    size_t size = std::stoull(cls[0]);
    if (size == 0 || size > kMaxBodyBytes)
        throw RequestError(413, "Teaching request exceeds the permitted body size");

    std::string raw;
    raw.reserve(size);
    if (!req.initial_body.empty()) {
        size_t take = std::min(size, req.initial_body.size());
        raw.append(req.initial_body.data(), take);
    }
    while (raw.size() < size) {
        char tmp[8192];
        size_t want = std::min(sizeof(tmp), size - raw.size());
        ssize_t n = recv_with_deadline(client_fd, srv->wake_pipe[0], tmp, want, deadline, srv->stopping);
        if (n <= 0)
            throw RequestError(400, "Incomplete request body");
        raw.append(tmp, static_cast<size_t>(n));
    }

    json body;
    try {
        body = strict_json_parse(raw);
    } catch (const std::exception &) {
        throw RequestError(400, "Malformed JSON");
    }

    std::string unescaped = body.dump(-1, ' ', false);
    for (const auto &sec : srv->secrets) {
        if (!sec.empty() && unescaped.find(sec) != std::string::npos)
            throw RequestError(400, "Credentials do not belong in teaching evidence");
    }
    return body;
}

void require_keys(const json &body, const std::vector<std::string> &needed,
                  const std::vector<std::string> &optional = {}) {
    if (!body.is_object())
        throw RequestError(400, "Incorrect JSON request fields");
    std::unordered_set<std::string> allowed(needed.begin(), needed.end());
    allowed.insert(optional.begin(), optional.end());
    for (const auto &k : needed) {
        if (!body.contains(k))
            throw RequestError(400, "Incorrect JSON request fields");
    }
    for (auto it = body.begin(); it != body.end(); ++it) {
        if (allowed.count(it.key()) == 0)
            throw RequestError(400, "Incorrect JSON request fields");
    }
}

std::pair<int, json> dispatch_discover_hook(anpm_portable_server *srv, const std::string &method,
                                            const std::string &path, const json *body) {
    if (!srv->has_hooks || !srv->hooks.on_discover)
        throw RequestError(503, "Teaching store or verifier unavailable");
    std::string body_str = body ? body->dump() : "";
    int status_out = 200;
    char *resp_raw = nullptr;
    int rc = 0;
    {
        // The native host holds only the writer lock while waiting for a teacher.
        // Read-only requests can use the last fully published generation.
        std::lock_guard g(srv->concurrent_reads ? srv->discovery_lock : srv->state_lock);
        rc = srv->hooks.on_discover(srv->store_dir.c_str(), method.c_str(), path.c_str(),
                                    body ? body_str.c_str() : nullptr, srv->hooks.ctx,
                                    &status_out, &resp_raw);
    }
    if (rc == 1) {
        if (!resp_raw) throw std::runtime_error("Empty hook response");
        std::string s(resp_raw);
        std::free(resp_raw);
        return {status_out, strict_json_parse(s)};
    }
    std::free(resp_raw);
    if (rc == 0) throw RequestError(404, "Unknown operation");
    throw std::invalid_argument("Discovery handler rejected request");
}

std::pair<int, json> handle_route(anpm_portable_server *srv, const HttpRequest &req, int client_fd,
                                  std::chrono::steady_clock::time_point deadline) {
    authorize_request(srv, req);

    if (req.method == "GET") {
        if (req.path == "/v1/describe") {
            json info;
            json learned = json::array();
            {
                std::lock_guard g(srv->state_lock);
                info = describe_cpp(srv->store_dir);
                if (srv->has_hooks && srv->hooks.on_describe_concepts) {
                    char *raw = nullptr;
                    int rc = srv->hooks.on_describe_concepts(srv->store_dir.c_str(), srv->hooks.ctx, &raw);
                    std::unique_ptr<char, decltype(&std::free)> text(raw, std::free);
                    if (rc < 0 || (rc == 1 && !raw))
                        throw RequestError(503, "Teaching catalog unavailable");
                    if (rc == 1) learned = strict_json_parse(raw);
                }
            }
            info["operations"] = json::array({"describe", "submit", "discover", "result", "ask"});
            info["example_induction"] = json{
                {"concepts", std::move(learned)},
                {"domain", "bounded scalar count"},
            };
            return {200, std::move(info)};
        }

        constexpr std::string_view kDiscPrefix = "/v1/discover/";
        constexpr std::string_view kEvSuffix = "/evidence";
        if (req.path.starts_with(kDiscPrefix) && req.path.ends_with(kEvSuffix) &&
            req.path.size() > kDiscPrefix.size() + kEvSuffix.size()) {
            std::string_view key = std::string_view(req.path).substr(
                kDiscPrefix.size(), req.path.size() - kDiscPrefix.size() - kEvSuffix.size());
            if (!is_valid_lesson_id(key))
                throw RequestError(400, "Invalid discovery lesson");
            return dispatch_discover_hook(srv, "GET", req.path, nullptr);
        }

        constexpr std::string_view kLessonsPrefix = "/v1/lessons/";
        if (req.path.starts_with(kLessonsPrefix)) {
            std::string key = req.path.substr(kLessonsPrefix.size());
            if (!is_valid_lesson_id(key))
                throw RequestError(400, "Invalid lesson identifier");
            json row;
            {
                std::lock_guard g(srv->state_lock);
                row = get_result_cpp(srv->store_dir, key);
                if (row.value("status", "") == "unknown" && srv->has_hooks &&
                    srv->hooks.on_lesson_fallback) {
                    char *raw = nullptr;
                    int rc = srv->hooks.on_lesson_fallback(srv->store_dir.c_str(), key.c_str(),
                                                           srv->hooks.ctx, &raw);
                    std::unique_ptr<char, decltype(&std::free)> text(raw, std::free);
                    if (rc < 0 || (rc == 1 && !raw))
                        throw RequestError(503, "Teaching result unavailable");
                    if (rc == 1) row = strict_json_parse(raw);
                }
            }
            std::string st = row.value("status", "");
            int code = (st == "unknown" || st == "missing" || st == "not_found") ? 404 : 200;
            return {code, std::move(row)};
        }

        throw RequestError(404, "Unknown operation");
    }

    // POST routes
    if (req.path != "/v1/ask" && req.path != "/v1/lessons" && req.path != "/v1/discover" &&
        req.path != "/v1/discover/import" && req.path != "/v1/discover/wording") {
        throw RequestError(404, "Unknown operation");
    }

    json body = read_request_body(srv, req, client_fd, deadline);

    if (req.path == "/v1/discover/wording") {
        require_keys(body, {"lesson_id", "graph_id", "prompts"}, {"curriculum"});
        return dispatch_discover_hook(srv, "POST", req.path, &body);
    }
    if (req.path == "/v1/discover/import") {
        check_no_transport_secrets(body);
        return dispatch_discover_hook(srv, "POST", req.path, &body);
    }
    if (req.path == "/v1/discover") {
        require_keys(body, {"lesson_id", "lesson"});
        return dispatch_discover_hook(srv, "POST", req.path, &body);
    }
    if (req.path == "/v1/ask") {
        require_keys(body, {"prompt"});
        if (!body["prompt"].is_string())
            throw RequestError(400, "Expected a short text prompt");
        const std::string &prompt = body["prompt"].get_ref<const std::string &>();
        size_t plen = utf8_codepoints(prompt);
        if (plen == 0 || plen > 8192)
            throw RequestError(400, "Expected a short text prompt");
        std::lock_guard g(srv->state_lock);
        if (srv->has_hooks && srv->hooks.on_discover) {
            std::string body_str = body.dump();
            int code = 200;
            char *raw = nullptr;
            int rc = srv->hooks.on_discover(srv->store_dir.c_str(), "POST", "/v1/ask",
                                            body_str.c_str(), srv->hooks.ctx, &code, &raw);
            std::unique_ptr<char, decltype(&std::free)> text(raw, std::free);
            if (rc < 0 || (rc == 1 && !raw))
                throw RequestError(503, "Teaching verifier unavailable");
            if (rc == 1) return {code, strict_json_parse(raw)};
        }
        return {200, offline_answer_cpp(srv->store_dir, prompt)};
    }

    // POST /v1/lessons
    require_keys(body, {"capability", "lesson_id", "proposal", "receipt"}, {"expected_generation"});
    if (!body["capability"].is_string() ||
        !is_valid_capability_name(body["capability"].get_ref<const std::string &>())) {
        throw RequestError(400, "Invalid capability name");
    }
    if (!body["lesson_id"].is_string() ||
        !is_valid_lesson_id(body["lesson_id"].get_ref<const std::string &>())) {
        throw RequestError(400, "Invalid lesson identifier");
    }
    if (!body["proposal"].is_object() || !body["receipt"].is_object())
        throw RequestError(400, "Proposal and receipt must be objects");

    check_no_transport_secrets(body);
    json row;
    {
        std::unique_lock writer(srv->discovery_lock, std::defer_lock);
        if (srv->concurrent_reads) writer.lock();
        std::lock_guard g(srv->state_lock);
        row = submit_lesson_cpp(srv->store_dir, body);
    }
    int status = (row.value("status", "") == "conflict") ? 409 : 200;
    row["receipt_origin"] = "client_asserted";
    return {status, std::move(row)};
}

void handle_client_connection(anpm_portable_server *srv, int client_fd) {
    struct FdCloser {
        int fd;
        ~FdCloser() {
            if (fd >= 0) {
                ::shutdown(fd, SHUT_RDWR);
                ::close(fd);
            }
        }
    } closer{client_fd};

    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(kReadDeadlineSeconds);
    int code = 500;
    json result = {{"error", "Internal error"}};
    bool should_reply = true;

    try {
        HttpRequest req;
        int malformed_code = 0;
        if (!read_http_head(client_fd, srv->wake_pipe[0], deadline, srv->stopping, req, malformed_code)) {
            if (malformed_code == 0) {
                should_reply = false;
            } else {
                code = malformed_code;
                result = {{"error", "Unsupported or malformed HTTP request"}};
            }
        } else {
            auto [c, r] = handle_route(srv, req, client_fd, deadline);
            code = c;
            result = std::move(r);
        }
    } catch (const TimeoutError &) {
        if (srv->stopping.load(std::memory_order_relaxed)) {
            should_reply = false;
        } else {
            code = 408;
            result = {{"error", "Request timed out"}};
        }
    } catch (const RequestError &exc) {
        code = exc.status;
        result = {{"error", exc.what()}};
    } catch (const OsError &) {
        code = 503;
        result = {{"error", "Teaching store or verifier unavailable"}};
    } catch (const std::invalid_argument &) {
        code = 400;
        result = {{"error", "Invalid lesson, receipt, capability or generation"}};
    } catch (const std::exception &) {
        code = 503;
        result = {{"error", "Teaching store or verifier unavailable"}};
    }

    if (should_reply) {
        send_json_reply(client_fd, srv, code, result);
    }
}

void reap_finished_workers_locked(anpm_portable_server *srv) {
    auto it = srv->workers.begin();
    while (it != srv->workers.end()) {
        if (it->finished->load(std::memory_order_acquire)) {
            if (it->th.joinable()) it->th.join();
            it = srv->workers.erase(it);
        } else {
            ++it;
        }
    }
}

void accept_loop(anpm_portable_server *srv) {
    while (!srv->stopping.load(std::memory_order_relaxed)) {
        struct pollfd fds[2];
        fds[0].fd = srv->listen_fd;
        fds[0].events = POLLIN;
        fds[0].revents = 0;
        fds[1].fd = srv->wake_pipe[0];
        fds[1].events = POLLIN;
        fds[1].revents = 0;

        int rc = ::poll(fds, 2, -1);
        if (rc < 0) {
            if (errno == EINTR) continue;
            break;
        }
        if (fds[1].revents & POLLIN) break;
        if (!(fds[0].revents & POLLIN)) continue;

        int client_fd = ::accept4(srv->listen_fd, nullptr, nullptr, SOCK_CLOEXEC);
        if (client_fd < 0) {
            if (errno == EINTR || errno == EAGAIN || errno == EWOULDBLOCK) continue;
            if (srv->stopping.load(std::memory_order_relaxed)) break;
            continue;
        }

        std::lock_guard g(srv->worker_mu);
        reap_finished_workers_locked(srv);
        if (srv->active_workers >= kMaxWorkers) {
            ::shutdown(client_fd, SHUT_RDWR);
            ::close(client_fd);
            continue;
        }
        ++srv->active_workers;
        auto done_flag = std::make_shared<std::atomic<bool>>(false);
        try {
            std::thread t([srv, client_fd, done_flag]() {
                handle_client_connection(srv, client_fd);
                {
                    std::lock_guard lg(srv->worker_mu);
                    --srv->active_workers;
                }
                done_flag->store(true, std::memory_order_release);
            });
            srv->workers.push_back({std::move(t), std::move(done_flag)});
        } catch (...) {
            --srv->active_workers;
            ::shutdown(client_fd, SHUT_RDWR);
            ::close(client_fd);
        }
    }
}

} // namespace

int anpm::portable_detail::start_server(const char *store_path, const char *host, uint16_t port,
                                        const anpm_portable_server_hooks *hooks,
                                        anpm_portable_server **out, uint16_t *bound_port_out,
                                        bool concurrent_reads) {
    clear_error();
    try {
        if (!store_path || !*store_path || !out)
            throw std::invalid_argument("Null argument");
        std::string host_str = (host && *host) ? std::string(host) : std::string("127.0.0.1");

        struct in_addr in4 {};
        struct in6_addr in6 {};
        bool is_v6 = false;
        std::string formatted_host;

        if (::inet_pton(AF_INET, host_str.c_str(), &in4) == 1) {
            uint32_t haddr = ntohl(in4.s_addr);
            if ((haddr >> 24) != 127u)
                throw std::invalid_argument(
                    "The teaching service must bind to a numeric loopback address");
            char buf[INET_ADDRSTRLEN]{};
            ::inet_ntop(AF_INET, &in4, buf, sizeof(buf));
            formatted_host = buf;
            is_v6 = false;
        } else if (::inet_pton(AF_INET6, host_str.c_str(), &in6) == 1) {
            if (!IN6_IS_ADDR_LOOPBACK(&in6))
                throw std::invalid_argument(
                    "The teaching service must bind to a numeric loopback address");
            char buf[INET6_ADDRSTRLEN]{};
            ::inet_ntop(AF_INET6, &in6, buf, sizeof(buf));
            formatted_host = std::string("[") + buf + "]";
            is_v6 = true;
        } else {
            throw std::invalid_argument(
                "The teaching service must bind to a numeric loopback address");
        }

        auto srv = std::make_unique<anpm_portable_server>();
        srv->store_dir = expand_and_resolve(store_path);
        srv->concurrent_reads = concurrent_reads;
        if (hooks) {
            srv->hooks = *hooks;
            srv->has_hooks = true;
        }

        if (::pipe2(srv->wake_pipe, O_CLOEXEC | O_NONBLOCK) != 0)
            throw OsError(errno, "pipe2() failed");

        int domain = is_v6 ? AF_INET6 : AF_INET;
        srv->listen_fd = ::socket(domain, SOCK_STREAM | SOCK_CLOEXEC, 0);
        if (srv->listen_fd < 0) {
            int e = errno;
            ::close(srv->wake_pipe[0]);
            ::close(srv->wake_pipe[1]);
            throw OsError(e, "socket() failed");
        }

        int reuse = 1;
        ::setsockopt(srv->listen_fd, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse));
        if (is_v6) {
            int v6only = 1;
            ::setsockopt(srv->listen_fd, IPPROTO_IPV6, IPV6_V6ONLY, &v6only, sizeof(v6only));
        }

        int bind_rc = 0;
        if (is_v6) {
            struct sockaddr_in6 sa {};
            sa.sin6_family = AF_INET6;
            sa.sin6_addr = in6;
            sa.sin6_port = htons(port);
            bind_rc = ::bind(srv->listen_fd, reinterpret_cast<struct sockaddr *>(&sa), sizeof(sa));
        } else {
            struct sockaddr_in sa {};
            sa.sin_family = AF_INET;
            sa.sin_addr = in4;
            sa.sin_port = htons(port);
            bind_rc = ::bind(srv->listen_fd, reinterpret_cast<struct sockaddr *>(&sa), sizeof(sa));
        }
        if (bind_rc != 0) {
            int e = errno;
            ::close(srv->listen_fd);
            ::close(srv->wake_pipe[0]);
            ::close(srv->wake_pipe[1]);
            throw OsError(e, std::string("bind() failed: ") + std::strerror(e));
        }

        if (::listen(srv->listen_fd, 16) != 0) {
            int e = errno;
            ::close(srv->listen_fd);
            ::close(srv->wake_pipe[0]);
            ::close(srv->wake_pipe[1]);
            throw OsError(e, std::string("listen() failed: ") + std::strerror(e));
        }

        struct sockaddr_storage bound_sa {};
        socklen_t bound_len = sizeof(bound_sa);
        if (::getsockname(srv->listen_fd, reinterpret_cast<struct sockaddr *>(&bound_sa), &bound_len) != 0) {
            int e = errno;
            ::close(srv->listen_fd);
            ::close(srv->wake_pipe[0]);
            ::close(srv->wake_pipe[1]);
            throw OsError(e, "getsockname() failed");
        }
        srv->bound_port = is_v6
                              ? ntohs(reinterpret_cast<struct sockaddr_in6 *>(&bound_sa)->sin6_port)
                              : ntohs(reinterpret_cast<struct sockaddr_in *>(&bound_sa)->sin_port);

        const char *env_tok = std::getenv("ANPM_TEACHING_SERVER_TOKEN");
        if (env_tok && *env_tok) srv->token = env_tok;
        const char *env_key = std::getenv("ANPM_TEACHER_API_KEY");
        if (!srv->token.empty()) srv->secrets.push_back(srv->token);
        if (env_key && *env_key) srv->secrets.push_back(env_key);

        std::string port_s = std::to_string(srv->bound_port);
        std::string low_fmt = to_lower_ascii(formatted_host);
        srv->allowed_hosts.insert(low_fmt + ":" + port_s);
        srv->allowed_hosts.insert("localhost:" + port_s);
        if (srv->bound_port == 80) {
            srv->allowed_hosts.insert(low_fmt);
            srv->allowed_hosts.insert("localhost");
        }

        anpm_portable_server *raw = srv.get();
        srv->accept_thread = std::thread([raw]() { accept_loop(raw); });

        if (bound_port_out) *bound_port_out = srv->bound_port;
        *out = srv.release();
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

extern "C" {

int anpm_portable_server_start(const char *store_path, const char *host,
                               uint16_t port,
                               const anpm_portable_server_hooks *hooks,
                               anpm_portable_server **out,
                               uint16_t *bound_port_out) {
    return anpm::portable_detail::start_server(store_path, host, port, hooks, out, bound_port_out, false);
}

void anpm_portable_server_stop(anpm_portable_server *srv) {
    if (!srv) return;
    srv->stopping.store(true, std::memory_order_release);
    if (srv->wake_pipe[1] >= 0) {
        char b = 1;
        ssize_t ignored = ::write(srv->wake_pipe[1], &b, 1);
        (void)ignored;
    }
    if (srv->accept_thread.joinable()) srv->accept_thread.join();

    std::vector<anpm_portable_server::WorkerEntry> to_join;
    {
        std::lock_guard g(srv->worker_mu);
        to_join = std::move(srv->workers);
        srv->workers.clear();
    }
    for (auto &w : to_join) {
        if (w.th.joinable()) w.th.join();
    }

    if (srv->listen_fd >= 0) ::close(srv->listen_fd);
    if (srv->wake_pipe[0] >= 0) ::close(srv->wake_pipe[0]);
    if (srv->wake_pipe[1] >= 0) ::close(srv->wake_pipe[1]);
    delete srv;
}

} // extern "C"
