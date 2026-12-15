#include "transport_internal.hpp"

#include <fcntl.h>
#include <sys/file.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <filesystem>
#include <string>

namespace anpm::transport_detail {

namespace fs = std::filesystem;

namespace {

constexpr const char *kRouterJournalFolder = "router-teaching-v1";

struct MailLockGuard {
    int fd = -1;
    ~MailLockGuard() {
        if (fd >= 0) {
            ::flock(fd, LOCK_UN);
            ::close(fd);
        }
    }
};

std::string router_teaching_mode(const fs::path &store_resolved) {
    std::string mode = get_env_default("ANPM_ROUTER_TEACHING", "auto");
    if (mode != "auto" && mode != "on" && mode != "off" && mode != "manual") {
        throw TransportError("Unknown router teaching mode");
    }
    if (mode == "auto") {
        auto ckpt = get_env_opt("ANPM_CHECKPOINT_DIR");
        fs::path personal = ckpt ? fs::path(*ckpt) : (default_state_dir() / "pathways");
        fs::path personal_resolved = resolve_path_like_python(personal);
        mode = (store_resolved == personal_resolved) ? "on" : "off";
    }
    return mode;
}

std::string finish_reason_display(const json &native) {
    if (!native.contains("finish_reason")) return "unknown";
    const json &fr = native["finish_reason"];
    if (fr.is_null()) return "unknown";
    if (fr.is_boolean()) return fr.get<bool>() ? "True" : "unknown";
    if (fr.is_string()) {
        const std::string &s = fr.get_ref<const std::string &>();
        return s.empty() ? "unknown" : utf8_truncate_codepoints(s, 80);
    }
    if (fr.is_number_integer() && fr.get<int64_t>() == 0) return "unknown";
    if (fr.is_number_unsigned() && fr.get<uint64_t>() == 0) return "unknown";
    if (fr.is_number_float() && fr.get<double>() == 0.0) return "unknown";
    if ((fr.is_array() || fr.is_object()) && fr.empty()) return "unknown";
    return utf8_truncate_codepoints(fr.dump(), 80);
}

std::optional<std::string> completion_issue_cpp(const json &native) {
    if (!native.is_object() || native.empty()) {
        return "The ordinary teacher returned no usable receipt.";
    }
    bool route_ok = native.contains("route") && native["route"].is_string() &&
                    (native["route"].get_ref<const std::string &>() == "inkling" ||
                     native["route"].get_ref<const std::string &>() == "teacher");
    bool id_ok = native.contains("id") && native["id"].is_string() &&
                 !is_blank(native["id"].get_ref<const std::string &>());
    if (!route_ok || !id_ok) {
        return "The ordinary teacher receipt has no confirmed request identity.";
    }
    if (!native.contains("finish_reason") || !native["finish_reason"].is_string() ||
        native["finish_reason"].get_ref<const std::string &>() != "eos") {
        return "The teacher stopped before completion (" + finish_reason_display(native) + ").";
    }
    if (!native.contains("answer") || !native["answer"].is_string() ||
        is_blank(native["answer"].get_ref<const std::string &>())) {
        return "The ordinary teacher completed with an empty visible answer.";
    }
    if (!valid_meter_cpp(native)) {
        return "The ordinary teacher receipt has invalid position counts.";
    }
    return std::nullopt;
}

} // namespace

} // namespace anpm::transport_detail

using namespace anpm::transport_detail;

extern "C" {

int anpm_unanswered_completion_issue(const char *native_json, char **issue_out) {
    clear_error();
    if (issue_out) *issue_out = nullptr;
    try {
        if (!native_json || !issue_out) {
            throw TransportError("Null argument to anpm_unanswered_completion_issue");
        }
        json native = json::parse(native_json);
        auto issue = completion_issue_cpp(native);
        if (!issue.has_value()) {
            *issue_out = nullptr;
            return 0;
        }
        *issue_out = dup_string(*issue);
        return 1;
    } catch (const TransportError &e) {
        set_error(e.what(), e.err_no);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_unanswered_enqueue(const char *store_path, const char *req_json,
                            char **resp_json_out) {
    clear_error();
    if (resp_json_out) *resp_json_out = nullptr;
    try {
        if (!store_path || store_path[0] == '\0' || !req_json || !resp_json_out) {
            throw TransportError("Null or empty argument to anpm_unanswered_enqueue");
        }
        fs::path store_resolved = resolve_path_like_python(fs::path(store_path));
        std::string mode = router_teaching_mode(store_resolved);
        if (mode == "off") {
            *resp_json_out = dup_string("{\"decision\":\"disabled\"}");
            return 1;
        }

        json req = json::parse(req_json);
        if (!req.is_object()) {
            throw TransportError("Request must be a JSON object");
        }

        std::string kind = "request";
        if (req.contains("kind") && !req["kind"].is_null()) {
            if (!req["kind"].is_string()) {
                throw TransportError("Unknown fallback diagnostic kind");
            }
            kind = req["kind"].get<std::string>();
        }
        if (kind != "request" && kind != "scene") {
            throw TransportError("Unknown fallback diagnostic kind");
        }

        if (!req.contains("request_id") || !req["request_id"].is_string()) {
            throw TransportError("Expected the original request identifier");
        }
        const std::string request_id = req["request_id"].get<std::string>();
        size_t id_len = utf8_codepoint_count(trim_ws(request_id));
        if (id_len == 0 || id_len > 256) {
            throw TransportError("Expected the original request identifier");
        }

        if (!req.contains("prompt") || !req["prompt"].is_string() ||
            is_blank(req["prompt"].get_ref<const std::string &>())) {
            throw TransportError("Missing original request");
        }
        const std::string prompt = req["prompt"].get<std::string>();

        bool image_present = false;
        if (req.contains("image_present") && !req["image_present"].is_null()) {
            if (req["image_present"].is_boolean()) {
                image_present = req["image_present"].get<bool>();
            } else {
                throw TransportError("image_present must be a boolean");
            }
        }

        std::string reason = "No complete teacher evidence.";
        if (req.contains("reason") && !req["reason"].is_null()) {
            if (req["reason"].is_string()) {
                const std::string &r = req["reason"].get_ref<const std::string &>();
                if (!r.empty()) reason = utf8_truncate_codepoints(r, 1000);
            } else {
                std::string dumped = req["reason"].dump();
                if (!dumped.empty()) reason = utf8_truncate_codepoints(dumped, 1000);
            }
        }

        std::string key_input;
        key_input.reserve(12 + kind.size() + request_id.size());
        key_input.append("unanswered", 10);
        key_input.push_back('\0');
        key_input.append(kind);
        key_input.push_back('\0');
        key_input.append(request_id);
        std::string key = sha256_hex(key_input.data(), key_input.size());

        fs::path root = store_resolved / kRouterJournalFolder;
        ensure_dir_synced(root);

        fs::path lock_path = root / "mail.lock";
        int lock_fd = ::open(lock_path.c_str(), O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0666);
        if (lock_fd < 0) {
            throw TransportError("Cannot open router mailbox lock: " + lock_path.string(), errno);
        }
        MailLockGuard lock_guard{lock_fd};
        while (::flock(lock_fd, LOCK_EX) < 0) {
            if (errno == EINTR) continue;
            throw TransportError("Cannot lock router mailbox: " + lock_path.string(), errno);
        }

        fs::path target = root / "unanswered" / (key + ".json");
        std::error_code ec;
        bool duplicate = fs::exists(target, ec);
        if (!duplicate) {
            ensure_dir_synced(target.parent_path());
            double created_at =
                std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch())
                    .count();
            json record = {
                {"id", key},
                {"kind", kind},
                {"request_id", request_id},
                {"prompt", prompt},
                {"image_present", image_present},
                {"decision", "unanswered"},
                {"reason", reason},
                {"created_at", created_at},
            };
            save_report_atomic(target, record, true);
        }

        json resp = {
            {"id", key},
            {"work_id", key},
            {"decision", duplicate ? "duplicate" : "unanswered"},
        };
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
