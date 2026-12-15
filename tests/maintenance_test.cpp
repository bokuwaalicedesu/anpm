#include "anpm/maintenance.h"
#include "anpm/sleep.h"
#include "anpm/workers.h"

#include <nlohmann/json.hpp>

#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <thread>

using namespace std::chrono_literals;
using json = nlohmann::json;
namespace fs = std::filesystem;
#define CHECK(x) do { if (!(x)) throw std::runtime_error(#x); } while(false)
namespace {
struct Scratch {
    char name[48] = "/tmp/anpm-native-maintenance-XXXXXX";
    Scratch() { CHECK(mkdtemp(name)); }
    ~Scratch() { std::error_code ec; fs::remove_all(name, ec); }
};
using Host = std::unique_ptr<void, decltype(&anpm_maintenance_stop)>;
Host start(const fs::path &store) {
    void *p = nullptr;
    CHECK(anpm_maintenance_start(store.c_str(), R"({"poll_ms":25})", &p) == 1);
    return Host(p, anpm_maintenance_stop);
}
json report(const Host &owner) {
    char *out = nullptr;
    CHECK(anpm_maintenance_status(owner.get(), &out) == 1);
    auto result = json::parse(out);
    anpm_maintenance_free(out);
    CHECK(result["error"].is_null());
    return result;
}
json sleep_status(const fs::path &store) {
    char *out = nullptr;
    CHECK(anpm_auto_sleep_status(store.c_str(), &out) == 1);
    auto result = json::parse(out);
    anpm_sleep_free(out);
    return result;
}
template<typename F>
void until(F pass) {
    auto deadline = std::chrono::steady_clock::now() + 4s;
    while (!pass()) {
        CHECK(std::chrono::steady_clock::now() < deadline);
        std::this_thread::sleep_for(10ms);
    }
}
void queue(const fs::path &store, const char *id) {
    json run = {
        {"id", id}, {"route", "inkling"}, {"mode", "anpm-enabled"}, {"variant", "text"},
        {"semantic", {{"schema", "anpm.semantic.v1"}, {"mode", "assist"}, {"decision", "clarify"}}},
        {"native", {{"id", id}, {"answer", "Which quantity?"}, {"finish_reason", "eos"},
                    {"route", "inkling"}, {"teacher_provider", "Fixture"},
                    {"teacher_adapter", "native"}, {"prompt_rows", 5}, {"decode_rows", 2},
                    {"elapsed_ms", 1.4}}}
    };
    char *out = nullptr;
    CHECK(anpm_router_cycle_enqueue_text(store.c_str(), "Which one?", run.dump().c_str(), 0, &out) == 1);
    CHECK(json::parse(out).at("decision") == "queued");
    anpm_workers_free(out);
}
int refuse(void *, char **) { return 0; }
} // namespace

int main() {
    try {
        Scratch scratch;
        auto store = fs::path(scratch.name) / "isolated";
        void *second = nullptr;
        setenv("ANPM_ROUTER_TEACHING", "off", 1);
        setenv("ANPM_AUTO_SLEEP", "off", 1);
        setenv("ANPM_FIVE_W", "off", 1);
        setenv("ANPM_TEACHER_ADAPTER", "disconnected", 1);
        CHECK(anpm_maintenance_start(store.c_str(), nullptr, &second) == 0 && !second);
        CHECK(anpm_maintenance_start(store.c_str(), R"({"skip_ram_check":true})", &second) == -1);
        CHECK(!fs::exists(store));
        setenv("ANPM_ROUTER_TEACHING", "manual", 1);
        setenv("ANPM_ROUTER_BATCH_SIZE", "1", 1);
        setenv("ANPM_ROUTER_RETRY_S", "1", 1);
        setenv("ANPM_AUTO_SLEEP", "on", 1);
        char *result = nullptr;
        CHECK(anpm_auto_sleep_set_policy(store.c_str(), R"({"mode":"manual"})", &result) == 1);
        anpm_sleep_free(result);
        queue(store, "fixture-1");
        {
            auto host = start(store);
            CHECK(anpm_maintenance_start(store.c_str(), "{}", &second) == 0 && !second);
            std::ofstream(store / "a.apm") << "test-source";
            until([&] { return sleep_status(store)["pending"] == 1; });
            CHECK(sleep_status(store)["phase"] == "manual");
            CHECK(report(host)["cycles"] == 0);
        }
        setenv("ANPM_ROUTER_TEACHING", "on", 1);
        uint64_t token = 0;
        CHECK(anpm_sleep_priority_enter(store.c_str(), &token) == 1);
        {
            auto host = start(store);
            until([&] { return report(host)["decision"] == "foreground"; });
            CHECK(report(host)["cycles"] == 0);
            anpm_router_cycle_set_ram_check_hook(refuse, nullptr);
            CHECK(anpm_sleep_priority_leave(store.c_str(), token) == 1);
            until([&] { return report(host)["cycles"] != 0; });
            CHECK(report(host)["completed"] == 0);
        }
        anpm_router_cycle_set_ram_check_hook(nullptr, nullptr);
        {
            auto host = start(store);
            until([&] { return report(host)["completed"] == 1; });
            queue(store, "fixture-2");
            until([&] { return report(host)["completed"] == 2; });
            CHECK(sleep_status(store)["pending"] == 1);
            std::cout << report(host).dump() << '\n';
        }
        {
            auto host = start(store);
            until([&] { return report(host)["decision"] == "idle"; });
            CHECK(report(host)["completed"] == 0);
        }
        return 0;
    } catch (const std::exception &e) {
        std::cerr << e.what() << " " << anpm_maintenance_error() << " " << anpm_sleep_last_error()
                  << " " << anpm_workers_last_error() << '\n';
        return 1;
    }
}
