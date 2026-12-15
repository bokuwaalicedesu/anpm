#include "anpm/arena.h"
#include "anpm/goods_ir.h"
#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/sleep.h"
#include "anpm/store.h"

#include <dlfcn.h>
#include <link.h>
#include <nlohmann/json.hpp>
#include <openssl/sha.h>

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <set>
#include <sstream>
#include <string>
#include <sys/stat.h>
#include <sys/wait.h>
#include <thread>
#include <unistd.h>
#include <vector>

using json = nlohmann::json;
namespace fs = std::filesystem;

#define REQUIRE(cond)                                                                              \
    do {                                                                                           \
        if (!(cond)) {                                                                             \
            std::cerr << "FAIL at " << __FILE__ << ":" << __LINE__ << ": " #cond                   \
                      << " (sleep_err=\"" << anpm_sleep_last_error() << "\" store_err=\""          \
                      << anpm_store_last_error() << "\")\n";                                       \
            std::exit(1);                                                                          \
        }                                                                                          \
    } while (0)

namespace {

std::string take_sleep_str(char *p) {
    REQUIRE(p != nullptr);
    std::string s(p);
    anpm_sleep_free(p);
    return s;
}

std::string take_store_str(char *p) {
    REQUIRE(p != nullptr);
    std::string s(p);
    anpm_store_free(p);
    return s;
}

std::string sha256_hex(const void *data, size_t len) {
    uint8_t d[32]{};
    SHA256(static_cast<const unsigned char *>(data), len, d);
    static constexpr char kHex[] = "0123456789abcdef";
    std::string out;
    out.reserve(64);
    for (uint8_t b : d) {
        out.push_back(kHex[b >> 4]);
        out.push_back(kHex[b & 0x0f]);
    }
    return out;
}

std::string read_file_str(const fs::path &p) {
    std::ifstream in(p, std::ios::binary);
    REQUIRE(in.good());
    std::ostringstream ss;
    ss << in.rdbuf();
    return ss.str();
}

void write_file_str(const fs::path &p, const std::string &s) {
    if (p.has_parent_path()) fs::create_directories(p.parent_path());
    std::ofstream out(p, std::ios::binary | std::ios::trunc);
    REQUIRE(out.good());
    out.write(s.data(), static_cast<std::streamsize>(s.size()));
    REQUIRE(out.good());
}

struct TempDir {
    fs::path path;
    explicit TempDir(const char *prefix = "/tmp/anpm_sleep_test_XXXXXX") {
        std::string tmpl(prefix);
        std::vector<char> buf(tmpl.begin(), tmpl.end());
        buf.push_back('\0');
        char *res = ::mkdtemp(buf.data());
        REQUIRE(res != nullptr);
        path = fs::weakly_canonical(fs::path(res));
    }
    ~TempDir() {
        std::error_code ec;
        fs::remove_all(path, ec);
    }
};

void extract_tar_gz(const fs::path &archive, const fs::path &dest) {
    fs::create_directories(dest);
    pid_t pid = ::fork();
    REQUIRE(pid >= 0);
    if (pid == 0) {
        ::execlp("tar", "tar", "-xzf", archive.c_str(), "-C", dest.c_str(), nullptr);
        ::_exit(127);
    }
    int status = 0;
    REQUIRE(::waitpid(pid, &status, 0) == pid);
    REQUIRE(WIFEXITED(status) && WEXITSTATUS(status) == 0);
}

fs::path repo_root() {
    if (const char *env = std::getenv("ANPM_REPO_ROOT"); env && *env) return fs::path(env);
    return fs::path("/home/david/projects/anpm");
}

std::string contract_hex(const json &c) {
    char hex[65]{};
    REQUIRE(anpm_contract_id(c.dump().c_str(), hex) == 1);
    return std::string(hex);
}

/* ============================================================================
 * 1. Packed Layout Selection
 * ============================================================================ */
void test_packed_selection() {
    auto make_row = [](const std::string &name, int64_t size, json p95 = 100,
                       bool pre = true, bool sealed = true, std::string arm = "direct") {
        return json{
            {"id", "direct:" + name},
            {"layout", name},
            {"arm", arm},
            {"packed_bytes", size},
            {"public_p95_us", p95},
            {"preflight_passed", pre},
            {"sealed_passed", sealed},
        };
    };

    json incumbent = make_row("local", 100);
    json discounted = make_row("shared", 90, 110);
    discounted["accounted_resident_bytes"] = 1000000000;
    json rows = json::array({
        incumbent,
        make_row("less", 89, 120),
        make_row("even", 100, 20),
        make_row("known-bad", 1, 100, true, false),
        make_row("wrong-root", 2, 100, false, true),
        make_row("expanded", 3, 100, true, true, "expanded"),
        make_row("absent-time", 4, nullptr),
        make_row("oversized", 110, 10),
        discounted,
    });

    char *out = nullptr;
    REQUIRE(anpm_packed_ranked_challengers(rows.dump().c_str(), "direct:local", 110.0, &out) == 1);
    json ranked = json::parse(take_sleep_str(out));
    REQUIRE(ranked.size() == 1 && ranked[0]["layout"] == "shared");

    REQUIRE(anpm_packed_select_layout(rows.dump().c_str(), "direct:local", 99.0, &out) == 1);
    json sel1 = json::parse(take_sleep_str(out));
    REQUIRE(sel1["id"] == "direct:local");

    json tie_rows = json::array({incumbent, discounted, make_row("tie", 90, 100)});
    REQUIRE(anpm_packed_select_layout(tie_rows.dump().c_str(), "direct:local", 110.0, &out) == 1);
    json sel2 = json::parse(take_sleep_str(out));
    REQUIRE(sel2["layout"] == "tie");

    /* Invalid limits / baselines must fail */
    REQUIRE(anpm_packed_ranked_challengers(rows.dump().c_str(), "direct:local", 0.0, &out) < 0);
    REQUIRE(anpm_packed_ranked_challengers(rows.dump().c_str(), "direct:local", NAN, &out) < 0);

    /* Qualified slots distinguish head/policy/runtime */
    char *slot1 = nullptr, *slot2 = nullptr;
    json head0 = {{"active", nullptr}, {"revision", 0}};
    json head4 = {{"active", "other"}, {"revision", 4}};
    REQUIRE(anpm_packed_qualified_slot("/proof", "source", head0.dump().c_str(), "runtime", &slot1) == 1);
    std::string s1 = take_sleep_str(slot1);
    REQUIRE(s1 == std::string("/proof/source/") + anpm_sleep_selection_policy() + "/head-0-canonical/runtime");
    REQUIRE(anpm_packed_qualified_slot("/proof", "source", head4.dump().c_str(), "runtime", &slot2) == 1);
    std::string s2 = take_sleep_str(slot2);
    REQUIRE(s2 != s1);
    REQUIRE(s2.find("head-4-other/runtime") != std::string::npos);

    std::cout << "[PASS] test_packed_selection\n";
}

/* ============================================================================
 * 2. Foreground Priority & Cross-Process Yield
 * ============================================================================ */
void test_foreground_priority() {
    TempDir tmp;
    fs::path store = tmp.path / "store";
    fs::create_directories(store);

    REQUIRE(anpm_sleep_priority_busy(store.c_str()) == 0);
    uint64_t tok1 = 0, tok2 = 0;
    REQUIRE(anpm_sleep_priority_enter(store.c_str(), &tok1) == 1);
    REQUIRE(anpm_sleep_priority_busy(store.c_str()) == 1);
    REQUIRE(anpm_sleep_priority_enter(store.c_str(), &tok2) == 1);
    REQUIRE(tok1 != tok2);
    REQUIRE(anpm_sleep_priority_wait_idle(store.c_str(), 0.02) == 0);

    REQUIRE(anpm_sleep_priority_leave(store.c_str(), tok1) == 1);
    REQUIRE(anpm_sleep_priority_busy(store.c_str()) == 1);

    std::thread releaser([&]() {
        std::this_thread::sleep_for(std::chrono::milliseconds(30));
        REQUIRE(anpm_sleep_priority_leave(store.c_str(), tok2) == 1);
    });
    REQUIRE(anpm_sleep_priority_wait_idle(store.c_str(), 2.0) == 1);
    releaser.join();
    REQUIRE(anpm_sleep_priority_busy(store.c_str()) == 0);

    /* Cross-process foreground priority check */
    int p_ready[2], p_go[2];
    REQUIRE(::pipe(p_ready) == 0 && ::pipe(p_go) == 0);
    pid_t pid = ::fork();
    REQUIRE(pid >= 0);
    if (pid == 0) {
        ::close(p_ready[0]);
        ::close(p_go[1]);
        uint64_t ctok = 0;
        if (anpm_sleep_priority_enter(store.c_str(), &ctok) != 1) ::_exit(2);
        char b = '1';
        ssize_t wn = ::write(p_ready[1], &b, 1);
        ssize_t rn = ::read(p_go[0], &b, 1);
        (void)wn;
        (void)rn;
        (void)anpm_sleep_priority_leave(store.c_str(), ctok);
        (void)anpm_auto_sleep_shutdown(store.c_str());
        ::_exit(0);
    }
    ::close(p_ready[1]);
    ::close(p_go[0]);
    char ready = 0;
    REQUIRE(::read(p_ready[0], &ready, 1) == 1);
    REQUIRE(anpm_sleep_priority_busy(store.c_str()) == 1);
    REQUIRE(::write(p_go[1], "x", 1) == 1);
    int st = 0;
    REQUIRE(::waitpid(pid, &st, 0) == pid);
    REQUIRE(WIFEXITED(st) && WEXITSTATUS(st) == 0);
    ::close(p_ready[0]);
    ::close(p_go[1]);
    REQUIRE(anpm_sleep_priority_busy(store.c_str()) == 0);
    REQUIRE(anpm_auto_sleep_shutdown(store.c_str()) == 1);

    std::cout << "[PASS] test_foreground_priority\n";
}

/* ============================================================================
 * 3. Sleep Scan Priority (moc_sleep_priority)
 * ============================================================================ */
void test_sleep_priority_scan() {
    TempDir tmp;
    fs::path root = tmp.path;
    std::vector<json> items;
    json roots_json = json::array();
    for (int i = 0; i < 9; ++i) {
        json c = {{"domain", "example"}, {"operation", std::to_string(i)}};
        items.push_back(c);
        roots_json.push_back({{"contract", c}, {"key_hex", contract_hex(c)}, {"changed_ns", i}});
    }

    char *link_c = nullptr;
    REQUIRE(anpm_link_remember(root.c_str(), items[2].dump().c_str(), "read",
                               items[4].dump().c_str(), "a", "b",
                               nullptr, nullptr, nullptr, &link_c) == 1);
    json link = json::parse(take_store_str(link_c));

    fs::path logs = root / "requests";
    fs::create_directories(logs);
    json edge = {
        {"from", link["parent"].get<std::string>() + "/2"},
        {"to", link["target"].get<std::string>() + "/0"},
        {"role", link["role"]},
    };
    auto write_trace = [&](const std::string &name, json used, json edges, int order) {
        json stage = {
            {"name", "plan"},
            {"details", {{"dendrite", {{"used", used}, {"role", "read"}}}, {"edges", edges}}},
        };
        fs::path f = logs / (name + ".json");
        write_file_str(f, json{{"trace", {{"stages", json::array({stage, stage})}}}}.dump());
        struct timespec ts[2] = {
            {1700000000, order},
            {1700000000, order},
        };
        REQUIRE(::utimensat(AT_FDCWD, f.c_str(), ts, 0) == 0);
    };
    write_trace("original", true, json::array({edge, edge}), 1);
    write_trace("repeat", true, json::array({edge}), 2);
    write_trace("unused", false, json::array({edge}), 3);
    write_trace("string false", "false", json::array({edge}), 4);
    json bad_edge = edge;
    bad_edge["to"] = "not a node";
    write_trace("bad node", true, json::array({bad_edge}), 5);

    char *out = nullptr;
    REQUIRE(anpm_sleep_trace_uses(root.c_str(), 1024, nullptr, nullptr, &out) == 1);
    json heat = json::parse(take_sleep_str(out));
    REQUIRE(heat["receipts_examined"] == 5);
    REQUIRE(heat["unreadable"] == 2);
    REQUIRE(heat["edges"].size() == 1);
    REQUIRE(heat["edges"][0]["requests"] == 2);

    REQUIRE(anpm_sleep_trace_uses(root.c_str(), 1, nullptr, nullptr, &out) == 1);
    json heat1 = json::parse(take_sleep_str(out));
    REQUIRE(heat1["edges"].empty());
    REQUIRE(anpm_sleep_trace_uses(root.c_str(), -1, nullptr, nullptr, &out) < 0);

    heat["edges"].push_back({
        {"sender", roots_json[3]["key_hex"]},
        {"receiver", roots_json[5]["key_hex"]},
        {"role", "made up"},
        {"requests", 999},
    });
    REQUIRE(anpm_sleep_plan_scan(root.c_str(), roots_json.dump().c_str(), heat.dump().c_str(),
                                 nullptr, nullptr, &out) == 1);
    json plan = json::parse(take_sleep_str(out));
    const auto &ordered = plan["roots"];
    REQUIRE(ordered.size() == 9);
    REQUIRE(ordered[0]["operation"] == "8" && ordered[0]["priority"] == "recent");
    REQUIRE(ordered[1]["operation"] == "4" && ordered[1]["priority"] == "dendrite use");
    REQUIRE(ordered[2]["operation"] == "7" && ordered[2]["priority"] == "recent");
    REQUIRE(ordered[3]["operation"] == "0" && ordered[3]["priority"] == "older");

    /* Duplicate contract must be rejected */
    json dup_roots = roots_json;
    dup_roots.push_back(roots_json[0]);
    REQUIRE(anpm_sleep_plan_scan(root.c_str(), dup_roots.dump().c_str(), heat.dump().c_str(),
                                 nullptr, nullptr, &out) < 0);

    std::cout << "[PASS] test_sleep_priority_scan\n";
}

/* ============================================================================
 * 4. Direct Packed Helper Images & Offline Proposals
 * ============================================================================ */
void test_direct_and_offline_pack() {
    TempDir tmp;
    fs::path seed = repo_root() / "docs/experiments/2026-12-12-oven-retail-probe/execution-seed.tar.gz";
    extract_tar_gz(seed, tmp.path);

    char *disc_c = nullptr;
    REQUIRE(anpm_sleep_discover(tmp.path.c_str(), nullptr, nullptr, nullptr, &disc_c) == 1);
    json groups = json::parse(take_sleep_str(disc_c));
    REQUIRE(groups.contains("rate_fraction"));
    REQUIRE(groups.contains("percentage_amount"));

    /* Pack nested layout with both helpers */
    uint8_t *blob = nullptr;
    size_t blob_len = 0;
    char *charges_c = nullptr;
    json helpers = json::array({"rate_fraction", "percentage_amount"});
    REQUIRE(anpm_sleep_pack(tmp.path.c_str(), helpers.dump().c_str(), 1, nullptr,
                            nullptr, nullptr, &blob, &blob_len, &charges_c) == 1);
    json charges = json::parse(take_sleep_str(charges_c));
    REQUIRE(charges["header"].get<size_t>() + charges["directory"].get<size_t>() +
                charges["helper_bank"].get<size_t>() + charges["program_payload"].get<size_t>() ==
            blob_len);
    REQUIRE(charges["helper_reference_opcodes"].get<int>() > 0);

    anpm_sleep_direct *img = nullptr;
    REQUIRE(anpm_sleep_direct_open(blob, blob_len, &img) == 1);

    /* Unknown 32 zero bytes must return not found */
    char *lu = nullptr;
    REQUIRE(anpm_sleep_direct_lookup_id(img, std::string(64, '0').c_str(), &lu) == 0);

    /* Compare every root against canonical store */
    anpm_store *store = anpm_store_open(tmp.path.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    REQUIRE(store != nullptr);
    char *recs_c = nullptr;
    REQUIRE(anpm_store_records(store, 0, &recs_c) == 1);
    json recs = json::parse(take_store_str(recs_c));
    REQUIRE(!recs.empty());

    json increased_c, amount_lost_c;
    for (const auto &r : recs) {
        std::string c_str = r["contract"].dump();
        char *ord_c = nullptr, *dir_c = nullptr;
        REQUIRE(anpm_store_lookup_execution(store, c_str.c_str(), &ord_c) == 1);
        REQUIRE(anpm_sleep_direct_lookup(img, c_str.c_str(), &dir_c) == 1);
        json ord = json::parse(take_store_str(ord_c));
        json dir = json::parse(take_sleep_str(dir_c));
        REQUIRE(dir["program"] == ord["program"]);
        if (ord.contains("graph")) {
            REQUIRE(dir.contains("graph"));
            REQUIRE(dir["graph"] == ord["graph"]);
        }
        if (r["contract"].value("domain", "") == "percentage_change") {
            if (r["contract"].value("operation", "") == "increased_final") increased_c = r["contract"];
            if (r["contract"].value("operation", "") == "amount_lost") amount_lost_c = r["contract"];
        }
    }
    REQUIRE(!increased_c.is_null() && !amount_lost_c.is_null());

    /* Stats */
    char *stats_c = nullptr;
    REQUIRE(anpm_sleep_direct_stats(img, &stats_c) == 1);
    json st = json::parse(take_sleep_str(stats_c));
    REQUIRE(st["requested_bytes"] == blob_len);
    REQUIRE(st["usable_bytes"].get<size_t>() >= blob_len);

    /* Discover numeric links & test direct transfer execution + negative port controls */
    char *drep_c = nullptr;
    REQUIRE(anpm_dendrite_discover_numeric(tmp.path.c_str(), nullptr, nullptr, &drep_c) == 1);
    anpm_sleep_free(drep_c);
    char *inv_c = nullptr;
    REQUIRE(anpm_link_inventory(tmp.path.c_str(), &inv_c) == 1);
    json inv = json::parse(take_store_str(inv_c));
    json links = inv["links"];

    /* Find the certified link increased_final -> amount_lost (base,rate quantity) */
    std::string inc_id = contract_hex(increased_c);
    std::string lost_id = contract_hex(amount_lost_c);
    json chosen_link;
    json src_c = increased_c, dst_c = amount_lost_c;
    for (const auto &l : links) {
        if (l["parent"] == inc_id && l["target"] == lost_id) {
            chosen_link = l;
            break;
        }
    }
    REQUIRE(!chosen_link.is_null());
    uint32_t sn = 0, dn = 0;
    REQUIRE(anpm_sleep_direct_ports(img, chosen_link.dump().c_str(), src_c.dump().c_str(),
                                    dst_c.dump().c_str(), &sn, &dn) == 1);
    json bad_link = chosen_link;
    bad_link["input_type"] = "fee";
    REQUIRE(anpm_sleep_direct_ports(img, bad_link.dump().c_str(), src_c.dump().c_str(),
                                    dst_c.dump().c_str(), &sn, &dn) == 0);
    /* Swapped contracts rejected */
    REQUIRE(anpm_sleep_direct_ports(img, chosen_link.dump().c_str(), dst_c.dump().c_str(),
                                    src_c.dump().c_str(), &sn, &dn) == 0);

    /* Execute paired parts directly with shared helper descents and dendrite reuse */
    json parts = json::array({
        {{"contract", src_c}, {"bindings", {{"base", 200}, {"rate", 15}, {"unit", "litres"}}}},
        {{"contract", dst_c}, {"bindings", {{"base", 200}, {"rate", 15}, {"unit", "litres"}}}},
    });
    char *run_c = nullptr;
    REQUIRE(anpm_sleep_direct_run(img, tmp.path.c_str(), parts.dump().c_str(),
                                  links.dump().c_str(), &run_c) == 1);
    json run_res = json::parse(take_sleep_str(run_c));
    REQUIRE(run_res["helper_descents"].get<uint32_t>() > 0);
    REQUIRE(run_res["results"].size() == 2);
    REQUIRE(!run_res["results"][1]["reused"].empty());

    /* Mismatched unit, rate, or base disables transfer reuse */
    for (const auto &[field, val] : std::vector<std::pair<std::string, json>>{
             {"unit", "kg"}, {"rate", 3}, {"base", 719}}) {
        json diff = parts;
        diff[1]["bindings"][field] = val;
        REQUIRE(anpm_sleep_direct_run(img, tmp.path.c_str(), diff.dump().c_str(),
                                      links.dump().c_str(), &run_c) == 1);
        json dres = json::parse(take_sleep_str(run_c));
        REQUIRE(dres["results"][1]["reused"].empty());
    }

    /* Clock runs */
    uint64_t elapsed_ns = 0;
    REQUIRE(anpm_sleep_direct_clock(img, tmp.path.c_str(), parts.dump().c_str(),
                                    links.dump().c_str(), 8, &elapsed_ns) == 1);
    REQUIRE(elapsed_ns > 0);

    /* Range overflow yields ANPM_SLEEP_ERR_RANGE */
    json overflow_parts = json::array({
        {{"contract", increased_c},
         {"bindings", {{"base", std::to_string(int64_t{1} << 62)}, {"rate", 199}, {"unit", "litres"}}}},
    });
    REQUIRE(anpm_sleep_direct_run(img, tmp.path.c_str(), overflow_parts.dump().c_str(),
                                  nullptr, &run_c) == ANPM_SLEEP_ERR_RANGE);

    /* Invalid images rejected */
    anpm_sleep_direct *bad_img = nullptr;
    uint8_t bad_bytes[8] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff};
    REQUIRE(anpm_sleep_direct_open(bad_bytes, sizeof(bad_bytes), &bad_img) < 0);
    REQUIRE(anpm_sleep_direct_open(blob, 8, &bad_img) < 0);

    /* Teacher-augmented population */
    json gnames = json::array();
    for (int i = 0; i < 12; ++i) gnames.push_back(std::to_string(i));
    json props = json::array({{{"executable", true}, {"helpers", json::array({"10", "11"})}}});
    char *pop_c = nullptr;
    REQUIRE(anpm_sleep_teacher_augmented_population(gnames.dump().c_str(), props.dump().c_str(),
                                                    &pop_c) == 1);
    json pop = json::parse(take_sleep_str(pop_c));
    REQUIRE(pop.size() == 24);
    REQUIRE(pop[0]["helpers"].empty());
    REQUIRE(pop[1]["helpers"] == json::array({"10", "11"}));

    anpm_sleep_direct_close(img);
    anpm_sleep_free(blob);
    anpm_store_close(store);
    std::cout << "[PASS] test_direct_and_offline_pack\n";
}

/* ============================================================================
 * 5. Sleep Generations Lifecycle, Cross-Process Leases & Dispatch
 * ============================================================================ */
void test_generations_lifecycle_and_dispatch() {
    TempDir tmp;
    REQUIRE(anpm_sleep_benchmark_workspace_mark(tmp.path.c_str()) == 1);
    fs::path store_dir = tmp.path / "frozen";
    extract_tar_gz(repo_root() / "docs/experiments/2026-12-12-direct-consolidation/serving-seed.tar.gz",
                   store_dir);

    char *head_c = nullptr;
    REQUIRE(anpm_sleep_read_head(store_dir.c_str(), &head_c) == 1);
    json start_head = json::parse(take_sleep_str(head_c));
    REQUIRE(start_head["revision"] == 0 && start_head["active"].is_null());

    anpm_sleep_lease *none_lease = nullptr;
    REQUIRE(anpm_sleep_acquire_lease(store_dir.c_str(), &none_lease) == 0);
    REQUIRE(none_lease == nullptr);

    char src_hex[65]{};
    REQUIRE(anpm_sleep_source_identity(store_dir.c_str(), nullptr, nullptr, src_hex) == 1);

    uint8_t *local_b = nullptr, *shared_b = nullptr, *nested_b = nullptr;
    size_t local_n = 0, shared_n = 0, nested_n = 0;
    REQUIRE(anpm_sleep_pack(store_dir.c_str(), "[]", 0, nullptr, nullptr, nullptr,
                            &local_b, &local_n, nullptr) == 1);
    REQUIRE(anpm_sleep_pack(store_dir.c_str(), R"(["rate_fraction","percentage_amount"])", 0,
                            nullptr, nullptr, nullptr, &shared_b, &shared_n, nullptr) == 1);
    REQUIRE(anpm_sleep_pack(store_dir.c_str(), R"(["rate_fraction","percentage_amount"])", 1,
                            nullptr, nullptr, nullptr, &nested_b, &nested_n, nullptr) == 1);
    REQUIRE(nested_n < shared_n && shared_n < local_n);

    auto make_qual = [&](const uint8_t *base, size_t base_n, const uint8_t *cand, size_t cand_n) {
        return json{
            {"selection_policy", anpm_sleep_selection_policy()},
            {"source", std::string(src_hex)},
            {"arena_sha256", sha256_hex(cand, cand_n)},
            {"baseline_arena_sha256", sha256_hex(base, base_n)},
            {"baseline_packed_bytes", base_n},
            {"candidate_packed_bytes", cand_n},
            {"heldout_cases", 3},
            {"heldout_passed", 3},
            {"regressions", 0},
            {"candidate_p95_us", 11.5},
            {"limit_p95_us", 12.0},
            {"release_checkpointed", false},
        };
    };

    /* Forged packed size must be rejected */
    json q_shared = make_qual(local_b, local_n, shared_b, shared_n);
    json forged = q_shared;
    forged["baseline_packed_bytes"] = local_n + 1;
    char key_out[65]{};
    REQUIRE(anpm_sleep_publish_generation(store_dir.c_str(), shared_b, shared_n, src_hex,
                                          start_head.dump().c_str(), forged.dump().c_str(),
                                          nullptr, nullptr, key_out) < 0);

    /* Publish shared */
    char g1[65]{};
    REQUIRE(anpm_sleep_publish_generation(store_dir.c_str(), shared_b, shared_n, src_hex,
                                          start_head.dump().c_str(), q_shared.dump().c_str(),
                                          nullptr, nullptr, g1) == 1);
    REQUIRE(anpm_sleep_read_head(store_dir.c_str(), &head_c) == 1);
    json h1 = json::parse(take_sleep_str(head_c));
    REQUIRE(h1["active"] == std::string(g1) && h1["revision"] == 1);

    /* Idempotent publish returns same key */
    char g1_again[65]{};
    REQUIRE(anpm_sleep_publish_generation(store_dir.c_str(), shared_b, shared_n, src_hex,
                                          h1.dump().c_str(), q_shared.dump().c_str(),
                                          nullptr, nullptr, g1_again) == 1);
    REQUIRE(std::string(g1_again) == std::string(g1));

    /* Incumbent image equals shared */
    uint8_t *inc_b = nullptr;
    size_t inc_n = 0;
    REQUIRE(anpm_sleep_incumbent_image(store_dir.c_str(), src_hex, h1.dump().c_str(),
                                       nullptr, nullptr, &inc_b, &inc_n) == 1);
    REQUIRE(inc_n == shared_n && std::memcmp(inc_b, shared_b, shared_n) == 0);
    anpm_sleep_free(inc_b);

    /* Cross-process lease holds g1 against pruning while g2 and g3 publish */
    int p_ready[2], p_go[2];
    REQUIRE(::pipe(p_ready) == 0 && ::pipe(p_go) == 0);
    pid_t pid = ::fork();
    REQUIRE(pid >= 0);
    if (pid == 0) {
        ::close(p_ready[0]);
        ::close(p_go[1]);
        anpm_sleep_lease *cl = nullptr;
        if (anpm_sleep_acquire_lease(store_dir.c_str(), &cl) != 1 || !cl) ::_exit(2);
        char b = '1';
        ssize_t wn = ::write(p_ready[1], &b, 1);
        ssize_t rn = ::read(p_go[0], &b, 1);
        (void)wn;
        (void)rn;
        uint8_t *rb = nullptr;
        size_t rlen = 0;
        if (anpm_sleep_lease_read(cl, &rb, &rlen) != 1 || rlen != shared_n) ::_exit(3);
        anpm_sleep_free(rb);
        anpm_sleep_release_lease(cl);
        ::_exit(0);
    }
    ::close(p_ready[1]);
    ::close(p_go[0]);
    char rdy = 0;
    REQUIRE(::read(p_ready[0], &rdy, 1) == 1);

    /* Publish g2 (nested) against shared incumbent, then stage g3 */
    json q_nested = make_qual(shared_b, shared_n, nested_b, nested_n);
    char g2[65]{};
    REQUIRE(anpm_sleep_publish_generation(store_dir.c_str(), nested_b, nested_n, src_hex,
                                          h1.dump().c_str(), q_nested.dump().c_str(),
                                          nullptr, nullptr, g2) == 1);
    REQUIRE(anpm_sleep_read_head(store_dir.c_str(), &head_c) == 1);
    json h2 = json::parse(take_sleep_str(head_c));

    json q_stage = q_nested;
    q_stage["fixture"] = "test-stage";
    q_stage["run"] = 3;
    char g3[65]{};
    REQUIRE(anpm_sleep_stage_generation(store_dir.c_str(), nested_b, nested_n, src_hex,
                                        h2.dump().c_str(), q_stage.dump().c_str(),
                                        nullptr, nullptr, g3) == 1);

    /* Prune while child holds g1 lease -> g1 must be reported in leased, NOT removed */
    char *prune_c = nullptr;
    REQUIRE(anpm_sleep_prune_generations(store_dir.c_str(), &prune_c) == 1);
    json pr1 = json::parse(take_sleep_str(prune_c));
    REQUIRE(pr1["removed"].empty());
    REQUIRE(pr1["leased"] == json::array({std::string(g1)}));

    /* Release child lease -> prune now removes g1 */
    REQUIRE(::write(p_go[1], "x", 1) == 1);
    int st = 0;
    REQUIRE(::waitpid(pid, &st, 0) == pid);
    REQUIRE(WIFEXITED(st) && WEXITSTATUS(st) == 0);
    ::close(p_ready[0]);
    ::close(p_go[1]);

    REQUIRE(anpm_sleep_prune_generations(store_dir.c_str(), &prune_c) == 1);
    json pr2 = json::parse(take_sleep_str(prune_c));
    REQUIRE(pr2["removed"] == json::array({std::string(g1)}));
    REQUIRE(pr2["leased"].empty());

    /* Rollback CAS check */
    char *rb_c = nullptr;
    REQUIRE(anpm_sleep_rollback_generation(store_dir.c_str(), h1.dump().c_str(), &rb_c) ==
            ANPM_SLEEP_ERR_STALE);
    REQUIRE(anpm_sleep_read_head(store_dir.c_str(), &head_c) == 1);
    json h3 = json::parse(take_sleep_str(head_c));
    REQUIRE(anpm_sleep_rollback_generation(store_dir.c_str(), h3.dump().c_str(), &rb_c) == 1);
    json h4 = json::parse(take_sleep_str(rb_c));
    REQUIRE(h4["active"] == std::string(g2));

    /* Serving dispatch uses direct mode, lookup, and execute */
    anpm_store *canon = anpm_store_open(store_dir.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    REQUIRE(canon != nullptr);
    anpm_sleep_dispatch *disp = nullptr;
    REQUIRE(anpm_sleep_serving_image_for_store(canon, store_dir.c_str(), &disp) == 1);
    char *dinfo_c = nullptr;
    REQUIRE(anpm_sleep_dispatch_info(disp, &dinfo_c) == 1);
    json dinfo = json::parse(take_sleep_str(dinfo_c));
    REQUIRE(dinfo["mode"] == "direct" && dinfo["generation_id"] == std::string(g2));

    char *crecs_c = nullptr;
    REQUIRE(anpm_store_records(canon, 0, &crecs_c) == 1);
    json crecs = json::parse(take_store_str(crecs_c));
    json rem_c;
    for (const auto &r : crecs) {
        if (r["contract"].value("domain", "") == "percentage_change" &&
            r["contract"].value("operation", "") == "remaining") {
            rem_c = r["contract"];
            break;
        }
    }
    REQUIRE(!rem_c.is_null());
    char *dl_c = nullptr;
    REQUIRE(anpm_sleep_dispatch_lookup(disp, rem_c.dump().c_str(), &dl_c) == 1);
    json dl = json::parse(take_sleep_str(dl_c));
    REQUIRE(dl["numeric_qualified"] == true);

    json exec_parts = json::array({
        {{"contract", rem_c}, {"bindings", {{"base", 100}, {"rate", 25}, {"unit", "litres"}}}},
    });
    char *ex_c = nullptr;
    REQUIRE(anpm_sleep_dispatch_execute(disp, exec_parts.dump().c_str(), nullptr, &ex_c) == 1);
    json ex = json::parse(take_sleep_str(ex_c));
    REQUIRE(ex["backend"] == "C++ direct shared helpers");
    REQUIRE(ex["results"][0]["value"] == "75");
    anpm_sleep_dispatch_close(disp);

    /* Corrupt arena triggers graceful fallback to canonical */
    fs::path g2_arena = store_dir / "consolidated-v1/arenas" / (std::string(g2) + ".arena");
    write_file_str(g2_arena, "damaged");
    REQUIRE(anpm_sleep_serving_image_for_store(canon, store_dir.c_str(), &disp) == 1);
    REQUIRE(anpm_sleep_dispatch_info(disp, &dinfo_c) == 1);
    json dinfo_fb = json::parse(take_sleep_str(dinfo_c));
    REQUIRE(dinfo_fb["mode"] == "canonical");
    REQUIRE(dinfo_fb["error"].get<std::string>().find("Corrupt generation") != std::string::npos);
    anpm_sleep_dispatch_close(disp);

    anpm_store_close(canon);
    anpm_sleep_free(local_b);
    anpm_sleep_free(shared_b);
    anpm_sleep_free(nested_b);
    std::cout << "[PASS] test_generations_lifecycle_and_dispatch\n";
}

/* ============================================================================
 * 6. Sleep Cycle & Independent Qualification Replay
 * ============================================================================ */
struct InterruptState {
    int count = 0;
    int limit = 15;
};

int interrupt_check(void *raw) {
    auto *st = static_cast<InterruptState *>(raw);
    if (++st->count >= st->limit) return ANPM_SLEEP_ERR_FOREGROUND;
    return 0;
}

void test_sleep_cycle_and_qualification_replay() {
    TempDir tmp;
    fs::path store = tmp.path / "store";
    fs::path reports = tmp.path / "evidence";
    fs::create_directories(store);

    /* Empty store */
    char *out = nullptr;
    REQUIRE(anpm_sleep_run_cycle(store.c_str(), nullptr, nullptr, nullptr, &out) == 1);
    json empty = json::parse(take_sleep_str(out));
    REQUIRE(empty["status"] == "retained" && empty["candidate_count"] == 1 && empty["pathways"] == 0);

    /* Real serving-seed.tar.gz */
    fs::path ref = repo_root() / "docs/experiments/2026-12-12-direct-consolidation";
    extract_tar_gz(ref / "serving-seed.tar.gz", store);

    json opts = {{"qualification_dir", reports.string()}};
    REQUIRE(anpm_sleep_run_cycle(store.c_str(), opts.dump().c_str(), nullptr, nullptr, &out) == 1);
    json initial = json::parse(take_sleep_str(out));
    REQUIRE(initial["candidate_count"] == 5);
    REQUIRE(initial["pathways"] == 15);
    REQUIRE(initial["graph_comparison"]["reference_bytes"] == 766);
    REQUIRE(initial["graph_comparison"]["candidate_bytes"] == 752);
    REQUIRE(initial["graph_comparison"]["bytes_saved"] == 14);
    REQUIRE(initial["graph_comparison"]["basis"] == "smallest verified");
    for (const auto &c : initial["candidates"]) {
        REQUIRE(c["equivalent"] == true);
        REQUIRE(c["roots_verified"] == 15);
        REQUIRE(c["numeric_probes"] == 20);
        REQUIRE(c["median_root_kernel_ns"].get<double>() > 0.0);
    }

    /* Cooperative check interruption aborts cleanly */
    InterruptState ist{0, 10};
    REQUIRE(anpm_sleep_run_cycle(store.c_str(), nullptr, interrupt_check, &ist, &out) ==
            ANPM_SLEEP_ERR_FOREGROUND);

    /* Qualification dir inside store rejected */
    json bad_opts = {{"qualification_dir", (store / "studies").string()}};
    REQUIRE(anpm_sleep_run_cycle(store.c_str(), bad_opts.dump().c_str(), nullptr, nullptr, &out) < 0);

    /* Build full valid qualification bundle matching C++ runtime identity and replay! */
    fs::create_directories(reports);
    json baseline;
    for (const auto &c : initial["candidates"]) {
        if (c["layout"] == "local") baseline = c;
    }
    REQUIRE(!baseline.is_null());
    std::string source = initial["source"].get<std::string>();
    json archive_res = json::parse(read_file_str(ref / "results.json"));
    json archive_checks = archive_res["checks"]["sealed"];

    json samples = json::object(), setup = json::object(), sealed = json::object(), rows = json::array();
    for (const auto &r : initial["candidates"]) {
        std::string key = "direct:" + r["layout"].get<std::string>();
        samples[key] = std::vector<double>(128, 100.0);
        setup[key] = {{"logical_roots", r["roots_verified"]}, {"public_workloads", 4}};
        bool qualifies = r["image_bytes"].get<size_t>() < baseline["image_bytes"].get<size_t>();
        if (qualifies) sealed[key] = archive_checks;
        rows.push_back({
            {"id", key},
            {"layout", r["layout"]},
            {"arm", "direct"},
            {"packed_bytes", r["image_bytes"]},
            {"arena_sha256", r["arena_sha256"]},
            {"preflight_passed", true},
            {"sealed_passed", qualifies},
            {"public_p95_us", 100.0},
            {"eligible", qualifies},
        });
    }
    double limit = 105.0;
    char *rk_c = nullptr;
    REQUIRE(anpm_packed_ranked_challengers(rows.dump().c_str(), "direct:local", limit, &rk_c) == 1);
    json ranks = json::parse(take_sleep_str(rk_c));
    REQUIRE(ranks.size() >= 2);
    json ranked_ids = json::array();
    for (const auto &r : ranks) ranked_ids.push_back(r["id"]);

    std::string arena_so_path;
    dl_iterate_phdr(
        [](struct dl_phdr_info *info, size_t, void *data) -> int {
            if (info->dlpi_name && std::strstr(info->dlpi_name, "libanpm_arena.so") != nullptr) {
                *static_cast<std::string *>(data) = info->dlpi_name;
                return 1;
            }
            return 0;
        },
        &arena_so_path);
    REQUIRE(!arena_so_path.empty());
    std::string arena_lib_bytes = read_file_str(fs::canonical(arena_so_path));
    std::string wl_bytes = read_file_str(ref / "workload.json");
    std::string sl_bytes = read_file_str(ref / "sealed.json");

    json primary = {
        {"selection_policy", anpm_sleep_selection_policy()},
        {"source", source},
        {"baseline_layout", baseline["layout"]},
        {"baseline_arena_sha256", baseline["arena_sha256"]},
        {"baseline_serving_mode", "growing"},
        {"native_library_sha256", sha256_hex(arena_lib_bytes.data(), arena_lib_bytes.size())},
        {"candidates", rows},
        {"protocol",
         {{"calibration_us", std::vector<double>(5, 100.0)},
          {"tolerance", 0.05},
          {"blocks", 128},
          {"workload_sha256", sha256_hex(wl_bytes.data(), wl_bytes.size())},
          {"holdout_sha256", sha256_hex(sl_bytes.data(), sl_bytes.size())}}},
        {"summary",
         {{"winner", ranks[0]["id"]},
          {"ranked", ranked_ids},
          {"baseline_id", "direct:local"},
          {"p95_limit_us", limit}}},
        {"measurements", {{"public_us", samples}}},
        {"checks", {{"public_setup", setup}, {"by_candidate", sealed}}},
    };
    std::string primary_str = primary.dump();
    write_file_str(reports / "results.json", primary_str);
    std::string primary_sha = sha256_hex(primary_str.data(), primary_str.size());

    auto make_attempt = [&](const json &cand, double latency) {
        json profiles = json::object();
        const std::array<std::tuple<const char *, const char *, int>, 3> arms = {{
            {"baseline", "growing", 4},
            {"candidate", "leased", 4},
            {"switch", "switch", 1},
        }};
        for (const auto &[arm, mode, cnt] : arms) {
            double t = (std::string(arm) == "baseline") ? 100.0 : latency;
            json arn = (std::string(arm) == "baseline") ? json(nullptr) : cand["arena_sha256"];
            json cases = {{"pair", {{"test", "pair"}}}, {"equality", {{"test", "equality"}}}};
            json workers = json::array();
            for (int i = 0; i < cnt; ++i) {
                workers.push_back({
                    {"mode", mode},
                    {"arena_sha256", arn},
                    {"traced", i == 3},
                    {"teacher_positions", 0},
                    {"public_p95_us", t},
                    {"public_us", std::vector<double>(128, t)},
                    {"cases", i == 0 ? cases : json::object()},
                    {"foreground",
                     {{"protocol", "enrolled-idle-v1"},
                      {"marker_advanced", true},
                      {"idle_before", true},
                      {"idle_after", true},
                      {"timed_requests", 128}}},
                });
            }
            profiles[arm] = std::move(workers);
        }
        return json{
            {"selected_shadow", cand["id"]},
            {"selected_arena_sha256", cand["arena_sha256"]},
            {"baseline_serving_mode", "growing"},
            {"profiles", std::move(profiles)},
            {"p95_limit_us", limit},
            {"measured",
             {{"baseline", {{"public_p95_us", 100.0}}},
              {"candidate", {{"public_p95_us", latency}}}}},
            {"gates",
             {{"behavior", true},
              {"source_stable", true},
              {"packed_size", true},
              {"tail_latency", latency <= limit}}},
            {"eligible", latency <= limit},
        };
    };

    char rt_hex[65]{};
    REQUIRE(anpm_sleep_runtime_identity(rt_hex) == 1);
    json selected = ranks[0];
    size_t panel_count = archive_checks.size() + 2;
    json q = {
        {"selection_policy", anpm_sleep_selection_policy()},
        {"source", source},
        {"arena_sha256", selected["arena_sha256"]},
        {"baseline_arena_sha256", baseline["arena_sha256"]},
        {"baseline_packed_bytes", baseline["image_bytes"]},
        {"candidate_packed_bytes", selected["packed_bytes"]},
        {"primary_sha256", primary_sha},
        {"heldout_cases", panel_count},
        {"heldout_passed", panel_count},
        {"regressions", 0},
        {"candidate_p95_us", 100.0},
        {"limit_p95_us", limit},
        {"release_checkpointed", false},
    };
    json decision = make_attempt(selected, 100.0);
    decision["source"] = source;
    decision["fixture"] = false;
    decision["selection_policy"] = anpm_sleep_selection_policy();
    decision["baseline_head"] = {{"active", nullptr}, {"previous", nullptr}, {"revision", 0}};
    decision["runtime_sha256"] = std::string(rt_hex);
    decision["baseline_arena_sha256"] = baseline["arena_sha256"];
    decision["primary_report_sha256"] = primary_sha;
    decision["publication_qualification"] = q;
    decision["foreground_protocol"] = "enrolled-idle-v1";
    decision["deployment_attempts"] = json::array();

    /* Tracked deployment check */
    REQUIRE(anpm_sleep_tracked_deployment(decision["profiles"].dump().c_str()) == 1);

    /* Tampered decision must NOT publish */
    json bad_dec = decision;
    bad_dec["profiles"]["candidate"][0]["public_us"] = std::vector<double>(128, 200.0);
    write_file_str(reports / "decision.json", bad_dec.dump());
    REQUIRE(anpm_sleep_run_cycle(store.c_str(), opts.dump().c_str(), nullptr, nullptr, &out) == 1);
    json bad_run = json::parse(take_sleep_str(out));
    REQUIRE(bad_run["published"] == false);

    /* Valid decision publishes 752-byte generation */
    write_file_str(reports / "decision.json", decision.dump());
    REQUIRE(anpm_sleep_run_cycle(store.c_str(), opts.dump().c_str(), nullptr, nullptr, &out) == 1);
    json pub = json::parse(take_sleep_str(out));
    REQUIRE(pub["published"] == true);
    REQUIRE(pub["status"] == "published");
    REQUIRE(pub["graph_comparison"]["candidate_bytes"] == 752);
    REQUIRE(pub["head_after"]["revision"] == 1);

    /* Second cycle retains because incumbent is already 752 bytes */
    REQUIRE(anpm_sleep_run_cycle(store.c_str(), opts.dump().c_str(), nullptr, nullptr, &out) == 1);
    json rep = json::parse(take_sleep_str(out));
    REQUIRE(rep["published"] == false);
    REQUIRE(rep["graph_comparison"]["reference_bytes"] == 752);

    std::cout << "[PASS] test_sleep_cycle_and_qualification_replay\n";
}

/* ============================================================================
 * 7. Numeric Dendrites, Training Discovery & Handoff
 * ============================================================================ */
void test_numeric_dendrites_and_handoff() {
    TempDir tmp;
    fs::path store_dir = tmp.path / "numeric";
    fs::path fixture = repo_root() / "docs/experiments/2026-12-07-ram-pathways/learned-graph.json";
    json doc = json::parse(read_file_str(fixture));

    anpm_store *store = anpm_store_open(store_dir.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    REQUIRE(store != nullptr);
    std::vector<json> numeric_contracts;
    for (const auto &r : doc.at("rows")) {
        char *prov = nullptr;
        std::string g = r.contains("graph") && !r["graph"].is_null() ? r["graph"].dump() : "";
        json prog = r.contains("program") ? r["program"] : json::array();
        if (prog.empty() && r.contains("graph") && r["graph"].is_object()) {
            for (const auto &n : r["graph"]["nodes"]) prog.push_back(n["op"]);
        }
        REQUIRE(anpm_store_admit(store, r["contract"].dump().c_str(), prog.dump().c_str(),
                                 r["provenance"].dump().c_str(),
                                 g.empty() ? nullptr : g.c_str(), &prov) == 1);
        anpm_store_free(prov);
        if (r.contains("graph") && r["graph"].is_object() &&
            r["graph"].value("schema", "") == "anpm.expression-dag.v1") {
            numeric_contracts.push_back(r["contract"]);
        }
    }
    anpm_store_close(store);
    REQUIRE(numeric_contracts.size() >= 2);

    /* Discover numeric links */
    char *out = nullptr;
    REQUIRE(anpm_dendrite_discover_numeric(store_dir.c_str(), nullptr, nullptr, &out) == 1);
    json report = json::parse(take_sleep_str(out));
    REQUIRE(report["graphs_checked"].get<size_t>() >= 2);
    REQUIRE(!report["registered"].empty());

    /* Second discovery finds them as existing */
    REQUIRE(anpm_dendrite_discover_numeric(store_dir.c_str(), nullptr, nullptr, &out) == 1);
    json report2 = json::parse(take_sleep_str(out));
    REQUIRE(report2["registered"].empty());
    REQUIRE(report2["existing"].size() == report["registered"].size());

    /* Evaluate paired request reusing certified link */
    std::string src_id = report["registered"][0]["source_id"];
    std::string dst_id = report["registered"][0]["target_id"];
    json src_c, dst_c;
    for (const auto &c : numeric_contracts) {
        std::string h = contract_hex(c);
        if (h == src_id) src_c = c;
        if (h == dst_id) dst_c = c;
    }
    REQUIRE(!src_c.is_null() && !dst_c.is_null());

    auto make_binding = [](const json &c, const std::string &base, const std::string &rate) {
        if (c["domain"] == "purchase_adjustment")
            return json{{"base", base}, {"parameter", rate}, {"unit", "USD"}};
        return json{{"base", base}, {"rate", rate}, {"unit", "dollars"}};
    };
    json eval_req = json::array({
        {{"contract", src_c}, {"bindings", make_binding(src_c, "87", "12.5")}},
        {{"contract", dst_c}, {"bindings", make_binding(dst_c, "87", "12.5")}},
    });
    REQUIRE(anpm_dendrite_evaluate_numeric(store_dir.c_str(), eval_req.dump().c_str(), &out) == 1);
    json eval_res = json::parse(take_sleep_str(out));
    REQUIRE(eval_res.size() == 2);
    REQUIRE(!eval_res[1]["reused"].empty());

    /* Arbitrary-precision 2^70 evaluation succeeds via BigRat */
    json huge_req = json::array({
        {{"contract", src_c}, {"bindings", make_binding(src_c, "1180591620717411303424", "10")}},
    });
    REQUIRE(anpm_dendrite_evaluate_numeric(store_dir.c_str(), huge_req.dump().c_str(), &out) == 1);
    json huge_res = json::parse(take_sleep_str(out));
    REQUIRE(huge_res.size() == 1 && !huge_res[0]["value"].get<std::string>().empty());

    /* Training discovery wrapper */
    REQUIRE(anpm_dendrite_discover(store_dir.c_str(), nullptr, nullptr, &out) == 1);
    json train_res = json::parse(take_sleep_str(out));
    REQUIRE(train_res["schema"] == "anpm.dendrite-discovery.v1");

    /* Durable handoff enqueue / resume / wait with manual sync */
    fs::path hdir = tmp.path / "handoff";
    anpm_store *hstore = anpm_store_open(hdir.c_str(), 64ULL << 20, "manual", 16, nullptr, nullptr);
    REQUIRE(hstore != nullptr);
    json dummy = {{"domain", "dummy"}};
    char *prov = nullptr;
    REQUIRE(anpm_store_admit(hstore, dummy.dump().c_str(), R"(["op"])", R"({"source":"fixture"})",
                             nullptr, &prov) == 1);
    anpm_store_free(prov);
    REQUIRE(anpm_dendrite_handoff_enqueue(hdir.c_str(), dummy.dump().c_str()) == 1);
    REQUIRE(anpm_dendrite_handoff_wait(hdir.c_str(), 5.0) == 1);
    /* Marker still pending because dummy.apm wasn't flushed yet */
    REQUIRE(fs::exists(hdir / "dendrite-training" / (contract_hex(dummy) + ".pending")));
    int flushed = 0;
    REQUIRE(anpm_store_flush(hstore, nullptr, &flushed) == 1);
    anpm_store_close(hstore);
    REQUIRE(anpm_dendrite_handoff_resume(hdir.c_str()) == 1);
    REQUIRE(anpm_dendrite_handoff_wait(hdir.c_str(), 5.0) == 1);
    REQUIRE(!fs::exists(hdir / "dendrite-training" / (contract_hex(dummy) + ".pending")));
    REQUIRE(fs::exists(hdir / "dendrite-training" / "latest.json"));
    anpm_dendrite_handoff_shutdown();

    std::cout << "[PASS] test_numeric_dendrites_and_handoff\n";
}

/* ============================================================================
 * 8. Component Sleep Deduplication
 * ============================================================================ */
void test_component_sleep() {
    TempDir tmp;
    fs::path store_dir = tmp.path / "comp";

    json math_ctx = {{"domain", "basic_math"}, {"operation", "extend_units"}, {"policy", "typed-component-v1"}};
    json econ_ctx = {{"domain", "basic_economics"}, {"operation", "exclusive_transaction_levy"}, {"policy", "typed-component-v1"}};
    json py_ctx = {{"domain", "python_coding"}, {"operation", "positional_integer_cli"}, {"policy", "typed-component-v1"}};

    std::string src_a(64, 'a');
    /* math: MUL ARG0 ARG1 = 05 00 01 */
    json math_prog = json::array({src_a, "050001"});
    /* economics unshared: tax = ((arg0*arg1)+5000)//10000, total = arg0 + tax */
    json econ_prog = json::array({src_a, "060305000102138802271003000603050001021388022710"});
    /* python CLI: ARGS(0) ARITY(1) PARSE(2) NATURAL(3) APPLY(4) LABEL(5) = 000102030405 */
    json py_prog = json::array({src_a, "000102030405"});

    anpm_store *store = anpm_store_open(store_dir.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    REQUIRE(store != nullptr);
    auto admit_and_claim = [&](const json &ctx, const json &prog) {
        char *prov = nullptr;
        REQUIRE(anpm_store_admit(store, ctx.dump().c_str(), prog.dump().c_str(),
                                 R"({"teacher":"test"})", nullptr, &prov) == 1);
        anpm_store_free(prov);
        char *st_c = nullptr;
        REQUIRE(anpm_component_record_trial(store_dir.c_str(), "goods_app_component",
                                            contract_hex(ctx).c_str(), src_a.c_str(), "test",
                                            R"({"target":true,"control":true})", nullptr, &st_c) == 1);
        json st = json::parse(take_sleep_str(st_c));
        REQUIRE(st["active"] == true);
    };
    admit_and_claim(math_ctx, math_prog);
    admit_and_claim(econ_ctx, econ_prog);
    admit_and_claim(py_ctx, py_prog);
    anpm_store_close(store);

    /* Test commit & recover_intent on a copy first */
    fs::path commit_dir = tmp.path / "comp_commit";
    fs::copy(store_dir, commit_dir, fs::copy_options::recursive);
    char *cands_c = nullptr;
    REQUIRE(anpm_goods_iter_candidates(econ_ctx.dump().c_str(), econ_prog.dump().c_str(), &cands_c) == 1);
    json variants = json::parse(take_store_str(cands_c));
    REQUIRE(!variants.empty());
    json smaller = variants[0][1];

    /* Tampered source rejected */
    json bad_src = json::array({std::string(64, 'b'), smaller[1]});
    char *bk_c = nullptr;
    REQUIRE(anpm_component_commit(commit_dir.c_str(), "economics", bad_src.dump().c_str(),
                                  nullptr, nullptr, nullptr, nullptr, &bk_c) < 0);

    /* Commit with crash-recovery journal */
    fs::path journal = tmp.path / "prepared.json";
    char *head_c = nullptr;
    REQUIRE(anpm_sleep_read_head(commit_dir.c_str(), &head_c) == 1);
    std::string h0 = take_sleep_str(head_c);
    REQUIRE(anpm_component_commit(commit_dir.c_str(), "economics", smaller.dump().c_str(),
                                  h0.c_str(), journal.c_str(), nullptr, nullptr, &bk_c) == 1);
    std::string backup_path = take_sleep_str(bk_c);
    REQUIRE(fs::is_regular_file(backup_path));

    /* Recover intent matches installed checkpoint */
    char *rec_c = nullptr;
    REQUIRE(anpm_component_recover_intent(journal.c_str(), commit_dir.c_str(), &rec_c) == 1);
    json recovered = json::parse(take_sleep_str(rec_c));
    REQUIRE(recovered["contract_id"] == contract_hex(econ_ctx));

    /* Full component consolidation end-to-end (shadow arms, timing, confirmation, publish) */
    char *cons_c = nullptr;
    REQUIRE(anpm_component_consolidate(store_dir.c_str(), h0.c_str(), nullptr,
                                       nullptr, nullptr, &cons_c) == 1);
    json cons = json::parse(take_sleep_str(cons_c));
    REQUIRE(cons["domain"] == "basic_economics");
    REQUIRE(cons["candidates"].size() >= 2);
    REQUIRE(cons["candidates"][0]["passed"] == true);
    REQUIRE(cons["candidates"][1]["passed"] == true);
    REQUIRE(cons["candidates"][1]["record_bytes"].get<size_t>() <
            cons["candidates"][0]["record_bytes"].get<size_t>());
    /* Confirm physical checkpoint shrunk if p95 cleared */
    if (cons["published"].get<bool>()) {
        REQUIRE(fs::is_regular_file(cons["original_checkpoint"].get<std::string>()));
        anpm_store *reopened = anpm_store_open(store_dir.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
        char *lu = nullptr;
        REQUIRE(anpm_store_lookup_execution(reopened, econ_ctx.dump().c_str(), &lu) == 1);
        json row = json::parse(take_store_str(lu));
        bool matched_variant = false;
        for (const auto &v : variants) {
            if (row["program"] == v[1]) {
                matched_variant = true;
                break;
            }
        }
        REQUIRE(matched_variant);
        REQUIRE(row["program"][1].get<std::string>().size() < econ_prog[1].get<std::string>().size());
        anpm_store_close(reopened);
    }

    std::cout << "[PASS] test_component_sleep\n";
}

/* ============================================================================
 * 9. Auto-Sleep Scheduler & Learning Hooks
 * ============================================================================ */
void test_auto_sleep_and_learning_hooks() {
    TempDir tmp;
    fs::path store = tmp.path / "pathways";

    /* Disabled store has zero side effects */
    ::setenv("ANPM_AUTO_SLEEP", "off", 1);
    REQUIRE(anpm_auto_sleep_enabled(store.c_str()) == 0);
    REQUIRE(anpm_auto_sleep_prepare(store.c_str()) == 1);
    REQUIRE(anpm_auto_sleep_notify(store.c_str(), "admission", "record") == 1);
    REQUIRE(anpm_auto_sleep_resume(store.c_str()) == 1);
    char *st_c = nullptr;
    REQUIRE(anpm_auto_sleep_status(store.c_str(), &st_c) == 1);
    REQUIRE(json::parse(take_sleep_str(st_c))["phase"] == "disabled");
    REQUIRE(!fs::exists(store));

    /* Enable auto-sleep */
    ::setenv("ANPM_AUTO_SLEEP", "on", 1);
    REQUIRE(anpm_auto_sleep_enabled(store.c_str()) == 1);

    /* Policy validation */
    char *pol_c = nullptr;
    REQUIRE(anpm_auto_sleep_set_policy(store.c_str(), R"({"window_start":"22:00","window_end":"06:00"})", &pol_c) == 1);
    json cfg = json::parse(take_sleep_str(pol_c));
    REQUIRE(cfg["window_start"] == "22:00" && cfg["window_end"] == "06:00");
    REQUIRE(anpm_auto_sleep_set_policy(store.c_str(), R"({"min_changes":0})", &pol_c) < 0);
    REQUIRE(anpm_auto_sleep_set_policy(store.c_str(), R"({"idle_seconds":-1})", &pol_c) < 0);
    REQUIRE(anpm_auto_sleep_set_policy(store.c_str(), R"({"timezone":"Invalid/Zone"})", &pol_c) < 0);
    REQUIRE(anpm_auto_sleep_set_policy(store.c_str(), R"({"window_start":""})", &pol_c) < 0);
    REQUIRE(anpm_auto_sleep_set_policy(store.c_str(), R"({"mode":"event"})", &pol_c) < 0);
    REQUIRE(anpm_auto_sleep_set_policy(store.c_str(), R"({"min_changes":true})", &pol_c) < 0);

    /* Manual mode + reconciliation + deduplication */
    REQUIRE(anpm_auto_sleep_set_policy(store.c_str(),
        R"({"mode":"manual","window_start":"","window_end":""})", &pol_c) == 1);
    anpm_sleep_free(pol_c);
    fs::create_directories(store);
    fs::path rec = store / "new.apm";
    write_file_str(rec, "fixture");
    REQUIRE(anpm_auto_sleep_resume(store.c_str()) == 1);
    REQUIRE(anpm_auto_sleep_notify(store.c_str(), "admission", rec.c_str()) == 1);
    REQUIRE(anpm_auto_sleep_resume(store.c_str()) == 1);
    REQUIRE(anpm_auto_sleep_status(store.c_str(), &st_c) == 1);
    json s1 = json::parse(take_sleep_str(st_c));
    REQUIRE(s1["pending"] == 1 && s1["phase"] == "manual");
    /* Replace file -> 2nd distinct change */
    write_file_str(rec, "replacement-longer");
    REQUIRE(anpm_auto_sleep_notify(store.c_str(), "admission", rec.c_str()) == 1);
    REQUIRE(anpm_auto_sleep_resume(store.c_str()) == 1);
    REQUIRE(anpm_auto_sleep_status(store.c_str(), &st_c) == 1);
    REQUIRE(json::parse(take_sleep_str(st_c))["pending"] == 2);

    /* Pause / unpause */
    REQUIRE(anpm_auto_sleep_pause(store.c_str(), 1) == 1);
    REQUIRE(anpm_auto_sleep_status(store.c_str(), &st_c) == 1);
    REQUIRE(json::parse(take_sleep_str(st_c))["phase"] == "paused");
    REQUIRE(anpm_auto_sleep_pause(store.c_str(), 0) == 1);

    /* Automatic cycle runs after 2 real admissions once foreground yields */
    fs::path auto_dir = tmp.path / "auto_store";
    REQUIRE(anpm_auto_sleep_set_policy(auto_dir.c_str(),
        R"({"mode":"automatic","min_changes":2,"idle_seconds":0})", &pol_c) == 1);
    anpm_sleep_free(pol_c);
    anpm_store *st = anpm_store_open(auto_dir.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    REQUIRE(st != nullptr);
    anpm_store_hooks hooks{};
    hooks.before_commit = [](void *, const char *sd, const char *, const char *) {
        anpm_learning_before_commit(sd);
    };
    hooks.committed = [](void *, const char *sd, const char *reason, const char *p) {
        anpm_learning_committed(sd, reason, p);
    };
    anpm_store_set_hooks(st, &hooks);

    uint64_t fg_tok = 0;
    REQUIRE(anpm_sleep_priority_enter(auto_dir.c_str(), &fg_tok) == 1);
    char *prov = nullptr;
    REQUIRE(anpm_store_admit(st, R"({"operation":"fixture-one"})", R"(["one"])",
                             R"({"source":"test"})", nullptr, &prov) == 1);
    anpm_store_free(prov);
    REQUIRE(anpm_auto_sleep_status(auto_dir.c_str(), &st_c) == 1);
    REQUIRE(json::parse(take_sleep_str(st_c))["pending"] == 1);
    REQUIRE(anpm_store_admit(st, R"({"operation":"fixture-two"})", R"(["two"])",
                             R"({"source":"test"})", nullptr, &prov) == 1);
    anpm_store_free(prov);
    REQUIRE(anpm_auto_sleep_status(auto_dir.c_str(), &st_c) == 1);
    REQUIRE(json::parse(take_sleep_str(st_c))["phase"] == "foreground active");

    /* Yield foreground -> background worker runs cycle automatically */
    REQUIRE(anpm_sleep_priority_leave(auto_dir.c_str(), fg_tok) == 1);
    REQUIRE(anpm_auto_sleep_wait_idle(auto_dir.c_str(), 15.0) == 1);
    REQUIRE(anpm_auto_sleep_status(auto_dir.c_str(), &st_c) == 1);
    json fin = json::parse(take_sleep_str(st_c));
    REQUIRE(fin["completed_cycles"] == 1);
    REQUIRE(fin["last_result"]["trigger"] == "automatic");
    REQUIRE(fin["last_result"]["pathways"] == 2);
    REQUIRE(fin["last_result"]["changes"] == 2);
    REQUIRE(fs::is_regular_file(fin["last_result"]["receipt"].get<std::string>()));

    /* Manual trigger coalesces and runs a 2nd cycle */
    REQUIRE(anpm_auto_sleep_trigger(auto_dir.c_str(), &st_c) == 1);
    anpm_sleep_free(st_c);
    REQUIRE(anpm_auto_sleep_wait_idle(auto_dir.c_str(), 15.0) == 1);
    REQUIRE(anpm_auto_sleep_status(auto_dir.c_str(), &st_c) == 1);
    json fin2 = json::parse(take_sleep_str(st_c));
    REQUIRE(fin2["completed_cycles"] == 2);
    REQUIRE(fin2["last_result"]["trigger"] == "manual");
    REQUIRE(fin2["last_result"]["changes"] == 0);

    anpm_store_close(st);
    REQUIRE(anpm_auto_sleep_shutdown(nullptr) == 1);
    std::cout << "[PASS] test_auto_sleep_and_learning_hooks\n";
}

/* ============================================================================
 * 10. Standalone CLI (anpm-consolidate)
 * ============================================================================ */
void test_consolidate_cli(const char *cli_bin) {
    if (!cli_bin || !*cli_bin || !fs::is_regular_file(cli_bin)) {
        std::cout << "[SKIP] test_consolidate_cli (no CLI binary path passed)\n";
        return;
    }
    TempDir tmp;
    fs::path empty = tmp.path / "empty";
    fs::create_directories(empty);
    fs::path out_empty = tmp.path / "empty-report.json";

    auto run_cli = [&](const std::vector<std::string> &args) -> int {
        pid_t pid = ::fork();
        REQUIRE(pid >= 0);
        if (pid == 0) {
            std::vector<char *> argv;
            argv.push_back(const_cast<char *>(cli_bin));
            for (const auto &a : args) argv.push_back(const_cast<char *>(a.c_str()));
            argv.push_back(nullptr);
            ::execv(cli_bin, argv.data());
            ::_exit(127);
        }
        int status = 0;
        REQUIRE(::waitpid(pid, &status, 0) == pid);
        return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
    };

    REQUIRE(run_cli({"--store", empty.string(), "--output", out_empty.string()}) == 0);
    json rep_empty = json::parse(read_file_str(out_empty));
    REQUIRE(rep_empty["published"] == false);
    REQUIRE(rep_empty["source_records"] == 0);
    REQUIRE(rep_empty["candidates"].size() == 1);

    /* Output inside store must be refused */
    REQUIRE(run_cli({"--store", empty.string(), "--output", (empty / "bad.json").string()}) != 0);
    REQUIRE(fs::is_empty(empty));

    /* Real serving seed scan */
    fs::path seed_dir = tmp.path / "seed";
    extract_tar_gz(repo_root() / "docs/experiments/2026-12-12-direct-consolidation/serving-seed.tar.gz",
                   seed_dir);
    fs::path out_seed = tmp.path / "seed-report.json";
    REQUIRE(run_cli({"--store", seed_dir.string(), "--output", out_seed.string()}) == 0);
    json rep_seed = json::parse(read_file_str(out_seed));
    REQUIRE(rep_seed["source_records"] == 15);
    REQUIRE(rep_seed["qualified_numeric_roots"] == 5);
    REQUIRE(rep_seed["smallest_examined"]["packed_bytes"] == 752);
    REQUIRE(rep_seed["teacher_positions"] == 0);

    std::cout << "[PASS] test_consolidate_cli\n";
}

/* ============================================================================
 * 11. Extra Parity Edge Cases (Legacy Generation, Workspace Isolation, Claim Hooks)
 * ============================================================================ */
void test_extra_parity_edge_cases() {
    TempDir tmp;

    /* 1. Benchmark staging outside disposable workspace must fail */
    fs::path non_bench = tmp.path / "not_bench";
    anpm_store *s0 = anpm_store_open(non_bench.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    REQUIRE(s0 != nullptr);
    char *prov = nullptr;
    REQUIRE(anpm_store_admit(s0, R"({"operation":"one"})", R"(["observed"])",
                             R"({"teacher":"fixture"})", nullptr, &prov) == 1);
    anpm_store_free(prov);
    anpm_store_close(s0);

    char src0[65]{};
    REQUIRE(anpm_sleep_source_identity(non_bench.c_str(), nullptr, nullptr, src0) == 1);
    uint8_t *blob0 = nullptr;
    size_t blob0_n = 0;
    REQUIRE(anpm_sleep_pack(non_bench.c_str(), "[]", 0, nullptr, nullptr, nullptr,
                            &blob0, &blob0_n, nullptr) == 1);
    json stage_q = {
        {"source", std::string(src0)},
        {"arena_sha256", sha256_hex(blob0, blob0_n)},
        {"heldout_cases", 3},
        {"heldout_passed", 3},
        {"regressions", 0},
        {"candidate_p95_us", 10.0},
        {"limit_p95_us", 12.0},
        {"fixture", "disposable"},
    };
    char kout[65]{};
    REQUIRE(anpm_sleep_stage_generation(non_bench.c_str(), blob0, blob0_n, src0,
                                        R"({"active":null,"previous":null,"revision":0})",
                                        stage_q.dump().c_str(), nullptr, nullptr, kout) < 0);
    anpm_sleep_free(blob0);

    /* 2. Legacy generation readable & rollbackable, ineligible for new publish */
    fs::path leg_dir = tmp.path / "legacy_store";
    extract_tar_gz(repo_root() / "docs/experiments/2026-12-12-direct-consolidation/serving-seed.tar.gz",
                   leg_dir);
    char leg_src[65]{};
    REQUIRE(anpm_sleep_source_identity(leg_dir.c_str(), nullptr, nullptr, leg_src) == 1);
    uint8_t *shared_b = nullptr, *nested_b = nullptr;
    size_t shared_n = 0, nested_n = 0;
    REQUIRE(anpm_sleep_pack(leg_dir.c_str(), R"(["rate_fraction","percentage_amount"])", 0,
                            nullptr, nullptr, nullptr, &shared_b, &shared_n, nullptr) == 1);
    REQUIRE(anpm_sleep_pack(leg_dir.c_str(), R"(["rate_fraction","percentage_amount"])", 1,
                            nullptr, nullptr, nullptr, &nested_b, &nested_n, nullptr) == 1);
    json legacy_q = {
        {"arena_sha256", sha256_hex(shared_b, shared_n)},
        {"baseline_resident_bytes", 100},
        {"candidate_p95_us", 11.5},
        {"candidate_resident_bytes", 90},
        {"heldout_cases", 3},
        {"heldout_passed", 3},
        {"limit_p95_us", 12.0},
        {"regressions", 0},
        {"run", "historical"},
        {"source", std::string(leg_src)},
    };
    std::string leg_q_canon = legacy_q.dump(-1, ' ', true);
    std::string leg_key = sha256_hex(leg_q_canon.data(), leg_q_canon.size());
    fs::path gen_dir = leg_dir / "consolidated-v1";
    fs::create_directories(gen_dir / "arenas");
    fs::create_directories(gen_dir / "evidence");
    write_file_str(gen_dir / "writer.lock", "");
    write_file_str(gen_dir / "arenas" / (leg_key + ".arena"),
                   std::string(reinterpret_cast<const char *>(shared_b), shared_n));
    write_file_str(gen_dir / "evidence" / (leg_key + ".json"), leg_q_canon);
    json leg_head = {{"active", leg_key}, {"previous", nullptr}, {"revision", 1}};
    write_file_str(gen_dir / "head.json", leg_head.dump(-1, ' ', true));

    /* Lease reads legacy generation cleanly */
    anpm_sleep_lease *ll = nullptr;
    REQUIRE(anpm_sleep_acquire_lease(leg_dir.c_str(), &ll) == 1 && ll != nullptr);
    uint8_t *rb = nullptr;
    size_t rn = 0;
    REQUIRE(anpm_sleep_lease_read(ll, &rb, &rn) == 1 && rn == shared_n);
    anpm_sleep_free(rb);
    anpm_sleep_release_lease(ll);

    /* Can upgrade from legacy to nested, then roll back to legacy, but cannot re-publish legacy */
    json upgrade_q = {
        {"selection_policy", anpm_sleep_selection_policy()},
        {"source", std::string(leg_src)},
        {"arena_sha256", sha256_hex(nested_b, nested_n)},
        {"baseline_arena_sha256", sha256_hex(shared_b, shared_n)},
        {"baseline_packed_bytes", shared_n},
        {"candidate_packed_bytes", nested_n},
        {"heldout_cases", 3},
        {"heldout_passed", 3},
        {"regressions", 0},
        {"candidate_p95_us", 11.5},
        {"limit_p95_us", 12.0},
    };
    REQUIRE(anpm_sleep_publish_generation(leg_dir.c_str(), nested_b, nested_n, leg_src,
                                          leg_head.dump().c_str(), upgrade_q.dump().c_str(),
                                          nullptr, nullptr, kout) == 1);
    char *cur_head_c = nullptr;
    REQUIRE(anpm_sleep_read_head(leg_dir.c_str(), &cur_head_c) == 1);
    std::string cur_head_s = take_sleep_str(cur_head_c);
    char *rb_head_c = nullptr;
    REQUIRE(anpm_sleep_rollback_generation(leg_dir.c_str(), cur_head_s.c_str(), &rb_head_c) == 1);
    json after_rb = json::parse(take_sleep_str(rb_head_c));
    REQUIRE(after_rb["active"] == leg_key);
    REQUIRE(anpm_sleep_publish_generation(leg_dir.c_str(), shared_b, shared_n, leg_src,
                                          after_rb.dump().c_str(), legacy_q.dump().c_str(),
                                          nullptr, nullptr, kout) < 0);
    anpm_sleep_free(shared_b);
    anpm_sleep_free(nested_b);

    /* 3. Claim index & dendrite topology hooks (test_learning_sleep_hooks parity) */
    ::setenv("ANPM_AUTO_SLEEP", "on", 1);
    fs::path hook_dir = tmp.path / "hooks";
    char *pol_c = nullptr;
    REQUIRE(anpm_auto_sleep_set_policy(hook_dir.c_str(), R"({"mode":"manual"})", &pol_c) == 1);
    anpm_sleep_free(pol_c);

    anpm_store *hs = anpm_store_open(hook_dir.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    REQUIRE(hs != nullptr);
    anpm_store_hooks hooks{};
    hooks.before_commit = [](void *, const char *sd, const char *, const char *) {
        anpm_learning_before_commit(sd);
    };
    hooks.committed = [](void *, const char *sd, const char *reason, const char *p) {
        anpm_learning_committed(sd, reason, p);
    };
    anpm_store_set_hooks(hs, &hooks);
    REQUIRE(anpm_store_admit(hs, R"({"domain":"calendar","reference":"today"})",
                             R"(["weekday"])", R"({})", nullptr, &prov) == 1);
    anpm_store_free(prov);
    anpm_store_close(hs);

    char before_src[65]{}, after_src[65]{};
    REQUIRE(anpm_sleep_source_identity(hook_dir.c_str(), nullptr, nullptr, before_src) == 1);
    fs::path claim_idx = hook_dir / "teaching-v1/claims/fixture/index.bin";
    anpm_learning_before_commit(hook_dir.c_str());
    write_file_str(claim_idx, "validated domain binding");
    REQUIRE(anpm_auto_sleep_resume(hook_dir.c_str()) == 1);
    anpm_learning_committed(hook_dir.c_str(), "Binding admitted", claim_idx.c_str());
    REQUIRE(anpm_auto_sleep_resume(hook_dir.c_str()) == 1);

    char *st_c = nullptr;
    REQUIRE(anpm_auto_sleep_status(hook_dir.c_str(), &st_c) == 1);
    REQUIRE(json::parse(take_sleep_str(st_c))["pending"] == 2); /* 1 .apm + 1 claim index */
    REQUIRE(anpm_sleep_source_identity(hook_dir.c_str(), nullptr, nullptr, after_src) == 1);
    REQUIRE(std::string(before_src) == std::string(after_src));

    /* Dendrite remember + publish_active = 2 distinct durable changes */
    fs::path link_dir = tmp.path / "link_hooks";
    REQUIRE(anpm_auto_sleep_set_policy(link_dir.c_str(), R"({"mode":"manual"})", &pol_c) == 1);
    anpm_sleep_free(pol_c);
    char *l1_c = nullptr, *l2_c = nullptr, *ret_c = nullptr;
    REQUIRE(anpm_link_remember(link_dir.c_str(), R"({"operation":"oven"})", "convert",
                               R"({"operation":"temperature"})", "celsius", "fahrenheit",
                               hooks.before_commit, hooks.committed, nullptr, &l1_c) == 1);
    std::string edge_json = take_store_str(l1_c);
    REQUIRE(anpm_link_remember(link_dir.c_str(), R"({"operation":"oven"})", "convert",
                               R"({"operation":"temperature"})", "celsius", "fahrenheit",
                               hooks.before_commit, hooks.committed, nullptr, &l2_c) == 1);
    anpm_store_free(l2_c);
    REQUIRE(anpm_auto_sleep_status(link_dir.c_str(), &st_c) == 1);
    REQUIRE(json::parse(take_sleep_str(st_c))["pending"] == 1);

    std::string arr = "[" + edge_json + "]";
    REQUIRE(anpm_link_publish_active(link_dir.c_str(), arr.c_str(),
                                     hooks.before_commit, hooks.committed, nullptr, &ret_c) == 1);
    anpm_store_free(ret_c);
    REQUIRE(anpm_link_publish_active(link_dir.c_str(), arr.c_str(),
                                     hooks.before_commit, hooks.committed, nullptr, &ret_c) == 1);
    anpm_store_free(ret_c);
    REQUIRE(anpm_auto_sleep_status(link_dir.c_str(), &st_c) == 1);
    REQUIRE(json::parse(take_sleep_str(st_c))["pending"] == 2);
    REQUIRE(anpm_auto_sleep_resume(link_dir.c_str()) == 1);
    REQUIRE(anpm_auto_sleep_status(link_dir.c_str(), &st_c) == 1);
    REQUIRE(json::parse(take_sleep_str(st_c))["pending"] == 2);

    REQUIRE(anpm_auto_sleep_shutdown(nullptr) == 1);
    std::cout << "[PASS] test_extra_parity_edge_cases\n";
}

} // namespace

int main(int argc, char **argv) {
    /* Keep Linux /proc/meminfo & cgroup RAM guard active; skip slow Windows PowerShell host probe in unit tests */
    ::setenv("ANPM_RAM_GUARD_SKIP_HOST", "1", 1);

    test_packed_selection();
    test_foreground_priority();
    test_sleep_priority_scan();
    test_direct_and_offline_pack();
    test_generations_lifecycle_and_dispatch();
    test_sleep_cycle_and_qualification_replay();
    test_numeric_dendrites_and_handoff();
    test_component_sleep();
    test_auto_sleep_and_learning_hooks();
    test_consolidate_cli(argc > 1 ? argv[1] : nullptr);
    test_extra_parity_edge_cases();

    std::cout << "ALL LAYER 2 SLEEP TESTS PASSED\n";
    return 0;
}
