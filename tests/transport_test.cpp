#include "anpm/transport.h"

#include <arpa/inet.h>
#include <netinet/in.h>
#include <openssl/evp.h>
#include <openssl/pem.h>
#include <openssl/rsa.h>
#include <openssl/sha.h>
#include <openssl/ssl.h>
#include <openssl/x509.h>
#include <openssl/x509v3.h>
#include <poll.h>
#include <signal.h>
#include <sys/socket.h>
#include <unistd.h>

#include <nlohmann/json.hpp>

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <mutex>
#include <optional>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

using json = nlohmann::json;
namespace fs = std::filesystem;

/* Never use <cassert> assert(): REQUIRE works identically in Release (-DNDEBUG) and Debug. */
#define REQUIRE(cond)                                                                              \
    do {                                                                                           \
        if (!(cond)) {                                                                             \
            std::cerr << "FAIL at " << __FILE__ << ":" << __LINE__ << ": " #cond                   \
                      << " (err=\"" << anpm_transport_last_error()                                 \
                      << "\", errno=" << anpm_transport_last_errno() << ")\n";                     \
            std::exit(1);                                                                          \
        }                                                                                          \
    } while (0)

namespace {

std::string take_str(char *p) {
    REQUIRE(p != nullptr);
    std::string s(p);
    anpm_transport_free(p);
    return s;
}

bool contains(const std::string &haystack, const std::string &needle) {
    return haystack.find(needle) != std::string::npos;
}

struct EnvGuard {
    std::vector<std::pair<std::string, std::optional<std::string>>> saved;

    void set(const char *k, const char *v) {
        const char *old = std::getenv(k);
        saved.emplace_back(k, old ? std::optional<std::string>(old) : std::nullopt);
        if (v) {
            ::setenv(k, v, 1);
        } else {
            ::unsetenv(k);
        }
    }

    void unset(const char *k) { set(k, nullptr); }

    ~EnvGuard() {
        for (auto it = saved.rbegin(); it != saved.rend(); ++it) {
            if (it->second.has_value()) {
                ::setenv(it->first.c_str(), it->second->c_str(), 1);
            } else {
                ::unsetenv(it->first.c_str());
            }
        }
    }
};

struct TempDir {
    fs::path path;
    TempDir() {
        std::string tmpl = "/tmp/anpm_transport_test_XXXXXX";
        std::vector<char> buf(tmpl.begin(), tmpl.end());
        buf.push_back('\0');
        char *res = ::mkdtemp(buf.data());
        REQUIRE(res != nullptr);
        path = fs::path(res);
    }
    ~TempDir() {
        std::error_code ec;
        fs::remove_all(path, ec);
    }
};

std::string sha256_str(std::string_view s) {
    unsigned char d[SHA256_DIGEST_LENGTH];
    SHA256(reinterpret_cast<const unsigned char *>(s.data()), s.size(), d);
    static constexpr char kHex[] = "0123456789abcdef";
    std::string out(64, '\0');
    for (int i = 0; i < SHA256_DIGEST_LENGTH; ++i) {
        out[2 * i] = kHex[d[i] >> 4];
        out[2 * i + 1] = kHex[d[i] & 0x0Fu];
    }
    return out;
}

/* ============================================================================
 * Minimal Embedded Loopback HTTP / HTTPS Test Server (Pure C++20 + OpenSSL)
 * ============================================================================ */

struct IncomingReq {
    std::string method;
    std::string path;
    std::map<std::string, std::string> headers; // lowercased header names
    std::string body;
};

struct ConnWriter {
    int fd = -1;
    SSL *ssl = nullptr;

    bool write_all(const char *data, size_t len) const {
        size_t sent = 0;
        while (sent < len) {
            if (ssl) {
                int n = SSL_write(ssl, data + sent, static_cast<int>(len - sent));
                if (n <= 0) return false;
                sent += static_cast<size_t>(n);
            } else {
                ssize_t n = ::send(fd, data + sent, len - sent, MSG_NOSIGNAL);
                if (n <= 0) return false;
                sent += static_cast<size_t>(n);
            }
        }
        return true;
    }

    bool write_str(std::string_view s) const { return write_all(s.data(), s.size()); }
};

std::string lower_ascii(std::string_view s) {
    std::string out(s);
    for (char &c : out) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return out;
}

std::string trim_ascii(std::string_view s) {
    size_t b = 0, e = s.size();
    while (b < e && (s[b] == ' ' || s[b] == '\t' || s[b] == '\r' || s[b] == '\n')) ++b;
    while (e > b && (s[e - 1] == ' ' || s[e - 1] == '\t' || s[e - 1] == '\r' || s[e - 1] == '\n'))
        --e;
    return std::string(s.substr(b, e - b));
}

struct EphemeralCert {
    fs::path cert_path;
    fs::path key_path;
};

EphemeralCert generate_self_signed_cert(const fs::path &dir, const char *san_ext) {
    EVP_PKEY *pkey = EVP_PKEY_new();
    REQUIRE(pkey != nullptr);
    BIGNUM *bn = BN_new();
    REQUIRE(bn != nullptr && BN_set_word(bn, RSA_F4) == 1);
    RSA *rsa = RSA_new();
    REQUIRE(rsa != nullptr && RSA_generate_key_ex(rsa, 2048, bn, nullptr) == 1);
    BN_free(bn);
    REQUIRE(EVP_PKEY_assign_RSA(pkey, rsa) == 1);

    X509 *x509 = X509_new();
    REQUIRE(x509 != nullptr);
    X509_set_version(x509, 2);
    ASN1_INTEGER_set(X509_get_serialNumber(x509), 1);
    X509_gmtime_adj(X509_get_notBefore(x509), -60);
    X509_gmtime_adj(X509_get_notAfter(x509), 3600);
    X509_set_pubkey(x509, pkey);

    X509_NAME *name = X509_get_subject_name(x509);
    X509_NAME_add_entry_by_txt(name, "CN", MBSTRING_ASC,
                               reinterpret_cast<const unsigned char *>("127.0.0.1"), -1, -1, 0);
    X509_set_issuer_name(x509, name);

    X509V3_CTX v3ctx;
    X509V3_set_ctx_nodb(&v3ctx);
    X509V3_set_ctx(&v3ctx, x509, x509, nullptr, nullptr, 0);
    X509_EXTENSION *ext = X509V3_EXT_conf_nid(nullptr, &v3ctx, NID_subject_alt_name, san_ext);
    REQUIRE(ext != nullptr);
    X509_add_ext(x509, ext, -1);
    X509_EXTENSION_free(ext);

    X509_EXTENSION *bc = X509V3_EXT_conf_nid(nullptr, &v3ctx, NID_basic_constraints,
                                             "critical,CA:TRUE");
    REQUIRE(bc != nullptr);
    X509_add_ext(x509, bc, -1);
    X509_EXTENSION_free(bc);

    REQUIRE(X509_sign(x509, pkey, EVP_sha256()) > 0);

    EphemeralCert out{dir / "cert.pem", dir / "key.pem"};
    FILE *fc = std::fopen(out.cert_path.c_str(), "wb");
    REQUIRE(fc != nullptr && PEM_write_X509(fc, x509) == 1);
    std::fclose(fc);
    FILE *fk = std::fopen(out.key_path.c_str(), "wb");
    REQUIRE(fk != nullptr && PEM_write_PrivateKey(fk, pkey, nullptr, nullptr, 0, nullptr, nullptr) == 1);
    std::fclose(fk);

    X509_free(x509);
    EVP_PKEY_free(pkey);
    return out;
}

class LoopbackServer {
public:
    using Handler = std::function<void(const IncomingReq &, const ConnWriter &)>;

    LoopbackServer(Handler h, const EphemeralCert *tls_cert = nullptr) : handler_(std::move(h)) {
        if (tls_cert) {
            ssl_ctx_ = SSL_CTX_new(TLS_server_method());
            REQUIRE(ssl_ctx_ != nullptr);
            REQUIRE(SSL_CTX_use_certificate_file(ssl_ctx_, tls_cert->cert_path.c_str(),
                                                 SSL_FILETYPE_PEM) == 1);
            REQUIRE(SSL_CTX_use_PrivateKey_file(ssl_ctx_, tls_cert->key_path.c_str(),
                                                SSL_FILETYPE_PEM) == 1);
        }

        listen_fd_ = ::socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
        REQUIRE(listen_fd_ >= 0);
        int one = 1;
        ::setsockopt(listen_fd_, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));

        struct sockaddr_in addr {};
        addr.sin_family = AF_INET;
        addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        addr.sin_port = 0;
        REQUIRE(::bind(listen_fd_, reinterpret_cast<struct sockaddr *>(&addr), sizeof(addr)) == 0);
        REQUIRE(::listen(listen_fd_, 16) == 0);

        socklen_t alen = sizeof(addr);
        REQUIRE(::getsockname(listen_fd_, reinterpret_cast<struct sockaddr *>(&addr), &alen) == 0);
        port_ = ntohs(addr.sin_port);

        thread_ = std::thread([this]() { serve(); });
    }

    ~LoopbackServer() {
        stop_.store(true);
        if (listen_fd_ >= 0) {
            ::shutdown(listen_fd_, SHUT_RDWR);
            ::close(listen_fd_);
            listen_fd_ = -1;
        }
        if (thread_.joinable()) thread_.join();
        for (auto &w : workers_) {
            if (w.joinable()) w.join();
        }
        if (ssl_ctx_) SSL_CTX_free(ssl_ctx_);
    }

    uint16_t port() const { return port_; }
    std::string base_url() const {
        return std::string(ssl_ctx_ ? "https" : "http") + "://127.0.0.1:" + std::to_string(port_);
    }

private:
    Handler handler_;
    SSL_CTX *ssl_ctx_ = nullptr;
    int listen_fd_ = -1;
    uint16_t port_ = 0;
    std::atomic<bool> stop_{false};
    std::thread thread_;
    std::vector<std::thread> workers_;

    void serve() {
        while (!stop_.load()) {
            struct pollfd pfd { listen_fd_, POLLIN, 0 };
            int rc = ::poll(&pfd, 1, 50);
            if (rc <= 0) continue;
            int cfd = ::accept4(listen_fd_, nullptr, nullptr, SOCK_CLOEXEC);
            if (cfd < 0) continue;
            workers_.emplace_back([this, cfd]() { handle_client(cfd); });
        }
    }

    void handle_client(int cfd) {
        SSL *ssl = nullptr;
        auto cleanup = [&]() {
            if (ssl) {
                SSL_shutdown(ssl);
                SSL_free(ssl);
                ssl = nullptr;
            }
            ::close(cfd);
        };
        if (ssl_ctx_) {
            ssl = SSL_new(ssl_ctx_);
            if (!ssl) { cleanup(); return; }
            SSL_set_fd(ssl, cfd);
            if (SSL_accept(ssl) != 1) { cleanup(); return; }
        }

        auto read_some = [&](char *buf, size_t cap) -> ssize_t {
            if (ssl) return SSL_read(ssl, buf, static_cast<int>(cap));
            return ::recv(cfd, buf, cap, 0);
        };

        std::string raw;
        size_t hdr_end = std::string::npos;
        while (hdr_end == std::string::npos) {
            char buf[4096];
            ssize_t n = read_some(buf, sizeof(buf));
            if (n <= 0) { cleanup(); return; }
            raw.append(buf, static_cast<size_t>(n));
            hdr_end = raw.find("\r\n\r\n");
            if (raw.size() > 65536) { cleanup(); return; }
        }

        std::string hdr_block = raw.substr(0, hdr_end);
        std::string body = raw.substr(hdr_end + 4);

        IncomingReq req;
        std::istringstream iss(hdr_block);
        std::string req_line;
        std::getline(iss, req_line);
        if (!req_line.empty() && req_line.back() == '\r') req_line.pop_back();
        {
            std::istringstream rl(req_line);
            rl >> req.method >> req.path;
        }
        size_t content_len = 0;
        std::string line;
        while (std::getline(iss, line)) {
            if (!line.empty() && line.back() == '\r') line.pop_back();
            size_t c = line.find(':');
            if (c == std::string::npos) continue;
            std::string k = lower_ascii(trim_ascii(std::string_view(line).substr(0, c)));
            std::string v = trim_ascii(std::string_view(line).substr(c + 1));
            req.headers[k] = v;
            if (k == "content-length") content_len = std::stoull(v);
        }
        while (body.size() < content_len) {
            char buf[4096];
            ssize_t n = read_some(buf, sizeof(buf));
            if (n <= 0) break;
            body.append(buf, static_cast<size_t>(n));
        }
        req.body = body.substr(0, content_len);

        ConnWriter writer{cfd, ssl};
        handler_(req, writer);
        cleanup();
    }
};

void send_http_json(const ConnWriter &w, int status, const json &payload,
                    bool with_content_length = true) {
    std::string body = payload.dump();
    std::ostringstream os;
    os << "HTTP/1.1 " << status << (status == 200 ? " OK" : " ERR") << "\r\n";
    os << "Content-Type: application/json\r\n";
    if (with_content_length) {
        os << "Content-Length: " << body.size() << "\r\n";
    }
    os << "Connection: close\r\n\r\n";
    os << body;
    w.write_str(os.str());
}

void send_http_chunked(const ConnWriter &w, const std::string &body) {
    std::ostringstream os;
    os << "HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n";
    size_t pos = 0;
    while (pos < body.size()) {
        size_t chunk = std::min<size_t>(17, body.size() - pos);
        os << std::hex << chunk << "\r\n" << body.substr(pos, chunk) << "\r\n";
        pos += chunk;
    }
    os << "0\r\n\r\n";
    w.write_str(os.str());
}

json teacher_packet(const std::string &answer = R"({"code":"x"})",
                    const std::string &model = "teacher-1",
                    const std::string &finish = "stop") {
    return json{
        {"id", "chat-1"},
        {"model", model},
        {"choices",
         json::array({json{
             {"message", json{{"role", "assistant"}, {"content", answer}}},
             {"finish_reason", finish},
         }})},
    };
}

/* ============================================================================
 * 1. Strict JSON Tests
 * ============================================================================ */

void test_strict_json() {
    char *out = nullptr;
    const std::string valid = R"({"a":1,"b":[true,false,null,-42,3.5,1e-400],"u":"\ud83d\ude00"})";
    REQUIRE(anpm_http_strict_json(valid.data(), valid.size(), &out) == 1);
    json parsed = json::parse(take_str(out));
    REQUIRE(parsed["a"] == 1 && parsed["b"][3] == -42 && parsed["u"] == "\xF0\x9F\x98\x80");

    // Duplicate keys: top-level, nested, in array, unicode-escaped
    for (const std::string &dup : std::vector<std::string>{
             R"({"code":"a","code":"b"})",
             R"({"outer":{"k":1,"k":2}})",
             R"([{"x":1,"x":1}])",
             R"({"a":1,"\u0061":2})",
         }) {
        REQUIRE(anpm_http_strict_json(dup.data(), dup.size(), &out) == -1);
        REQUIRE(out == nullptr);
        REQUIRE(contains(anpm_transport_last_error(), "duplicate"));
    }

    // Non-finite tokens
    for (const std::string &nf : std::vector<std::string>{
             "NaN", "Infinity", "-Infinity", R"({"x":NaN})", R"([1,-Infinity])"}) {
        REQUIRE(anpm_http_strict_json(nf.data(), nf.size(), &out) == -1);
        REQUIRE(contains(anpm_transport_last_error(), "non-finite"));
    }

    // Out-of-range numbers
    for (const std::string &oor : std::vector<std::string>{"1e309", "-1e500", R"({"x":1e400})"}) {
        REQUIRE(anpm_http_strict_json(oor.data(), oor.size(), &out) == -1);
        REQUIRE(contains(anpm_transport_last_error(), "out-of-range"));
    }

    // Recursion depth limit (600 nested arrays)
    std::string deep(600, '[');
    deep.append(600, ']');
    REQUIRE(anpm_http_strict_json(deep.data(), deep.size(), &out) == -1);
    REQUIRE(contains(anpm_transport_last_error(), "invalid JSON"));

    // Invalid UTF-8, lone surrogate, embedded NUL, trailing garbage, leading zero
    std::string bad_utf8 = "\"\xff\xfe\"";
    REQUIRE(anpm_http_strict_json(bad_utf8.data(), bad_utf8.size(), &out) == -1);
    std::string lone_surr = R"("\ud800")";
    REQUIRE(anpm_http_strict_json(lone_surr.data(), lone_surr.size(), &out) == -1);
    std::string emb_nul = std::string("\"a", 2) + std::string("\0", 1) + "b\"";
    REQUIRE(anpm_http_strict_json(emb_nul.data(), emb_nul.size(), &out) == -1);
    std::string trail = R"({"a":1} extra)";
    REQUIRE(anpm_http_strict_json(trail.data(), trail.size(), &out) == -1);
    std::string lead_zero = "01";
    REQUIRE(anpm_http_strict_json(lead_zero.data(), lead_zero.size(), &out) == -1);
}

/* ============================================================================
 * 2. HTTP Teacher Config & Complete + TLS Tests
 * ============================================================================ */

void test_http_teacher_config() {
    EnvGuard env;
    env.set("ANPM_TEACHER_URL", "http://127.0.0.1:8080/v1");
    env.set("ANPM_TEACHER_MODEL", "teacher-1");
    env.set("ANPM_TEACHER_TIMEOUT_S", "30");
    env.set("ANPM_TEACHER_HTTP_STRUCTURED", "json_schema");
    env.set("ANPM_TEACHER_HTTP_GRAMMAR", "off");
    env.unset("ANPM_TEACHER_REVISION");

    char *out = nullptr;
    REQUIRE(anpm_teacher_http_config(&out) == 1);
    json cfg = json::parse(take_str(out));
    REQUIRE(cfg["scheme"] == "http" && cfg["host"] == "127.0.0.1" && cfg["port"] == 8080);
    REQUIRE(cfg["path"] == "/v1/chat/completions");
    std::string expected_sha = sha256_str(R"(["http","127.0.0.1",8080,"/v1/chat/completions"])");
    REQUIRE(cfg["identity"]["endpoint_sha256"] == expected_sha);
    REQUIRE(cfg["identity"]["revision"].is_null());

    // IPv6 loopback + revision
    env.set("ANPM_TEACHER_URL", "http://[::1]:9000/custom/chat/completions/");
    env.set("ANPM_TEACHER_REVISION", "rev-42");
    REQUIRE(anpm_teacher_http_config(&out) == 1);
    cfg = json::parse(take_str(out));
    REQUIRE(cfg["host"] == "::1" && cfg["path"] == "/custom/chat/completions");
    REQUIRE(cfg["identity"]["revision"] == "rev-42");

    // Non-loopback HTTP must be rejected
    env.set("ANPM_TEACHER_URL", "http://teacher.invalid/v1");
    REQUIRE(anpm_teacher_http_config(&out) == -1);
    REQUIRE(contains(anpm_transport_last_error(), "HTTPS"));

    // Credentials, query, fragment, control chars rejected
    for (const char *bad_url : {
             "http://user:pass@127.0.0.1/v1",
             "http://127.0.0.1/v1?x=1",
             "http://127.0.0.1/v1#frag",
             "http://127.0.0.1/v1 bad",
             "ftp://127.0.0.1/v1",
         }) {
        env.set("ANPM_TEACHER_URL", bad_url);
        REQUIRE(anpm_teacher_http_config(&out) == -1);
    }

    // Bad timeout & model
    env.set("ANPM_TEACHER_URL", "http://localhost/v1");
    env.set("ANPM_TEACHER_TIMEOUT_S", "601");
    REQUIRE(anpm_teacher_http_config(&out) == -1);
    env.set("ANPM_TEACHER_TIMEOUT_S", "0");
    REQUIRE(anpm_teacher_http_config(&out) == -1);
    env.set("ANPM_TEACHER_TIMEOUT_S", "10");
    env.set("ANPM_TEACHER_MODEL", "   ");
    REQUIRE(anpm_teacher_http_config(&out) == -1);
}

void test_http_teacher_complete_and_tls() {
    const json schema = {
        {"type", "object"},
        {"properties", {{"code", {{"type", "string"}}}}},
        {"additionalProperties", false},
        {"required", json::array({"code"})},
    };

    // 1. Secret handling, chunked encoding, schema, absent usage
    {
        std::mutex mu;
        std::string seen_path, seen_auth;
        json seen_body;
        LoopbackServer srv([&](const IncomingReq &req, const ConnWriter &w) {
            {
                std::lock_guard<std::mutex> lk(mu);
                seen_path = req.path;
                auto it = req.headers.find("authorization");
                seen_auth = (it != req.headers.end()) ? it->second : "";
                seen_body = json::parse(req.body);
            }
            send_http_chunked(w, teacher_packet().dump());
        });

        EnvGuard env;
        env.set("ANPM_TEACHER_ADAPTER", "http");
        env.set("ANPM_TEACHER_MODEL", "teacher-1");
        env.set("ANPM_TEACHER_URL", (srv.base_url() + "/v1").c_str());
        env.set("ANPM_TEACHER_TIMEOUT_S", "3");
        env.set("ANPM_TEACHER_HTTP_STRUCTURED", "json_schema");
        env.set("ANPM_TEACHER_HTTP_GRAMMAR", "off");
        env.set("ANPM_TEACHER_API_KEY", "local-sentinel-private");

        char *id_out = nullptr;
        REQUIRE(anpm_teacher_configuration(&id_out) == 1);
        json identity = json::parse(take_str(id_out));

        json req = {
            {"messages", json::array({json{{"role", "user"}, {"content", "Return a code."}}})},
            {"response_schema", schema},
            {"require_messages", true},
        };
        char *resp_out = nullptr, *inc_out = nullptr;
        REQUIRE(anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &resp_out, &inc_out) == 1);
        REQUIRE(inc_out == nullptr);
        std::string resp_raw = take_str(resp_out);
        REQUIRE(!contains(resp_raw, "local-sentinel-private"));
        json resp = json::parse(resp_raw);
        REQUIRE(resp["teacher_identity"] == identity);
        REQUIRE(seen_path == "/v1/chat/completions");
        REQUIRE(seen_auth == "Bearer local-sentinel-private");
        REQUIRE(seen_body["response_format"]["json_schema"]["schema"] == schema);
        REQUIRE(resp["usage"] ==
                json({{"kind", "unavailable"}, {"input", nullptr}, {"output", nullptr}, {"total", nullptr}}));
        REQUIRE(resp["structured"] == json({{"code", "x"}}));
        REQUIRE(resp["prompt_rows"].is_null());

        char *issue_out = nullptr;
        REQUIRE(anpm_unanswered_completion_issue(resp_raw.c_str(), &issue_out) == 0);
        REQUIRE(issue_out == nullptr);
    }

    // 2. Malformed/switched model, duplicate JSON keys, bad schema, bool usage, length, tool_calls
    {
        std::atomic<int> step{0};
        LoopbackServer srv([&](const IncomingReq &, const ConnWriter &w) {
            int s = step.fetch_add(1);
            if (s == 0) send_http_json(w, 200, teacher_packet(R"({"code":"x"})", "switched"), false);
            else if (s == 1) send_http_json(w, 200, teacher_packet(R"({"code":"a","code":"b"})"), false);
            else if (s == 2) send_http_json(w, 200, teacher_packet(R"({"code":4})"), false);
            else if (s == 3) send_http_json(w, 200, teacher_packet(R"({"code":"ok","extra":1})"), false);
            else if (s == 4) {
                json p = teacher_packet();
                p["usage"] = {{"prompt_tokens", true}};
                send_http_json(w, 200, p, false);
            } else if (s == 5) {
                send_http_json(w, 200, teacher_packet("{}", "teacher-1", "length"), false);
            } else {
                json p = teacher_packet();
                p["choices"][0]["message"]["tool_calls"] = json::array({json::object()});
                send_http_json(w, 200, p, false);
            }
        });

        EnvGuard env;
        env.set("ANPM_TEACHER_ADAPTER", "http");
        env.set("ANPM_TEACHER_MODEL", "teacher-1");
        env.set("ANPM_TEACHER_URL", (srv.base_url() + "/v1").c_str());
        env.set("ANPM_TEACHER_TIMEOUT_S", "3");
        env.unset("ANPM_TEACHER_API_KEY");

        json req = {
            {"messages", json::array({json{{"role", "user"}, {"content", "JSON"}}})},
            {"response_schema", schema},
        };
        for (int i = 0; i < 7; ++i) {
            char *resp_out = nullptr, *inc_out = nullptr;
            int rc = anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &resp_out, &inc_out);
            if (i == 5) {
                REQUIRE(rc == -2); // IncompleteStructuredResponse for finish_reason="length"!
                REQUIRE(resp_out == nullptr);
                json rec = json::parse(take_str(inc_out));
                REQUIRE(rec["finish_reason"] == "length");
            } else {
                REQUIRE(rc == -1);
                REQUIRE(resp_out == nullptr && inc_out == nullptr);
            }
        }
    }

    // 3. No redirect (307), 500 without body leak, credential echo rejection
    {
        std::atomic<int> step{0};
        LoopbackServer srv([&](const IncomingReq &, const ConnWriter &w) {
            int s = step.fetch_add(1);
            if (s == 0) {
                w.write_str("HTTP/1.1 307 Temporary Redirect\r\nLocation: http://127.0.0.1:1/bad\r\nConnection: close\r\n\r\n");
            } else if (s == 1) {
                send_http_json(w, 500, teacher_packet("example-secret-key"));
            } else {
                send_http_json(w, 200, teacher_packet("example-secret-key"));
            }
        });

        EnvGuard env;
        env.set("ANPM_TEACHER_ADAPTER", "http");
        env.set("ANPM_TEACHER_MODEL", "teacher-1");
        env.set("ANPM_TEACHER_URL", (srv.base_url() + "/v1").c_str());
        env.set("ANPM_TEACHER_TIMEOUT_S", "3");
        env.set("ANPM_TEACHER_API_KEY", "example-secret-key");

        json req = {{"messages", json::array({json{{"role", "user"}, {"content", "test"}}})}};
        const char *expected[3] = {"307", "500", "credential"};
        for (int i = 0; i < 3; ++i) {
            char *resp_out = nullptr, *inc_out = nullptr;
            REQUIRE(anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &resp_out, &inc_out) == -1);
            std::string err = anpm_transport_last_error();
            REQUIRE(contains(err, expected[i]));
            REQUIRE(!contains(err, "example-secret-key"));
        }
    }

    // 4. Whole-operation timeout: steady trickle cannot extend deadline!
    {
        LoopbackServer srv([](const IncomingReq &, const ConnWriter &w) {
            w.write_str("HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n");
            for (int i = 0; i < 80; ++i) {
                if (!w.write_str(" ")) break;
                std::this_thread::sleep_for(std::chrono::milliseconds(25));
            }
        });

        EnvGuard env;
        env.set("ANPM_TEACHER_ADAPTER", "http");
        env.set("ANPM_TEACHER_MODEL", "teacher-1");
        env.set("ANPM_TEACHER_URL", (srv.base_url() + "/v1").c_str());
        env.set("ANPM_TEACHER_TIMEOUT_S", "0.15");
        env.unset("ANPM_TEACHER_API_KEY");

        json req = {{"messages", json::array({json{{"role", "user"}, {"content", "trickle"}}})}};
        auto t0 = std::chrono::steady_clock::now();
        char *resp_out = nullptr, *inc_out = nullptr;
        REQUIRE(anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &resp_out, &inc_out) == -1);
        double elapsed_s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        REQUIRE(contains(anpm_transport_last_error(), "timed out"));
        REQUIRE(elapsed_s < 0.8);
    }

    // 5. Real HTTPS TLS (SNI + CA verification + hostname verification)
    {
        TempDir tmp;
        EphemeralCert cert = generate_self_signed_cert(tmp.path, "IP:127.0.0.1");
        LoopbackServer srv([](const IncomingReq &, const ConnWriter &w) {
            json p = teacher_packet("yes");
            p["usage"] = {{"prompt_tokens", 18}, {"completion_tokens", 3}, {"total_tokens", 21}};
            send_http_json(w, 200, p);
        }, &cert);

        EnvGuard env;
        env.set("ANPM_TEACHER_ADAPTER", "http");
        env.set("ANPM_TEACHER_MODEL", "teacher-1");
        env.set("ANPM_TEACHER_URL", (srv.base_url() + "/v1").c_str());
        env.set("ANPM_TEACHER_TIMEOUT_S", "3");
        env.unset("ANPM_TEACHER_API_KEY");
        env.unset("SSL_CERT_FILE");

        json req = {
            {"messages", json::array({json{{"role", "user"}, {"content", "Answer?"}}})},
            {"choices", json::array({"yes", "no"})},
        };
        char *resp_out = nullptr, *inc_out = nullptr;

        // Without trusting the ephemeral CA, TLS verification MUST fail!
        REQUIRE(anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &resp_out, &inc_out) == -1);

        // With SSL_CERT_FILE pointing to the ephemeral CA, TLS verification MUST succeed!
        env.set("SSL_CERT_FILE", cert.cert_path.c_str());
        REQUIRE(anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &resp_out, &inc_out) == 1);
        json resp = json::parse(take_str(resp_out));
        REQUIRE(resp["answer"] == "yes");
        REQUIRE(resp["usage"] == json({{"kind", "provider_tokens"}, {"input", 18}, {"output", 3}, {"total", 21}}));

        // Wrong hostname ("localhost" when cert SAN is ONLY IP:127.0.0.1) MUST fail!
        std::string wrong_host_url = "https://localhost:" + std::to_string(srv.port()) + "/v1";
        env.set("ANPM_TEACHER_URL", wrong_host_url.c_str());
        REQUIRE(anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &resp_out, &inc_out) == -1);
    }
}

/* ============================================================================
 * 3. Native Inkling Client Tests
 * ============================================================================ */

void test_native_client() {
    TempDir tmp;
    fs::path hist = tmp.path / "desktop-runs.jsonl";
    fs::path events = tmp.path / "native-events.jsonl";

    // Missing history -> []
    char *out = nullptr;
    REQUIRE(anpm_native_load_runs(hist.c_str(), &out) == 1);
    REQUIRE(json::parse(take_str(out)) == json::array());

    // Concurrent flock JSONL appends
    {
        std::vector<std::thread> writers;
        for (int i = 0; i < 4; ++i) {
            writers.emplace_back([&, i]() {
                for (int j = 0; j < 5; ++j) {
                    json r = {{"worker", i}, {"seq", j}, {"unicode", "日本語"}};
                    REQUIRE(anpm_native_save_run(hist.c_str(), r.dump().c_str()) == 1);
                }
            });
        }
        for (auto &t : writers) t.join();
        REQUIRE(anpm_native_load_runs(hist.c_str(), &out) == 1);
        json runs = json::parse(take_str(out));
        REQUIRE(runs.size() == 20);
    }

    // Mock native server for fit_budget & ask with live event tailing + pieces + continuation
    {
        std::atomic<int> ctx_size{4096};
        LoopbackServer srv([&](const IncomingReq &req, const ConnWriter &w) {
            if (req.path == "/props") {
                send_http_json(w, 200,
                               {{"default_generation_settings", {{"n_ctx", ctx_size.load()}}}});
                return;
            }
            if (req.path == "/apply-template") {
                send_http_json(w, 200, {{"prompt", "formatted prompt text"}});
                return;
            }
            if (req.path == "/tokenize") {
                json body = json::parse(req.body);
                if (body.value("with_pieces", false)) {
                    json rows = json::array();
                    for (const auto &id : body["content"]) {
                        rows.push_back({{"id", id}, {"piece", "tok_" + std::to_string(id.get<int>())}});
                    }
                    send_http_json(w, 200, {{"tokens", rows}});
                } else {
                    json toks = json::array();
                    for (int i = 0; i < 300; ++i) toks.push_back(i + 1);
                    send_http_json(w, 200, {{"tokens", toks}});
                }
                return;
            }
            if (req.path == "/v1/chat/completions") {
                json body = json::parse(req.body);
                std::string rid = body["anpm_request_id"];
                // Emit one unrelated event and two matching events while request is in flight!
                {
                    std::ofstream ef(events, std::ios::app);
                    ef << json({{"request_id", "other"}, {"step", 0}}).dump() << "\n";
                    ef << json({{"request_id", rid}, {"step", 1}}).dump() << "\n";
                    ef.flush();
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(40));
                {
                    std::ofstream ef(events, std::ios::app);
                    ef << json({{"request_id", rid}, {"step", 2}}).dump() << "\n";
                    ef.flush();
                }
                json resp = {
                    {"model", "anpm-inkling-2-mini"},
                    {"choices",
                     json::array({json{{"message", {{"role", "assistant"}, {"content", "408"}}}}})},
                    {"anpm",
                     {{"request_id", rid},
                      {"route", "inkling"},
                      {"prompt_ids", json::array({10, 11, 12})},
                      {"prompt_rows", 3},
                      {"decode_rows", 2},
                      {"before", 0},
                      {"after", 0},
                      {"lookup_us", 12},
                      {"record_us", 5}}},
                    {"__verbose",
                     {{"tokens", json::array({40, 8})},
                      {"stop_type", "eos"},
                      {"prompt", "rendered"},
                      {"timings", {{"predicted_n", 2}}}}},
                };
                send_http_json(w, 200, resp);
                return;
            }
            send_http_json(w, 404, {{"error", "not found"}});
        });

        // fit_budget checks matching test_moc_client.py
        struct Case { std::optional<int> ceiling; int ctx; int expected; };
        for (auto tc : std::vector<Case>{{std::nullopt, 4096, 3788}, {48, 4096, 48}, {1200, 480, 172}}) {
            ctx_size.store(tc.ctx);
            json body = {{"messages", json::array({json{{"role", "user"}, {"content", "hi"}}})}};
            json rec = {{"requested", tc.ceiling ? json(*tc.ceiling) : json(nullptr)}};
            char *bout = nullptr, *rout = nullptr;
            REQUIRE(anpm_native_fit_budget(srv.base_url().c_str(), body.dump().c_str(),
                                           rec.dump().c_str(), &bout, &rout) == 1);
            json b2 = json::parse(take_str(bout));
            json r2 = json::parse(take_str(rout));
            REQUIRE(b2["max_tokens"] == tc.expected);
            REQUIRE(r2["effective"] == tc.expected && r2["reserve"] == 8 && r2["prompt_tokens"] == 300);
        }

        // Context overflow check
        ctx_size.store(305);
        {
            json body = {{"messages", json::array({json{{"role", "user"}, {"content", "hi"}}})}};
            char *bout = nullptr, *rout = nullptr;
            REQUIRE(anpm_native_fit_budget(srv.base_url().c_str(), body.dump().c_str(),
                                           nullptr, &bout, &rout) == -1);
            REQUIRE(contains(anpm_transport_last_error(), "300 positions"));
        }

        // Full anpm_native_ask with live event tailing, pieces, continuation prefix, and save
        ctx_size.store(4096);
        // Pre-populate stale event that MUST be skipped because cursor starts at initial EOF
        {
            std::ofstream ef(events, std::ios::app);
            ef << json({{"request_id", "stale"}, {"step", -1}}).dump() << "\n";
        }
        std::vector<json> received_events;
        auto cb = [](void *ctx, const char *ev_json) {
            auto *vec = static_cast<std::vector<json> *>(ctx);
            vec->push_back(json::parse(ev_json));
        };

        fs::path ask_hist = tmp.path / "ask-runs.jsonl";
        json ask_req = {
            {"prompt", "What is 17 times 24?"},
            {"base_url", srv.base_url()},
            {"max_tokens", nullptr},
            {"fit_context", true},
            {"assistant_prefix", "Answer: "},
            {"pieces", true},
            {"save", true},
            {"events_path", events.string()},
            {"history_path", ask_hist.string()},
        };
        char *run_out = nullptr;
        REQUIRE(anpm_native_ask(ask_req.dump().c_str(), cb, &received_events, &run_out) == 1);
        json run = json::parse(take_str(run_out));
        REQUIRE(run["answer"] == "Answer: 408");
        REQUIRE(run["assistant_prefix"] == "Answer: ");
        REQUIRE(run["completion_suffix"] == "408");
        REQUIRE(run["route"] == "inkling" && run["finish_reason"] == "eos");
        REQUIRE(run["token_budget"]["effective"] == 3788 && run["token_budget"]["sampled"] == 2);
        REQUIRE(run["tokens"].size() == 2);
        REQUIRE(run["tokens"][0]["piece"] == "tok_40" && run["tokens"][0]["position"] == 3);
        REQUIRE(run["tokens"][1]["piece"] == "tok_8" && run["tokens"][1]["position"] == 4);
        REQUIRE(received_events.size() == 2);
        REQUIRE(received_events[0]["step"] == 1 && received_events[1]["step"] == 2);

        REQUIRE(anpm_native_load_runs(ask_hist.c_str(), &out) == 1);
        json saved_runs = json::parse(take_str(out));
        REQUIRE(saved_runs.size() == 1 && saved_runs[0]["id"] == run["id"]);
    }
}

/* ============================================================================
 * 4. Connected Teacher, Schema Validator & Native Grammar Tests
 * ============================================================================ */

void test_schema_validator_and_grammar() {
    // Reject non-local $ref / $dynamicRef / $id and oversized schema
    REQUIRE(anpm_teacher_validate_structured("{}", R"({"$ref":"https://invalid/schema.json"})") == -1);
    REQUIRE(contains(anpm_transport_last_error(), "local"));
    REQUIRE(anpm_teacher_validate_structured("{}", R"({"$dynamicRef":"file:///etc/passwd"})") == -1);
    REQUIRE(anpm_teacher_validate_structured("{}", R"({"$id":"https://example.com/s"})") == -1);
    REQUIRE(contains(anpm_transport_last_error(), "External"));
    REQUIRE(anpm_teacher_validate_structured("Infinity", R"({"type":"number"})") == -1);
    REQUIRE(contains(anpm_transport_last_error(), "finite"));

    std::string huge = R"({"description":")" + std::string(33000, 'x') + R"("})";
    REQUIRE(anpm_teacher_validate_structured("{}", huge.c_str()) == -1);
    REQUIRE(contains(anpm_transport_last_error(), "oversized"));

    // Schema self-validation errors
    REQUIRE(anpm_teacher_validate_structured("1", R"({"type":"bogus"})") == -1);
    REQUIRE(anpm_teacher_validate_structured("{}", R"({"required":["a","a"]})") == -1);
    REQUIRE(anpm_teacher_validate_structured("1", R"({"multipleOf":0})") == -1);
    REQUIRE(anpm_teacher_validate_structured("\"x\"", R"({"minLength":-1})") == -1);

    // Comprehensive Draft 2020-12 coverage
    const json complex_schema = {
        {"$defs",
         {{"posInt", {{"type", "integer"}, {"minimum", 1}}},
          {"tag/name", {{"type", "string"}, {"minLength", 2}, {"maxLength", 4}, {"pattern", "^[a-z日本]+$"}}}}},
        {"type", "object"},
        {"required", json::array({"count", "tag", "tuple", "mode", "ratio"})},
        {"additionalProperties", false},
        {"minProperties", 5},
        {"maxProperties", 6},
        {"properties",
         {{"count", {{"$ref", "#/$defs/posInt"}, {"maximum", 10}, {"exclusiveMinimum", 0}, {"exclusiveMaximum", 11}}},
          {"tag", {{"$ref", "#/$defs/tag~1name"}}},
          {"tuple",
           {{"type", "array"},
            {"prefixItems", json::array({json{{"const", "ok"}}, json{{"type", "integer"}}})},
            {"items", {{"type", "boolean"}}},
            {"minItems", 2},
            {"maxItems", 4},
            {"uniqueItems", true}}},
          {"mode", {{"enum", json::array({"fast", "slow", 1})}}},
          {"ratio", {{"type", "number"}, {"multipleOf", 0.1}}},
          {"extra", {{"oneOf", json::array({json{{"type", "string"}}, json{{"type", "null"}}})}}}}},
        {"if", {{"properties", {{"mode", {{"const", "fast"}}}}}}},
        {"then", {{"properties", {{"count", {{"maximum", 5}}}}}}},
        {"else", {{"not", {{"properties", {{"count", {{"const", 99}}}}}}}}},
        {"allOf", json::array({json{{"anyOf", json::array({json{{"required", json::array({"count"})}}, json{{"required", json::array({"never"})}}})}}})},
    };
    std::string cs = complex_schema.dump();

    // Valid instance (includes 1.0 matching integer, Unicode "日本" length 2, 0.3 multipleOf 0.1, sibling max<=10 next to $ref!)
    json good = {
        {"count", 4.0},
        {"tag", "日本"},
        {"tuple", json::array({"ok", 1, true})},
        {"mode", "fast"},
        {"ratio", 0.3},
        {"extra", nullptr},
    };
    REQUIRE(anpm_teacher_validate_structured(good.dump().c_str(), cs.c_str()) == 1);

    // Violate if/then (mode="fast" requires count<=5)
    json bad_ifthen = good;
    bad_ifthen["count"] = 7;
    REQUIRE(anpm_teacher_validate_structured(bad_ifthen.dump().c_str(), cs.c_str()) == 0);

    // Violate sibling keyword next to $ref (count=11 exceeds maximum:10 even though $defs/posInt allows it)
    json bad_sibling = good;
    bad_sibling["mode"] = "slow";
    bad_sibling["count"] = 11;
    REQUIRE(anpm_teacher_validate_structured(bad_sibling.dump().c_str(), cs.c_str()) == 0);

    // Violate uniqueItems (1 == 1.0 in JSON Schema!)
    REQUIRE(anpm_teacher_validate_structured("[1, 1.0]", R"({"type":"array","uniqueItems":true})") == 0);
    // 1 != true in JSON Schema!
    REQUIRE(anpm_teacher_validate_structured("[1, true]", R"({"type":"array","uniqueItems":true})") == 1);
    // true is NOT integer or number!
    REQUIRE(anpm_teacher_validate_structured("true", R"({"type":"integer"})") == 0);
    REQUIRE(anpm_teacher_validate_structured("true", R"({"type":"number"})") == 0);
    // false != 0 in const!
    REQUIRE(anpm_teacher_validate_structured("0", R"({"const":false})") == 0);
    // Pattern regex search
    json bad_pat = good;
    bad_pat["tag"] = "AB";
    REQUIRE(anpm_teacher_validate_structured(bad_pat.dump().c_str(), cs.c_str()) == 0);

    // Native GBNF grammar exact property ordering parity
    const char *ordered_schema =
        R"({"type":"object","additionalProperties":false,"required":["z","a"],"properties":{"z":{"type":"string"},"a":{"type":"integer"}}})";
    char *g_out = nullptr;
    REQUIRE(anpm_teacher_native_grammar(ordered_schema, nullptr, &g_out) == 1);
    std::string g = take_str(g_out);
    const std::string expected_root =
        R"(root ::= "{" ws "\"z\"" ws ":" ws string "," ws "\"a\"" ws ":" ws integer "}")";
    REQUIRE(g.rfind(expected_root + "\n", 0) == 0);

    // Open schema leaves root ::= value untouched
    const char *open_schema = R"({"type":"object","properties":{"a":{"type":"string"}}})";
    REQUIRE(anpm_teacher_native_grammar(open_schema, nullptr, &g_out) == 1);
    REQUIRE(take_str(g_out).rfind("root ::= value\n", 0) == 0);
}

void test_plugin_teacher_and_meter() {
    EnvGuard env;
    env.set("ANPM_TEACHER_ADAPTER", "anpm_test_provider:answer");
    env.unset("ANPM_TEACHER_MODEL");

    char *out = nullptr;
    REQUIRE(anpm_teacher_configuration(&out) == 1);
    json cfg = json::parse(take_str(out));
    REQUIRE(cfg["adapter"] == "anpm_test_provider:answer" && cfg["model"].is_null());

    REQUIRE(anpm_teacher_capabilities(&out) == 1);
    json caps = json::parse(take_str(out));
    REQUIRE(caps["usage"] == "adapter_reported" && caps["gbnf"] == "adapter");

    struct PluginState {
        std::string model = "controlled-model";
        std::string answer = "inventory_count";
    } st;

    auto plugin_cb = [](void *ctx, const char *, const char *, char **res_out, char **) -> int {
        auto *s = static_cast<PluginState *>(ctx);
        json r = {
            {"id", "p-1"},
            {"model", s->model},
            {"answer", s->answer},
            {"finish_reason", "stop"},
            {"prompt_rows", 18},
            {"decode_rows", 3},
        };
        std::string dumped = r.dump();
        *res_out = static_cast<char *>(std::malloc(dumped.size() + 1));
        std::memcpy(*res_out, dumped.c_str(), dumped.size() + 1);
        return 1;
    };

    // Empty messages allowed for plugin when require_messages=false (component curriculum parity)
    json req = {
        {"messages", json::array()},
        {"max_tokens", 16},
        {"choices", json::array({"inventory_count", "unknown"})},
        {"expected_teacher", json::array({"anpm_test_provider:answer", "controlled-model"})},
    };
    char *resp_out = nullptr, *inc_out = nullptr;
    REQUIRE(anpm_teacher_complete(req.dump().c_str(), plugin_cb, &st, &resp_out, &inc_out) == 1);
    json resp = json::parse(take_str(resp_out));
    REQUIRE(resp["route"] == "teacher" && resp["finish_reason"] == "eos" &&
            resp["provider_finish_reason"] == "stop");
    REQUIRE(resp["usage"] == json({{"kind", "adapter_reported"}, {"input", 18}, {"output", 3}, {"total", 21}}));

    // Switched model under same adapter must be rejected
    st.model = "other-model";
    REQUIRE(anpm_teacher_complete(req.dump().c_str(), plugin_cb, &st, &resp_out, &inc_out) == -1);
    REQUIRE(contains(anpm_transport_last_error(), "teacher changed"));

    // Out-of-vocabulary choice rejected
    st.model = "controlled-model";
    st.answer = "maybe";
    REQUIRE(anpm_teacher_complete(req.dump().c_str(), plugin_cb, &st, &resp_out, &inc_out) == -1);
    REQUIRE(contains(anpm_transport_last_error(), "outside"));

    // valid_meter edge cases
    REQUIRE(anpm_teacher_valid_meter(R"({"prompt_rows":10,"decode_rows":0})") == 1);
    REQUIRE(anpm_teacher_valid_meter(R"({"prompt_rows":0,"decode_rows":0})") == 0);
    REQUIRE(anpm_teacher_valid_meter(R"({"prompt_rows":false,"decode_rows":0})") == 0);
    REQUIRE(anpm_teacher_valid_meter(R"({"prompt_rows":10,"decode_rows":-1})") == 0);
    REQUIRE(anpm_teacher_valid_meter(
                R"({"teacher_adapter":"http","prompt_rows":null,"decode_rows":null,"usage":{"kind":"unavailable","input":null,"output":null,"total":null}})") == 1);
    REQUIRE(anpm_teacher_valid_meter(
                R"({"teacher_adapter":"http","prompt_rows":1,"decode_rows":null,"usage":{"kind":"unavailable"}})") == 0);
}

/* ============================================================================
 * 5. RAM-Guarded Training Supervisor Tests
 * ============================================================================ */

void test_training_supervisor() {
    TempDir tmp;

    // 1. Real anpm_supervise_command linked to libanpm_store's anpm_ram_require_headroom
    {
        fs::path rep = tmp.path / "ok.json";
        fs::path pid_file = tmp.path / "sup.pid";
        std::string cmd_str = "echo $ANPM_RAM_SUPERVISOR_PID > " + pid_file.string();
        const char *argv[] = {"/bin/sh", "-c", cmd_str.c_str()};
        int ec = -1;
        char *rjson = nullptr;
        REQUIRE(anpm_supervise_command_ex(argv, 3, rep.c_str(), 0.05, 1, 0, nullptr, nullptr, &ec,
                                          &rjson) == 1);
        json r = json::parse(take_str(rjson));
        REQUIRE(ec == 0 && r["status"] == "complete" && r["sample_count"].get<int>() >= 1);
        REQUIRE(fs::exists(rep));
        std::ifstream pf(pid_file);
        long recorded_pid = 0;
        pf >> recorded_pid;
        REQUIRE(recorded_pid == static_cast<long>(::getpid()));
    }

    // 2. Preflight low-memory NEVER launches child!
    {
        fs::path marker = tmp.path / "should_not_exist";
        std::string cmd_str = "touch " + marker.string();
        const char *argv[] = {"/bin/sh", "-c", cmd_str.c_str()};
        auto low_cb = [](void *, char **out) -> int {
            json err = {{"message", "fixture threshold"},
                        {"snapshot", {{"linux", {{"available_percent", 5.0}}}}}};
            std::string s = err.dump();
            *out = static_cast<char *>(std::malloc(s.size() + 1));
            std::memcpy(*out, s.c_str(), s.size() + 1);
            return 0;
        };
        int ec = 0;
        char *rjson = nullptr;
        REQUIRE(anpm_supervise_command_ex(argv, 3, nullptr, 0.05, 10, 0, low_cb, nullptr, &ec,
                                          &rjson) == 1);
        json r = json::parse(take_str(rjson));
        REQUIRE(ec == 75 && r["status"] == "stopped_for_ram" && r["sample_count"] == 0);
        REQUIRE(!fs::exists(marker));
    }

    // 3. Mid-run RAM crossing stops SIGTERM-ignoring process group via SIGKILL escalation!
    {
        fs::path ready = tmp.path / "ready";
        fs::path gpid_file = tmp.path / "grandchild.pid";
        fs::path rep = tmp.path / "killed.json";
        std::string script =
            "trap '' TERM; sleep 30 & echo $! > " + gpid_file.string() +
            "; touch " + ready.string() + "; sleep 30";
        const char *argv[] = {"/bin/sh", "-c", script.c_str()};

        struct Ctx { fs::path ready; };
        Ctx sctx{ready};
        auto crossing_cb = [](void *raw, char **out) -> int {
            auto *c = static_cast<Ctx *>(raw);
            if (fs::exists(c->ready)) {
                json err = {{"message", "fixture 10% RAM"},
                            {"snapshot", {{"linux", {{"available_percent", 9.5}}}}}};
                std::string s = err.dump();
                *out = static_cast<char *>(std::malloc(s.size() + 1));
                std::memcpy(*out, s.c_str(), s.size() + 1);
                return 0;
            }
            json ok = {{"linux", {{"available_percent", 25.0}}}};
            std::string s = ok.dump();
            *out = static_cast<char *>(std::malloc(s.size() + 1));
            std::memcpy(*out, s.c_str(), s.size() + 1);
            return 1;
        };

        int ec = 0;
        char *rjson = nullptr;
        REQUIRE(anpm_supervise_command_ex(argv, 3, rep.c_str(), 0.03, 10, 0, crossing_cb, &sctx,
                                          &ec, &rjson) == 1);
        json r = json::parse(take_str(rjson));
        REQUIRE(ec == 75 && r["status"] == "stopped_for_ram");
        REQUIRE(r["minimum_percent"]["linux"] == 25.0);
        REQUIRE(fs::exists(rep));

        // Verify grandchild in the process group was also terminated!
        std::ifstream gf(gpid_file);
        pid_t gpid = 0;
        gf >> gpid;
        REQUIRE(gpid > 0);
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
        REQUIRE(::kill(gpid, 0) == -1 && errno == ESRCH);
    }
}

/* ============================================================================
 * 6. Unanswered Diagnostics Tests
 * ============================================================================ */

void test_router_unanswered() {
    // completion_issue checks matching test_router_capture_boundaries.py
    json good = {
        {"id", "native-1"},
        {"prompt", "Prompt"},
        {"route", "inkling"},
        {"answer", "A completed answer."},
        {"prompt_rows", 52},
        {"decode_rows", 0},
        {"finish_reason", "eos"},
    };
    char *issue = nullptr;
    REQUIRE(anpm_unanswered_completion_issue(good.dump().c_str(), &issue) == 0);
    REQUIRE(issue == nullptr);

    for (const json &patch : std::vector<json>{
             {{"id", nullptr}},
             {{"route", "moc"}},
             {{"finish_reason", "limit"}},
             {{"answer", nullptr}},
             {{"answer", "   "}},
             {{"prompt_rows", false}},
             {{"decode_rows", -1}},
         }) {
        json mod = good;
        for (auto it = patch.begin(); it != patch.end(); ++it) mod[it.key()] = it.value();
        REQUIRE(anpm_unanswered_completion_issue(mod.dump().c_str(), &issue) == 1);
        std::string msg = take_str(issue);
        REQUIRE(!msg.empty());
    }
    REQUIRE(anpm_unanswered_completion_issue("{}", &issue) == 1);
    REQUIRE(contains(take_str(issue), "no usable receipt"));

    // enqueue_unanswered concurrency, idempotency, SHA-256 key, and policy checks
    TempDir tmp;
    fs::path store = tmp.path / "store";
    EnvGuard env;
    env.set("ANPM_ROUTER_TEACHING", "manual");

    std::vector<std::string> decisions(4);
    std::vector<std::thread> threads;
    for (int i = 0; i < 4; ++i) {
        threads.emplace_back([&, i]() {
            json req = {
                {"prompt", "What is visible?"},
                {"request_id", "teacherless-user-id"},
                {"reason", "Transport failure"},
                {"kind", "request"},
                {"image_present", true},
            };
            char *out = nullptr;
            REQUIRE(anpm_unanswered_enqueue(store.c_str(), req.dump().c_str(), &out) == 1);
            json r = json::parse(take_str(out));
            decisions[i] = r["decision"].get<std::string>();
        });
    }
    for (auto &t : threads) t.join();

    int n_unanswered = 0, n_dup = 0;
    for (const auto &d : decisions) {
        if (d == "unanswered") ++n_unanswered;
        else if (d == "duplicate") ++n_dup;
    }
    REQUIRE(n_unanswered == 1 && n_dup == 3);

    std::string raw_key = std::string("unanswered", 10) + '\0' + "request" + '\0' +
                          "teacherless-user-id";
    std::string expected_key = sha256_str(raw_key);
    fs::path saved = store / "router-teaching-v1" / "unanswered" / (expected_key + ".json");
    REQUIRE(fs::exists(saved));
    std::ifstream sf(saved);
    json doc = json::parse(sf);
    REQUIRE(doc["id"] == expected_key && doc["image_present"] == true &&
            doc["decision"] == "unanswered");

    // Disabled policy
    env.set("ANPM_ROUTER_TEACHING", "off");
    {
        json req = {{"prompt", "Other"}, {"request_id", "other"}, {"reason", "offline"}};
        char *out = nullptr;
        REQUIRE(anpm_unanswered_enqueue(store.c_str(), req.dump().c_str(), &out) == 1);
        REQUIRE(json::parse(take_str(out))["decision"] == "disabled");
    }

    // Validation errors when enabled
    env.set("ANPM_ROUTER_TEACHING", "manual");
    {
        char *out = nullptr;
        REQUIRE(anpm_unanswered_enqueue(store.c_str(),
                                        R"({"prompt":"x","request_id":"id","kind":"bogus"})",
                                        &out) == -1);
        REQUIRE(anpm_unanswered_enqueue(store.c_str(),
                                        R"({"prompt":"  ","request_id":"id"})", &out) == -1);
        std::string long_id(257, 'a');
        json req = {{"prompt", "ok"}, {"request_id", long_id}};
        REQUIRE(anpm_unanswered_enqueue(store.c_str(), req.dump().c_str(), &out) == -1);
    }
}

} // namespace

int main() {
    test_strict_json();
    std::cout << "[PASS] strict_json\n";
    test_http_teacher_config();
    std::cout << "[PASS] http_teacher_config\n";
    test_http_teacher_complete_and_tls();
    std::cout << "[PASS] http_teacher_complete_and_tls\n";
    test_native_client();
    std::cout << "[PASS] native_client\n";
    test_schema_validator_and_grammar();
    std::cout << "[PASS] schema_validator_and_grammar\n";
    test_plugin_teacher_and_meter();
    std::cout << "[PASS] plugin_teacher_and_meter\n";
    test_training_supervisor();
    std::cout << "[PASS] training_supervisor\n";
    test_router_unanswered();
    std::cout << "[PASS] router_unanswered\n";
    std::cout << "ALL LAYER 1A TRANSPORT TESTS PASSED\n";
    return 0;
}
