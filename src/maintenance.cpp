#include "v2_cycle.hpp"
#include "anpm/maintenance.h"
#include "anpm/sleep.h"
#include "anpm/store.h"
#include "workers_internal.hpp"

#include <chrono>
#include <condition_variable>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <mutex>
#include <thread>

namespace {
namespace workers = anpm::workers_detail;
namespace fs = std::filesystem;
using json = nlohmann::json;
using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;
thread_local std::string error;

void check_sleep(int rc) {
    if (rc < 0) throw std::runtime_error(anpm_sleep_last_error());
}
json take_worker(int rc, char *p) {
    std::unique_ptr<char, decltype(&anpm_workers_free)> owned(p, anpm_workers_free);
    if (rc != 1 || !p) throw std::runtime_error(anpm_workers_last_error());
    return json::parse(p);
}

struct Owner {
    const fs::path store;
    const fs::path queue;
    const workers::RouterPolicy policy;
    const bool sleep;
    const std::chrono::milliseconds poll;
    workers::FlockGuard owner;
    std::mutex mutex;
    std::condition_variable wake;
    bool stopping = false;
    json report;
    std::thread thread;
    bool reviewed = false;
    fs::file_time_type store_stamp{};
    Clock::time_point next_scan{};
    Clock::time_point next_batch{};

    Owner(const char *path, int ms, bool enabled)
        : store(workers::resolve_path(path)), queue(workers::journal_dir(store)),
          policy(workers::router_policy(store)), sleep(enabled), poll(ms),
          report({{"router", policy.mode}, {"sleep", sleep}, {"completed", 0},
                  {"cycles", 0}, {"decision", "starting"}, {"error", nullptr}}) {}

    bool start() {
        if (!sleep && policy.mode != "on") return false;
        fs::create_directories(store);
        if (!owner.acquire(store / ".native-maintenance.lock", false)) return false;
        if (sleep) check_sleep(anpm_auto_sleep_prepare(store.c_str()));
        thread = std::thread([this] { run(); });
        return true;
    }
    ~Owner() {
        if (thread.joinable()) {
            {
                std::lock_guard lock(mutex);
                stopping = true;
            }
            wake.notify_all();
            thread.join();
            if (sleep && anpm_auto_sleep_shutdown(store.c_str()) < 0)
                error = anpm_sleep_last_error();
        }
    }

    // Resume reconciles the durable source manifest and hands scheduling to the
    // existing sleep policy. It never forces a consolidation. Check nested
    // publications periodically even if the root directory did not change.
    void reconcile(bool after_batch = false) {
        if (!sleep) return;
        auto stamp = fs::last_write_time(store);
        if (!after_batch && stamp == store_stamp && Clock::now() < next_scan) return;
        check_sleep(anpm_auto_sleep_resume(store.c_str()));
        store_stamp = stamp;
        next_scan = Clock::now() + 60s;
    }

    std::string drain() {
        if (policy.mode != "on" || !fs::is_directory(queue)) return "idle";
        if (Clock::now() < next_batch) return "backoff";
        workers::FlockGuard service;
        if (!service.acquire(queue / "service.lock", false)) return "external_worker";
        if (!reviewed) {
            if (fs::is_directory(queue / "done")) {
                char *out = nullptr;
                int rc = anpm_router_cycle_revisit(store.c_str(), "all", &out);
                take_worker(rc, out);
            }
            reviewed = true;
        }
        auto markers = workers::router_pending_markers(queue);
        if (markers.empty()) return "idle";
        if (markers.size() < static_cast<size_t>(policy.batch)) {
            bool due = false;
            for (const auto &path : markers) {
                std::error_code ec;
                auto modified = fs::last_write_time(path, ec);
                if (!ec && fs::file_time_type::clock::now() - modified >=
                    std::chrono::duration<double>(policy.max_wait)) {
                    due = true;
                    break;
                }
            }
            if (!due) return "collecting";
        }

        // Keep the worker's normal teacher, reserve checks, retry deadlines,
        // crash recovery, verifier and publication locks. Never install process
        // signal handlers in a library loaded by a GUI.
        char *out = nullptr;
        int rc = anpm_router_cycle_run_once(store.c_str(), R"({"force":false})", nullptr, nullptr, &out);
        auto result = take_worker(rc, out);
        auto decision = result.at("decision").get<std::string>();
        {
            std::lock_guard lock(mutex);
            report["cycles"] = report["cycles"].get<uint64_t>() + 1;
            report["completed"] = report["completed"].get<uint64_t>() + result.value("completed", 0);
            report["last_batch"] = decision;
        }
        if (decision == "paused" || decision == "retry" || decision == "idle")
            next_batch = Clock::now() + std::chrono::seconds(std::min(5, int(policy.retry)));
        if (result.value("completed", 0)) reconcile(true);
        return decision;
    }

    void run() {
#ifdef ANPM_V2
        anpm_attach_learning_thread();
#endif
        std::unique_lock lock(mutex);
        while (!stopping) {
            lock.unlock();
            std::string decision;
            std::string failure;
            try {
                int busy = anpm_sleep_priority_busy(store.c_str());
                check_sleep(busy);
                if (busy) decision = "foreground";
                else {
                    reconcile();
                    decision = drain();
                }
            } catch (const std::exception &ex) {
                failure = ex.what();
                decision = "error";
            }
            lock.lock();
            report["decision"] = decision;
            report["error"] = failure.empty() ? json(nullptr) : json(failure);
            wake.wait_for(lock, failure.empty() ? poll : 5s, [this] { return stopping; });
        }
    }
};
} // namespace

extern "C" int anpm_maintenance_start(const char *store, const char *opts, void **out) {
    error.clear();
    if (out) *out = nullptr;
    try {
        if (!store || !*store || !out) throw std::invalid_argument("Missing store path or output");
        auto options = opts && *opts ? json::parse(opts) : json::object();
        if (!options.is_object() || options.size() > options.count("poll_ms") ||
            (options.contains("poll_ms") && !options.at("poll_ms").is_number_integer()))
            throw std::invalid_argument("Expected optional poll_ms only");
        auto ms = options.value("poll_ms", 1000LL);
        if (ms < 25 || ms > 60000) throw std::invalid_argument("poll_ms outside 25..60000");
        int enabled = anpm_auto_sleep_enabled(store);
        check_sleep(enabled);
        auto p = std::make_unique<Owner>(store, static_cast<int>(ms), enabled == 1);
        if (!p->start()) return 0;
        *out = p.release();
        return 1;
    } catch (const std::exception &e) { error = e.what(); return -1; }
}

extern "C" int anpm_maintenance_status(void *handle, char **out) {
    error.clear();
    if (out) *out = nullptr;
    try {
        if (!handle || !out) throw std::invalid_argument("Invalid maintenance handle or output");
        auto &p = *static_cast<Owner *>(handle);
        std::lock_guard lock(p.mutex);
        *out = ::strdup(p.report.dump().c_str());
        if (!*out) throw std::bad_alloc();
        return 1;
    } catch (const std::exception &e) { error = e.what(); return -1; }
}
extern "C" void anpm_maintenance_stop(void *p) { delete static_cast<Owner *>(p); }
extern "C" void anpm_maintenance_free(void *p) { std::free(p); }
extern "C" const char *anpm_maintenance_error() { return error.c_str(); }

extern "C" void anpm_maintenance_attach_store(anpm_store *store) {
    if (!store) return;
    anpm_store_hooks hooks{};
    hooks.before_commit = [](void *, const char *path, const char *, const char *) {
        anpm_learning_before_commit(path);
    };
    hooks.committed = [](void *, const char *path, const char *reason, const char *checkpoint) {
        anpm_learning_committed(path, reason, checkpoint);
    };
    anpm_store_set_hooks(store, &hooks);
}
#ifdef ANPM_V2
extern "C" void anpm_attach_learning_thread(){
    anpm_router_attach_trainer([](const char *store,const char *id)->int{
        try{
            auto r=anpm::learning::cycle(workers::resolve_path(store),false,std::string(id));
            return (r.at("decision")=="paused"||r.at("decision")=="busy")?0:1;
        }catch(const std::exception &e){error=e.what();return 0;}
    });
}
static int visit_learning(const char *store, char **out, bool step) {
    error.clear();
    if(out)*out=nullptr;
    try{
        if(!store||!*store||!out)throw std::invalid_argument("Missing store or output");
        auto root=workers::resolve_path(store);
        auto result=step?anpm::learning::cycle(root):anpm::learning::status(root);
        *out=::strdup(result.dump().c_str());
        if(!*out)throw std::bad_alloc();
        return 1;
    }catch(const std::exception &e){error=e.what();return -1;}
}
extern "C" int anpm_learning_status(const char *store, char **out){return visit_learning(store,out,false);}
extern "C" int anpm_learning_step(const char *store, char **out){return visit_learning(store,out,true);}
#endif
