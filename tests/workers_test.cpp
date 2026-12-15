#include "anpm/domains_core.h"
#include "anpm/graph_codec.h"
#include "anpm/store.h"
#include "anpm/teaching_claims.h"
#include "anpm/workers.h"

#include "workers_internal.hpp"

#include <nlohmann/json.hpp>

#include <atomic>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <unistd.h>
#include <vector>

namespace fs = std::filesystem;
using json = nlohmann::json;
using namespace anpm::workers_detail;

namespace {

int g_tests_run = 0;
int g_checks_run = 0;

void fail_require(const char *expr, const char *file, int line) {
    std::cerr << "REQUIRE failed at " << file << ":" << line << ": " << expr
              << " (last_error=" << anpm_workers_last_error() << ")\n";
    std::exit(1);
}

#define REQUIRE(cond)                                    \
    do {                                                 \
        ++g_checks_run;                                  \
        if (!(cond)) fail_require(#cond, __FILE__, __LINE__); \
    } while (0)

struct TempDir {
    fs::path path;
    TempDir() {
        std::string tmpl = "/tmp/anpm_workers_test_XXXXXX";
        std::vector<char> buf(tmpl.begin(), tmpl.end());
        buf.push_back('\0');
        char *made = ::mkdtemp(buf.data());
        REQUIRE(made != nullptr);
        path = fs::path(made);
    }
    ~TempDir() {
        std::error_code ec;
        fs::remove_all(path, ec);
    }
};

struct EnvGuard {
    std::string key;
    bool had = false;
    std::string prev;
    EnvGuard(std::string k, const char *val) : key(std::move(k)) {
        if (const char *old = std::getenv(key.c_str())) {
            had = true;
            prev = old;
        }
        if (val) ::setenv(key.c_str(), val, 1);
        else ::unsetenv(key.c_str());
    }
    ~EnvGuard() {
        if (had) ::setenv(key.c_str(), prev.c_str(), 1);
        else ::unsetenv(key.c_str());
    }
};

json native_receipt(const std::string &id, const std::string &answer,
                    const std::string &finish = "eos",
                    const std::string &provider = "Inkling 2 Mini") {
    return {
        {"id", id},
        {"answer", answer},
        {"finish_reason", finish},
        {"route", "inkling"},
        {"prompt_rows", 5},
        {"decode_rows", 2},
        {"elapsed_ms", 1.4},
        {"teacher_provider", provider},
        {"teacher_adapter", "native"}
    };
}

json make_text_run(const std::string &key, const std::string &answer = "fixture answer",
                   const std::string &route = "inkling", const std::string &mode = "anpm-enabled") {
    return {
        {"id", "request-" + key},
        {"route", route},
        {"mode", mode},
        {"instant", "2026-12-12T12:00:00Z"},
        {"variant", "text"},
        {"admission", {{"decision", "unrecognized"}}},
        {"native", native_receipt(key, answer)}
    };
}

std::string take_worker_json(char *p) {
    REQUIRE(p != nullptr);
    std::string s(p);
    anpm_workers_free(p);
    return s;
}

/* --------------------- Mock Teacher & Qualifier Helpers --------------------- */

struct MockTeacher {
    std::mutex mu;
    int calls = 0;
    std::string fixed_id = "nomination";
    std::string fixed_answer = "LEFT";
    std::string fixed_provider = "Inkling 2 Mini";
    bool fail_if_called = false;
    std::vector<std::string> sequence;
    size_t seq_idx = 0;

    static int callback(const char * /*query*/, const char * /*labels*/, void *vctx, char **out) {
        auto *self = static_cast<MockTeacher *>(vctx);
        std::lock_guard<std::mutex> lk(self->mu);
        ++self->calls;
        if (self->fail_if_called) {
            *out = dup_string("Unexpected teacher call");
            return -1;
        }
        std::string ans = self->fixed_answer;
        std::string id = self->fixed_id + "-" + std::to_string(self->calls);
        if (!self->sequence.empty()) {
            size_t idx = std::min(self->seq_idx++, self->sequence.size() - 1);
            ans = self->sequence[idx];
        }
        json rec = native_receipt(id, ans, "eos", self->fixed_provider);
        *out = dup_string(rec.dump());
        return 1;
    }
};

struct ProposalVerifierCtx {
    bool fail_once = false;
    bool failed = false;
};

int proposal_verifier_cb(const char *store_path, const char *item_json, const char * /*guess*/,
                         anpm_worker_teacher_cb teacher_cb, void *teacher_ctx,
                         void *vctx, char **out) {
    auto *ctx = static_cast<ProposalVerifierCtx *>(vctx);
    char *rec_c = nullptr;
    int rc = anpm_router_cycle_nomination(store_path, item_json, "Classify this fixture.",
                                          R"(["LEFT","RIGHT"])", teacher_cb, teacher_ctx, &rec_c);
    if (rc != 1 || !rec_c) {
        *out = dup_string(anpm_workers_last_error());
        return -1;
    }
    json rec = json::parse(rec_c);
    anpm_workers_free(rec_c);
    if (ctx && ctx->fail_once && !ctx->failed) {
        ctx->failed = true;
        *out = dup_string("simulated interruption before validation");
        return -1;
    }
    json dec = {
        {"decision", "verified"},
        {"proposed_domain", "fixture"},
        {"reason", "fixture check passed"},
        {"rules", json::array({
            {{"key", "fixture-key"}, {"label", rec["label"]}, {"proof", {{"cold_only", "evidence"}}}}
        })}
    };
    *out = dup_string(dec.dump());
    return 1;
}

struct CountingRamHook {
    int trips = 0;
    int fail_on_trip = 0; /* 0 = always fail, >0 = fail on exact trip */
    static int cb(void *vctx, char **err_out) {
        auto *self = static_cast<CountingRamHook *>(vctx);
        ++self->trips;
        if (self->fail_on_trip == 0 || self->trips == self->fail_on_trip) {
            *err_out = dup_string("Available RAM in linux reached the 10% reserve.");
            return 0;
        }
        return 1;
    }
};

/* ============================================================================
 * 1. Binary Plist & ARTR1 Router Bank Tests
 * ============================================================================ */

void test_bplist_and_router_bank() {
    ++g_tests_run;
    json model = {
        {"schema", "anpm.router.rules.v1"},
        {"generation", 7},
        {"rules", json::array({
            {{"family", "request"}, {"kind", "request"}, {"key", "abc"}, {"label", "calendar"},
             {"score", 0.875}, {"flag", true}, {"neg", -42}, {"unicode", "caf\xc3\xa9 \xe2\x80\x94 20 \xc2\xb0""C"},
             {"features", json::array({"today", "tomorrow", "day"})}},
            {{"family", "food-lexical-roles.v1"}, {"kind", "request"}, {"key", "def"}, {"label", "CONTRIBUTE"},
             {"big", int64_t(100000000000LL)}}
        })},
        {"conflicts", json::array({json::array({"request", "quarantined"})})}
    };
    Bytes blob = router_bank_pack(model);
    REQUIRE(blob.size() > 38);
    REQUIRE(std::memcmp(blob.data(), "ARTR1", 5) == 0);
    json decoded = router_bank_unpack(blob.data(), blob.size());
    REQUIRE(decoded == model);

    /* Tamper last checksum byte -> must throw */
    Bytes bad = blob;
    bad.back() ^= 0x0Fu;
    bool threw = false;
    try {
        (void)router_bank_unpack(bad.data(), bad.size());
    } catch (const std::invalid_argument &e) {
        threw = (std::string(e.what()).find("checksum") != std::string::npos);
    }
    REQUIRE(threw);

    /* Verify real live model.bin read-only if present */
    fs::path live_store = resolve_path("~/.local/state/anpm/pathways");
    if (fs::is_regular_file(live_store / "router-teaching-v1" / "model.bin")) {
        EnvGuard eg("ANPM_ROUTER_TEACHING", "manual");
        char *out = nullptr;
        REQUIRE(anpm_router_cycle_active_model(live_store.c_str(), &out) == 1);
        json lm = json::parse(take_worker_json(out));
        REQUIRE(lm.value("schema", "") == "anpm.router.rules.v1");
        REQUIRE(lm.value("generation", 0) >= 1);
        REQUIRE(!lm.contains("error"));
        REQUIRE(lm["rules"].is_array());
        REQUIRE(!lm["rules"].empty());
    }
}

/* ============================================================================
 * 2. Router Teaching Cycle Tests (full moc_router_cycle.py parity)
 * ============================================================================ */

void test_router_cycle_dedup_publish_and_cold_proof() {
    ++g_tests_run;
    TempDir tmp;
    EnvGuard eg1("ANPM_ROUTER_TEACHING", "manual");
    EnvGuard eg2("ANPM_ROUTER_RETRY_S", "1");
    EnvGuard eg3("ANPM_TEACHER_ADAPTER", "native");

    /* Read-only status on empty dir does NOT create router-teaching-v1/ */
    char *out = nullptr;
    REQUIRE(anpm_router_cycle_status(tmp.path.c_str(), "invalid", &out) == 0);
    REQUIRE(out == nullptr);
    REQUIRE(anpm_router_cycle_status(tmp.path.c_str(), nullptr, &out) == 1);
    json st = json::parse(take_worker_json(out));
    REQUIRE(st["finished"] == 0);
    REQUIRE(!fs::exists(tmp.path / "router-teaching-v1"));

    /* Enqueue, dedup, conflicting fallback rejection */
    json run = make_text_run("ordinary");
    REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "First request", run.dump().c_str(), 1, &out) == 1);
    json r1 = json::parse(take_worker_json(out));
    REQUIRE(r1["decision"] == "queued");
    std::string wid = r1["id"];

    REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "First request", run.dump().c_str(), 1, &out) == 1);
    json r2 = json::parse(take_worker_json(out));
    REQUIRE(r2["decision"] == "duplicate");

    REQUIRE(anpm_router_cycle_status(tmp.path.c_str(), wid.c_str(), &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["state"] == "pending");

    REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "Different prompt, same receipt", run.dump().c_str(), 1, &out) == -1);
    REQUIRE(std::string(anpm_workers_last_error()).find("Conflicting fallback") != std::string::npos);

    /* Register override qualifier and run_once */
    MockTeacher mt;
    ProposalVerifierCtx vctx;
    REQUIRE(anpm_workers_register_qualifier("override:proposal", proposal_verifier_cb, &vctx) == 1);
    json opts = {{"verifier", "override:proposal"}, {"skip_ram_check", true}};
    REQUIRE(anpm_router_cycle_run_once(tmp.path.c_str(), opts.dump().c_str(), MockTeacher::callback, &mt, &out) == 1);
    json batch = json::parse(take_worker_json(out));
    REQUIRE(batch["completed"] == 1);
    REQUIRE(batch["published"] == true);
    REQUIRE(mt.calls == 1);

    /* Verify model.bin starts with ARTR1 and excludes cold_only proof */
    Bytes bank = read_bytes_file(tmp.path / "router-teaching-v1" / "model.bin");
    REQUIRE(bank.size() > 5 && std::memcmp(bank.data(), "ARTR1", 5) == 0);
    std::string bank_s(bank.begin(), bank.end());
    REQUIRE(bank_s.find("cold_only") == std::string::npos);

    /* Active model matches expected rule */
    REQUIRE(anpm_router_cycle_active_model(tmp.path.c_str(), &out) == 1);
    json am = json::parse(take_worker_json(out));
    REQUIRE(am["generation"] == 1);
    REQUIRE(am["rules"].size() == 1);
    REQUIRE(am["rules"][0]["key"] == "fixture-key");
    REQUIRE(am["rules"][0]["label"] == "LEFT");

    /* Done receipt keeps cold_only proof and reports teacher_positions == 7 */
    REQUIRE(anpm_router_cycle_status(tmp.path.c_str(), wid.c_str(), &out) == 1);
    json det = json::parse(take_worker_json(out));
    REQUIRE(det["decision"] == "verified");
    REQUIRE(det["teacher_positions"] == 7);
    REQUIRE(det["state"] == "done");
    json done_raw = read_json_file(tmp.path / "router-teaching-v1" / "done" / (wid + ".json"));
    REQUIRE(done_raw.dump().find("cold_only") != std::string::npos);

    /* Duplicate after done, idle on drain */
    REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "First request", run.dump().c_str(), 1, &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["decision"] == "duplicate");
    REQUIRE(anpm_router_cycle_run_once(tmp.path.c_str(), opts.dump().c_str(), MockTeacher::callback, &mt, &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["decision"] == "idle");
    REQUIRE(mt.calls == 1);
    REQUIRE(anpm_workers_unregister_qualifier("override:proposal") == 1);
}

void test_semantic_preflight_and_cold_recovery() {
    ++g_tests_run;
    TempDir tmp;
    EnvGuard mode("ANPM_ROUTER_TEACHING", "manual");
    EnvGuard adapter("ANPM_TEACHER_ADAPTER", "native");
    MockTeacher teacher;
    teacher.fail_if_called = true;
    char *out = nullptr;
    const auto root = tmp.path / "router-teaching-v1";
    for (const char *reason : {"read_only", "offline", "teacher_blocked", "requires_context",
                               "previous_turn"}) {
        auto rec = make_text_run("do-not-retain-this-fragment");
        auto &sem = rec["semantic"];
        sem = {{"schema", "anpm.semantic.v1"}, {"mode", "assist"},
               {"decision", "missing_capability"}, {"graph", {{"private_turn", "sensitive"}}}};
        const std::string policy = reason;
        if (policy == "requires_context") sem["requires_context"] = true;
        else if (policy == "previous_turn") sem["graph"]["previous_turn"] = 1;
        else rec[policy] = true;
        REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "Each pin.", rec.dump().c_str(),
                                               0, &out) == 1);
        REQUIRE(json::parse(take_worker_json(out)).at("decision") == "skipped");
        REQUIRE(!fs::exists(root));
    }
    REQUIRE(anpm_router_cycle_verified_example(tmp.path.c_str(), "../missing", &out) == -1);
    REQUIRE(out == nullptr && !fs::exists(root));
    auto enqueue = [&](const std::string &name, const std::string &diagnosis) {
        auto rec = make_text_run(name);
        rec["semantic"] = {{"schema", "anpm.semantic.v1"}, {"mode", "assist"},
                           {"decision", diagnosis}, {"graph", {{"private_turn", "not retained"}}}};
        REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "Question", rec.dump().c_str(),
                                               0, &out) == 1);
        json decision = json::parse(take_worker_json(out));
        REQUIRE(decision.at("decision") == "queued");
        return decision.at("id").get<std::string>() + ".json";
    };
    for (const char *reason : {"contradiction","clarify","backend_failure","invalid_dependency","resource_limit"}) {
        auto file = enqueue(reason, reason);
        json item = read_json_file(root / "pending" / file);
        REQUIRE(item.at("semantic_gap") == reason);
        REQUIRE(item.dump().find("private_turn") == std::string::npos);
        REQUIRE(anpm_router_cycle_run_once(tmp.path.c_str(), R"({"skip_ram_check":true})",
                                           MockTeacher::callback, &teacher, &out) == 1);
        REQUIRE(json::parse(take_worker_json(out))["completed"] == 1);
        REQUIRE(read_json_file(root / "done" / file).at("decision") == "withheld");
    }
    auto file = enqueue("prepared-before-interruption", "language_gap");
    auto pending = root / "pending" / file;
    auto item = read_json_file(pending);
    item["curriculum"] = nullptr;
    item["variant"] = nullptr;
    write_json_durable(pending, item);
    ensure_dir(root / "prepared");
    write_json_durable(root / "prepared" / file, {
        {"id", item.at("id")}, {"kind","request"}, {"decision","admitted"},
        {"rules",json::array()}, {"probes",json::array()}});
    REQUIRE(anpm_router_cycle_run_once(tmp.path.c_str(),
            R"({"skip_ram_check":true,"enqueue_followups":true})",
            MockTeacher::callback, &teacher, &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["completed"] == 1);
    REQUIRE(fs::is_regular_file(root / "done" / file));
    REQUIRE(!fs::exists(root / "prepared" / file));
    REQUIRE(teacher.calls == 0);
}

void test_router_cycle_capture_limits_scene_and_interrupted() {
    ++g_tests_run;
    TempDir tmp;
    EnvGuard eg1("ANPM_ROUTER_TEACHING", "manual");
    EnvGuard eg2("ANPM_TEACHER_ADAPTER", "native");

    char *out = nullptr;
    for (const char *mode : {"inkling-only", "control", "bypass", "anpm-only"}) {
        json run = make_text_run("k1", "ans", "inkling", mode);
        REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "Hi", run.dump().c_str(), 0, &out) == 1);
        REQUIRE(json::parse(take_worker_json(out))["decision"] == "skipped");
    }
    for (const char *route : {"moc", "anpm"}) {
        json run = make_text_run("k2", "ans", route);
        REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "Hi", run.dump().c_str(), 0, &out) == 1);
        REQUIRE(json::parse(take_worker_json(out))["decision"] == "skipped");
    }
    {
        EnvGuard off("ANPM_ROUTER_TEACHING", "off");
        json run = make_text_run("k3");
        REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "Hi", run.dump().c_str(), 0, &out) == 1);
        REQUIRE(json::parse(take_worker_json(out))["decision"] == "disabled");
        REQUIRE(!fs::exists(tmp.path / "router-teaching-v1"));
    }

    /* Scene enqueue and classification */
    json scene_req = {
        {"prompt", "unknown visual request"},
        {"inference", {
            {"mode", "anpm-enabled"}, {"engine_route", "inkling"},
            {"teacher_request_id", "real-shape"}, {"prompt_positions", 2},
            {"decode_positions", 4}, {"finish_reason", "eos"}
        }}
    };
    REQUIRE(anpm_router_cycle_enqueue_scene(tmp.path.c_str(), scene_req.dump().c_str(), 0, &out) == 1);
    json srec = json::parse(take_worker_json(out));
    REQUIRE(srec["decision"] == "queued");
    MockTeacher mt;
    mt.fixed_answer = "UNKNOWN";
    REQUIRE(anpm_router_cycle_run_once(tmp.path.c_str(), R"({"skip_ram_check":true})",
                                       MockTeacher::callback, &mt, &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["completed"] == 1);
    REQUIRE(anpm_router_cycle_status(tmp.path.c_str(), srec["id"].get<std::string>().c_str(), &out) == 1);
    json sdet = json::parse(take_worker_json(out));
    REQUIRE(sdet["decision"] == "withheld");
    REQUIRE(sdet["classification"] == "UNKNOWN");

    /* Interrupted foreground observations never call qualification teacher */
    MockTeacher strict_mt;
    strict_mt.fail_if_called = true;
    json r_empty = make_text_run("empty", "");
    json r_limit = make_text_run("partial", "cut off");
    r_limit["native"]["finish_reason"] = "limit";
    REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "fixture 0", r_empty.dump().c_str(), 0, &out) == 1);
    std::string id0 = json::parse(take_worker_json(out))["id"];
    REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "fixture 1", r_limit.dump().c_str(), 0, &out) == 1);
    std::string id1 = json::parse(take_worker_json(out))["id"];
    REQUIRE(anpm_router_cycle_run_once(tmp.path.c_str(), R"({"skip_ram_check":true})",
                                       MockTeacher::callback, &strict_mt, &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["completed"] == 2);
    REQUIRE(strict_mt.calls == 0);
    REQUIRE(anpm_router_cycle_status(tmp.path.c_str(), id0.c_str(), &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["decision"] == "withheld");
    REQUIRE(anpm_router_cycle_status(tmp.path.c_str(), id1.c_str(), &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["decision"] == "withheld");
}

void test_router_cycle_concurrency_retry_conflict_corrupt_and_ram() {
    ++g_tests_run;
    TempDir tmp;
    EnvGuard eg1("ANPM_ROUTER_TEACHING", "manual");
    EnvGuard eg2("ANPM_ROUTER_RETRY_S", "1");
    EnvGuard eg3("ANPM_TEACHER_ADAPTER", "native");

    /* 1. Concurrent capture + concurrent workers */
    {
        std::atomic<int> queued_n{0};
        std::vector<std::thread> ts;
        json run = make_text_run("conc");
        std::string run_s = run.dump();
        for (int i = 0; i < 8; ++i) {
            ts.emplace_back([&]() {
                char *out = nullptr;
                REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "Same prompt", run_s.c_str(), 0, &out) == 1);
                if (json::parse(take_worker_json(out))["decision"] == "queued") ++queued_n;
            });
        }
        for (auto &t : ts) t.join();
        REQUIRE(queued_n.load() == 1);

        MockTeacher mt;
        ProposalVerifierCtx vctx;
        REQUIRE(anpm_workers_register_qualifier("override:conc", proposal_verifier_cb, &vctx) == 1);
        std::atomic<int> comp_n{0};
        std::vector<std::thread> ws;
        std::string opts = R"({"verifier":"override:conc","skip_ram_check":true})";
        for (int i = 0; i < 6; ++i) {
            ws.emplace_back([&]() {
                char *out = nullptr;
                REQUIRE(anpm_router_cycle_run_once(tmp.path.c_str(), opts.c_str(),
                                                   MockTeacher::callback, &mt, &out) == 1);
                comp_n += json::parse(take_worker_json(out)).value("completed", 0);
            });
        }
        for (auto &t : ws) t.join();
        REQUIRE(comp_n.load() == 1);
        REQUIRE(mt.calls == 1);
        anpm_workers_unregister_qualifier("override:conc");
    }

    /* 2. Retry after probe uses durable probe observation (0 extra teacher calls) */
    {
        TempDir t2;
        MockTeacher mt;
        ProposalVerifierCtx vctx{true, false};
        REQUIRE(anpm_workers_register_qualifier("override:retry", proposal_verifier_cb, &vctx) == 1);
        char *out = nullptr;
        json run = make_text_run("ret1");
        REQUIRE(anpm_router_cycle_enqueue_text(t2.path.c_str(), "Retry req", run.dump().c_str(), 0, &out) == 1);
        std::string wid = json::parse(take_worker_json(out))["id"];
        std::string opts = R"({"verifier":"override:retry","skip_ram_check":true})";
        REQUIRE(anpm_router_cycle_run_once(t2.path.c_str(), opts.c_str(), MockTeacher::callback, &mt, &out) == 1);
        REQUIRE(json::parse(take_worker_json(out))["decision"] == "retry");
        REQUIRE(anpm_router_cycle_status(t2.path.c_str(), wid.c_str(), &out) == 1);
        REQUIRE(json::parse(take_worker_json(out))["attempts"] == 1);

        mt.fail_if_called = true;
        REQUIRE(anpm_router_cycle_run_once(t2.path.c_str(), opts.c_str(), MockTeacher::callback, &mt, &out) == 1);
        json b2 = json::parse(take_worker_json(out));
        REQUIRE(b2["published"] == true);
        REQUIRE(mt.calls == 1);
        anpm_workers_unregister_qualifier("override:retry");
    }

    /* 3. Conflict quarantine + corrupt successor defers & refuses overwrite */
    {
        TempDir t3;
        MockTeacher mt;
        ProposalVerifierCtx vctx;
        REQUIRE(anpm_workers_register_qualifier("override:conf", proposal_verifier_cb, &vctx) == 1);
        std::string opts = R"({"verifier":"override:conf","skip_ram_check":true})";
        char *out = nullptr;
        REQUIRE(anpm_router_cycle_enqueue_text(t3.path.c_str(), "First", make_text_run("c1").dump().c_str(), 0, &out) == 1);
        anpm_workers_free(out);
        REQUIRE(anpm_router_cycle_run_once(t3.path.c_str(), opts.c_str(), MockTeacher::callback, &mt, &out) == 1);
        anpm_workers_free(out);

        mt.fixed_answer = "RIGHT";
        REQUIRE(anpm_router_cycle_enqueue_text(t3.path.c_str(), "Second", make_text_run("c2").dump().c_str(), 0, &out) == 1);
        anpm_workers_free(out);
        REQUIRE(anpm_router_cycle_run_once(t3.path.c_str(), opts.c_str(), MockTeacher::callback, &mt, &out) == 1);
        anpm_workers_free(out);

        REQUIRE(anpm_router_cycle_active_model(t3.path.c_str(), &out) == 1);
        json m = json::parse(take_worker_json(out));
        REQUIRE(m["rules"].empty());
        REQUIRE(m["conflicts"] == json::array({json::array({"request", "fixture-key"})}));
        REQUIRE(m["generation"] == 2);

        /* Corrupt model.bin */
        fs::path bp = t3.path / "router-teaching-v1" / "model.bin";
        Bytes broken = read_bytes_file(bp);
        broken.back() ^= 15u;
        write_bytes_atomic(bp, broken.data(), broken.size());
        REQUIRE(anpm_router_cycle_active_model(t3.path.c_str(), &out) == 1);
        json rej = json::parse(take_worker_json(out));
        REQUIRE(rej["rules"].empty());
        REQUIRE(rej.value("error", "").find("checksum") != std::string::npos);

        REQUIRE(anpm_router_cycle_enqueue_text(t3.path.c_str(), "Third", make_text_run("c3").dump().c_str(), 0, &out) == 1);
        anpm_workers_free(out);
        REQUIRE(anpm_router_cycle_run_once(t3.path.c_str(), opts.c_str(), MockTeacher::callback, &mt, &out) == -1);
        REQUIRE(std::string(anpm_workers_last_error()).find("checksum") != std::string::npos);
        REQUIRE(read_bytes_file(bp) == broken);
        anpm_workers_unregister_qualifier("override:conf");
    }

    /* 4. RAM reserve blocks before asking & before publication (with prepared/ preserved), then rejoins */
    {
        TempDir t4;
        MockTeacher mt;
        ProposalVerifierCtx vctx;
        REQUIRE(anpm_workers_register_qualifier("override:ram", proposal_verifier_cb, &vctx) == 1);
        std::string opts = R"({"verifier":"override:ram"})";
        char *out = nullptr;
        REQUIRE(anpm_router_cycle_enqueue_text(t4.path.c_str(), "RAM req", make_text_run("rm1").dump().c_str(), 0, &out) == 1);
        std::string wid = json::parse(take_worker_json(out))["id"];

        CountingRamHook h1{0, 0}; /* always low RAM */
        anpm_router_cycle_set_ram_check_hook(CountingRamHook::cb, &h1);
        REQUIRE(anpm_router_cycle_run_once(t4.path.c_str(), opts.c_str(), MockTeacher::callback, &mt, &out) == 1);
        REQUIRE(json::parse(take_worker_json(out))["decision"] == "retry");
        REQUIRE(mt.calls == 0);

        CountingRamHook h2{0, 4}; /* fail on 4th check: right before publication */
        anpm_router_cycle_set_ram_check_hook(CountingRamHook::cb, &h2);
        REQUIRE(anpm_router_cycle_run_once(t4.path.c_str(), opts.c_str(), MockTeacher::callback, &mt, &out) == 1);
        REQUIRE(json::parse(take_worker_json(out))["decision"] == "paused");
        REQUIRE(mt.calls == 1);
        REQUIRE(fs::is_regular_file(t4.path / "router-teaching-v1" / "prepared" / (wid + ".json")));

        anpm_router_cycle_set_ram_check_hook(nullptr, nullptr);
        mt.fail_if_called = true;
        std::string opts_skip = R"({"verifier":"override:ram","skip_ram_check":true})";
        REQUIRE(anpm_router_cycle_run_once(t4.path.c_str(), opts_skip.c_str(), MockTeacher::callback, &mt, &out) == 1);
        REQUIRE(json::parse(take_worker_json(out))["decision"] == "finished");
        REQUIRE(mt.calls == 1);
        anpm_workers_unregister_qualifier("override:ram");
    }
}

void test_router_worker_stale_claim_and_revisit() {
    ++g_tests_run;
    TempDir tmp;
    EnvGuard eg1("ANPM_ROUTER_TEACHING", "manual");
    EnvGuard eg2("ANPM_TEACHER_ADAPTER", "native");

    char *out = nullptr;
    REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "Worker item", make_text_run("wk1").dump().c_str(), 0, &out) == 1);
    std::string wid = json::parse(take_worker_json(out))["id"];

    /* Plant a stale .claim from a dead PID */
    fs::path claim = tmp.path / "router-teaching-v1" / "pending" / (wid + ".json.claim");
    write_json_durable(claim, {{"pid", 99999999}, {"claimed_at", 1.0}, {"id", wid}});
    REQUIRE(fs::is_regular_file(claim));

    MockTeacher mt;
    ProposalVerifierCtx vctx;
    REQUIRE(anpm_workers_register_qualifier("override:wk", proposal_verifier_cb, &vctx) == 1);
    json wopts = {{"verifier", "override:wk"}, {"force", true}, {"skip_ram_check", true},
                  {"max_cycles", 4}, {"exit_when_idle", true}, {"poll_interval_ms", 10}};
    REQUIRE(anpm_router_cycle_run_worker(tmp.path.c_str(), wopts.dump().c_str(),
                                         MockTeacher::callback, &mt, &out) == 1);
    json wres = json::parse(take_worker_json(out));
    REQUIRE(wres["completed"] == 1);
    REQUIRE(!fs::exists(claim));
    REQUIRE(fs::is_regular_file(tmp.path / "router-teaching-v1" / "worker-heartbeat.json"));
    anpm_workers_unregister_qualifier("override:wk");

    /* Revisit all archive versions writes version stamps */
    REQUIRE(anpm_router_cycle_revisit(tmp.path.c_str(), "all", &out) == 1);
    json rev = json::parse(take_worker_json(out));
    REQUIRE(rev.contains("explanation-review-scoped-v2"));
    REQUIRE(rev.contains("ordered-repeated-choice-review-v1"));
    REQUIRE(fs::is_regular_file(tmp.path / "router-teaching-v1" / "explanation-review-scoped-v2.json"));
}

void test_router_text_wrapper_and_nomination() {
    ++g_tests_run;
    /* Calendar agreement checks */
    REQUIRE(router_text_agreed("Sunday, 2026-12-13", "Sunday, 2026-12-13", "What day is tomorrow?", "calendar"));
    REQUIRE(router_text_agreed("Tomorrow is Sunday, December 13, 2026.", "Sunday, 2026-12-13", "What day is tomorrow?", "calendar"));
    REQUIRE(!router_text_agreed("Yesterday was Sunday, 2026-12-13.", "Sunday, 2026-12-13", "What day is tomorrow?", "calendar"));
    REQUIRE(!router_text_agreed("Monday, 2026-12-13", "Monday, 2026-12-13", "What day is tomorrow?", "calendar"));

    /* Changed measurements */
    auto temps = router_text_changed_measurements("Convert 50 F to C.", "temperature_conversion");
    REQUIRE(temps.size() == 2);
    REQUIRE(temps[0] == "Convert 95 F to C.");
    REQUIRE(temps[1] == "Convert 5 F to C.");
    auto pcts = router_text_changed_measurements("Compute 10% of 200 people.", "percentage_change");
    REQUIRE(pcts.size() == 3);

    /* Wrapper learning & serving on admitted temperature pathway */
    TempDir tmp;
    EnvGuard eg1("ANPM_ROUTER_TEACHING", "manual");
    EnvGuard eg2("ANPM_TEACHER_ADAPTER", "native");

    anpm_store *st = anpm_store_open(tmp.path.c_str(), 64ull << 20, "always", 1, nullptr, nullptr);
    REQUIRE(st != nullptr);
    char *b_c = nullptr, *c_c = nullptr, *p_c = nullptr, *prov_c = nullptr;
    REQUIRE(anpm_temp_bind("Convert 20 °C to °F.", &b_c) == 1);
    REQUIRE(anpm_temp_contract(b_c, &c_c) == 1);
    REQUIRE(anpm_temp_compose(b_c, &p_c) == 1);
    REQUIRE(anpm_store_admit(st, c_c, p_c, R"({"source":"test fixture"})", nullptr, &prov_c) == 1);
    anpm_domains_core_free(b_c);
    anpm_domains_core_free(c_c);
    anpm_domains_core_free(p_c);
    anpm_store_free(prov_c);
    anpm_store_close(st);

    json run = make_text_run("tw1", "68 °F");
    run["instant"] = "2026-12-12T02:30:00Z";
    run["default_zone"] = "UTC";
    char *out = nullptr;
    REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "Quick question: Convert 20 °C to °F.",
                                           run.dump().c_str(), 0, &out) == 1);
    anpm_workers_free(out);

    MockTeacher mt;
    mt.sequence = {"temperature_conversion", "INTRO"};
    REQUIRE(anpm_router_cycle_run_once(tmp.path.c_str(), R"({"skip_ram_check":true})",
                                       MockTeacher::callback, &mt, &out) == 1);
    json res = json::parse(take_worker_json(out));
    REQUIRE(res["completed"] == 1);
    REQUIRE(res["published"] == true);

    /* Serve wrapped prompt via verified intro rule */
    REQUIRE(anpm_router_text_serve(tmp.path.c_str(), "Quick question: convert 10 C to F?",
                                   "2026-12-12T02:30:00Z", "UTC", &out) == 1);
    json srv = json::parse(take_worker_json(out));
    REQUIRE(srv["run"]["answer"] == "10 °C = 50 °F.");
    /* Opposite direction not admitted for this contract scope -> abstains */
    REQUIRE(anpm_router_text_serve(tmp.path.c_str(), "Quick question: convert 68 F to C?",
                                   "2026-12-12T02:30:00Z", "UTC", &out) == 0);

    /* Nomination scoring */
    REQUIRE(anpm_router_cycle_active_model(tmp.path.c_str(), &out) == 1);
    json active = json::parse(take_worker_json(out));
    REQUIRE(anpm_router_text_nomination("Quick question: Convert 20 °C to °F.",
                                        active["rules"].dump().c_str(), &out) == 1);
    json nom = json::parse(take_worker_json(out));
    REQUIRE(nom["domain"] == "temperature_conversion");
    REQUIRE(nom["authority"] == "candidate only");
}

/* ============================================================================
 * 3. Teaching Agenda Tests (moc_teaching_agenda.py parity)
 * ============================================================================ */

void test_teaching_agenda() {
    ++g_tests_run;
    TempDir tmp;
    EnvGuard eg1("ANPM_ROUTER_TEACHING", "manual");
    EnvGuard eg2("ANPM_FIVE_W", "on");
    EnvGuard eg3("ANPM_TEACHER_ADAPTER", "native");

    /* BACKGROUND toggle */
    REQUIRE(anpm_agenda_background_get() == 0);
    anpm_agenda_background_set(1);
    REQUIRE(anpm_agenda_background_get() == 1);
    anpm_agenda_background_set(0);
    REQUIRE(anpm_agenda_background_get() == 0);

    /* Facets enqueue & dedup & ANPM_FIVE_W=off */
    char *out = nullptr;
    REQUIRE(anpm_agenda_enqueue_facets(tmp.path.c_str(), "Memory", "what", "memory", "t1", &out) == 1);
    json f1 = json::parse(take_worker_json(out));
    REQUIRE(f1["decision"] == "scheduled");
    REQUIRE(f1["queued"] == 4);

    REQUIRE(anpm_agenda_enqueue_facets(tmp.path.c_str(), "Memory", "what", "memory", "t2", &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["queued"] == 0);

    {
        EnvGuard off("ANPM_FIVE_W", "off");
        REQUIRE(anpm_agenda_enqueue_facets(tmp.path.c_str(), "Bridge", "what", "bridge", "t3", &out) == 1);
        REQUIRE(json::parse(take_worker_json(out))["decision"] == "disabled");
    }

    /* review_issue branches */
    auto check_issue = [&](const json &it, const json &res, const std::string &want) {
        char *is_c = nullptr;
        REQUIRE(anpm_agenda_review_issue(it.dump().c_str(), res.dump().c_str(), &is_c) == 1);
        REQUIRE(take_worker_json(is_c) == want);
    };
    check_issue({{"kind", "facet"}}, {{"decision", "verified"}}, "verified facet");
    check_issue({{"kind", "facet"}}, {{"decision", "withheld"}}, "unverified facet");
    check_issue({{"kind", "request"}}, {{"decision", "admitted"}}, "verified binding");
    check_issue({{"kind", "request"}, {"execution_status", "error"}}, {{"decision", "withheld"}}, "execution failed");
    check_issue({{"kind", "scene"}, {"qualified", false}}, {{"decision", "withheld"}}, "scene qualification withheld");
    check_issue({{"kind", "request"}}, {{"decision", "withheld"}, {"proposed_domain", "UNCLEAR"}}, "ambiguous or compound request");
    check_issue({{"kind", "request"}}, {{"decision", "withheld"}, {"proposed_domain", "NEW"}}, "unrepresented capability");
    check_issue({{"kind", "request"}}, {{"decision", "withheld"}, {"proposed_domain", "calendar"}}, "missing verified binding");

    /* Inquiry enqueue & study_inquiry (never publishes rules!) */
    json inq_item = {{"kind", "request"}, {"prompt", "Which of the two parts do you mean?"},
                     {"teacher_id", "t-inq"}, {"teacher_answer", "Please specify the part."}};
    json inq_res = {{"decision", "withheld"}, {"teaching_issue", "ambiguous or compound request"}};
    REQUIRE(anpm_agenda_enqueue_inquiry(tmp.path.c_str(), inq_item.dump().c_str(), inq_res.dump().c_str(), &out) == 1);
    std::string inq_id = json::parse(take_worker_json(out))["id"];
    json queued_inq = read_json_file(tmp.path / "router-teaching-v1" / "pending" / (inq_id + ".json"));

    MockTeacher inq_mt;
    inq_mt.fixed_answer = json({{"what", "choose part"}, {"who", "user"}, {"where", "assembly"},
                                {"when", "UNKNOWN"}, {"why", "unknown target"}}).dump();
    REQUIRE(anpm_agenda_study_inquiry(queued_inq.dump().c_str(), MockTeacher::callback, &inq_mt, &out) == 1);
    json fit = json::parse(take_worker_json(out));
    REQUIRE(fit["decision"] == "proposed");
    REQUIRE(fit["rules"].empty());
    REQUIRE(fit["five_w"]["where"] == "assembly");
    REQUIRE(fit["facet_positions"] == 7);

    /* study_facet acquires verified explanation + claim into store */
    TempDir t_facet;
    ConceptRequest ram_what{"RAM", "what", "", ""};
    json facet_item = {
        {"kind", "facet"}, {"subject", "RAM"}, {"facet", "what"},
        {"root_id", ram_what.root_id()}, {"teacher_id", "t0"},
        {"teacher_adapter", "native"}, {"prompt", "What is RAM?"}
    };
    std::string ram_ans = "RAM is fast volatile working memory used by a computer to hold active programs and data.";
    std::string raw_sha = sha256_hex(ram_ans);
    int last_nib = (raw_sha.back() >= '0' && raw_sha.back() <= '9') ? (raw_sha.back() - '0')
                                                                    : (10 + raw_sha.back() - 'a');
    std::string exp_ab = (last_nib % 2 == 0) ? "A" : "B";
    MockTeacher facet_mt;
    facet_mt.sequence = {ram_ans, exp_ab, "INSUFFICIENT"};
    REQUIRE(anpm_agenda_study_facet(t_facet.path.c_str(), facet_item.dump().c_str(),
                                    MockTeacher::callback, &facet_mt, &out) == 1);
    json fres = json::parse(take_worker_json(out));
    REQUIRE(fres["decision"] == "verified");
    REQUIRE(fres["scope"] == "local");
    REQUIRE(!fres["claim_id"].get<std::string>().empty());

    /* teach_concept_wording distinguishes what vs who */
    auto stored = concept_stored(t_facet.path.string(), ram_what);
    REQUIRE(stored.has_value());
    json cw_item = {
        {"id", "cw1"}, {"prompt", "What is RAM?"},
        {"concept", {{"graph_id", ram_what.graph_id()}, {"source_id", stored->source_id},
                     {"claim_id", stored->claim_status["claim_id"]}}}
    };
    MockTeacher cw_mt;
    cw_mt.sequence = {"DEFINITION", "BENEFICIARY"};
    REQUIRE(anpm_agenda_teach_concept_wording(t_facet.path.c_str(), cw_item.dump().c_str(),
                                              MockTeacher::callback, &cw_mt, &out) == 1);
    json cw_res = json::parse(take_worker_json(out));
    REQUIRE(cw_res["decision"] == "verified");
    REQUIRE(cw_res["rules"].size() == 1);
    REQUIRE(cw_res["rules"][0]["use"] == "nomination");

    /* Mismatched source_id returns 0 without calling teacher */
    cw_item["concept"]["source_id"] = "other-source";
    MockTeacher no_call;
    no_call.fail_if_called = true;
    REQUIRE(anpm_agenda_teach_concept_wording(t_facet.path.c_str(), cw_item.dump().c_str(),
                                              MockTeacher::callback, &no_call, &out) == 0);
    REQUIRE(no_call.calls == 0);

    /* agenda status reports coverage */
    REQUIRE(anpm_agenda_status(t_facet.path.c_str(), &out) == 1);
    json ast = json::parse(take_worker_json(out));
    REQUIRE(ast["coverage"]["RAM"]["what"] == "local");
}

/* ============================================================================
 * 4. Curriculum, Component, Boundary & Phase 3 Batch Tests
 * ============================================================================ */

void test_curriculum_trainer_and_recovery() {
    ++g_tests_run;
    TempDir tmp;
    fs::path store_dir = tmp.path / "store";
    fs::path journal_dir = tmp.path / "journal";
    fs::path manifest_path = tmp.path / "curriculum.json";

    json manifest = {
        {"schema", "anpm.curriculum.v1"},
        {"id", "unit-numeric-v1"},
        {"source", "unit-test"},
        {"examples", json::array({
            {{"id", "pct1"}, {"domain", "percentage_change"}, {"prompt", "What is 15% of 60 litres?"}},
            {{"id", "fee1"}, {"prompt", "A purchase starts at USD 64. Add a fixed handling fee of USD 7. What is the new total?"},
             {"base", "64"}, {"parameter", "7"}, {"operation", "flat_fee"}}
        })}
    };
    REQUIRE(anpm_curriculum_write_durable(manifest_path.c_str(), manifest.dump().c_str()) == 1);

    char *out = nullptr;
    REQUIRE(anpm_curriculum_load_manifest(manifest_path.c_str(), &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["id"] == "unit-numeric-v1");

    /* Invalid manifest (eval split) must be rejected */
    fs::path bad_m = tmp.path / "bad.json";
    json bad_manifest = manifest;
    bad_manifest["examples"][0]["split"] = "eval";
    REQUIRE(anpm_curriculum_write_durable(bad_m.c_str(), bad_manifest.dump().c_str()) == 1);
    REQUIRE(anpm_curriculum_load_manifest(bad_m.c_str(), &out) == -1);
    REQUIRE(std::string(anpm_workers_last_error()).find("evaluation split") != std::string::npos);

    /* Run curriculum with mock teacher */
    struct NumTeacher {
        int calls = 0;
        static int cb(const char *query, const char * /*meta*/, void *vctx, char **resp_out) {
            auto *self = static_cast<NumTeacher *>(vctx);
            ++self->calls;
            std::string q(query);
            json rec;
            if (q.find("litres") != std::string::npos) {
                rec = native_receipt("num-pct", "9 litres\n60 * (15/100) = 9");
            } else {
                rec = native_receipt("num-fee", "USD 71\n64 + 7 = 71");
            }
            *resp_out = dup_string(rec.dump());
            return 1;
        }
    } nt;

    json opts = {{"journal", journal_dir.string()}, {"skip_ram_check", true}};
    REQUIRE(anpm_curriculum_run(store_dir.c_str(), manifest_path.c_str(), opts.dump().c_str(),
                                NumTeacher::cb, &nt, &out) == 1);
    json res1 = json::parse(take_worker_json(out));
    REQUIRE(res1["success"] == true);
    REQUIRE(res1["counts"]["admitted"] == 2);
    REQUIRE(nt.calls == 2);

    /* Second run on same journal reuses durable jobs with ZERO extra teacher calls! */
    MockTeacher forbid;
    forbid.fail_if_called = true;
    REQUIRE(anpm_curriculum_run(store_dir.c_str(), manifest_path.c_str(), opts.dump().c_str(),
                                MockTeacher::callback, &forbid, &out) == 1);
    json res2 = json::parse(take_worker_json(out));
    REQUIRE(res2["success"] == true);
    REQUIRE(res2["budget"]["reused"] == 2);
    REQUIRE(res2["budget"]["taught"] == 0);
    REQUIRE(forbid.calls == 0);

    /* Simulated crash recovery: reset one status file to "working" -> recovers without teacher call */
    std::string pct_key = digest_json(manifest["examples"][0]);
    write_json_durable(journal_dir / "status" / (pct_key + ".json"),
                       {{"job_id", pct_key}, {"status", "working"}, {"attempts", 1}});
    REQUIRE(anpm_curriculum_run(store_dir.c_str(), manifest_path.c_str(), opts.dump().c_str(),
                                MockTeacher::callback, &forbid, &out) == 1);
    json res3 = json::parse(take_worker_json(out));
    REQUIRE(res3["success"] == true);
    REQUIRE(forbid.calls == 0);
    json recovered_status = read_json_file(journal_dir / "status" / (pct_key + ".json"));
    REQUIRE(recovered_status["attempts"] == 2);

    /* Different store with same journal must fail */
    fs::path other_store = tmp.path / "other_store";
    REQUIRE(anpm_curriculum_run(other_store.c_str(), manifest_path.c_str(), opts.dump().c_str(),
                                MockTeacher::callback, &forbid, &out) == -1);
    REQUIRE(std::string(anpm_workers_last_error()).find("different ANPM checkpoint") != std::string::npos);
}

void test_component_and_boundary_curricula() {
    ++g_tests_run;
    TempDir tmp;
    EnvGuard eg1("ANPM_ROUTER_TEACHING", "manual");
    EnvGuard eg2("ANPM_COMPONENT_CURRICULUM", "on");
    EnvGuard eg3("ANPM_TEACHER_ADAPTER", "native");
    EnvGuard eg4("ANPM_FIVE_W", "on");

    /* Component curriculum authenticity & tampering */
    ConceptRequest econ{"economics", "what", "", ""};
    char *out = nullptr;
    json creq = {{"subject", "economics"}, {"facet", "what"}, {"source_id", "lesson1"}};
    REQUIRE(anpm_component_curriculum_connect(tmp.path.c_str(), creq.dump().c_str(), &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["decision"] == "withheld");

    json trial = {
        {"domain", "explanation"}, {"relation", econ.relation()}, {"source_id", "lesson1"},
        {"teacher_id", "inkling-source1"},
        {"checks", {{"target", true}, {"control", true}}},
        {"evidence", {{"teacher_provider", "Inkling 2 Mini"}, {"teacher_adapter", "native"}}}
    };
    char *tr_c = nullptr;
    REQUIRE(anpm_claims_record_trial(tmp.path.c_str(), trial.dump().c_str(), &tr_c) == 1);
    json active = json::parse(tr_c);
    anpm_claims_free(tr_c);

    REQUIRE(anpm_component_curriculum_connect(tmp.path.c_str(), creq.dump().c_str(), &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["decision"] == "queued");
    REQUIRE(anpm_component_curriculum_connect(tmp.path.c_str(), creq.dump().c_str(), &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["decision"] == "duplicate");

    /* Non-matching facet/refinement returns 0 */
    json creq_why = {{"subject", "economics"}, {"facet", "why"}, {"source_id", "lesson1"}};
    REQUIRE(anpm_component_curriculum_connect(tmp.path.c_str(), creq_why.dump().c_str(), &out) == 0);

    /* Tamper witness JSON -> withheld; delete witness -> unavailable */
    fs::path wfile = tmp.path / "teaching-v1" / "claims" / active["claim_id"].get<std::string>() /
                     (active["evidence_id"].get<std::string>() + ".json");
    json tampered = read_json_file(wfile);
    tampered["evidence"]["teacher_provider"] = "Edited";
    write_json_durable(wfile, tampered);
    REQUIRE(anpm_component_curriculum_connect(tmp.path.c_str(), creq.dump().c_str(), &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["decision"] == "withheld");
    fs::remove(wfile);
    REQUIRE(anpm_component_curriculum_connect(tmp.path.c_str(), creq.dump().c_str(), &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["decision"] == "unavailable");

    /* Boundary curriculum capacity bind & full study flow */
    TempDir tb;
    auto ram_ex = capacity_bind("I have 13 GB of available RAM. The workload needs 19 GB of RAM in total. Would more RAM help?");
    REQUIRE(ram_ex.has_value());
    REQUIRE(ram_ex->rank() == -1);
    auto seat_ex = capacity_bind("I have 27 available seats. The event needs 19 seats in total. Would more seats help?");
    REQUIRE(seat_ex.has_value());
    REQUIRE(seat_ex->rank() == 1);
    REQUIRE(!capacity_bind("I have 13 available medicines. The event needs 19 medicines in total. Would more medicines help?").has_value());

    /* Admit a verified RAM "who" explanation via study_facet */
    ConceptRequest ram_who{"RAM", "who", "", ""};
    json f_who = {
        {"kind", "facet"}, {"subject", "RAM"}, {"facet", "who"},
        {"root_id", ram_who.root_id()}, {"teacher_id", "t-who"},
        {"teacher_adapter", "native"}, {"prompt", "Who benefits most from RAM?"}
    };
    std::string who_ans = "Users running memory-intensive workloads such as video editing and virtual machines benefit most from additional RAM.";
    std::string who_sha = sha256_hex(who_ans);
    int nib = (who_sha.back() >= '0' && who_sha.back() <= '9') ? (who_sha.back() - '0') : (10 + who_sha.back() - 'a');
    MockTeacher who_mt;
    who_mt.sequence = {who_ans, (nib % 2 == 0) ? "A" : "B", "INSUFFICIENT"};
    REQUIRE(anpm_agenda_study_facet(tb.path.c_str(), f_who.dump().c_str(),
                                    MockTeacher::callback, &who_mt, &out) == 1);
    REQUIRE(json::parse(take_worker_json(out))["decision"] == "verified");

    auto stored_who = concept_stored(tb.path.string(), ram_who);
    REQUIRE(stored_who.has_value());

    /* Admit verified capacity program for RAM */
    anpm_store *st = anpm_store_open(tb.path.c_str(), 64ull << 20, "always", 1, nullptr, nullptr);
    REQUIRE(st != nullptr);
    json cap_prog = {"read_capacity", "read_requirement", "compare_capacity", "choose_effect_012", "mechanism_paging"};
    char *prov_c = nullptr;
    REQUIRE(anpm_store_admit(st, ram_ex->contract().dump().c_str(), cap_prog.dump().c_str(),
                             R"({"teacher_request_id":"cap-1"})", nullptr, &prov_c) == 1);
    anpm_store_free(prov_c);
    anpm_store_close(st);

    /* Connect schedules boundary item */
    json b_conn_req = {
        {"subject", "RAM"}, {"facet", "who"}, {"source_id", stored_who->source_id},
        {"run", {{"route", "moc"}, {"answer", "Source passage."},
                 {"concept_explanation", {{"links", json::array()}, {"claim_id", stored_who->claim_status["claim_id"]}}}}}
    };
    REQUIRE(anpm_boundary_curriculum_connect(tb.path.c_str(), b_conn_req.dump().c_str(), &out) == 1);
    json b_conn_res = json::parse(take_worker_json(out));
    REQUIRE(b_conn_res["capacity_curriculum"]["decision"] == "queued");
    std::string b_id = b_conn_res["capacity_curriculum"]["id"];
    json b_item = read_json_file(tb.path / "router-teaching-v1" / "pending" / (b_id + ".json"));

    /* Run boundary study with mock teacher passing 3 applicability probes */
    int byte0 = std::stoi(stored_who->source_id.substr(0, 2), nullptr, 16);
    std::string p1_want = (byte0 % 2 != 0) ? "A" : "B";
    MockTeacher b_mt;
    b_mt.sequence = {p1_want, "INSUFFICIENT", "ONE"};
    REQUIRE(anpm_boundary_curriculum_study(tb.path.c_str(), b_item.dump().c_str(),
                                           MockTeacher::callback, &b_mt, &out) == 1);
    json b_study = json::parse(take_worker_json(out));
    REQUIRE(b_study["decision"] == "verified");

    /* Now connect augments run answer with the two contrasting examples! */
    REQUIRE(anpm_boundary_curriculum_connect(tb.path.c_str(), b_conn_req.dump().c_str(), &out) == 1);
    json b_aug = json::parse(take_worker_json(out));
    REQUIRE(b_aug["answer"].get<std::string>().find("Two examples with the same requirement") != std::string::npos);
    REQUIRE(b_aug["concept_explanation"]["links"].size() == 1);
}

void test_phase3_batch_driver() {
    ++g_tests_run;
    TempDir tmp;
    EnvGuard eg1("ANPM_ROUTER_TEACHING", "manual");
    EnvGuard eg2("ANPM_TEACHER_ADAPTER", "native");
    EnvGuard eg3("ANPM_FIVE_W", "off");

    fs::path store_dir = tmp.path / "store";
    fs::path out_dir = tmp.path / "batch_out";
    ensure_dir(store_dir);

    /* Reject non-train split */
    json bad_batch = {
        {"schema", "anpm.external-stimuli.v1"}, {"split", "eval"},
        {"eligible_for_training", true}, {"offset", 0},
        {"examples", json::array({{{"id", "ex1"}, {"prompt", "Hello"}}})}
    };
    char *out = nullptr;
    REQUIRE(anpm_phase3_batch_run(store_dir.c_str(), bad_batch.dump().c_str(), out_dir.c_str(),
                                  R"({"allow_manual":true,"skip_ram_check":true})", nullptr, nullptr, &out) == -1);

    /* Valid train batch */
    json good_batch = {
        {"schema", "anpm.external-stimuli.v1"}, {"split", "train"},
        {"eligible_for_training", true}, {"offset", 0},
        {"examples", json::array({
            {{"id", "s1"}, {"source_component", "smoke"}, {"prompt", "Write a short haiku."}},
            {{"id", "s2"}, {"source_component", "smoke"}, {"prompt", "Describe a blue cube."}}
        })}
    };
    MockTeacher mt;
    mt.sequence = {"Autumn leaves fall down.", "NEW", "A blue cube sits still.", "NEW"};
    json opts = {{"allow_manual", true}, {"skip_ram_check", true}, {"drain_inline", true}};
    REQUIRE(anpm_phase3_batch_run(store_dir.c_str(), good_batch.dump().c_str(), out_dir.c_str(),
                                  opts.dump().c_str(), MockTeacher::callback, &mt, &out) == 1);
    json bres = json::parse(take_worker_json(out));
    REQUIRE(bres["rows"].size() == 2);
    REQUIRE(fs::is_regular_file(out_dir / "manifest.json"));
    REQUIRE(fs::is_regular_file(out_dir / "row-1.json"));
    REQUIRE(fs::is_regular_file(out_dir / "row-2.json"));
    REQUIRE(fs::is_regular_file(out_dir / "results.json"));

    /* Resuming the same batch makes zero additional teacher calls */
    MockTeacher forbid;
    forbid.fail_if_called = true;
    REQUIRE(anpm_phase3_batch_run(store_dir.c_str(), good_batch.dump().c_str(), out_dir.c_str(),
                                  opts.dump().c_str(), MockTeacher::callback, &forbid, &out) == 1);
    anpm_workers_free(out);
    REQUIRE(forbid.calls == 0);
}

/* ============================================================================
 * 5. Evidence Audit & Tamper Detection Tests (moc_evidence.py parity)
 * ============================================================================ */

void test_evidence_audit_and_tamper_detection() {
    ++g_tests_run;
    TempDir tmp;
    EnvGuard eg1("ANPM_ROUTER_TEACHING", "manual");
    EnvGuard eg2("ANPM_TEACHER_ADAPTER", "native");

    /* Build a clean store with: checkpoint .apm, router model.bin, claim + witness, explanation */
    anpm_store *st = anpm_store_open(tmp.path.c_str(), 64ull << 20, "always", 1, nullptr, nullptr);
    REQUIRE(st != nullptr);
    char *prov_c = nullptr;
    json c1 = {{"domain", "temperature_conversion"}, {"operation", "c_to_f"}};
    REQUIRE(anpm_store_admit(st, c1.dump().c_str(), R"(["c_to_f"])",
                             R"({"teacher_request_id":"tr1"})", nullptr, &prov_c) == 1);
    anpm_store_free(prov_c);
    anpm_store_close(st);

    /* Publish router bank */
    MockTeacher mt;
    ProposalVerifierCtx vctx;
    REQUIRE(anpm_workers_register_qualifier("override:ev", proposal_verifier_cb, &vctx) == 1);
    char *out = nullptr;
    REQUIRE(anpm_router_cycle_enqueue_text(tmp.path.c_str(), "Ev prompt", make_text_run("ev1").dump().c_str(), 0, &out) == 1);
    anpm_workers_free(out);
    REQUIRE(anpm_router_cycle_run_once(tmp.path.c_str(), R"({"verifier":"override:ev","skip_ram_check":true})",
                                       MockTeacher::callback, &mt, &out) == 1);
    anpm_workers_free(out);
    anpm_workers_unregister_qualifier("override:ev");

    /* Record claim + explanation */
    ConceptRequest ram{"RAM", "what", "", ""};
    json f_item = {{"kind", "facet"}, {"subject", "RAM"}, {"facet", "what"},
                   {"root_id", ram.root_id()}, {"teacher_id", "t-ev"},
                   {"teacher_adapter", "native"}, {"prompt", "What is RAM?"}};
    std::string ans = "RAM stores working memory for currently running programs and operating system processes.";
    std::string sha = sha256_hex(ans);
    int nib = (sha.back() >= '0' && sha.back() <= '9') ? (sha.back() - '0') : (10 + sha.back() - 'a');
    MockTeacher fm;
    fm.sequence = {ans, (nib % 2 == 0) ? "A" : "B", "INSUFFICIENT"};
    REQUIRE(anpm_agenda_study_facet(tmp.path.c_str(), f_item.dump().c_str(),
                                    MockTeacher::callback, &fm, &out) == 1);
    anpm_workers_free(out);

    /* 1. Clean store audit must pass with valid=true, tamper_detected=false */
    REQUIRE(anpm_evidence_audit_store(tmp.path.c_str(), nullptr, &out) == 1);
    json clean = json::parse(take_worker_json(out));
    REQUIRE(clean["valid"] == true);
    REQUIRE(clean["tamper_detected"] == false);
    REQUIRE(clean["summary"]["checkpoints_valid"] == 1);
    REQUIRE(clean["summary"]["router_bank_valid"] == true);
    REQUIRE(clean["summary"]["claims_valid"] == 1);
    REQUIRE(clean["summary"]["witnesses_valid"] == 1);
    REQUIRE(clean["summary"]["explanations_valid"] == true);
    /* Link inventory is an object. Even one rejected file must invalidate the audit. */
    ensure_dir(tmp.path / "context-links");
    const auto bad_link = tmp.path / "context-links" / (std::string(64, '0') + ".acl");
    write_json_durable(bad_link, {{"kind", "not-an-edge"}});
    REQUIRE(anpm_evidence_audit_store(tmp.path.c_str(), nullptr, &out) == 1);
    auto broken = json::parse(take_worker_json(out));
    REQUIRE(broken.at("valid") == false);
    REQUIRE(broken.at("issues").at(0).at("kind") == "dendrite");
    REQUIRE(fs::remove(bad_link));

    /* 2. Verify individual desktop-study manifest & case_status parity */
    json study = {
        {"schema", "anpm.desktop-study.v1"},
        {"title", "Unit study"},
        {"description", "Parity check"},
        {"iteration", "context-roots"},
        {"metrics", json::array({{{"label", "Score"}, {"value", "1/1"}, {"scope", "all"}}})},
        {"method", json::array({{{"label", "Protocol"}, {"value", "Offline"}}})},
        {"sources", json::array({"results.json"})},
        {"cases", json::array({
            {{"name", "c1"}, {"group", "g"}, {"expected", json::array({"lookup", "compute"})},
             {"predicted", json::array({"compute"})}, {"correct", false}},
            {{"name", "c2"}, {"group", "g"}, {"expected", json::array({"compute"})},
             {"predicted", json::array()}, {"correct", false}},
            {{"name", "c3"}, {"group", "g"}, {"expected", json::array()},
             {"predicted", json::array()}, {"correct", true}},
            {{"name", "c4"}, {"group", "g"}, {"expected", "ok"}, {"predicted", "ok"}, {"correct", true}}
        })}
    };
    REQUIRE(anpm_evidence_verify_record(tmp.path.c_str(), study.dump().c_str(), &out) == 1);
    json sver = json::parse(take_worker_json(out));
    REQUIRE(sver["valid"] == true);
    REQUIRE(sver["case_statuses"]["Partial"] == 1);
    REQUIRE(sver["case_statuses"]["Abstained"] == 1);
    REQUIRE(sver["case_statuses"]["Correct abstention"] == 1);
    REQUIRE(sver["case_statuses"]["Correct"] == 1);

    /* 3. Tamper detection: flip 1 byte in .apm checkpoint */
    fs::path apm_path;
    for (const auto &e : fs::directory_iterator(tmp.path)) {
        if (e.is_regular_file() && e.path().extension() == ".apm") {
            apm_path = e.path();
            break;
        }
    }
    REQUIRE(!apm_path.empty());
    Bytes apm_orig = read_bytes_file(apm_path);
    Bytes apm_bad = apm_orig;
    apm_bad.back() ^= 0xFFu;
    write_bytes_atomic(apm_path, apm_bad.data(), apm_bad.size());

    REQUIRE(anpm_evidence_verify_record(tmp.path.c_str(), apm_path.c_str(), &out) == 0);
    REQUIRE(json::parse(take_worker_json(out))["tampered"] == true);
    REQUIRE(anpm_evidence_audit_store(tmp.path.c_str(), nullptr, &out) == 1);
    json t_rep = json::parse(take_worker_json(out));
    REQUIRE(t_rep["tamper_detected"] == true);
    REQUIRE(t_rep["summary"]["checkpoints_invalid"] == 1);

    /* Restore .apm, tamper explanations state.bin */
    write_bytes_atomic(apm_path, apm_orig.data(), apm_orig.size());
    fs::path state_bin = tmp.path / "explanations-v1" / "state.bin";
    Bytes sb_bad = read_bytes_file(state_bin);
    sb_bad.back() ^= 0x01u;
    write_bytes_atomic(state_bin, sb_bad.data(), sb_bad.size());
    REQUIRE(anpm_evidence_verify_record(tmp.path.c_str(), state_bin.c_str(), &out) == 0);
    REQUIRE(json::parse(take_worker_json(out))["tampered"] == true);

    /* Tamper router model.bin */
    fs::path mb = tmp.path / "router-teaching-v1" / "model.bin";
    Bytes mb_bad = read_bytes_file(mb);
    mb_bad.back() ^= 0x01u;
    write_bytes_atomic(mb, mb_bad.data(), mb_bad.size());
    REQUIRE(anpm_evidence_verify_record(tmp.path.c_str(), mb.c_str(), &out) == 0);
    REQUIRE(json::parse(take_worker_json(out))["tampered"] == true);
}

} // namespace

int main() {
    test_bplist_and_router_bank();
    test_router_cycle_dedup_publish_and_cold_proof();
    test_semantic_preflight_and_cold_recovery();
    test_router_cycle_capture_limits_scene_and_interrupted();
    test_router_cycle_concurrency_retry_conflict_corrupt_and_ram();
    test_router_worker_stale_claim_and_revisit();
    test_router_text_wrapper_and_nomination();
    test_teaching_agenda();
    test_curriculum_trainer_and_recovery();
    test_component_and_boundary_curricula();
    test_phase3_batch_driver();
    test_evidence_audit_and_tamper_detection();

    std::cout << "workers_test: " << g_tests_run << " test suites passed ("
              << g_checks_run << " checks)\n";
    return 0;
}
