#include "transport_internal.hpp"

#include <arpa/inet.h>
#include <fcntl.h>
#include <locale.h>
#include <netdb.h>
#include <netinet/in.h>
#include <openssl/bio.h>
#include <openssl/err.h>
#include <openssl/rand.h>
#include <openssl/sha.h>
#include <openssl/ssl.h>
#include <openssl/x509v3.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <cctype>
#include <cerrno>
#include <charconv>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <iomanip>
#include <limits>
#include <memory>
#include <mutex>
#include <sstream>
#include <thread>

namespace anpm::transport_detail {

namespace fs = std::filesystem;

namespace {

thread_local std::string g_last_error;
thread_local int g_last_errno = 0;

struct CLocaleHolder {
    locale_t loc = nullptr;
    CLocaleHolder() { loc = ::newlocale(LC_NUMERIC_MASK, "C", nullptr); }
    ~CLocaleHolder() {
        if (loc) ::freelocale(loc);
    }
};

locale_t c_numeric_locale() {
    static CLocaleHolder holder;
    return holder.loc;
}

bool parse_double_c(const std::string &s, double &out) {
    if (s.empty()) return false;
    errno = 0;
    char *end = nullptr;
    locale_t loc = c_numeric_locale();
    double v = loc ? ::strtod_l(s.c_str(), &end, loc) : std::strtod(s.c_str(), &end);
    if (end != s.c_str() + s.size()) return false;
    out = v;
    return true;
}

bool is_ascii_space(unsigned char c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v';
}

/* Decode one UTF-8 scalar at s[pos], advancing pos. Returns false if invalid. */
bool decode_utf8_one(std::string_view s, size_t &pos, uint32_t &cp) {
    if (pos >= s.size()) return false;
    unsigned char b0 = static_cast<unsigned char>(s[pos]);
    if (b0 < 0x80) {
        cp = b0;
        pos += 1;
        return true;
    }
    if ((b0 & 0xE0) == 0xC0) {
        if (pos + 1 >= s.size()) return false;
        unsigned char b1 = static_cast<unsigned char>(s[pos + 1]);
        if ((b1 & 0xC0) != 0x80) return false;
        uint32_t v = ((b0 & 0x1Fu) << 6) | (b1 & 0x3Fu);
        if (v < 0x80u) return false; // overlong
        cp = v;
        pos += 2;
        return true;
    }
    if ((b0 & 0xF0) == 0xE0) {
        if (pos + 2 >= s.size()) return false;
        unsigned char b1 = static_cast<unsigned char>(s[pos + 1]);
        unsigned char b2 = static_cast<unsigned char>(s[pos + 2]);
        if ((b1 & 0xC0) != 0x80 || (b2 & 0xC0) != 0x80) return false;
        uint32_t v = ((b0 & 0x0Fu) << 12) | ((b1 & 0x3Fu) << 6) | (b2 & 0x3Fu);
        if (v < 0x800u || (v >= 0xD800u && v <= 0xDFFFu)) return false;
        cp = v;
        pos += 3;
        return true;
    }
    if ((b0 & 0xF8) == 0xF0) {
        if (pos + 3 >= s.size()) return false;
        unsigned char b1 = static_cast<unsigned char>(s[pos + 1]);
        unsigned char b2 = static_cast<unsigned char>(s[pos + 2]);
        unsigned char b3 = static_cast<unsigned char>(s[pos + 3]);
        if ((b1 & 0xC0) != 0x80 || (b2 & 0xC0) != 0x80 || (b3 & 0xC0) != 0x80) return false;
        uint32_t v = ((b0 & 0x07u) << 18) | ((b1 & 0x3Fu) << 12) | ((b2 & 0x3Fu) << 6) |
                     (b3 & 0x3Fu);
        if (v < 0x10000u || v > 0x10FFFFu) return false;
        cp = v;
        pos += 4;
        return true;
    }
    return false;
}

void append_utf8(std::string &out, uint32_t cp) {
    if (cp <= 0x7Fu) {
        out.push_back(static_cast<char>(cp));
    } else if (cp <= 0x7FFu) {
        out.push_back(static_cast<char>(0xC0u | (cp >> 6)));
        out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
    } else if (cp <= 0xFFFFu) {
        out.push_back(static_cast<char>(0xE0u | (cp >> 12)));
        out.push_back(static_cast<char>(0x80u | ((cp >> 6) & 0x3Fu)));
        out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
    } else {
        out.push_back(static_cast<char>(0xF0u | (cp >> 18)));
        out.push_back(static_cast<char>(0x80u | ((cp >> 12) & 0x3Fu)));
        out.push_back(static_cast<char>(0x80u | ((cp >> 6) & 0x3Fu)));
        out.push_back(static_cast<char>(0x80u | (cp & 0x3Fu)));
    }
}

void append_json_escaped_string(std::string &out, std::string_view s, bool ensure_ascii) {
    out.push_back('"');
    size_t i = 0;
    while (i < s.size()) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        switch (c) {
            case '"': out += "\\\""; ++i; break;
            case '\\': out += "\\\\"; ++i; break;
            case '\b': out += "\\b"; ++i; break;
            case '\f': out += "\\f"; ++i; break;
            case '\n': out += "\\n"; ++i; break;
            case '\r': out += "\\r"; ++i; break;
            case '\t': out += "\\t"; ++i; break;
            default:
                if (c < 0x20u) {
                    char buf[8];
                    std::snprintf(buf, sizeof(buf), "\\u%04x", static_cast<unsigned>(c));
                    out += buf;
                    ++i;
                } else if (!ensure_ascii || c < 0x80u) {
                    out.push_back(static_cast<char>(c));
                    ++i;
                } else {
                    size_t next = i;
                    uint32_t cp = 0;
                    if (!decode_utf8_one(s, next, cp)) {
                        throw TransportError("Invalid UTF-8 string in JSON serialization");
                    }
                    i = next;
                    if (cp <= 0xFFFFu) {
                        char buf[8];
                        std::snprintf(buf, sizeof(buf), "\\u%04x", static_cast<unsigned>(cp));
                        out += buf;
                    } else {
                        uint32_t u = cp - 0x10000u;
                        uint32_t hi = 0xD800u + (u >> 10);
                        uint32_t lo = 0xDC00u + (u & 0x3FFu);
                        char buf[16];
                        std::snprintf(buf, sizeof(buf), "\\u%04x\\u%04x",
                                      static_cast<unsigned>(hi), static_cast<unsigned>(lo));
                        out += buf;
                    }
                }
                break;
        }
    }
    out.push_back('"');
}

void dump_json_impl(const json &j, std::string &out, bool ensure_ascii,
                    std::string_view item_sep, std::string_view kv_sep) {
    switch (j.type()) {
        case json::value_t::null:
            out += "null";
            break;
        case json::value_t::boolean:
            out += j.get<bool>() ? "true" : "false";
            break;
        case json::value_t::number_integer:
            out += std::to_string(j.get<int64_t>());
            break;
        case json::value_t::number_unsigned:
            out += std::to_string(j.get<uint64_t>());
            break;
        case json::value_t::number_float: {
            double d = j.get<double>();
            if (!std::isfinite(d)) {
                throw TransportError("Teacher values must be finite JSON data");
            }
            out += j.dump();
            break;
        }
        case json::value_t::string:
            append_json_escaped_string(out, j.get_ref<const std::string &>(), ensure_ascii);
            break;
        case json::value_t::array: {
            out.push_back('[');
            bool first = true;
            for (const auto &el : j) {
                if (!first) out += item_sep;
                first = false;
                dump_json_impl(el, out, ensure_ascii, item_sep, kv_sep);
            }
            out.push_back(']');
            break;
        }
        case json::value_t::object: {
            out.push_back('{');
            bool first = true;
            for (auto it = j.begin(); it != j.end(); ++it) {
                if (!first) out += item_sep;
                first = false;
                append_json_escaped_string(out, it.key(), ensure_ascii);
                out += kv_sep;
                dump_json_impl(it.value(), out, ensure_ascii, item_sep, kv_sep);
            }
            out.push_back('}');
            break;
        }
        default:
            throw TransportError("Unsupported JSON value type");
    }
}

/* Strict RFC 8259 JSON recursive-descent parser */
class StrictJsonParser {
public:
    explicit StrictJsonParser(std::string_view src) : src_(src) {}

    json parse() {
        if (!is_valid_utf8(src_)) {
            throw TransportError("Teacher returned invalid JSON");
        }
        skip_ws();
        json root = parse_value(0);
        skip_ws();
        if (pos_ != src_.size()) {
            throw TransportError("Teacher returned invalid JSON");
        }
        return root;
    }

private:
    std::string_view src_;
    size_t pos_ = 0;

    void skip_ws() {
        while (pos_ < src_.size()) {
            char c = src_[pos_];
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r') {
                ++pos_;
            } else {
                break;
            }
        }
    }

    bool match_literal(std::string_view lit) {
        if (src_.size() - pos_ < lit.size()) return false;
        if (src_.substr(pos_, lit.size()) == lit) {
            pos_ += lit.size();
            return true;
        }
        return false;
    }

    static int hex_val(char c) {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
        if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
        return -1;
    }

    uint32_t parse_hex4() {
        if (src_.size() - pos_ < 4) {
            throw TransportError("Teacher returned invalid JSON");
        }
        uint32_t v = 0;
        for (int i = 0; i < 4; ++i) {
            int h = hex_val(src_[pos_++]);
            if (h < 0) throw TransportError("Teacher returned invalid JSON");
            v = (v << 4) | static_cast<uint32_t>(h);
        }
        return v;
    }

    std::string parse_string() {
        if (pos_ >= src_.size() || src_[pos_] != '"') {
            throw TransportError("Teacher returned invalid JSON");
        }
        ++pos_;
        std::string out;
        while (pos_ < src_.size()) {
            unsigned char c = static_cast<unsigned char>(src_[pos_]);
            if (c == '"') {
                ++pos_;
                return out;
            }
            if (c < 0x20u) {
                throw TransportError("Teacher returned invalid JSON");
            }
            if (c == '\\') {
                ++pos_;
                if (pos_ >= src_.size()) throw TransportError("Teacher returned invalid JSON");
                char esc = src_[pos_++];
                switch (esc) {
                    case '"': out.push_back('"'); break;
                    case '\\': out.push_back('\\'); break;
                    case '/': out.push_back('/'); break;
                    case 'b': out.push_back('\b'); break;
                    case 'f': out.push_back('\f'); break;
                    case 'n': out.push_back('\n'); break;
                    case 'r': out.push_back('\r'); break;
                    case 't': out.push_back('\t'); break;
                    case 'u': {
                        uint32_t cp = parse_hex4();
                        if (cp >= 0xD800u && cp <= 0xDBFFu) {
                            if (src_.size() - pos_ < 2 || src_[pos_] != '\\' ||
                                src_[pos_ + 1] != 'u') {
                                throw TransportError("Teacher returned invalid JSON");
                            }
                            pos_ += 2;
                            uint32_t lo = parse_hex4();
                            if (lo < 0xDC00u || lo > 0xDFFFu) {
                                throw TransportError("Teacher returned invalid JSON");
                            }
                            cp = 0x10000u + (((cp - 0xD800u) << 10) | (lo - 0xDC00u));
                        } else if (cp >= 0xDC00u && cp <= 0xDFFFu) {
                            throw TransportError("Teacher returned invalid JSON");
                        }
                        append_utf8(out, cp);
                        break;
                    }
                    default:
                        throw TransportError("Teacher returned invalid JSON");
                }
            } else {
                out.push_back(static_cast<char>(c));
                ++pos_;
            }
        }
        throw TransportError("Teacher returned invalid JSON");
    }

    json parse_number() {
        size_t start = pos_;
        bool neg = false;
        if (pos_ < src_.size() && src_[pos_] == '-') {
            neg = true;
            ++pos_;
            if (src_.substr(pos_, 8) == "Infinity") {
                throw TransportError("Teacher JSON contains a non-finite value");
            }
        }
        if (pos_ >= src_.size()) throw TransportError("Teacher returned invalid JSON");
        if (src_[pos_] == '0') {
            ++pos_;
            if (pos_ < src_.size() && src_[pos_] >= '0' && src_[pos_] <= '9') {
                throw TransportError("Teacher returned invalid JSON");
            }
        } else if (src_[pos_] >= '1' && src_[pos_] <= '9') {
            ++pos_;
            while (pos_ < src_.size() && src_[pos_] >= '0' && src_[pos_] <= '9') ++pos_;
        } else {
            throw TransportError("Teacher returned invalid JSON");
        }

        bool is_float = false;
        if (pos_ < src_.size() && src_[pos_] == '.') {
            is_float = true;
            ++pos_;
            if (pos_ >= src_.size() || src_[pos_] < '0' || src_[pos_] > '9') {
                throw TransportError("Teacher returned invalid JSON");
            }
            while (pos_ < src_.size() && src_[pos_] >= '0' && src_[pos_] <= '9') ++pos_;
        }
        if (pos_ < src_.size() && (src_[pos_] == 'e' || src_[pos_] == 'E')) {
            is_float = true;
            ++pos_;
            if (pos_ < src_.size() && (src_[pos_] == '+' || src_[pos_] == '-')) ++pos_;
            if (pos_ >= src_.size() || src_[pos_] < '0' || src_[pos_] > '9') {
                throw TransportError("Teacher returned invalid JSON");
            }
            while (pos_ < src_.size() && src_[pos_] >= '0' && src_[pos_] <= '9') ++pos_;
        }

        std::string_view token = src_.substr(start, pos_ - start);
        if (!is_float) {
            if (neg) {
                int64_t val = 0;
                auto res = std::from_chars(token.data(), token.data() + token.size(), val);
                if (res.ec == std::errc() && res.ptr == token.data() + token.size()) {
                    return json(val);
                }
            } else {
                uint64_t val = 0;
                auto res = std::from_chars(token.data(), token.data() + token.size(), val);
                if (res.ec == std::errc() && res.ptr == token.data() + token.size()) {
                    if (val <= static_cast<uint64_t>(std::numeric_limits<int64_t>::max())) {
                        return json(static_cast<int64_t>(val));
                    }
                    return json(val);
                }
            }
        }

        std::string num_str(token);
        double d = 0.0;
        if (!parse_double_c(num_str, d)) {
            throw TransportError("Teacher returned invalid JSON");
        }
        if (!std::isfinite(d)) {
            throw TransportError("Teacher JSON contains an out-of-range number");
        }
        return json(d);
    }

    json parse_object(int depth) {
        if (depth >= MAX_JSON_DEPTH) {
            throw TransportError("Teacher returned invalid JSON");
        }
        ++pos_; // consume '{'
        json obj = json::object();
        skip_ws();
        if (pos_ < src_.size() && src_[pos_] == '}') {
            ++pos_;
            return obj;
        }
        while (true) {
            skip_ws();
            if (pos_ >= src_.size() || src_[pos_] != '"') {
                throw TransportError("Teacher returned invalid JSON");
            }
            std::string key = parse_string();
            skip_ws();
            if (pos_ >= src_.size() || src_[pos_] != ':') {
                throw TransportError("Teacher returned invalid JSON");
            }
            ++pos_;
            skip_ws();
            json val = parse_value(depth + 1);
            if (obj.contains(key)) {
                throw TransportError("Teacher JSON contains a duplicate property");
            }
            obj.emplace(std::move(key), std::move(val));
            skip_ws();
            if (pos_ >= src_.size()) throw TransportError("Teacher returned invalid JSON");
            if (src_[pos_] == '}') {
                ++pos_;
                return obj;
            }
            if (src_[pos_] != ',') {
                throw TransportError("Teacher returned invalid JSON");
            }
            ++pos_;
        }
    }

    json parse_array(int depth) {
        if (depth >= MAX_JSON_DEPTH) {
            throw TransportError("Teacher returned invalid JSON");
        }
        ++pos_; // consume '['
        json arr = json::array();
        skip_ws();
        if (pos_ < src_.size() && src_[pos_] == ']') {
            ++pos_;
            return arr;
        }
        while (true) {
            skip_ws();
            arr.push_back(parse_value(depth + 1));
            skip_ws();
            if (pos_ >= src_.size()) throw TransportError("Teacher returned invalid JSON");
            if (src_[pos_] == ']') {
                ++pos_;
                return arr;
            }
            if (src_[pos_] != ',') {
                throw TransportError("Teacher returned invalid JSON");
            }
            ++pos_;
        }
    }

    json parse_value(int depth) {
        if (pos_ >= src_.size()) {
            throw TransportError("Teacher returned invalid JSON");
        }
        char c = src_[pos_];
        if (c == '{') return parse_object(depth);
        if (c == '[') return parse_array(depth);
        if (c == '"') return json(parse_string());
        if (c == '-' || (c >= '0' && c <= '9')) return parse_number();
        if (c == 't' && match_literal("true")) return json(true);
        if (c == 'f' && match_literal("false")) return json(false);
        if (c == 'n' && match_literal("null")) return json(nullptr);
        if (match_literal("NaN") || match_literal("Infinity")) {
            throw TransportError("Teacher JSON contains a non-finite value");
        }
        throw TransportError("Teacher returned invalid JSON");
    }
};

/* Custom OpenSSL BIO that sends with MSG_NOSIGNAL so broken peer sockets never
 * raise SIGPIPE in library code. */
int nosigpipe_bio_read(BIO *b, char *buf, int len) {
    if (!buf || len <= 0) return 0;
    int fd = static_cast<int>(reinterpret_cast<intptr_t>(BIO_get_data(b)));
    BIO_clear_retry_flags(b);
    ssize_t n = ::recv(fd, buf, static_cast<size_t>(len), 0);
    if (n < 0) {
        int e = errno;
        if (e == EAGAIN || e == EWOULDBLOCK || e == EINTR) {
            BIO_set_retry_read(b);
        }
        return -1;
    }
    return static_cast<int>(n);
}

int nosigpipe_bio_write(BIO *b, const char *buf, int len) {
    if (!buf || len <= 0) return 0;
    int fd = static_cast<int>(reinterpret_cast<intptr_t>(BIO_get_data(b)));
    BIO_clear_retry_flags(b);
    ssize_t n = ::send(fd, buf, static_cast<size_t>(len), MSG_NOSIGNAL);
    if (n < 0) {
        int e = errno;
        if (e == EAGAIN || e == EWOULDBLOCK || e == EINTR) {
            BIO_set_retry_write(b);
        }
        return -1;
    }
    return static_cast<int>(n);
}

long nosigpipe_bio_ctrl(BIO *b, int cmd, long num, void *ptr) {
    (void)num;
    switch (cmd) {
        case BIO_CTRL_FLUSH:
            return 1;
        case BIO_C_GET_FD: {
            int fd = static_cast<int>(reinterpret_cast<intptr_t>(BIO_get_data(b)));
            if (ptr) *static_cast<int *>(ptr) = fd;
            return fd;
        }
        case BIO_CTRL_GET_CLOSE:
            return BIO_get_shutdown(b);
        case BIO_CTRL_SET_CLOSE:
            BIO_set_shutdown(b, static_cast<int>(num));
            return 1;
        default:
            return 0;
    }
}

int nosigpipe_bio_create(BIO *b) {
    BIO_set_init(b, 0);
    BIO_set_data(b, reinterpret_cast<void *>(static_cast<intptr_t>(-1)));
    BIO_set_shutdown(b, 0);
    return 1;
}

int nosigpipe_bio_destroy(BIO *b) {
    if (!b) return 0;
    BIO_set_init(b, 0);
    return 1;
}

BIO_METHOD *nosigpipe_bio_method() {
    struct MethodHolder {
        BIO_METHOD *m = nullptr;
        MethodHolder() {
            m = BIO_meth_new(BIO_TYPE_SOCKET, "anpm_nosigpipe_sock");
            if (m) {
                BIO_meth_set_read(m, nosigpipe_bio_read);
                BIO_meth_set_write(m, nosigpipe_bio_write);
                BIO_meth_set_ctrl(m, nosigpipe_bio_ctrl);
                BIO_meth_set_create(m, nosigpipe_bio_create);
                BIO_meth_set_destroy(m, nosigpipe_bio_destroy);
            }
        }
        ~MethodHolder() {
            if (m) BIO_meth_free(m);
        }
    };
    static MethodHolder holder;
    return holder.m;
}

struct ExchangeState {
    std::mutex mu;
    std::condition_variable cv;
    int sock_fd = -1;
    bool expired = false;
    bool finished = false;
    HttpResponse response;
    std::string error_msg;
    bool timed_out = false;
};

int remaining_ms(std::chrono::steady_clock::time_point deadline) {
    auto now = std::chrono::steady_clock::now();
    if (now >= deadline) return 0;
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(deadline - now).count();
    if (ms <= 0) return 1;
    if (ms > 30000) return 30000;
    return static_cast<int>(ms);
}

bool wait_socket(int fd, short events, std::chrono::steady_clock::time_point deadline,
                 const std::shared_ptr<ExchangeState> &state) {
    while (true) {
        {
            std::lock_guard<std::mutex> lk(state->mu);
            if (state->expired) return false;
        }
        int rem = remaining_ms(deadline);
        if (rem <= 0) return false;
        struct pollfd pfd {};
        pfd.fd = fd;
        pfd.events = events;
        int rc = ::poll(&pfd, 1, rem);
        if (rc > 0) return true;
        if (rc == 0) return false;
        if (errno == EINTR) continue;
        return false;
    }
}

struct SocketTransport {
    int fd = -1;
    SSL_CTX *ctx = nullptr;
    SSL *ssl = nullptr;
    std::shared_ptr<ExchangeState> state;
    std::chrono::steady_clock::time_point deadline;

    ~SocketTransport() { close_all(); }

    void close_all() {
        if (ssl) {
            SSL_free(ssl);
            ssl = nullptr;
        }
        if (ctx) {
            SSL_CTX_free(ctx);
            ctx = nullptr;
        }
        int to_close = -1;
        if (state) {
            std::lock_guard<std::mutex> lk(state->mu);
            to_close = state->sock_fd;
            state->sock_fd = -1;
            fd = -1;
        } else {
            to_close = fd;
            fd = -1;
        }
        if (to_close >= 0) {
            ::close(to_close);
        }
    }

    bool write_all(const char *data, size_t len) {
        size_t sent = 0;
        while (sent < len) {
            {
                std::lock_guard<std::mutex> lk(state->mu);
                if (state->expired) return false;
            }
            if (std::chrono::steady_clock::now() >= deadline) return false;
            if (ssl) {
                int n = SSL_write(ssl, data + sent,
                                  static_cast<int>(std::min<size_t>(len - sent, 65536)));
                if (n > 0) {
                    sent += static_cast<size_t>(n);
                    continue;
                }
                int err = SSL_get_error(ssl, n);
                if (err == SSL_ERROR_WANT_READ) {
                    if (!wait_socket(fd, POLLIN, deadline, state)) return false;
                } else if (err == SSL_ERROR_WANT_WRITE) {
                    if (!wait_socket(fd, POLLOUT, deadline, state)) return false;
                } else {
                    return false;
                }
            } else {
                ssize_t n = ::send(fd, data + sent, len - sent, MSG_NOSIGNAL);
                if (n > 0) {
                    sent += static_cast<size_t>(n);
                    continue;
                }
                if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) {
                    if (!wait_socket(fd, POLLOUT, deadline, state)) return false;
                    continue;
                }
                return false;
            }
        }
        return true;
    }

    /* Returns >0 bytes read, 0 on clean EOF, -1 on error/timeout. */
    ssize_t read_some(char *buf, size_t cap) {
        while (true) {
            {
                std::lock_guard<std::mutex> lk(state->mu);
                if (state->expired) return -1;
            }
            if (std::chrono::steady_clock::now() >= deadline) return -1;
            if (ssl) {
                int n = SSL_read(ssl, buf, static_cast<int>(std::min<size_t>(cap, 65536)));
                if (n > 0) return n;
                int err = SSL_get_error(ssl, n);
                if (err == SSL_ERROR_ZERO_RETURN) return 0;
                if (err == SSL_ERROR_SYSCALL && n == 0) return 0;
                if (err == SSL_ERROR_WANT_READ) {
                    if (!wait_socket(fd, POLLIN, deadline, state)) return -1;
                    continue;
                }
                if (err == SSL_ERROR_WANT_WRITE) {
                    if (!wait_socket(fd, POLLOUT, deadline, state)) return -1;
                    continue;
                }
                return -1;
            } else {
                ssize_t n = ::recv(fd, buf, cap, 0);
                if (n > 0) return n;
                if (n == 0) return 0;
                if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) {
                    if (!wait_socket(fd, POLLIN, deadline, state)) return -1;
                    continue;
                }
                return -1;
            }
        }
    }
};

std::string to_lower_ascii(std::string_view sv) {
    std::string out;
    out.reserve(sv.size());
    for (char c : sv) {
        out.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(c))));
    }
    return out;
}

bool is_ip_literal(const std::string &host) {
    struct in_addr a4 {};
    struct in6_addr a6 {};
    return ::inet_pton(AF_INET, host.c_str(), &a4) == 1 ||
           ::inet_pton(AF_INET6, host.c_str(), &a6) == 1;
}

bool read_line_crlf(SocketTransport &tr, std::string &buf, std::string &line_out,
                    size_t max_line_len) {
    while (true) {
        size_t nl = buf.find('\n');
        if (nl != std::string::npos) {
            size_t end = (nl > 0 && buf[nl - 1] == '\r') ? nl - 1 : nl;
            line_out.assign(buf.data(), end);
            buf.erase(0, nl + 1);
            return true;
        }
        if (buf.size() > max_line_len) return false;
        char tmp[4096];
        ssize_t n = tr.read_some(tmp, sizeof(tmp));
        if (n <= 0) return false;
        buf.append(tmp, static_cast<size_t>(n));
    }
}

bool read_exact_bytes(SocketTransport &tr, std::string &buf, size_t nbytes,
                      std::string &out, size_t max_total, bool &overflow) {
    while (nbytes > 0) {
        if (!buf.empty()) {
            size_t take = std::min(nbytes, buf.size());
            size_t allowed = (out.size() <= max_total) ? (max_total + 1 - out.size()) : 0;
            if (take > allowed) {
                out.append(buf.data(), allowed);
                overflow = true;
                return true;
            }
            out.append(buf.data(), take);
            if (out.size() > max_total) {
                overflow = true;
                return true;
            }
            buf.erase(0, take);
            nbytes -= take;
            continue;
        }
        char tmp[8192];
        ssize_t n = tr.read_some(tmp, sizeof(tmp));
        if (n <= 0) return false;
        buf.append(tmp, static_cast<size_t>(n));
    }
    return true;
}

bool parse_chunk_size_hex(std::string_view line, size_t &out) {
    size_t semi = line.find(';');
    if (semi != std::string_view::npos) line = line.substr(0, semi);
    std::string trimmed = trim_ws(line);
    if (trimmed.empty()) return false;
    size_t val = 0;
    for (char c : trimmed) {
        int h = -1;
        if (c >= '0' && c <= '9') h = c - '0';
        else if (c >= 'a' && c <= 'f') h = 10 + (c - 'a');
        else if (c >= 'A' && c <= 'F') h = 10 + (c - 'A');
        else return false;
        if (val > (std::numeric_limits<size_t>::max() >> 4)) return false;
        val = (val << 4) | static_cast<size_t>(h);
    }
    out = val;
    return true;
}

void run_http_worker(const HttpRequest &req,
                     std::shared_ptr<ExchangeState> state,
                     std::chrono::steady_clock::time_point deadline) {
    auto started = std::chrono::steady_clock::now();
    SocketTransport tr;
    tr.state = state;
    tr.deadline = deadline;

    auto finish_err = [&](const std::string &msg, bool was_timeout = false) {
        tr.close_all();
        std::lock_guard<std::mutex> lk(state->mu);
        state->error_msg = msg;
        state->timed_out = was_timeout;
        state->finished = true;
        state->cv.notify_all();
    };

    try {
        struct addrinfo hints {};
        hints.ai_family = AF_UNSPEC;
        hints.ai_socktype = SOCK_STREAM;
        struct addrinfo *res = nullptr;
        std::string port_str = std::to_string(req.port);
        int gai = ::getaddrinfo(req.host.c_str(), port_str.c_str(), &hints, &res);
        if (gai != 0 || !res) {
            finish_err("Teacher connection failed or timed out");
            return;
        }
        std::unique_ptr<struct addrinfo, decltype(&::freeaddrinfo)> res_guard(
            res, &::freeaddrinfo);

        {
            std::lock_guard<std::mutex> lk(state->mu);
            if (state->expired || std::chrono::steady_clock::now() >= deadline) {
                finish_err("Teacher connection timed out", true);
                return;
            }
        }

        bool connected = false;
        for (struct addrinfo *rp = res; rp != nullptr; rp = rp->ai_next) {
            {
                std::lock_guard<std::mutex> lk(state->mu);
                if (state->expired || std::chrono::steady_clock::now() >= deadline) {
                    finish_err("Teacher connection timed out", true);
                    return;
                }
            }
            int sfd = ::socket(rp->ai_family, rp->ai_socktype | SOCK_CLOEXEC, rp->ai_protocol);
            if (sfd < 0) continue;
            int flags = ::fcntl(sfd, F_GETFL, 0);
            if (flags < 0 || ::fcntl(sfd, F_SETFL, flags | O_NONBLOCK) < 0) {
                ::close(sfd);
                continue;
            }
            {
                std::lock_guard<std::mutex> lk(state->mu);
                if (state->expired) {
                    ::close(sfd);
                    finish_err("Teacher connection timed out", true);
                    return;
                }
                state->sock_fd = sfd;
                tr.fd = sfd;
            }
            int rc = ::connect(sfd, rp->ai_addr, rp->ai_addrlen);
            if (rc == 0) {
                connected = true;
                break;
            }
            if (errno == EINPROGRESS) {
                if (wait_socket(sfd, POLLOUT, deadline, state)) {
                    int so_err = 0;
                    socklen_t slen = sizeof(so_err);
                    if (::getsockopt(sfd, SOL_SOCKET, SO_ERROR, &so_err, &slen) == 0 &&
                        so_err == 0) {
                        connected = true;
                        break;
                    }
                } else {
                    tr.close_all();
                    if (std::chrono::steady_clock::now() >= deadline) {
                        finish_err("Teacher connection timed out", true);
                        return;
                    }
                    continue;
                }
            }
            tr.close_all();
        }
        if (!connected) {
            bool to = (std::chrono::steady_clock::now() >= deadline);
            finish_err(to ? "Teacher connection timed out"
                          : "Teacher connection failed or timed out",
                       to);
            return;
        }

        if (req.scheme == "https") {
            tr.ctx = SSL_CTX_new(TLS_client_method());
            if (!tr.ctx) {
                finish_err("TLS context initialization failed");
                return;
            }
            SSL_CTX_set_min_proto_version(tr.ctx, TLS1_2_VERSION);
            if (SSL_CTX_set_default_verify_paths(tr.ctx) != 1) {
                finish_err("Failed to load system TLS CA certificates");
                return;
            }
            SSL_CTX_set_verify(tr.ctx, SSL_VERIFY_PEER, nullptr);
            tr.ssl = SSL_new(tr.ctx);
            if (!tr.ssl) {
                finish_err("TLS session initialization failed");
                return;
            }
            BIO_METHOD *meth = nosigpipe_bio_method();
            BIO *bio = meth ? BIO_new(meth) : nullptr;
            if (!bio) {
                finish_err("TLS BIO initialization failed");
                return;
            }
            BIO_set_data(bio, reinterpret_cast<void *>(static_cast<intptr_t>(tr.fd)));
            BIO_set_init(bio, 1);
            BIO_set_shutdown(bio, 0);
            SSL_set_bio(tr.ssl, bio, bio);

            X509_VERIFY_PARAM *param = SSL_get0_param(tr.ssl);
            if (is_ip_literal(req.host)) {
                if (X509_VERIFY_PARAM_set1_ip_asc(param, req.host.c_str()) != 1) {
                    finish_err("TLS IP verification setup failed");
                    return;
                }
            } else {
                SSL_set_tlsext_host_name(tr.ssl, req.host.c_str());
                if (X509_VERIFY_PARAM_set1_host(param, req.host.c_str(), req.host.size()) != 1) {
                    finish_err("TLS hostname verification setup failed");
                    return;
                }
            }

            while (true) {
                {
                    std::lock_guard<std::mutex> lk(state->mu);
                    if (state->expired || std::chrono::steady_clock::now() >= deadline) {
                        finish_err("Teacher connection timed out", true);
                        return;
                    }
                }
                int rc = SSL_connect(tr.ssl);
                if (rc == 1) break;
                int err = SSL_get_error(tr.ssl, rc);
                if (err == SSL_ERROR_WANT_READ) {
                    if (!wait_socket(tr.fd, POLLIN, deadline, state)) {
                        finish_err("Teacher connection timed out", true);
                        return;
                    }
                } else if (err == SSL_ERROR_WANT_WRITE) {
                    if (!wait_socket(tr.fd, POLLOUT, deadline, state)) {
                        finish_err("Teacher connection timed out", true);
                        return;
                    }
                } else {
                    finish_err("Teacher connection failed or timed out");
                    return;
                }
            }
            if (SSL_get_verify_result(tr.ssl) != X509_V_OK) {
                finish_err("Teacher TLS certificate verification failed");
                return;
            }
        }

        /* Observe cancellation before sending the HTTP request. */
        {
            std::lock_guard<std::mutex> lk(state->mu);
            if (state->expired || std::chrono::steady_clock::now() >= deadline) {
                finish_err("Teacher connection timed out", true);
                return;
            }
        }

        std::string host_hdr = req.host;
        if (host_hdr.find(':') != std::string::npos) {
            host_hdr = "[" + host_hdr + "]";
        }
        uint16_t def_port = (req.scheme == "https") ? 443 : 80;
        if (req.explicit_port_in_host || req.port != def_port) {
            host_hdr += ":" + std::to_string(req.port);
        }

        std::ostringstream wire;
        wire << req.method << " " << req.path << " HTTP/1.1\r\n";
        wire << "Host: " << host_hdr << "\r\n";
        wire << "Connection: close\r\n";
        for (const auto &[k, v] : req.headers) {
            wire << k << ": " << v << "\r\n";
        }
        if (req.method == "POST" || !req.body.empty()) {
            wire << "Content-Length: " << req.body.size() << "\r\n";
        }
        wire << "\r\n";
        std::string head = wire.str();

        if (!tr.write_all(head.data(), head.size()) ||
            (!req.body.empty() && !tr.write_all(req.body.data(), req.body.size()))) {
            bool to = (std::chrono::steady_clock::now() >= deadline);
            finish_err(to ? "Teacher connection timed out"
                          : "Teacher connection failed or timed out",
                       to);
            return;
        }

        /* Read response status line and headers (skip 1xx interim responses). */
        std::string rbuf;
        int status_code = 0;
        bool is_chunked = false;
        std::optional<size_t> content_length;

        constexpr size_t MAX_HEADER_BLOCK = 64u * 1024u;
        while (true) {
            std::string status_line;
            if (!read_line_crlf(tr, rbuf, status_line, 8192)) {
                bool to = (std::chrono::steady_clock::now() >= deadline);
                finish_err(to ? "Teacher connection timed out"
                              : "Teacher connection failed or timed out",
                           to);
                return;
            }
            if (status_line.rfind("HTTP/1.", 0) != 0 || status_line.size() < 12 ||
                status_line[8] != ' ') {
                finish_err("Teacher connection failed or timed out");
                return;
            }
            int code = 0;
            for (int i = 9; i < 12; ++i) {
                if (status_line[i] < '0' || status_line[i] > '9') {
                    finish_err("Teacher connection failed or timed out");
                    return;
                }
                code = code * 10 + (status_line[i] - '0');
            }
            if (status_line.size() > 12 && status_line[12] != ' ') {
                finish_err("Teacher connection failed or timed out");
                return;
            }

            is_chunked = false;
            content_length.reset();
            size_t header_bytes = status_line.size();
            while (true) {
                std::string hline;
                if (!read_line_crlf(tr, rbuf, hline, 16384)) {
                    bool to = (std::chrono::steady_clock::now() >= deadline);
                    finish_err(to ? "Teacher connection timed out"
                                  : "Teacher connection failed or timed out",
                               to);
                    return;
                }
                if (hline.empty()) break;
                header_bytes += hline.size();
                if (header_bytes > MAX_HEADER_BLOCK) {
                    finish_err("Teacher connection failed or timed out");
                    return;
                }
                size_t colon = hline.find(':');
                if (colon == std::string::npos) continue;
                std::string name = to_lower_ascii(trim_ws(std::string_view(hline).substr(0, colon)));
                std::string val = trim_ws(std::string_view(hline).substr(colon + 1));
                if (name == "transfer-encoding") {
                    if (to_lower_ascii(val).find("chunked") != std::string::npos) {
                        is_chunked = true;
                    }
                } else if (name == "content-length") {
                    size_t cl = 0;
                    auto res_cl = std::from_chars(val.data(), val.data() + val.size(), cl);
                    if (res_cl.ec != std::errc() || res_cl.ptr != val.data() + val.size()) {
                        finish_err("Teacher connection failed or timed out");
                        return;
                    }
                    if (content_length.has_value() && *content_length != cl) {
                        finish_err("Teacher connection failed or timed out");
                        return;
                    }
                    content_length = cl;
                }
            }
            if (code >= 100 && code < 200 && code != 101) {
                continue; // skip 100 Continue etc.
            }
            status_code = code;
            break;
        }

        HttpResponse resp;
        resp.status = status_code;
        size_t cap = req.max_response_bytes > 0 ? req.max_response_bytes : (64u << 20);
        bool read_body = (status_code == 200) || req.allow_non_200_body;
        if (status_code != 200 && req.allow_non_200_body) {
            cap = std::min(cap, req.error_body_limit);
        }

        if (read_body) {
            if (is_chunked) {
                while (true) {
                    std::string size_line;
                    if (!read_line_crlf(tr, rbuf, size_line, 4096)) {
                        if (status_code != 200) break;
                        bool to = (std::chrono::steady_clock::now() >= deadline);
                        finish_err(to ? "Teacher connection timed out"
                                      : "Teacher connection failed or timed out",
                                   to);
                        return;
                    }
                    size_t chunk_sz = 0;
                    if (!parse_chunk_size_hex(size_line, chunk_sz)) {
                        finish_err("Teacher connection failed or timed out");
                        return;
                    }
                    if (chunk_sz == 0) {
                        // Consume optional trailers until blank line
                        std::string trailer;
                        while (read_line_crlf(tr, rbuf, trailer, 4096) && !trailer.empty()) {}
                        break;
                    }
                    if (!read_exact_bytes(tr, rbuf, chunk_sz, resp.body, cap, resp.body_overflow)) {
                        if (status_code != 200) break;
                        bool to = (std::chrono::steady_clock::now() >= deadline);
                        finish_err(to ? "Teacher connection timed out"
                                      : "Teacher connection failed or timed out",
                                   to);
                        return;
                    }
                    if (resp.body_overflow) break;
                    std::string crlf;
                    if (!read_line_crlf(tr, rbuf, crlf, 16) || !crlf.empty()) {
                        finish_err("Teacher connection failed or timed out");
                        return;
                    }
                }
            } else if (content_length.has_value()) {
                size_t want = *content_length;
                if (want > cap && status_code == 200) {
                    resp.body_overflow = true;
                } else {
                    size_t to_read = std::min(want, cap + 1);
                    if (!read_exact_bytes(tr, rbuf, to_read, resp.body, cap, resp.body_overflow)) {
                        if (status_code == 200) {
                            bool to = (std::chrono::steady_clock::now() >= deadline);
                            finish_err(to ? "Teacher connection timed out"
                                          : "Teacher connection failed or timed out",
                                       to);
                            return;
                        }
                    }
                }
            } else {
                // Read until EOF, capped at cap + 1
                if (!rbuf.empty()) {
                    size_t take = std::min(rbuf.size(), cap + 1);
                    resp.body.append(rbuf.data(), take);
                    rbuf.clear();
                    if (resp.body.size() > cap) resp.body_overflow = true;
                }
                while (!resp.body_overflow) {
                    char tmp[8192];
                    ssize_t n = tr.read_some(tmp, sizeof(tmp));
                    if (n == 0) break;
                    if (n < 0) {
                        if (status_code != 200) break;
                        bool to = (std::chrono::steady_clock::now() >= deadline);
                        finish_err(to ? "Teacher connection timed out"
                                      : "Teacher connection failed or timed out",
                                   to);
                        return;
                    }
                    size_t allowed = (cap + 1) - resp.body.size();
                    size_t take = std::min(static_cast<size_t>(n), allowed);
                    resp.body.append(tmp, take);
                    if (resp.body.size() > cap) {
                        resp.body_overflow = true;
                        break;
                    }
                }
            }
        }

        auto ended = std::chrono::steady_clock::now();
        resp.elapsed_ms = std::chrono::duration<double, std::milli>(ended - started).count();
        tr.close_all();

        std::lock_guard<std::mutex> lk(state->mu);
        state->response = std::move(resp);
        state->finished = true;
        state->cv.notify_all();
    } catch (const std::exception &e) {
        finish_err(e.what());
    }
}

bool is_falsy_json(const json &v) {
    if (v.is_null()) return true;
    if (v.is_boolean()) return !v.get<bool>();
    if (v.is_number_integer()) return v.get<int64_t>() == 0;
    if (v.is_number_unsigned()) return v.get<uint64_t>() == 0;
    if (v.is_number_float()) return v.get<double>() == 0.0;
    if (v.is_string()) return v.get_ref<const std::string &>().empty();
    if (v.is_array() || v.is_object()) return v.empty();
    return false;
}

json parse_provider_usage(const json &packet) {
    if (!packet.contains("usage") || packet["usage"].is_null()) {
        return json{{"kind", "unavailable"}, {"input", nullptr}, {"output", nullptr},
                    {"total", nullptr}};
    }
    const json &usage = packet["usage"];
    if (!usage.is_object()) {
        throw TransportError("Invalid provider usage object");
    }
    json out = json::object();
    bool any_present = false;
    const std::pair<const char *, const char *> fields[3] = {
        {"input", "prompt_tokens"},
        {"output", "completion_tokens"},
        {"total", "total_tokens"},
    };
    for (const auto &[dest, src] : fields) {
        if (!usage.contains(src) || usage[src].is_null()) {
            out[dest] = nullptr;
            continue;
        }
        const json &n = usage[src];
        if (!n.is_number_integer() || n.is_boolean()) {
            throw TransportError("Invalid provider token count");
        }
        if (n.is_number_unsigned()) {
            out[dest] = n.get<uint64_t>();
        } else {
            int64_t v = n.get<int64_t>();
            if (v < 0) throw TransportError("Invalid provider token count");
            out[dest] = v;
        }
        any_present = true;
    }
    out["kind"] = any_present ? "provider_tokens" : "unavailable";
    return out;
}

} // namespace

/* ============================================================================
 * Shared Internal Utilities
 * ============================================================================ */

void clear_error() {
    g_last_error.clear();
    g_last_errno = 0;
}

void set_error(const std::string &msg, int err) {
    g_last_error = msg;
    g_last_errno = err;
}

const char *last_error() { return g_last_error.c_str(); }
int last_errno() { return g_last_errno; }

char *dup_string(std::string_view s) {
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    if (!p) throw std::bad_alloc();
    if (!s.empty()) std::memcpy(p, s.data(), s.size());
    p[s.size()] = '\0';
    return p;
}

std::string trim_ws(std::string_view s) {
    size_t b = 0;
    while (b < s.size() && is_ascii_space(static_cast<unsigned char>(s[b]))) ++b;
    size_t e = s.size();
    while (e > b && is_ascii_space(static_cast<unsigned char>(s[e - 1]))) --e;
    return std::string(s.substr(b, e - b));
}

bool is_blank(std::string_view s) {
    return trim_ws(s).empty();
}

bool is_valid_utf8(std::string_view s) {
    size_t pos = 0;
    uint32_t cp = 0;
    while (pos < s.size()) {
        if (!decode_utf8_one(s, pos, cp)) return false;
    }
    return true;
}

size_t utf8_codepoint_count(std::string_view s) {
    size_t pos = 0;
    size_t count = 0;
    uint32_t cp = 0;
    while (pos < s.size()) {
        if (!decode_utf8_one(s, pos, cp)) {
            ++pos;
        }
        ++count;
    }
    return count;
}

std::string utf8_truncate_codepoints(std::string_view s, size_t max_cps) {
    size_t pos = 0;
    size_t count = 0;
    uint32_t cp = 0;
    while (pos < s.size() && count < max_cps) {
        size_t next = pos;
        if (!decode_utf8_one(s, next, cp)) {
            pos += 1;
        } else {
            pos = next;
        }
        ++count;
    }
    return std::string(s.substr(0, pos));
}

std::string sha256_hex(const void *data, size_t len) {
    std::array<unsigned char, SHA256_DIGEST_LENGTH> digest{};
    if (!SHA256(static_cast<const unsigned char *>(data), len, digest.data())) {
        throw TransportError("SHA-256 computation failed");
    }
    static constexpr char kHex[] = "0123456789abcdef";
    std::string out(SHA256_DIGEST_LENGTH * 2, '\0');
    for (size_t i = 0; i < SHA256_DIGEST_LENGTH; ++i) {
        out[2 * i] = kHex[digest[i] >> 4];
        out[2 * i + 1] = kHex[digest[i] & 0x0Fu];
    }
    return out;
}

std::string sha256_hex(std::string_view s) {
    return sha256_hex(s.data(), s.size());
}

std::string random_uuid4_hex() {
    std::array<unsigned char, 16> bytes{};
    if (RAND_bytes(bytes.data(), static_cast<int>(bytes.size())) != 1) {
        throw TransportError("RAND_bytes failed for UUIDv4 generation");
    }
    bytes[6] = static_cast<unsigned char>((bytes[6] & 0x0Fu) | 0x40u);
    bytes[8] = static_cast<unsigned char>((bytes[8] & 0x3Fu) | 0x80u);
    static constexpr char kHex[] = "0123456789abcdef";
    std::string out(32, '\0');
    for (size_t i = 0; i < 16; ++i) {
        out[2 * i] = kHex[bytes[i] >> 4];
        out[2 * i + 1] = kHex[bytes[i] & 0x0Fu];
    }
    return out;
}

std::string iso_utc_now() {
    auto now = std::chrono::system_clock::now();
    auto secs = std::chrono::time_point_cast<std::chrono::seconds>(now);
    auto us = std::chrono::duration_cast<std::chrono::microseconds>(now - secs).count();
    if (us < 0) us = 0;
    std::time_t tt = std::chrono::system_clock::to_time_t(secs);
    std::tm tm_utc{};
    ::gmtime_r(&tt, &tm_utc);
    char buf[128];
    std::snprintf(buf, sizeof(buf), "%04d-%02d-%02dT%02d:%02d:%02d.%06lld+00:00",
                  tm_utc.tm_year + 1900, tm_utc.tm_mon + 1, tm_utc.tm_mday,
                  tm_utc.tm_hour, tm_utc.tm_min, tm_utc.tm_sec,
                  static_cast<long long>(us));
    return std::string(buf);
}

std::string iso_local_now_ms() {
    auto now = std::chrono::system_clock::now();
    auto secs = std::chrono::time_point_cast<std::chrono::seconds>(now);
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(now - secs).count();
    if (ms < 0) ms = 0;
    std::time_t tt = std::chrono::system_clock::to_time_t(secs);
    std::tm tm_loc{};
    ::localtime_r(&tt, &tm_loc);
    long gmtoff = tm_loc.tm_gmtoff;
    char sign = gmtoff >= 0 ? '+' : '-';
    long abs_off = gmtoff >= 0 ? gmtoff : -gmtoff;
    long off_h = abs_off / 3600;
    long off_m = (abs_off % 3600) / 60;
    char buf[128];
    std::snprintf(buf, sizeof(buf), "%04d-%02d-%02dT%02d:%02d:%02d.%03lld%c%02ld:%02ld",
                  tm_loc.tm_year + 1900, tm_loc.tm_mon + 1, tm_loc.tm_mday,
                  tm_loc.tm_hour, tm_loc.tm_min, tm_loc.tm_sec,
                  static_cast<long long>(ms), sign, off_h, off_m);
    return std::string(buf);
}

void check_finite_json(const json &j) {
    if (j.is_number_float()) {
        if (!std::isfinite(j.get<double>())) {
            throw TransportError("Teacher values must be finite JSON data");
        }
    } else if (j.is_array()) {
        for (const auto &el : j) check_finite_json(el);
    } else if (j.is_object()) {
        for (auto it = j.begin(); it != j.end(); ++it) check_finite_json(it.value());
    }
}

std::string dump_json_ascii_compact(const json &j) {
    std::string out;
    dump_json_impl(j, out, true, ",", ":");
    return out;
}

std::string dump_json_py_default(const json &j, bool ensure_ascii) {
    std::string out;
    dump_json_impl(j, out, ensure_ascii, ", ", ": ");
    return out;
}

json parse_strict_json(std::string_view raw) {
    StrictJsonParser parser(raw);
    return parser.parse();
}

std::optional<std::string> get_env_opt(const char *name) {
    const char *v = std::getenv(name);
    if (!v) return std::nullopt;
    return std::string(v);
}

std::string get_env_default(const char *name, const char *fallback) {
    const char *v = std::getenv(name);
    return v ? std::string(v) : std::string(fallback);
}

fs::path expand_user_path(const std::string &raw) {
    if (raw == "~") {
        auto home = get_env_opt("HOME");
        if (home && !home->empty()) return fs::path(*home);
    } else if (raw.size() >= 2 && raw[0] == '~' && raw[1] == '/') {
        auto home = get_env_opt("HOME");
        if (home && !home->empty()) return fs::path(*home) / raw.substr(2);
    }
    return fs::path(raw);
}

fs::path resolve_path_like_python(const fs::path &p) {
    fs::path expanded = expand_user_path(p.string());
    std::error_code ec;
    fs::path abs = fs::absolute(expanded, ec);
    if (ec) abs = expanded;
    fs::path canon = fs::weakly_canonical(abs, ec);
    return ec ? abs.lexically_normal() : canon;
}

fs::path default_state_dir() {
    auto xdg = get_env_opt("XDG_STATE_HOME");
    if (xdg && !xdg->empty()) {
        return fs::path(*xdg) / "anpm";
    }
    auto home = get_env_opt("HOME");
    fs::path base = (home && !home->empty()) ? fs::path(*home) : fs::path("/");
    return base / ".local" / "state" / "anpm";
}

void fsync_dir(const fs::path &dir) {
    int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) {
        int e = errno;
        throw TransportError("Cannot open directory for fsync: " + dir.string(), e);
    }
    int rc = ::fsync(fd);
    int e = errno;
    ::close(fd);
    if (rc < 0) {
        throw TransportError("fsync failed on directory: " + dir.string(), e);
    }
}

void ensure_dir_synced(const fs::path &dir) {
    if (dir.empty()) return;
    std::error_code ec;
    if (fs::is_directory(dir, ec)) return;
    fs::path parent = dir.parent_path();
    if (!parent.empty() && parent != dir) {
        ensure_dir_synced(parent);
    }
    ec.clear();
    fs::create_directory(dir, ec);
    if (ec && !fs::is_directory(dir)) {
        throw TransportError("Cannot create directory: " + dir.string(), ec.value());
    }
    if (!parent.empty() && parent != dir) {
        fsync_dir(parent);
    }
}

void save_report_atomic(const fs::path &path, const json &report, bool fsync_parent) {
    fs::path parent = path.parent_path();
    if (parent.empty()) parent = ".";
    if (fsync_parent) {
        ensure_dir_synced(parent);
    } else {
        std::error_code ec;
        fs::create_directories(parent, ec);
        if (ec) throw TransportError("Cannot create directory: " + parent.string(), ec.value());
    }
    std::string payload = report.dump(2, ' ', false, json::error_handler_t::strict) + "\n";
    std::string tmpl = (parent / (path.filename().string() + ".XXXXXX")).string();
    std::vector<char> buf(tmpl.begin(), tmpl.end());
    buf.push_back('\0');
    int fd = ::mkostemp(buf.data(), O_CLOEXEC);
    if (fd < 0) {
        int e = errno;
        throw TransportError("Cannot create temporary report file", e);
    }
    std::string tmp_path(buf.data());
    try {
        size_t written = 0;
        while (written < payload.size()) {
            ssize_t n = ::write(fd, payload.data() + written, payload.size() - written);
            if (n < 0) {
                if (errno == EINTR) continue;
                int e = errno;
                ::close(fd);
                ::unlink(tmp_path.c_str());
                throw TransportError("Failed writing report file", e);
            }
            written += static_cast<size_t>(n);
        }
        if (::fsync(fd) < 0) {
            int e = errno;
            ::close(fd);
            ::unlink(tmp_path.c_str());
            throw TransportError("fsync failed on report file", e);
        }
        if (::close(fd) < 0) {
            int e = errno;
            ::unlink(tmp_path.c_str());
            throw TransportError("close failed on report file", e);
        }
        if (::rename(tmp_path.c_str(), path.c_str()) < 0) {
            int e = errno;
            ::unlink(tmp_path.c_str());
            throw TransportError("rename failed for report file", e);
        }
        if (fsync_parent) {
            fsync_dir(parent);
        }
    } catch (...) {
        ::unlink(tmp_path.c_str());
        throw;
    }
}

/* ============================================================================
 * URL Parsing & Loopback Enforcement
 * ============================================================================ */

ParsedUrl parse_url_strict(std::string_view raw) {
    ParsedUrl u;
    size_t scheme_end = raw.find("://");
    if (scheme_end == std::string_view::npos || scheme_end == 0) {
        throw TransportError(
            "Teacher endpoint requires an HTTP(S) URL without credentials, query or fragment");
    }
    u.scheme = to_lower_ascii(raw.substr(0, scheme_end));
    std::string_view rest = raw.substr(scheme_end + 3);

    size_t hash_pos = rest.find('#');
    if (hash_pos != std::string_view::npos) {
        u.fragment = std::string(rest.substr(hash_pos + 1));
        rest = rest.substr(0, hash_pos);
    }
    size_t q_pos = rest.find('?');
    if (q_pos != std::string_view::npos) {
        u.query = std::string(rest.substr(q_pos + 1));
        rest = rest.substr(0, q_pos);
    }
    size_t slash_pos = rest.find('/');
    std::string_view authority;
    if (slash_pos != std::string_view::npos) {
        authority = rest.substr(0, slash_pos);
        u.path = std::string(rest.substr(slash_pos));
    } else {
        authority = rest;
        u.path = "";
    }

    if (authority.find('@') != std::string_view::npos) {
        u.has_credentials = true;
        return u;
    }
    if (authority.empty()) {
        return u;
    }

    std::string_view host_part;
    std::string_view port_part;
    bool has_port_colon = false;

    if (authority.front() == '[') {
        size_t close = authority.find(']');
        if (close == std::string_view::npos) {
            throw TransportError("Invalid teacher endpoint");
        }
        host_part = authority.substr(1, close - 1);
        std::string_view after = authority.substr(close + 1);
        if (!after.empty()) {
            if (after.front() != ':') throw TransportError("Invalid teacher endpoint");
            has_port_colon = true;
            port_part = after.substr(1);
        }
    } else {
        size_t colon = authority.find(':');
        if (colon != std::string_view::npos) {
            if (authority.find(':', colon + 1) != std::string_view::npos) {
                throw TransportError("Invalid teacher endpoint");
            }
            host_part = authority.substr(0, colon);
            has_port_colon = true;
            port_part = authority.substr(colon + 1);
        } else {
            host_part = authority;
        }
    }

    if (has_port_colon && !port_part.empty()) {
        uint32_t port_num = 0;
        for (char c : port_part) {
            if (c < '0' || c > '9') throw TransportError("Invalid teacher endpoint");
            port_num = port_num * 10u + static_cast<uint32_t>(c - '0');
            if (port_num > 65535u) throw TransportError("Invalid teacher endpoint");
        }
        u.explicit_port = static_cast<uint16_t>(port_num);
    }

    u.host = to_lower_ascii(host_part);
    return u;
}

bool is_loopback_host(std::string_view host) {
    if (host == "localhost") return true;
    std::string h(host);
    struct in_addr a4 {};
    if (::inet_pton(AF_INET, h.c_str(), &a4) == 1) {
        uint32_t ip = ntohl(a4.s_addr);
        return (ip >> 24) == 127u;
    }
    struct in6_addr a6 {};
    if (::inet_pton(AF_INET6, h.c_str(), &a6) == 1) {
        return IN6_IS_ADDR_LOOPBACK(&a6) != 0;
    }
    return false;
}

/* ============================================================================
 * Bounded HTTP/1.1 (+ TLS) Exchange
 * ============================================================================ */

HttpResponse http_exchange(const HttpRequest &req) {
    auto state = std::make_shared<ExchangeState>();
    auto dur = std::chrono::duration_cast<std::chrono::steady_clock::duration>(
        std::chrono::duration<double>(req.timeout_s));
    auto deadline = std::chrono::steady_clock::now() + dur;

    std::thread worker([req, state, deadline]() { run_http_worker(req, state, deadline); });

    bool done = false;
    {
        std::unique_lock<std::mutex> lk(state->mu);
        done = state->cv.wait_until(lk, deadline, [&]() { return state->finished; });
        if (!done) {
            state->expired = true;
            if (state->sock_fd >= 0) {
                ::shutdown(state->sock_fd, SHUT_RDWR);
            }
        }
    }

    if (!done) {
        /* Give the worker a brief grace window to unwind cleanly so we can join()
         * and avoid leaking threads when socket I/O wakes immediately. Only detach
         * if stuck in a blocking OS getaddrinfo() call. */
        bool unwound = false;
        {
            std::unique_lock<std::mutex> lk(state->mu);
            unwound = state->cv.wait_for(lk, std::chrono::milliseconds(200),
                                         [&]() { return state->finished; });
        }
        if (unwound) {
            worker.join();
        } else {
            worker.detach();
        }
        throw TransportError("Teacher connection timed out");
    }

    worker.join();
    if (!state->error_msg.empty()) {
        throw TransportError(state->error_msg);
    }
    return std::move(state->response);
}

/* ============================================================================
 * moc_teacher_http.py Parity
 * ============================================================================ */

TeacherHttpConfig teacher_http_config_cpp() {
    std::string raw = get_env_default("ANPM_TEACHER_URL", "");
    if (raw.empty()) {
        throw TransportError("ANPM_TEACHER_URL must designate a chat endpoint");
    }
    for (unsigned char c : raw) {
        if (c <= 32u) {
            throw TransportError("ANPM_TEACHER_URL must designate a chat endpoint");
        }
    }

    ParsedUrl url = parse_url_strict(raw);
    if (url.host.empty() || (url.scheme != "http" && url.scheme != "https") ||
        url.has_credentials || !url.query.empty() || !url.fragment.empty()) {
        throw TransportError(
            "Teacher endpoint requires an HTTP(S) URL without credentials, query or fragment");
    }
    if (url.scheme == "http" && !is_loopback_host(url.host)) {
        throw TransportError("A non-loopback teacher requires HTTPS");
    }

    std::string path = url.path;
    while (!path.empty() && path.back() == '/') path.pop_back();
    if (path.empty()) path = "/v1";
    const std::string suffix = "/chat/completions";
    if (path.size() < suffix.size() ||
        path.compare(path.size() - suffix.size(), suffix.size(), suffix) != 0) {
        path += suffix;
    }

    std::string model = get_env_default("ANPM_TEACHER_MODEL", "");
    bool bad_model = is_blank(model) || utf8_codepoint_count(model) > 256;
    if (!bad_model) {
        for (unsigned char c : model) {
            if (c < 32u) {
                bad_model = true;
                break;
            }
        }
    }
    if (bad_model) {
        throw TransportError("Supply the exact served model ID in ANPM_TEACHER_MODEL");
    }

    std::string timeout_str = get_env_default("ANPM_TEACHER_TIMEOUT_S", "120");
    double timeout = 0.0;
    if (!parse_double_c(trim_ws(timeout_str), timeout) || !std::isfinite(timeout) ||
        !(timeout > 0.0 && timeout <= 600.0)) {
        throw TransportError("ANPM_TEACHER_TIMEOUT_S must be positive and at most 600");
    }

    std::string structured = get_env_default("ANPM_TEACHER_HTTP_STRUCTURED", "json_schema");
    if (structured != "json_schema" && structured != "prompt") {
        throw TransportError("ANPM_TEACHER_HTTP_STRUCTURED supports json_schema or prompt");
    }

    std::string syntax = get_env_default("ANPM_TEACHER_HTTP_GRAMMAR", "off");
    if (syntax != "on" && syntax != "off") {
        throw TransportError("ANPM_TEACHER_HTTP_GRAMMAR supports on or off");
    }

    auto rev_opt = get_env_opt("ANPM_TEACHER_REVISION");
    json rev_json = (rev_opt && !rev_opt->empty()) ? json(*rev_opt) : json(nullptr);

    uint16_t effective_port = url.effective_port();
    json hash_arr = json::array({url.scheme, url.host, static_cast<int>(effective_port), path});
    std::string ep_sha = sha256_hex(dump_json_ascii_compact(hash_arr));

    TeacherHttpConfig cfg;
    cfg.scheme = url.scheme;
    cfg.host = url.host;
    cfg.port = url.explicit_port;
    cfg.path = path;
    cfg.timeout_s = timeout;
    cfg.structured = structured;
    cfg.grammar = syntax;
    cfg.identity = json{
        {"adapter", "http"},
        {"model", model},
        {"endpoint_sha256", ep_sha},
        {"revision", rev_json},
    };
    return cfg;
}

json teacher_http_complete_cpp(const json &messages, int64_t max_tokens,
                               const std::vector<std::string> &choices,
                               const std::optional<std::string> &grammar,
                               const std::optional<json> &response_schema) {
    TeacherHttpConfig cfg = teacher_http_config_cpp();

    json body = {
        {"model", cfg.identity["model"]},
        {"messages", messages},
        {"stream", false},
        {"max_tokens", max_tokens},
    };
    if (response_schema.has_value() && cfg.structured == "json_schema") {
        body["response_format"] = {
            {"type", "json_schema"},
            {"json_schema",
             {{"name", "anpm_proposal"}, {"strict", true}, {"schema", *response_schema}}},
        };
    }
    if (grammar.has_value() && cfg.grammar == "on") {
        body["grammar"] = *grammar;
    } else if (grammar.has_value() && choices.empty()) {
        throw TransportError(
            "Provider grammar is unavailable. Configure a grammar-capable endpoint to use GBNF.");
    }
    if (!choices.empty()) {
        json choices_arr = json::array();
        for (const auto &c : choices) choices_arr.push_back(c);
        json sys_msg = {
            {"role", "system"},
            {"content",
             "Return exactly one of these values: " + dump_json_py_default(choices_arr, true)},
        };
        json new_msgs = json::array();
        new_msgs.push_back(std::move(sys_msg));
        for (const auto &m : body["messages"]) new_msgs.push_back(m);
        body["messages"] = std::move(new_msgs);
    }

    check_finite_json(body);
    std::string raw_body = body.dump(-1, ' ', false, json::error_handler_t::strict);
    if (raw_body.size() > TEACHER_MAX_BODY) {
        throw TransportError("Teacher request exceeded the size limit");
    }

    HttpRequest hreq;
    hreq.method = "POST";
    hreq.scheme = cfg.scheme;
    hreq.host = cfg.host;
    hreq.port = cfg.port.value_or(cfg.scheme == "https" ? 443 : 80);
    hreq.explicit_port_in_host = cfg.port.has_value();
    hreq.path = cfg.path;
    hreq.timeout_s = cfg.timeout_s;
    hreq.max_response_bytes = TEACHER_MAX_BODY;
    hreq.headers.emplace_back("Content-Type", "application/json");
    hreq.headers.emplace_back("Accept", "application/json");

    std::string api_key = get_env_default("ANPM_TEACHER_API_KEY", "");
    if (!api_key.empty()) {
        for (unsigned char c : api_key) {
            if (c < 33u || c > 126u) {
                throw TransportError("Invalid teacher authorization header");
            }
        }
        hreq.headers.emplace_back("Authorization", "Bearer " + api_key);
    }
    hreq.body = std::move(raw_body);

    HttpResponse hresp = http_exchange(hreq);
    if (hresp.status != 200) {
        throw TransportError("Teacher HTTP status " + std::to_string(hresp.status));
    }
    if (hresp.body_overflow || hresp.body.size() > TEACHER_MAX_BODY) {
        throw TransportError("Teacher response exceeded the size limit");
    }
    if (!api_key.empty() && hresp.body.find(api_key) != std::string::npos) {
        throw TransportError("Teacher echoed a credential in its response");
    }

    json packet = parse_strict_json(hresp.body);
    if (!packet.is_object() || !packet.contains("model") ||
        packet["model"] != cfg.identity["model"]) {
        throw TransportError("The response model differs from the configured teacher model");
    }
    if (!cfg.identity["revision"].is_null()) {
        json pkt_rev = packet.contains("model_revision") ? packet["model_revision"] : json(nullptr);
        if (pkt_rev != cfg.identity["revision"]) {
            throw TransportError("The response model revision differs from the pinned revision");
        }
    }
    if (!packet.contains("choices") || !packet["choices"].is_array() ||
        packet["choices"].size() != 1 || !packet["choices"][0].is_object()) {
        throw TransportError("Teacher must return exactly one completion");
    }
    const json &choice = packet["choices"][0];
    if (!choice.contains("message") || !choice["message"].is_object()) {
        throw TransportError("Teacher returned no usable assistant text");
    }
    const json &msg = choice["message"];
    bool bad_msg = !msg.contains("role") || !msg["role"].is_string() ||
                   msg["role"].get_ref<const std::string &>() != "assistant" ||
                   (msg.contains("tool_calls") && !is_falsy_json(msg["tool_calls"])) ||
                   (msg.contains("function_call") && !is_falsy_json(msg["function_call"])) ||
                   (msg.contains("refusal") && !is_falsy_json(msg["refusal"])) ||
                   !msg.contains("content") || !msg["content"].is_string();
    if (bad_msg) {
        throw TransportError("Teacher returned no usable assistant text");
    }

    json usage = parse_provider_usage(packet);
    return json{
        {"id", packet.contains("id") ? packet["id"] : json(nullptr)},
        {"model", cfg.identity["model"]},
        {"teacher_identity", cfg.identity},
        {"answer", msg["content"]},
        {"finish_reason", choice.contains("finish_reason") ? choice["finish_reason"] : json(nullptr)},
        {"usage", usage},
        {"service_fingerprint",
         packet.contains("system_fingerprint") ? packet["system_fingerprint"] : json(nullptr)},
        {"model_revision",
         packet.contains("model_revision") ? packet["model_revision"] : json(nullptr)},
        {"prompt_rows", nullptr},
        {"decode_rows", nullptr},
    };
}

} // namespace anpm::transport_detail

using namespace anpm::transport_detail;

extern "C" {

const char *anpm_transport_last_error(void) { return last_error(); }
int anpm_transport_last_errno(void) { return last_errno(); }
void anpm_transport_free(void *ptr) { std::free(ptr); }

int anpm_http_strict_json(const char *raw, size_t len, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!raw || !json_out) {
            throw TransportError("Null argument to anpm_http_strict_json");
        }
        json parsed = parse_strict_json(std::string_view(raw, len));
        *json_out = dup_string(parsed.dump(-1, ' ', false, json::error_handler_t::strict));
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_teacher_http_config(char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!json_out) throw TransportError("Null output pointer");
        TeacherHttpConfig cfg = teacher_http_config_cpp();
        json out = {
            {"scheme", cfg.scheme},
            {"host", cfg.host},
            {"port", cfg.port.has_value() ? json(static_cast<int>(*cfg.port)) : json(nullptr)},
            {"path", cfg.path},
            {"timeout_s", cfg.timeout_s},
            {"structured", cfg.structured},
            {"grammar", cfg.grammar},
            {"identity", cfg.identity},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_teacher_http_complete(const char *req_json, char **resp_json_out) {
    clear_error();
    if (resp_json_out) *resp_json_out = nullptr;
    try {
        if (!req_json || !resp_json_out) {
            throw TransportError("Null argument to anpm_teacher_http_complete");
        }
        json req = parse_strict_json(req_json);
        if (!req.is_object()) {
            throw TransportError("Request must be a JSON object");
        }
        if (!req.contains("messages") || !req["messages"].is_array()) {
            throw TransportError("Request requires a messages array");
        }
        if (!req.contains("max_tokens") || !req["max_tokens"].is_number_integer() ||
            req["max_tokens"].is_boolean()) {
            throw TransportError("Request requires an integer max_tokens");
        }
        int64_t max_tokens = req["max_tokens"].get<int64_t>();

        std::vector<std::string> choices;
        if (req.contains("choices") && !req["choices"].is_null()) {
            if (!req["choices"].is_array()) {
                throw TransportError("choices must be an array of strings");
            }
            for (const auto &c : req["choices"]) {
                if (!c.is_string()) throw TransportError("choices must contain strings");
                choices.push_back(c.get<std::string>());
            }
        }

        std::optional<std::string> grammar;
        if (req.contains("grammar") && !req["grammar"].is_null()) {
            if (!req["grammar"].is_string()) throw TransportError("grammar must be a string");
            grammar = req["grammar"].get<std::string>();
        }

        std::optional<json> schema;
        if (req.contains("response_schema") && !req["response_schema"].is_null()) {
            schema = req["response_schema"];
        }

        json resp = teacher_http_complete_cpp(req["messages"], max_tokens, choices, grammar, schema);
        *resp_json_out = dup_string(resp.dump(-1, ' ', false, json::error_handler_t::strict));
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
