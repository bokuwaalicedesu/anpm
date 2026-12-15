#include "sleep_internal.hpp"

#include <algorithm>
#include <atomic>
#include <cctype>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <map>
#include <mutex>
#include <poll.h>
#include <regex>
#include <set>
#include <sys/file.h>
#include <sys/stat.h>
#include <thread>
#include <unistd.h>

namespace anpm::sleep_detail {

namespace {

constexpr double kPollSec = 0.5;
constexpr double kBatchDelaySec = 0.08;

json default_policy() {
    return {
        {"mode", "automatic"},
        {"min_changes", 8},
        {"idle_seconds", 60},
        {"window_start", ""},
        {"window_end", ""},
        {"timezone", "Asia/Tokyo"},
    };
}

json initial_state() {
    return {
        {"policy", default_policy()},
        {"pending", json::object()},
        {"recent", json::array()},
        {"running", nullptr},
        {"manual", false},
        {"changed_at", 0},
        {"retry_at", 0},
        {"failures", 0},
        {"last_error", ""},
        {"last_result", json::object()},
        {"completed_cycles", 0},
    };
}

const std::chrono::time_zone *resolve_timezone(const std::string &tz) {
    if (tz.empty()) throw std::invalid_argument("Choose an IANA timezone, e.g. Asia/Tokyo");
    try {
        return std::chrono::locate_zone(tz);
    } catch (const std::exception &) {
        throw std::invalid_argument("Choose an IANA timezone, e.g. Asia/Tokyo");
    }
}

json validate_policy(const json &values) {
    static const std::set<std::string> kKeys = {
        "mode", "min_changes", "idle_seconds", "window_start", "window_end", "timezone",
    };
    if (!values.is_object() || values.size() != kKeys.size())
        throw std::invalid_argument("Unknown sleep policy field");
    for (const auto &k : kKeys) {
        if (!values.contains(k)) throw std::invalid_argument("Unknown sleep policy field");
    }
    if (!values["mode"].is_string() ||
        (values["mode"] != "automatic" && values["mode"] != "manual")) {
        throw std::invalid_argument("Choose automatic or manual sleep");
    }
    if (!is_strict_int(values["min_changes"]) || values["min_changes"].get<int64_t>() < 1)
        throw std::invalid_argument("Minimum changes must be a positive integer");
    if (!is_strict_number(values["idle_seconds"]) ||
        !std::isfinite(values["idle_seconds"].get<double>()) ||
        values["idle_seconds"].get<double>() < 0.0) {
        throw std::invalid_argument("Idle seconds must be finite and nonnegative");
    }
    if (!values["window_start"].is_string() || !values["window_end"].is_string())
        throw std::invalid_argument("Use blank strings to disable the daily window");
    std::string start = values["window_start"].get<std::string>();
    std::string end = values["window_end"].get<std::string>();
    if (!start.empty() || !end.empty()) {
        static const std::regex kTimeRe(R"(^(?:[01]\d|2[0-3]):[0-5]\d$)");
        if (!std::regex_match(start, kTimeRe) || !std::regex_match(end, kTimeRe) || start == end)
            throw std::invalid_argument("Choose two different daily window times in HH:MM");
    }
    if (!values["timezone"].is_string())
        throw std::invalid_argument("Choose an IANA timezone, e.g. Asia/Tokyo");
    (void)resolve_timezone(values["timezone"].get<std::string>());
    return values;
}

bool in_window(const json &cfg, double now_epoch) {
    std::string start = cfg.at("window_start").get<std::string>();
    std::string end = cfg.at("window_end").get<std::string>();
    if (start.empty()) return true;
    const auto *tz = resolve_timezone(cfg.at("timezone").get<std::string>());
    auto tp = std::chrono::system_clock::time_point(
        std::chrono::seconds(static_cast<int64_t>(std::floor(now_epoch))));
    auto zt = std::chrono::zoned_time{tz, tp};
    auto local_tp = zt.get_local_time();
    auto dp = std::chrono::floor<std::chrono::days>(local_tp);
    std::chrono::hh_mm_ss hms{local_tp - dp};
    char buf[16];
    std::snprintf(buf, sizeof(buf), "%02d:%02d",
                  static_cast<int>(hms.hours().count()),
                  static_cast<int>(hms.minutes().count()));
    std::string local_hhmm(buf);
    return (start < end) ? (start <= local_hhmm && local_hhmm < end)
                         : (local_hhmm >= start || local_hhmm < end);
}

json read_state_file(const fs::path &folder) {
    fs::path sp = folder / "state.json";
    std::error_code ec;
    if (!fs::exists(sp, ec)) return initial_state();
    Bytes raw = read_entire_file(sp);
    json state = json::parse(raw.begin(), raw.end());
    if (state.contains("observed") && fs::exists(folder / "sources.json", ec))
        state.erase("observed");
    return state;
}

void write_json_atomic(const fs::path &file, const json &data) {
    atomic_write_file(file, canonical_json(data));
}

std::optional<json> file_version(const fs::path &p) {
    struct stat st {};
    if (::stat(p.c_str(), &st) != 0) return std::nullopt;
    int64_t ctime_ns = static_cast<int64_t>(st.st_ctim.tv_sec) * 1000000000LL +
                       static_cast<int64_t>(st.st_ctim.tv_nsec);
    return json::array({static_cast<int64_t>(st.st_ino), ctime_ns,
                        static_cast<int64_t>(st.st_size)});
}

bool is_commit_source(const std::string &name) {
    auto ends_bin = name.size() >= 4 && name.compare(name.size() - 4, 4, ".bin") == 0;
    if (!ends_bin) return true;
    return !(name.rfind("public-binding/", 0) == 0 ||
             name.rfind("offer-scope/", 0) == 0 ||
             name.rfind("retail-context/", 0) == 0);
}

json collect_sources(const fs::path &store_path, const CheckFn &check = nullptr) {
    json result = json::object();
    auto files = source_files_cpp(store_path);
    for (size_t i = 0; i < files.size(); ++i) {
        if (check && (i % 128 == 0)) check();
        std::string name = fs::relative(files[i], store_path).generic_string();
        if (is_commit_source(name)) {
            if (auto ver = file_version(files[i])) result[name] = std::move(*ver);
        }
    }
    std::vector<fs::path> extra;
    extra.push_back(store_path / "explanations-v1" / "state.bin");
    std::error_code ec;
    fs::path claims = store_path / "teaching-v1" / "claims";
    if (fs::is_directory(claims, ec)) {
        for (const auto &entry : fs::directory_iterator(claims, ec)) {
            if (entry.is_directory(ec)) extra.push_back(entry.path() / "index.bin");
        }
    }
    for (size_t i = 0; i < extra.size(); ++i) {
        if (check && (i % 128 == 0)) check();
        if (auto ver = file_version(extra[i])) {
            result[fs::relative(extra[i], store_path).generic_string()] = std::move(*ver);
        }
    }
    return result;
}

std::string event_hash_id(const json &obj) {
    return to_hex(sha256_sv(obj.dump()));
}

bool add_event(json &s, const std::string &key, const std::string &reason) {
    for (const auto &r : s.at("recent")) {
        if (r.is_string() && r.get_ref<const std::string &>() == key) return false;
    }
    if (s.at("pending").contains(key)) return false;
    if (s.at("running").is_object() && s["running"].at("events").contains(key)) return false;
    s["pending"][key] = reason;
    s["changed_at"] = wall_epoch_sec();
    return true;
}

std::optional<json> reconcile_sources(const fs::path &store_path, json &s,
                                      const CheckFn &check = nullptr) {
    json current = collect_sources(store_path, check);
    fs::path sources_path = store_path / kAutoSleepDirectory / "sources.json";
    std::error_code ec;
    std::optional<json> saved;
    bool migrating = false;
    if (fs::exists(sources_path, ec)) {
        Bytes raw = read_entire_file(sources_path);
        saved = json::parse(raw.begin(), raw.end());
    } else {
        if (s.contains("observed")) {
            saved = s["observed"];
            s.erase("observed");
        }
        migrating = true;
    }
    std::optional<json> old;
    if (saved && saved->is_object()) {
        json filtered = json::object();
        for (auto it = saved->begin(); it != saved->end(); ++it) {
            if (is_commit_source(it.key())) filtered[it.key()] = it.value();
        }
        old = std::move(filtered);
    }
    if (old && current == *old) {
        return migrating ? std::optional<json>(std::move(current)) : std::nullopt;
    }
    if (old) {
        std::set<std::string> names;
        for (auto it = old->begin(); it != old->end(); ++it) names.insert(it.key());
        for (auto it = current.begin(); it != current.end(); ++it) names.insert(it.key());
        for (const auto &name : names) {
            json ov = old->contains(name) ? (*old)[name] : json(nullptr);
            json cv = current.contains(name) ? current[name] : json(nullptr);
            if (ov != cv) {
                add_event(s, event_hash_id(json::array({name, cv})),
                          "Recovered checkpoint change: " + name);
            }
        }
    }
    return current;
}

void save_state(const fs::path &folder, const json &s, const std::optional<json> &manifest) {
    write_json_atomic(folder / "state.json", s);
    if (manifest) write_json_atomic(folder / "sources.json", *manifest);
}

size_t pending_count(const json &s) {
    size_t n = s.at("pending").size();
    if (s.at("running").is_object()) n += s["running"].at("events").size();
    return n;
}

bool is_manual_pending(const json &s) {
    return s.value("manual", false) ||
           (s.at("running").is_object() && s["running"].value("manual", false));
}

bool should_watch(const json &s) {
    if (s.value("paused", false)) return false;
    if (is_manual_pending(s)) return true;
    const auto &pol = s.at("policy");
    if (pol.at("mode") == "automatic") {
        return s.at("running").is_object() ||
               s.at("pending").size() >= pol.at("min_changes").get<size_t>();
    }
    return false;
}

std::string compute_phase(const fs::path &store_path, const json &s,
                          std::optional<double> now_opt = std::nullopt,
                          std::optional<ForegroundState> fg_opt = std::nullopt) {
    if (s.value("paused", false)) return "paused";
    double now = now_opt ? *now_opt : wall_epoch_sec();
    bool manual = is_manual_pending(s);
    const auto &cfg = s.at("policy");
    if (!manual) {
        if (cfg.at("mode") == "manual") return "manual";
        if (pending_count(s) < cfg.at("min_changes").get<size_t>() && !s.at("running").is_object())
            return "waiting for changes";
    }
    if (s.at("retry_at").get<double>() > now) return "retry scheduled";
    if (!manual && !in_window(cfg, now)) return "outside window";
    if (inhibited_cpp(store_path)) return "foreground monitor unavailable";
    ForegroundState fg = fg_opt ? *fg_opt : foreground_status_cpp(store_path);
    if (fg.busy) return "foreground active";
    double idle_since_change = now - s.at("changed_at").get<double>();
    double idle_since_fg = monotonic_sec() - static_cast<double>(fg.latest_ns) / 1e9;
    if (!manual && std::min(idle_since_change, idle_since_fg) < cfg.at("idle_seconds").get<double>())
        return "waiting for idle";
    return "ready";
}

void wake_worker_fifo(const fs::path &store_path) {
    fs::path fifo = volatile_dir_cpp(store_path) / "wake.fifo";
    int fd = ::open(fifo.c_str(), O_WRONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return;
    char ch = 'w';
    ssize_t wn = ::write(fd, &ch, 1);
    (void)wn;
    ::close(fd);
}

double apply_backoff(json &s) {
    int fails = s.value("failures", 0) + 1;
    s["failures"] = fails;
    int shift = std::min(fails - 1, 7);
    double delay = std::min(3600.0, 30.0 * static_cast<double>(1 << shift));
    s["retry_at"] = wall_epoch_sec() + delay;
    return delay;
}

void finish_job(const fs::path &folder, json &s, const json &result, const fs::path &receipt) {
    const auto &job = s.at("running");
    json recent = s.at("recent");
    for (auto it = job.at("events").begin(); it != job.at("events").end(); ++it)
        recent.push_back(it.key());
    if (recent.size() > 1024) {
        json trimmed = json::array();
        for (size_t i = recent.size() - 1024; i < recent.size(); ++i) trimmed.push_back(recent[i]);
        recent = std::move(trimmed);
    }
    s["recent"] = std::move(recent);
    s["completed_cycles"] = s.value("completed_cycles", 0) + 1;

    json last_res = json::object();
    for (auto it = result.begin(); it != result.end(); ++it) {
        if (it.key() != "candidates") last_res[it.key()] = it.value();
    }
    if (result.contains("component_consolidation") && result["component_consolidation"].is_object()) {
        const auto &comp = result["component_consolidation"];
        json summary = json::object();
        for (auto it = comp.begin(); it != comp.end(); ++it) {
            if (it.key() != "candidates") summary[it.key()] = it.value();
        }
        json stripped = json::array();
        if (comp.contains("candidates") && comp["candidates"].is_array()) {
            for (const auto &row : comp["candidates"]) {
                json r = json::object();
                for (auto it = row.begin(); it != row.end(); ++it) {
                    if (it.key() != "program" && it.key() != "samples_us" &&
                        it.key() != "confirmation") {
                        r[it.key()] = it.value();
                    }
                }
                stripped.push_back(std::move(r));
            }
        }
        summary["candidates"] = std::move(stripped);
        last_res["component_consolidation"] = std::move(summary);

        if (comp.value("published", false) && comp.contains("checkpoint_sha256") &&
            comp["checkpoint_sha256"].is_string()) {
            std::string name = comp.at("contract_id").get<std::string>() + ".apm";
            fs::path target = folder.parent_path() / name;
            auto ver = file_version(target);
            if (ver) {
                Bytes cur = read_entire_file(target);
                if (to_hex(sha256_bytes(cur.data(), cur.size())) ==
                        comp["checkpoint_sha256"].get<std::string>() &&
                    file_version(target) == ver) {
                    fs::path manifest = folder / "sources.json";
                    std::error_code ec;
                    json sources = fs::is_regular_file(manifest, ec)
                                       ? json::parse(read_entire_file(manifest))
                                       : json::object();
                    sources[name] = *ver;
                    s["pending"].erase(event_hash_id(json::array({name, *ver})));
                    write_json_atomic(manifest, sources);
                }
            }
        }
    }

    last_res["receipt"] = receipt.string();
    last_res["completed_at"] = wall_epoch_sec();
    last_res["changes"] = job.at("events").size();
    last_res["trigger"] = job.value("manual", false) ? "manual" : "automatic";
    s["last_result"] = std::move(last_res);
    s["running"] = nullptr;
    s["last_error"] = "";
    s["retry_at"] = 0;
    s["failures"] = 0;
    write_json_atomic(folder / "state.json", s);

    fs::path prep = receipt;
    prep.replace_extension(".preparing");
    std::error_code ec;
    fs::remove(prep, ec);
}

json execute_cycle_for_worker(const fs::path &store_path, uint64_t activity_at_start) {
    auto check = [&]() {
        ForegroundState fg = foreground_status_cpp(store_path);
        if (inhibited_cpp(store_path) || fg.busy || fg.latest_ns > activity_at_start)
            throw ForegroundPriorityError("A foreground request took priority");
        require_ram_headroom_cpp();
    };
    check();
    fs::path folder = store_path / kAutoSleepDirectory;
    json job;
    {
        ensure_dir_synced(folder);
        FileLock lk(folder / "state.lock", true, true);
        json s = read_state_file(folder);
        auto manifest = reconcile_sources(store_path, s, check);
        if (manifest) save_state(folder, s, manifest);
        job = s.at("running");
    }
    json opts = json::object();
    if (job.is_object() && job.contains("id") && job["id"].is_string()) {
        opts["component_journal"] =
            (folder / "runs" / (job["id"].get<std::string>() + ".preparing")).string();
    }
    return run_cycle_cpp(store_path, opts, check);
}

/* ============================================================================
 * Notification Coalescing & Managed Worker Registry
 * ============================================================================ */

struct NotifyQueue {
    pid_t pid = 0;
    uint64_t sent = 0;
    uint64_t done = 0;
    uint64_t urgent = 0;
    bool active = false;
    bool stopping = false;
    std::map<std::string, std::string> events;
    std::string error;
    std::thread thread;
};

struct WorkerSlot {
    std::atomic<bool> stop{false};
    std::atomic<bool> finished{false};
    std::thread thread;
};

struct AutoSleepRuntime {
    std::mutex notify_mu;
    std::condition_variable notify_cv;
    std::map<fs::path, std::shared_ptr<NotifyQueue>> queues;

    std::mutex worker_mu;
    std::map<fs::path, std::shared_ptr<WorkerSlot>> workers;

    void wait_for_wake(int fifo_fd, double delay_sec, const std::atomic<bool> &stop) {
        double end = monotonic_sec() + delay_sec;
        while (!stop.load(std::memory_order_acquire)) {
            double rem = end - monotonic_sec();
            if (rem <= 0.0) break;
            int ms = static_cast<int>(std::min(rem, 0.1) * 1000.0);
            if (ms < 1) ms = 1;
            if (fifo_fd >= 0) {
                struct pollfd pfd {fifo_fd, POLLIN, 0};
                int rc = ::poll(&pfd, 1, ms);
                if (rc > 0 && (pfd.revents & POLLIN)) {
                    char buf[1024];
                    while (::read(fifo_fd, buf, sizeof(buf)) > 0) {}
                    return;
                }
            } else {
                std::this_thread::sleep_for(std::chrono::milliseconds(ms));
            }
        }
    }

    void worker_loop(const fs::path &store_path, int owner_fd, std::shared_ptr<WorkerSlot> slot) {
        fs::path folder = store_path / kAutoSleepDirectory;
        int fifo_fd = -1;
        try {
            fs::path sig = volatile_dir_cpp(store_path) / "wake.fifo";
            std::error_code ec;
            fs::create_directories(sig.parent_path(), ec);
            ::chmod(sig.parent_path().c_str(), 0700);
            (void)::mkfifo(sig.c_str(), 0600);
            fifo_fd = ::open(sig.c_str(), O_RDWR | O_NONBLOCK | O_CLOEXEC);
        } catch (...) {
            fifo_fd = -1;
        }

        auto release_all = [&]() {
            if (fifo_fd >= 0) {
                ::close(fifo_fd);
                fifo_fd = -1;
            }
            if (owner_fd >= 0) {
                ::close(owner_fd);
                owner_fd = -1;
            }
            slot->finished.store(true, std::memory_order_release);
        };

        try {
            while (!slot->stop.load(std::memory_order_acquire)) {
                std::optional<std::pair<std::string, uint64_t>> task;
                double delay = kPollSec;
                {
                    ensure_dir_synced(folder);
                    FileLock lk(folder / "state.lock", true, true);
                    json s = read_state_file(folder);
                    if (s.at("running").is_object()) {
                        std::string jid = s["running"].at("id").get<std::string>();
                        fs::path rec_path = folder / "runs" / (jid + ".json");
                        std::error_code ec;
                        if (fs::is_regular_file(rec_path, ec)) {
                            Bytes raw = read_entire_file(rec_path);
                            finish_job(folder, s, json::parse(raw.begin(), raw.end()), rec_path);
                        }
                    }
                    if (!should_watch(s) || slot->stop.load(std::memory_order_acquire)) {
                        ::close(owner_fd);
                        owner_fd = -1;
                        break;
                    }
                    ForegroundState fg = foreground_status_cpp(store_path);
                    std::string phase = compute_phase(store_path, s, std::nullopt, fg);
                    if (phase == "outside window") {
                        double now = wall_epoch_sec();
                        delay = 60.0 - std::fmod(now, 60.0);
                    } else if (phase == "retry scheduled") {
                        delay = std::max(kPollSec, s.at("retry_at").get<double>() - wall_epoch_sec());
                    }
                    if (phase == "ready" && !fg.busy) {
                        if (!s.at("running").is_object()) {
                            json job = {
                                {"id", random_uuid_hex()},
                                {"events", s.at("pending")},
                                {"manual", s.value("manual", false)},
                                {"executing", true},
                            };
                            s["running"] = std::move(job);
                            s["pending"] = json::object();
                            s["manual"] = false;
                        } else {
                            s["running"]["executing"] = true;
                        }
                        write_json_atomic(folder / "state.json", s);
                        task = std::make_pair(s["running"].at("id").get<std::string>(), fg.latest_ns);
                    }
                }

                if (!task) {
                    wait_for_wake(fifo_fd, delay, slot->stop);
                    continue;
                }

                const auto &[job_id, seen] = *task;
                fs::path receipt = folder / "runs" / (job_id + ".json");
                json result;
                bool ok = false;
                try {
                    result = execute_cycle_for_worker(store_path, seen);
                    write_json_atomic(receipt, result);
                    ok = true;
                } catch (const ForegroundPriorityError &exc) {
                    FileLock lk(folder / "state.lock", true, true);
                    json s = read_state_file(folder);
                    if (s.at("running").is_object()) s["running"]["executing"] = false;
                    s["last_error"] = std::string("ForegroundPriority: ") + exc.what();
                    s["retry_at"] = wall_epoch_sec() + kPollSec;
                    write_json_atomic(folder / "state.json", s);
                } catch (const std::exception &exc) {
                    FileLock lk(folder / "state.lock", true, true);
                    json s = read_state_file(folder);
                    if (s.at("running").is_object()) s["running"]["executing"] = false;
                    s["last_error"] = exc.what();
                    (void)apply_backoff(s);
                    write_json_atomic(folder / "state.json", s);
                }
                if (!ok) continue;

                {
                    FileLock lk(folder / "state.lock", true, true);
                    json s = read_state_file(folder);
                    finish_job(folder, s, result, receipt);
                    if (!should_watch(s) || slot->stop.load(std::memory_order_acquire)) {
                        ::close(owner_fd);
                        owner_fd = -1;
                        break;
                    }
                }
            }
        } catch (...) {
        }
        release_all();
    }

    /* Called while holding state.lock */
    void kick_locked(const fs::path &store_path, const json &s) {
        if (!should_watch(s)) {
            wake_worker_fifo(store_path);
            return;
        }
        fs::path lock_path = store_path / kAutoSleepDirectory / "worker.lock";
        int fd = ::open(lock_path.c_str(), O_CREAT | O_APPEND | O_WRONLY | O_CLOEXEC, 0600);
        if (fd < 0) return;
        if (::flock(fd, LOCK_EX | LOCK_NB) != 0) {
            ::close(fd);
            wake_worker_fifo(store_path);
            return;
        }
        std::shared_ptr<WorkerSlot> old_slot;
        {
            std::lock_guard lk(worker_mu);
            auto it = workers.find(store_path);
            if (it != workers.end()) {
                old_slot = std::move(it->second);
                workers.erase(it);
            }
            auto slot = std::make_shared<WorkerSlot>();
            slot->thread =
                std::thread([this, store_path, fd, slot] { worker_loop(store_path, fd, slot); });
            workers.emplace(store_path, std::move(slot));
        }
        if (old_slot && old_slot->thread.joinable()) old_slot->thread.join();
    }

    void commit_events(const fs::path &store_path,
                       const std::map<std::string, std::string> &events) {
        fs::path folder = store_path / kAutoSleepDirectory;
        ensure_dir_synced(folder);
        FileLock lk(folder / "state.lock", true, true);
        json s = read_state_file(folder);
        std::error_code ec;
        std::optional<json> baseline;
        if (!fs::is_regular_file(folder / "sources.json", ec)) {
            baseline = collect_sources(store_path);
        }
        bool added = false;
        for (const auto &[k, r] : events) added = add_event(s, k, r) || added;
        if (added || baseline) save_state(folder, s, baseline);
        kick_locked(store_path, s);
    }

    void reporter_loop(const fs::path &store_path, std::shared_ptr<NotifyQueue> q) {
        while (true) {
            std::map<std::string, std::string> batch;
            uint64_t ticket = 0;
            {
                std::unique_lock lk(notify_mu);
                if (!notify_cv.wait_for(lk, std::chrono::seconds(5),
                                        [&] { return q->stopping || !q->events.empty(); })) {
                    q->active = false;
                    return;
                }
                if (q->stopping && q->events.empty()) {
                    q->active = false;
                    return;
                }
                if (q->urgent <= q->done && !q->stopping) {
                    notify_cv.wait_for(lk, std::chrono::milliseconds(
                                               static_cast<int>(kBatchDelaySec * 1000)),
                                       [&] { return q->stopping || q->urgent > q->done; });
                }
                batch.swap(q->events);
                ticket = q->sent;
            }
            std::string err;
            if (!batch.empty()) {
                try {
                    commit_events(store_path, batch);
                } catch (const std::exception &exc) {
                    err = exc.what();
                }
            }
            {
                std::lock_guard lk(notify_mu);
                q->done = ticket;
                q->error = std::move(err);
                notify_cv.notify_all();
            }
        }
    }

    void enqueue(const fs::path &store_path, const std::string &key, const std::string &reason) {
        std::thread old_thread;
        {
            std::lock_guard lk(notify_mu);
            auto &slot = queues[store_path];
            pid_t me = ::getpid();
            if (!slot || slot->pid != me) {
                if (slot && slot->thread.joinable()) {
                    slot->stopping = true;
                    notify_cv.notify_all();
                    slot->thread.detach();
                }
                slot = std::make_shared<NotifyQueue>();
                slot->pid = me;
            }
            if (!slot->active) {
                if (slot->thread.joinable()) old_thread = std::move(slot->thread);
                slot->stopping = false;
                slot->active = true;
                auto qptr = slot;
                slot->thread = std::thread(
                    [this, store_path, qptr] { reporter_loop(store_path, qptr); });
            }
            slot->sent += 1;
            slot->events[key] = reason;
            notify_cv.notify_all();
        }
        if (old_thread.joinable()) old_thread.join();
    }

    void settle(const fs::path &store_path, std::optional<double> timeout_s) {
        std::unique_lock lk(notify_mu);
        auto it = queues.find(store_path);
        if (it == queues.end() || it->second->pid != ::getpid()) return;
        std::shared_ptr<NotifyQueue> q = it->second;
        uint64_t target = q->sent;
        q->urgent = target;
        notify_cv.notify_all();
        auto pred = [&] { return q->done >= target; };
        if (timeout_s) {
            if (!notify_cv.wait_for(lk, std::chrono::duration<double>(*timeout_s), pred))
                throw std::runtime_error("Sleep notifications did not settle");
        } else {
            notify_cv.wait(lk, pred);
        }
        if (!q->error.empty()) throw OsSleepError(EIO, q->error);
    }

    void shutdown(const fs::path *only_store) {
        /* 1. Flush and join notification reporter threads */
        std::vector<std::shared_ptr<NotifyQueue>> dying_queues;
        {
            std::vector<fs::path> targets;
            {
                std::lock_guard lk(notify_mu);
                for (const auto &[p, _] : queues) {
                    (void)_;
                    if (!only_store || p == *only_store) targets.push_back(p);
                }
            }
            for (const auto &p : targets) {
                try {
                    settle(p, 2.0);
                } catch (...) {
                }
            }
            std::lock_guard lk(notify_mu);
            for (auto it = queues.begin(); it != queues.end();) {
                if (!only_store || it->first == *only_store) {
                    it->second->stopping = true;
                    dying_queues.push_back(std::move(it->second));
                    it = queues.erase(it);
                } else {
                    ++it;
                }
            }
            notify_cv.notify_all();
        }
        for (auto &q : dying_queues)
            if (q->thread.joinable()) q->thread.join();
        dying_queues.clear();

        /* 2. Signal and join worker threads */
        std::vector<std::shared_ptr<WorkerSlot>> dying_workers;
        {
            std::lock_guard lk(worker_mu);
            for (auto it = workers.begin(); it != workers.end();) {
                if (!only_store || it->first == *only_store) {
                    it->second->stop.store(true, std::memory_order_release);
                    wake_worker_fifo(it->first);
                    dying_workers.push_back(std::move(it->second));
                    it = workers.erase(it);
                } else {
                    ++it;
                }
            }
        }
        for (auto &w : dying_workers)
            if (w->thread.joinable()) w->thread.join();
        dying_workers.clear();

        /* 3. Close local foreground markers */
        close_local_markers_cpp(only_store);
    }

    ~AutoSleepRuntime() { shutdown(nullptr); }
};

AutoSleepRuntime &auto_sleep_rt() {
    static AutoSleepRuntime rt;
    return rt;
}

json auto_sleep_status_cpp(const fs::path &store_path) {
    bool on = auto_sleep_enabled_cpp(store_path);
    if (on) auto_sleep_rt().settle(store_path, 5.0);
    json s = read_state_file(store_path / kAutoSleepDirectory);
    std::string phase = on ? compute_phase(store_path, s) : "disabled";
    if (s.at("running").is_object() && s["running"].value("executing", false) && phase == "ready")
        phase = "running";
    return {
        {"enabled", on},
        {"phase", phase},
        {"pending", pending_count(s)},
        {"manual_pending", is_manual_pending(s)},
        {"paused", s.value("paused", false)},
        {"last_result", s.at("last_result")},
        {"last_error", s.at("last_error")},
        {"retry_at", s.at("retry_at")},
        {"completed_cycles", s.at("completed_cycles")},
    };
}

} // namespace

bool auto_sleep_enabled_cpp(const fs::path &store_path) {
    if (const char *ov = std::getenv("ANPM_AUTO_SLEEP"); ov && *ov) {
        std::string low(ov);
        for (char &c : low) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        return low == "1" || low == "yes" || low == "true" || low == "on";
    }
    const char *xdg = std::getenv("XDG_STATE_HOME");
    fs::path home_state = (xdg && *xdg) ? fs::path(xdg) : resolve_path(fs::path("~/.local/state"));
    const char *ckpt = std::getenv("ANPM_CHECKPOINT_DIR");
    fs::path def = (ckpt && *ckpt) ? fs::path(ckpt) : (home_state / "anpm" / "pathways");
    return store_path == resolve_path(def);
}

void auto_sleep_prepare_cpp(const fs::path &store_path) {
    if (!auto_sleep_enabled_cpp(store_path)) return;
    fs::path folder = store_path / kAutoSleepDirectory;
    fs::path manifest = folder / "sources.json";
    std::error_code ec;
    if (fs::is_regular_file(manifest, ec)) return;
    ensure_dir_synced(folder);
    FileLock lk(folder / "state.lock", true, true);
    if (!fs::is_regular_file(manifest, ec)) {
        json s = read_state_file(folder);
        auto cur = reconcile_sources(store_path, s);
        save_state(folder, s, cur);
    }
}

void auto_sleep_notify_cpp(const fs::path &store_path, const std::string &reason,
                           const std::optional<std::string> &event_id) {
    if (!auto_sleep_enabled_cpp(store_path)) return;
    if (event_id) {
        fs::path candidate(*event_id);
        if (!candidate.is_absolute()) candidate = store_path / candidate;
        candidate = resolve_path(candidate);
        if (path_is_relative_to(candidate, store_path)) {
            if (auto ver = file_version(candidate)) {
                std::string rel = fs::relative(candidate, store_path).generic_string();
                std::string key = event_hash_id(json::array({rel, *ver}));
                auto_sleep_rt().enqueue(store_path, key, reason);
                return;
            }
        }
    }
    std::string key = event_hash_id(json::array({reason, event_id ? *event_id : random_uuid_hex()}));
    auto_sleep_rt().commit_events(store_path, {{key, reason}});
}

void auto_sleep_resume_cpp(const fs::path &store_path) {
    if (!auto_sleep_enabled_cpp(store_path)) return;
    fs::path folder = store_path / kAutoSleepDirectory;
    auto_sleep_rt().settle(store_path, 5.0);
    ensure_dir_synced(folder);
    FileLock lk(folder / "state.lock", true, true);
    json s = read_state_file(folder);
    auto manifest = reconcile_sources(store_path, s);
    if (manifest) save_state(folder, s, manifest);
    auto_sleep_rt().kick_locked(store_path, s);
}

} // namespace anpm::sleep_detail

using namespace anpm::sleep_detail;

extern "C" {

int anpm_auto_sleep_enabled(const char *store_path) {
    return wrap_c_api([&]() -> int {
        if (!store_path) throw std::invalid_argument("Null argument");
        return auto_sleep_enabled_cpp(resolve_store_path(store_path)) ? ANPM_SLEEP_OK
                                                                      : ANPM_SLEEP_NONE;
    });
}

int anpm_auto_sleep_prepare(const char *store_path) {
    return wrap_c_api([&]() -> int {
        if (!store_path) throw std::invalid_argument("Null argument");
        auto_sleep_prepare_cpp(resolve_store_path(store_path));
        return ANPM_SLEEP_OK;
    });
}

int anpm_auto_sleep_notify(const char *store_path, const char *reason,
                           const char *event_id_or_null) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !reason) throw std::invalid_argument("Null argument");
        std::optional<std::string> ev;
        if (event_id_or_null) ev = std::string(event_id_or_null);
        auto_sleep_notify_cpp(resolve_store_path(store_path), reason, ev);
        return ANPM_SLEEP_OK;
    });
}

int anpm_auto_sleep_resume(const char *store_path) {
    return wrap_c_api([&]() -> int {
        if (!store_path) throw std::invalid_argument("Null argument");
        auto_sleep_resume_cpp(resolve_store_path(store_path));
        return ANPM_SLEEP_OK;
    });
}

int anpm_auto_sleep_status(const char *store_path, char **json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !json_out) throw std::invalid_argument("Null argument");
        json st = auto_sleep_status_cpp(resolve_store_path(store_path));
        *json_out = dup_string(st.dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_auto_sleep_trigger(const char *store_path, char **json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path) throw std::invalid_argument("Null argument");
        fs::path sp = resolve_store_path(store_path);
        if (!auto_sleep_enabled_cpp(sp))
            throw std::invalid_argument("Sleep is disabled for this store");
        fs::path folder = sp / kAutoSleepDirectory;
        auto_sleep_rt().settle(sp, 5.0);
        {
            ensure_dir_synced(folder);
            FileLock lk(folder / "state.lock", true, true);
            json s = read_state_file(folder);
            auto manifest = reconcile_sources(sp, s);
            bool changed = manifest.has_value();
            bool retry = s.at("retry_at").get<double>() > wall_epoch_sec() &&
                         !(s.at("running").is_object() && s["running"].value("executing", false));
            if (retry) {
                s["retry_at"] = 0;
                changed = true;
            }
            if (!is_manual_pending(s)) {
                if (s.at("running").is_object()) s["running"]["manual"] = true;
                else s["manual"] = true;
                changed = true;
            }
            if (retry && s.at("running").is_object() && !s.at("pending").empty() &&
                !s.value("manual", false)) {
                s["manual"] = true;
                changed = true;
            }
            if (changed) save_state(folder, s, manifest);
            auto_sleep_rt().kick_locked(sp, s);
        }
        if (json_out) *json_out = dup_string(auto_sleep_status_cpp(sp).dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_auto_sleep_pause(const char *store_path, int paused) {
    return wrap_c_api([&]() -> int {
        if (!store_path) throw std::invalid_argument("Null argument");
        fs::path sp = resolve_store_path(store_path);
        if (!auto_sleep_enabled_cpp(sp))
            throw std::invalid_argument("Sleep is disabled for this store");
        fs::path folder = sp / kAutoSleepDirectory;
        auto_sleep_rt().settle(sp, 5.0);
        ensure_dir_synced(folder);
        FileLock lk(folder / "state.lock", true, true);
        json s = read_state_file(folder);
        if (paused != 0) s["paused"] = true;
        else s.erase("paused");
        write_json_atomic(folder / "state.json", s);
        auto_sleep_rt().kick_locked(sp, s);
        return ANPM_SLEEP_OK;
    });
}

int anpm_auto_sleep_set_policy(const char *store_path, const char *policy_changes_json,
                               char **policy_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !policy_changes_json) throw std::invalid_argument("Null argument");
        fs::path sp = resolve_store_path(store_path);
        if (!auto_sleep_enabled_cpp(sp))
            throw std::invalid_argument("Sleep is disabled for this store");
        json changes = json::parse(policy_changes_json);
        if (!changes.is_object()) throw std::invalid_argument("Policy changes must be a JSON object");
        fs::path folder = sp / kAutoSleepDirectory;
        auto_sleep_rt().settle(sp, 5.0);
        ensure_dir_synced(folder);
        FileLock lk(folder / "state.lock", true, true);
        json s = read_state_file(folder);
        json merged = s.at("policy");
        for (auto it = changes.begin(); it != changes.end(); ++it) merged[it.key()] = it.value();
        s["policy"] = validate_policy(merged);
        auto manifest = reconcile_sources(sp, s);
        save_state(folder, s, manifest);
        auto_sleep_rt().kick_locked(sp, s);
        if (policy_json_out) *policy_json_out = dup_string(s["policy"].dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_auto_sleep_get_policy(const char *store_path, char **policy_json_out) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !policy_json_out) throw std::invalid_argument("Null argument");
        json s = read_state_file(resolve_store_path(store_path) / kAutoSleepDirectory);
        *policy_json_out = dup_string(s.at("policy").dump());
        return ANPM_SLEEP_OK;
    });
}

int anpm_auto_sleep_settle(const char *store_path, double timeout_s) {
    return wrap_c_api([&]() -> int {
        if (!store_path) throw std::invalid_argument("Null argument");
        std::optional<double> t;
        if (timeout_s >= 0.0) t = timeout_s;
        auto_sleep_rt().settle(resolve_store_path(store_path), t);
        return ANPM_SLEEP_OK;
    });
}

int anpm_auto_sleep_wait_idle(const char *store_path, double timeout_s) {
    return wrap_c_api([&]() -> int {
        if (!store_path || !std::isfinite(timeout_s) || timeout_s < 0.0)
            throw std::invalid_argument("Invalid store path or timeout");
        fs::path sp = resolve_store_path(store_path);
        auto_sleep_resume_cpp(sp);
        double end = monotonic_sec() + timeout_s;
        while (true) {
            json info = auto_sleep_status_cpp(sp);
            if (info.at("pending").get<size_t>() == 0 && !info.at("manual_pending").get<bool>())
                return ANPM_SLEEP_OK;
            double rem = end - monotonic_sec();
            if (rem <= 0.0) return ANPM_SLEEP_NONE;
            std::this_thread::sleep_for(
                std::chrono::milliseconds(static_cast<int>(std::min(rem, 0.05) * 1000.0) + 1));
        }
    });
}

int anpm_auto_sleep_shutdown(const char *store_path_or_null) {
    return wrap_c_api([&]() -> int {
        if (store_path_or_null && *store_path_or_null) {
            fs::path sp = resolve_store_path(store_path_or_null);
            auto_sleep_rt().shutdown(&sp);
        } else {
            auto_sleep_rt().shutdown(nullptr);
        }
        return ANPM_SLEEP_OK;
    });
}

void anpm_learning_before_commit(const char *store_path) {
    if (!store_path || !*store_path) return;
    try {
        auto_sleep_prepare_cpp(resolve_store_path(store_path));
    } catch (...) {
    }
}

void anpm_learning_committed(const char *store_path, const char *reason,
                             const char *checkpoint_path) {
    if (!store_path || !*store_path || !reason) return;
    try {
        std::optional<std::string> ev;
        if (checkpoint_path && *checkpoint_path) ev = std::string(checkpoint_path);
        auto_sleep_notify_cpp(resolve_store_path(store_path), reason, ev);
    } catch (...) {
    }
}

void anpm_learning_resume(const char *store_path) {
    if (!store_path || !*store_path) return;
    try {
        auto_sleep_resume_cpp(resolve_store_path(store_path));
    } catch (...) {
    }
}

} // extern "C"
