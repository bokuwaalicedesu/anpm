#include "transport_internal.hpp"

#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <cstring>
#include <exception>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <thread>
#include <utility>
#include <vector>

namespace anpm::transport_detail {

namespace fs = std::filesystem;

namespace {

struct FdGuard {
    int fd = -1;
    bool locked = false;
    ~FdGuard() {
        if (fd >= 0) {
            if (locked) ::flock(fd, LOCK_UN);
            ::close(fd);
        }
    }
};

void flock_retry(int fd, int op) {
    while (::flock(fd, op) < 0) {
        if (errno == EINTR) continue;
        throw TransportError("flock failed", errno);
    }
}

fs::path resolve_events_path(const std::optional<std::string> &override_path) {
    if (override_path && !override_path->empty()) return fs::path(*override_path);
    auto env = get_env_opt("ANPM_EVENTS");
    if (env && !env->empty()) return fs::path(*env);
    return default_state_dir() / "native-events.jsonl";
}

fs::path resolve_history_path(const std::optional<std::string> &override_path) {
    if (override_path && !override_path->empty()) return fs::path(*override_path);
    auto env = get_env_opt("ANPM_HISTORY");
    if (env && !env->empty()) return fs::path(*env);
    return default_state_dir() / "desktop-runs.jsonl";
}

std::string strip_trailing_slashes(std::string s) {
    while (!s.empty() && s.back() == '/') s.pop_back();
    return s;
}

std::string sanitize_error_snippet(const std::string &raw, size_t max_len) {
    std::string clipped = raw.size() > max_len ? raw.substr(0, max_len) : raw;
    if (is_valid_utf8(clipped)) return clipped;
    std::string out;
    out.reserve(clipped.size());
    for (unsigned char c : clipped) {
        if (c < 0x80u) {
            out.push_back(static_cast<char>(c));
        } else {
            out += "\xEF\xBF\xBD"; // UTF-8 replacement character U+FFFD
        }
    }
    return out;
}

std::pair<json, double> native_http_json(const std::string &method,
                                         const std::string &base_url_in,
                                         const std::string &endpoint,
                                         const std::optional<json> &payload,
                                         double timeout_s) {
    std::string base_url = strip_trailing_slashes(base_url_in);
    ParsedUrl u = parse_url_strict(base_url);
    if (u.host.empty() || (u.scheme != "http" && u.scheme != "https")) {
        throw TransportError("Invalid native server URL: " + base_url);
    }
    std::string path = strip_trailing_slashes(u.path) + endpoint;

    HttpRequest hreq;
    hreq.method = method;
    hreq.scheme = u.scheme;
    hreq.host = u.host;
    hreq.port = u.effective_port();
    hreq.explicit_port_in_host = u.explicit_port.has_value();
    hreq.path = path;
    hreq.timeout_s = timeout_s;
    hreq.max_response_bytes = 64u << 20;
    hreq.allow_non_200_body = true;
    hreq.error_body_limit = 1200;
    if (payload.has_value()) {
        check_finite_json(*payload);
        hreq.headers.emplace_back("Content-Type", "application/json");
        hreq.body = payload->dump(-1, ' ', false, json::error_handler_t::strict);
    }

    HttpResponse resp = http_exchange(hreq);
    if (resp.status != 200) {
        std::string snippet = sanitize_error_snippet(resp.body, 1200);
        throw TransportError("llama.cpp returned HTTP " + std::to_string(resp.status) + ": " +
                             snippet);
    }
    if (resp.body_overflow) {
        throw TransportError("Native server response exceeded maximum size");
    }
    json parsed;
    try {
        parsed = json::parse(resp.body);
    } catch (const std::exception &e) {
        throw TransportError(std::string("Native server returned invalid JSON: ") + e.what());
    }
    return {std::move(parsed), resp.elapsed_ms};
}

bool is_nonneg_int(const json &v) {
    if (v.is_boolean()) return false;
    if (v.is_number_unsigned()) return true;
    if (v.is_number_integer()) return v.get<int64_t>() >= 0;
    return false;
}

bool is_pos_int(const json &v) {
    if (v.is_boolean()) return false;
    if (v.is_number_unsigned()) return v.get<uint64_t>() > 0;
    if (v.is_number_integer()) return v.get<int64_t>() > 0;
    return false;
}

} // namespace

json native_load_runs_cpp(const std::optional<std::string> &history_path) {
    fs::path file = resolve_history_path(history_path);
    int fd = ::open(file.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) {
        if (errno == ENOENT) return json::array();
        throw TransportError("Cannot open history file: " + file.string(), errno);
    }
    FdGuard guard;
    guard.fd = fd;
    flock_retry(fd, LOCK_SH);
    guard.locked = true;

    std::string content;
    char buf[16384];
    while (true) {
        ssize_t n = ::read(fd, buf, sizeof(buf));
        if (n > 0) {
            content.append(buf, static_cast<size_t>(n));
        } else if (n == 0) {
            break;
        } else if (errno == EINTR) {
            continue;
        } else {
            throw TransportError("Failed reading history file: " + file.string(), errno);
        }
    }

    json runs = json::array();
    size_t start = 0;
    while (start < content.size()) {
        size_t nl = content.find('\n', start);
        size_t end = (nl == std::string::npos) ? content.size() : nl;
        std::string_view line(content.data() + start, end - start);
        if (!is_blank(line)) {
            runs.push_back(json::parse(line));
        }
        if (nl == std::string::npos) break;
        start = nl + 1;
    }
    return runs;
}

void native_save_run_cpp(const std::optional<std::string> &history_path, const json &run) {
    check_finite_json(run);
    std::string line = dump_json_ascii_compact(run) + "\n";

    fs::path file = resolve_history_path(history_path);
    if (!file.parent_path().empty()) {
        std::error_code ec;
        fs::create_directories(file.parent_path(), ec);
        if (ec) {
            throw TransportError("Cannot create history directory: " + file.parent_path().string(),
                                 ec.value());
        }
    }

    int fd = ::open(file.c_str(), O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0666);
    if (fd < 0) {
        throw TransportError("Cannot open history file for append: " + file.string(), errno);
    }
    FdGuard guard;
    guard.fd = fd;
    flock_retry(fd, LOCK_EX);
    guard.locked = true;

    size_t written = 0;
    while (written < line.size()) {
        ssize_t n = ::write(fd, line.data() + written, line.size() - written);
        if (n < 0) {
            if (errno == EINTR) continue;
            throw TransportError("Failed writing history file: " + file.string(), errno);
        }
        written += static_cast<size_t>(n);
    }
    if (::fsync(fd) < 0) {
        throw TransportError("fsync failed on history file: " + file.string(), errno);
    }
}

void native_fit_budget_cpp(const std::string &base_url_in, json &body, json &receipt) {
    if (!body.is_object()) throw TransportError("body must be a JSON object");
    if (!receipt.is_object()) throw TransportError("receipt must be a JSON object");
    if (!receipt.contains("requested")) {
        receipt["requested"] = nullptr;
    }
    if (!receipt["requested"].is_null() && !is_pos_int(receipt["requested"])) {
        throw TransportError("A completion ceiling must be a positive integer");
    }

    std::string base_url = base_url_in.empty()
                               ? get_env_default("ANPM_NATIVE_URL", DEFAULT_NATIVE_URL)
                               : base_url_in;
    base_url = strip_trailing_slashes(base_url);

    auto [props, _elapsed_props] =
        native_http_json("GET", base_url, "/props", std::nullopt, 10.0);
    (void)_elapsed_props;
    int64_t size = 0;
    bool valid_size = false;
    if (props.is_object() && props.contains("default_generation_settings") &&
        props["default_generation_settings"].is_object() &&
        props["default_generation_settings"].contains("n_ctx")) {
        const json &n_ctx = props["default_generation_settings"]["n_ctx"];
        if (is_pos_int(n_ctx)) {
            size = n_ctx.get<int64_t>();
            valid_size = true;
        }
    }
    if (!valid_size) {
        throw TransportError("Native server did not report its per-slot context size");
    }

    json options = json::object();
    for (const char *k :
         {"messages", "chat_template_kwargs", "continue_final_message", "add_generation_prompt"}) {
        if (body.contains(k)) options[k] = body[k];
    }
    auto [tmpl, _elapsed_tmpl] =
        native_http_json("POST", base_url, "/apply-template", options, 180.0);
    (void)_elapsed_tmpl;
    if (!tmpl.is_object() || !tmpl.contains("prompt") || !tmpl["prompt"].is_string()) {
        throw TransportError("Native server did not return a formatted prompt");
    }

    json tok_req = {
        {"content", tmpl["prompt"]},
        {"parse_special", true},
        {"add_special", true},
    };
    auto [ids, _elapsed_tok] = native_http_json("POST", base_url, "/tokenize", tok_req, 180.0);
    (void)_elapsed_tok;
    if (!ids.is_object() || !ids.contains("tokens") || !ids["tokens"].is_array() ||
        ids["tokens"].empty()) {
        throw TransportError("Native tokenizer returned no usable prompt positions");
    }

    int64_t prompt_tokens = static_cast<int64_t>(ids["tokens"].size());
    constexpr int64_t reserve = 8;
    int64_t available = size - prompt_tokens - reserve;
    receipt["context_size"] = size;
    receipt["prompt_tokens"] = prompt_tokens;
    receipt["reserve"] = reserve;
    if (available <= 0) {
        throw TransportError("The formatted prompt needs " + std::to_string(prompt_tokens) +
                             " positions in a " + std::to_string(size) + "-position slot");
    }

    int64_t effective = available;
    if (!receipt["requested"].is_null()) {
        effective = std::min(receipt["requested"].get<int64_t>(), available);
    }
    receipt["effective"] = effective;
    body["max_tokens"] = effective;
}

json native_ask_cpp(const json &req, anpm_native_event_cb on_event, void *ctx) {
    if (!req.is_object()) {
        throw TransportError("Request must be a JSON object");
    }
    if (!req.contains("prompt") || !req["prompt"].is_string() ||
        is_blank(req["prompt"].get_ref<const std::string &>())) {
        throw TransportError("A nonempty prompt is required.");
    }
    const std::string prompt = req["prompt"].get<std::string>();

    std::string ns = "default";
    if (req.contains("namespace") && !req["namespace"].is_null()) {
        if (!req["namespace"].is_string()) throw TransportError("namespace must be a string");
        ns = req["namespace"].get<std::string>();
    }
    std::string mode = "control";
    if (req.contains("mode") && !req["mode"].is_null()) {
        if (!req["mode"].is_string()) throw TransportError("mode must be a string");
        mode = req["mode"].get<std::string>();
    }
    std::string base_url;
    if (req.contains("base_url") && !req["base_url"].is_null()) {
        if (!req["base_url"].is_string()) throw TransportError("base_url must be a string");
        base_url = req["base_url"].get<std::string>();
    }
    if (base_url.empty()) {
        base_url = get_env_default("ANPM_NATIVE_URL", DEFAULT_NATIVE_URL);
    }
    base_url = strip_trailing_slashes(base_url);

    bool save = true;
    if (req.contains("save") && !req["save"].is_null()) {
        if (!req["save"].is_boolean()) throw TransportError("save must be a boolean");
        save = req["save"].get<bool>();
    }
    bool pieces = true;
    if (req.contains("pieces") && !req["pieces"].is_null()) {
        if (!req["pieces"].is_boolean()) throw TransportError("pieces must be a boolean");
        pieces = req["pieces"].get<bool>();
    }
    bool fit_context = false;
    if (req.contains("fit_context") && !req["fit_context"].is_null()) {
        if (!req["fit_context"].is_boolean()) throw TransportError("fit_context must be a boolean");
        fit_context = req["fit_context"].get<bool>();
    }

    json max_tokens_val = 256;
    if (req.contains("max_tokens")) {
        if (req["max_tokens"].is_null()) {
            max_tokens_val = nullptr;
        } else if (req["max_tokens"].is_number_integer() && !req["max_tokens"].is_boolean()) {
            max_tokens_val = req["max_tokens"];
        } else {
            throw TransportError("max_tokens must be an integer or null");
        }
    }

    json messages;
    if (req.contains("messages") && !req["messages"].is_null()) {
        if (!req["messages"].is_array()) throw TransportError("messages must be an array");
        messages = req["messages"];
    } else {
        messages = json::array({json{{"role", "user"}, {"content", prompt}}});
    }

    std::optional<std::string> prefix;
    if (req.contains("assistant_prefix") && !req["assistant_prefix"].is_null()) {
        if (!req["assistant_prefix"].is_string() ||
            req["assistant_prefix"].get_ref<const std::string &>().empty()) {
            throw TransportError("Expected a nonempty assistant prefix");
        }
        prefix = req["assistant_prefix"].get<std::string>();
    }

    std::optional<std::string> events_override;
    if (req.contains("events_path") && !req["events_path"].is_null()) {
        if (!req["events_path"].is_string()) throw TransportError("events_path must be a string");
        events_override = req["events_path"].get<std::string>();
    }
    std::optional<std::string> history_override;
    if (req.contains("history_path") && !req["history_path"].is_null()) {
        if (!req["history_path"].is_string()) throw TransportError("history_path must be a string");
        history_override = req["history_path"].get<std::string>();
    }

    std::string request_id = random_uuid4_hex();
    std::string created_at = iso_local_now_ms();

    json body = {
        {"model", INKLING_ALIAS},
        {"messages", messages},
        {"temperature", 0},
        {"seed", 42},
        {"max_tokens", max_tokens_val},
        {"cache_prompt", false},
        {"stream", false},
        {"verbose", true},
        {"return_tokens", true},
        {"anpm_mode", mode},
        {"anpm_namespace", ns},
        {"anpm_request_id", request_id},
    };

    if (prefix.has_value()) {
        body["messages"].push_back(json{{"role", "assistant"}, {"content", *prefix}});
        body["continue_final_message"] = "content";
        body["add_generation_prompt"] = false;
        body["echo"] = false;
    }
    if (req.contains("output_grammar") && !req["output_grammar"].is_null()) {
        if (!req["output_grammar"].is_string()) {
            throw TransportError("output_grammar must be a string");
        }
        body["grammar"] = req["output_grammar"];
    }
    if (req.contains("chat_kwargs") && !req["chat_kwargs"].is_null()) {
        body["chat_template_kwargs"] = req["chat_kwargs"];
    }

    std::optional<json> budget_receipt;
    if (req.contains("budget_ceiling")) {
        const json &c = req["budget_ceiling"];
        if (!c.is_null() && !is_pos_int(c)) {
            throw TransportError("A completion ceiling must be a positive integer");
        }
        budget_receipt = json{{"requested", c}};
    } else if (fit_context || max_tokens_val.is_null()) {
        budget_receipt = json{{"requested", max_tokens_val}};
    }

    if (budget_receipt.has_value()) {
        native_fit_budget_cpp(base_url, body, *budget_receipt);
    }

    json response;
    double elapsed = 0.0;

    if (on_event != nullptr) {
        fs::path journal = resolve_events_path(events_override);
        off_t offset = 0;
        {
            struct stat st {};
            if (::stat(journal.c_str(), &st) == 0 && st.st_size > 0) {
                offset = st.st_size;
            }
        }
        std::string pending;

        auto drain = [&]() {
            int fd = ::open(journal.c_str(), O_RDONLY | O_CLOEXEC);
            if (fd < 0) return;
            FdGuard g;
            g.fd = fd;
            if (::lseek(fd, offset, SEEK_SET) < 0) return;
            std::string chunk;
            char buf[8192];
            while (true) {
                ssize_t n = ::read(fd, buf, sizeof(buf));
                if (n > 0) {
                    chunk.append(buf, static_cast<size_t>(n));
                    offset += n;
                } else if (n == 0) {
                    break;
                } else if (errno == EINTR) {
                    continue;
                } else {
                    break;
                }
            }
            if (chunk.empty()) return;
            pending.append(chunk);
            size_t start = 0;
            while (true) {
                size_t nl = pending.find('\n', start);
                if (nl == std::string::npos) {
                    pending.erase(0, start);
                    break;
                }
                std::string line = pending.substr(start, nl - start);
                start = nl + 1;
                if (is_blank(line)) continue;
                try {
                    json ev = json::parse(line);
                    if (ev.is_object() && ev.contains("request_id") &&
                        ev["request_id"].is_string() &&
                        ev["request_id"].get_ref<const std::string &>() == request_id) {
                        std::string serialized = ev.dump();
                        on_event(ctx, serialized.c_str());
                    }
                } catch (...) {
                    // Propagate invalid journal JSON matching Python json.loads(line)
                    throw;
                }
            }
        };

        std::atomic<bool> done{false};
        std::exception_ptr worker_exc = nullptr;
        std::pair<json, double> worker_res;

        std::thread worker([&]() {
            try {
                worker_res = native_http_json("POST", base_url, "/v1/chat/completions", body, 180.0);
            } catch (...) {
                worker_exc = std::current_exception();
            }
            done.store(true, std::memory_order_release);
        });

        std::exception_ptr drain_exc = nullptr;
        try {
            while (!done.load(std::memory_order_acquire)) {
                drain();
                std::this_thread::sleep_for(std::chrono::milliseconds(16));
            }
            worker.join();
            drain();
        } catch (...) {
            drain_exc = std::current_exception();
            if (worker.joinable()) worker.join();
        }
        if (worker_exc) std::rethrow_exception(worker_exc);
        if (drain_exc) std::rethrow_exception(drain_exc);
        response = std::move(worker_res.first);
        elapsed = worker_res.second;
    } else {
        auto res = native_http_json("POST", base_url, "/v1/chat/completions", body, 180.0);
        response = std::move(res.first);
        elapsed = res.second;
    }

    if (!response.is_object()) {
        throw TransportError("Native server returned a non-object response");
    }
    json trace = (response.contains("__verbose") && response["__verbose"].is_object())
                     ? response["__verbose"]
                     : json::object();
    json metadata = response.contains("anpm")
                        ? response["anpm"]
                        : (trace.contains("anpm") ? trace["anpm"] : json(nullptr));
    if (!metadata.is_object() || !metadata.contains("request_id") ||
        !metadata["request_id"].is_string() ||
        metadata["request_id"].get_ref<const std::string &>() != request_id) {
        throw TransportError("The response did not identify this request in the native ANPM engine.");
    }
    if (!metadata.contains("route") || !metadata["route"].is_string()) {
        throw TransportError("Unexpected native route");
    }
    const std::string route = metadata["route"].get<std::string>();
    if ((route != "inkling" && route != "anpm") || (mode == "control" && route != "inkling")) {
        throw TransportError("Unexpected native route '" + route + "'");
    }

    if (!trace.contains("tokens") || !trace["tokens"].is_array()) {
        throw TransportError("The server did not return a raw token sequence.");
    }
    const json &ids = trace["tokens"];
    for (const auto &tok : ids) {
        if (!is_nonneg_int(tok)) {
            throw TransportError("The server did not return a raw token sequence.");
        }
    }

    if (!metadata.contains("prompt_ids") || !metadata["prompt_ids"].is_array() ||
        metadata["prompt_ids"].empty()) {
        throw TransportError("The native server did not return the exact prompt IDs.");
    }
    const size_t prompt_len = metadata["prompt_ids"].size();

    json tokens = json::array();
    for (size_t i = 0; i < ids.size(); ++i) {
        tokens.push_back(json{
            {"token_id", ids[i]},
            {"position", static_cast<int64_t>(prompt_len + i)},
        });
    }

    if (pieces && !ids.empty()) {
        auto [labels, _el] = native_http_json(
            "POST", base_url, "/tokenize", json{{"content", ids}, {"with_pieces", true}}, 180.0);
        (void)_el;
        if (!labels.is_object() || !labels.contains("tokens") || !labels["tokens"].is_array()) {
            throw TransportError("Native tokenizer did not return piece labels.");
        }
        const json &rows = labels["tokens"];
        if (rows.size() != ids.size()) {
            throw TransportError("Vocabulary IDs changed during lookup.");
        }
        for (size_t i = 0; i < rows.size(); ++i) {
            if (!rows[i].is_object() || !rows[i].contains("id") || rows[i]["id"] != ids[i]) {
                throw TransportError("Vocabulary IDs changed during lookup.");
            }
            if (rows[i].contains("piece") && rows[i]["piece"].is_string()) {
                tokens[i]["piece"] = rows[i]["piece"];
            }
        }
    }

    if (!response.contains("choices") || !response["choices"].is_array() ||
        response["choices"].empty() || !response["choices"][0].is_object() ||
        !response["choices"][0].contains("message") ||
        !response["choices"][0]["message"].is_object() ||
        !response["choices"][0]["message"].contains("content")) {
        throw TransportError("Native server response missing completion message content");
    }
    if (!trace.contains("stop_type")) {
        throw TransportError("Native server response missing stop_type");
    }
    for (const char *k : {"prompt_rows", "decode_rows", "before", "after", "lookup_us", "record_us"}) {
        if (!metadata.contains(k)) {
            throw TransportError(std::string("Native metadata missing required key: ") + k);
        }
    }

    json engine_timings = trace.contains("timings")
                              ? trace["timings"]
                              : (response.contains("timings") ? response["timings"] : json(nullptr));

    json run = {
        {"id", request_id},
        {"created_at", created_at},
        {"namespace", ns},
        {"mode", mode},
        {"prompt", prompt},
        {"rendered_prompt", trace.contains("prompt") ? trace["prompt"] : json(nullptr)},
        {"answer", response["choices"][0]["message"]["content"]},
        {"finish_reason", trace["stop_type"]},
        {"route", route},
        {"elapsed_ms", elapsed},
        {"tokens", tokens},
        {"native", metadata},
        {"response_model", response.contains("model") ? response["model"] : json(nullptr)},
        {"engine_timings", engine_timings},
        {"prompt_rows", metadata["prompt_rows"]},
        {"decode_rows", metadata["decode_rows"]},
        {"before", metadata["before"]},
        {"after", metadata["after"]},
        {"lookup_us", metadata["lookup_us"]},
        {"record_us", metadata["record_us"]},
    };

    if (budget_receipt.has_value()) {
        json sampled = static_cast<int64_t>(ids.size());
        if (engine_timings.is_object() && engine_timings.contains("predicted_n")) {
            sampled = engine_timings["predicted_n"];
        }
        (*budget_receipt)["sampled"] = sampled;
        run["token_budget"] = *budget_receipt;
    }

    if (prefix.has_value()) {
        run["assistant_prefix"] = *prefix;
        run["completion_suffix"] = run["answer"];
        std::string suffix_str =
            run["completion_suffix"].is_string() ? run["completion_suffix"].get<std::string>() : "";
        run["answer"] = *prefix + suffix_str;
    }

    if (save) {
        native_save_run_cpp(history_override, run);
    }
    return run;
}

} // namespace anpm::transport_detail

using namespace anpm::transport_detail;

extern "C" {

int anpm_native_load_runs(const char *history_path, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!json_out) throw TransportError("Null output pointer");
        std::optional<std::string> hp;
        if (history_path && history_path[0] != '\0') hp = std::string(history_path);
        json runs = native_load_runs_cpp(hp);
        *json_out = dup_string(runs.dump(-1, ' ', false, json::error_handler_t::strict));
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_native_save_run(const char *history_path, const char *run_json) {
    clear_error();
    try {
        if (!run_json) throw TransportError("Null run_json");
        json run = json::parse(run_json);
        std::optional<std::string> hp;
        if (history_path && history_path[0] != '\0') hp = std::string(history_path);
        native_save_run_cpp(hp, run);
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_native_fit_budget(const char *base_url, const char *body_json,
                           const char *receipt_json, char **body_out,
                           char **receipt_out) {
    clear_error();
    if (body_out) *body_out = nullptr;
    if (receipt_out) *receipt_out = nullptr;
    try {
        if (!body_json) throw TransportError("Null body_json");
        json body = json::parse(body_json);
        json receipt = (receipt_json && receipt_json[0] != '\0')
                           ? json::parse(receipt_json)
                           : json{{"requested", nullptr}};
        std::string url = (base_url && base_url[0] != '\0') ? std::string(base_url) : "";
        native_fit_budget_cpp(url, body, receipt);
        if (body_out) {
            *body_out = dup_string(body.dump(-1, ' ', false, json::error_handler_t::strict));
        }
        if (receipt_out) {
            *receipt_out = dup_string(receipt.dump(-1, ' ', false, json::error_handler_t::strict));
        }
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_native_ask(const char *req_json, anpm_native_event_cb on_event, void *ctx,
                    char **run_json_out) {
    clear_error();
    if (run_json_out) *run_json_out = nullptr;
    try {
        if (!req_json || !run_json_out) throw TransportError("Null argument to anpm_native_ask");
        json req = json::parse(req_json);
        json run = native_ask_cpp(req, on_event, ctx);
        *run_json_out = dup_string(run.dump(-1, ' ', false, json::error_handler_t::strict));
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
