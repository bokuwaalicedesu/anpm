#include "anpm/goods_ir.h"
#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/ram_guard.h"
#include "anpm/store.h"

#include <nlohmann/json.hpp>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <unistd.h>

using json = nlohmann::json;
namespace fs = std::filesystem;

#define REQUIRE(cond)                                                                              \
    do {                                                                                           \
        if (!(cond)) {                                                                             \
            std::cerr << "FAIL at " << __FILE__ << ":" << __LINE__ << ": " #cond                   \
                      << " (err=" << anpm_store_last_error() << ")\n";                             \
            std::exit(1);                                                                          \
        }                                                                                          \
    } while (0)

static std::string take_str(char *p) {
    REQUIRE(p != nullptr);
    std::string s(p);
    anpm_store_free(p);
    return s;
}

struct RollbackCtx {
    int calls = 0;
};

static int fail_first_fsync_dir(void *raw, const char *) {
    auto *ctx = static_cast<RollbackCtx *>(raw);
    if (ctx->calls++ == 0)
        return -1;
    return 0;
}

static void test_graph_codec() {
    const std::string g = R"({"schema":"anpm.expression-dag.v1","output":4,"nodes":[
        {"op":"base","inputs":[]},{"op":"rate","inputs":[]},
        {"op":"constant","inputs":[],"value":"100"},
        {"op":"divide","inputs":[1,2]},{"op":"multiply","inputs":[0,3]}]})";
    const std::string p = R"(["base","rate","constant","divide","multiply"])";
    uint8_t *codes = nullptr, *edges = nullptr;
    size_t clen = 0, elen = 0;
    REQUIRE(anpm_graph_pack(g.c_str(), p.c_str(), &codes, &clen, &edges, &elen) == 1);
    REQUIRE(clen == 7 && elen == 4);
    uint32_t w = 0, n = 0, e = 0;
    REQUIRE(anpm_graph_layout(codes, clen, edges, elen, &w, &n, &e) == 1);
    REQUIRE(w == 1 && n == 5 && e == 4);
    char *unpacked = nullptr;
    REQUIRE(anpm_graph_unpack(codes, clen, edges, elen, &unpacked) == 1);
    REQUIRE(json::parse(take_str(unpacked)) == json::parse(g));
    anpm_store_free(codes);
    anpm_store_free(edges);

    char *enc = nullptr;
    REQUIRE(anpm_graph_node_encoding(g.c_str(), 4, &enc) == 1);
    auto ej = json::parse(take_str(enc));
    REQUIRE(ej["opcode"] == 6 && ej["edge_bytes_hex"] == "00 03" && ej["storage_bytes"] == 3);

    // Wide index boundary (257 nodes -> width 2)
    json nodes = json::array();
    json prog = json::array();
    for (int i = 0; i < 256; ++i) {
        nodes.push_back({{"op", "base"}, {"inputs", json::array()}});
        prog.push_back("base");
    }
    nodes.push_back({{"op", "add"}, {"inputs", {0, 255}}});
    prog.push_back("add");
    json wide = {{"schema", "anpm.expression-dag.v1"}, {"output", 256}, {"nodes", nodes}};
    REQUIRE(anpm_graph_pack(wide.dump().c_str(), prog.dump().c_str(), &codes, &clen, &edges, &elen) == 1);
    REQUIRE(codes[0] == 2 && elen == 4);
    REQUIRE(anpm_graph_unpack(codes, clen, edges, elen, &unpacked) == 1);
    REQUIRE(json::parse(take_str(unpacked)) == wide);
    anpm_store_free(codes);
    anpm_store_free(edges);
}

static void test_goods_ir() {
    // subtotal * rate // 10000 with half-up: ((arg0 * arg1) + 5000) // 10000
    // Two outputs: tax, arg0 + tax (unshared vs shared)
    // Unshared: DIV ADD MUL ARG0 ARG1 CONST(5000) CONST(10000), ADD ARG0 DIV ADD MUL ARG0 ARG1 CONST(5000) CONST(10000)
    const uint8_t unshared[] = {
        6, 3, 5, 0, 1, 2, 0x13, 0x88, 2, 0x27, 0x10,
        3, 0, 6, 3, 5, 0, 1, 2, 0x13, 0x88, 2, 0x27, 0x10
    };
    const uint8_t shared[] = {
        6, 3, 5, 0, 1, 2, 0x13, 0x88, 2, 0x27, 0x10,
        3, 0, 8 // ref offset 0
    };
    char *out = nullptr;
    REQUIRE(anpm_goods_check_math("economics", unshared, sizeof(unshared), &out) == 1);
    auto chk = json::parse(take_str(out));
    REQUIRE(chk["target"] == true && chk["control"] == true);
    REQUIRE(anpm_goods_check_math("economics", shared, sizeof(shared), &out) == 1);
    chk = json::parse(take_str(out));
    REQUIRE(chk["target"] == true && chk["control"] == true);

    const std::string h(64, 'a');
    auto to_hex = [](const uint8_t *p, size_t n) {
        static const char *d = "0123456789abcdef";
        std::string s;
        for (size_t i = 0; i < n; ++i) { s += d[p[i] >> 4]; s += d[p[i] & 15]; }
        return s;
    };
    json contract = {
        {"domain", "basic_economics"}, {"operation", "exclusive_transaction_levy"},
        {"policy", "typed-component-v1"}
    };
    json before = json::array({h, to_hex(unshared, sizeof(unshared))});
    json after = json::array({h, to_hex(shared, sizeof(shared))});
    REQUIRE(anpm_goods_verify_program(contract.dump().c_str(), before.dump().c_str(), after.dump().c_str()) == 1);

    REQUIRE(anpm_goods_iter_candidates(contract.dump().c_str(), before.dump().c_str(), &out) == 1);
    auto cands = json::parse(take_str(out));
    REQUIRE(!cands.empty() && cands[0][1] == after);
}

static void test_links_and_store() {
    fs::path tmp = fs::temp_directory_path() / ("anpm-store-test-" + std::to_string(::getpid()));
    fs::remove_all(tmp);
    fs::create_directories(tmp);

    // 1. Links ACL1 + AES1
    const std::string p_ctx = R"({"domain":"oven","format":"readout"})";
    const std::string t_ctx = R"({"domain":"temperature","format":"fahrenheit"})";
    REQUIRE(anpm_link_resolve(tmp.c_str(), p_ctx.c_str(), "reading", t_ctx.c_str(), "celsius", "fahrenheit") == 0);
    char *out = nullptr;
    REQUIRE(anpm_link_remember(tmp.c_str(), p_ctx.c_str(), "reading", t_ctx.c_str(), "celsius", "fahrenheit",
                              nullptr, nullptr, nullptr, &out) == 1);
    auto link_j = json::parse(take_str(out));
    REQUIRE(anpm_link_resolve(tmp.c_str(), p_ctx.c_str(), "reading", t_ctx.c_str(), "celsius", "fahrenheit") == 1);
    REQUIRE(anpm_link_inventory(tmp.c_str(), &out) == 1);
    auto inv = json::parse(take_str(out));
    REQUIRE(inv["links"].size() == 1 && inv["errors"].empty());

    // Auto link activation + retirement
    REQUIRE(anpm_link_remember(tmp.c_str(), p_ctx.c_str(), "expr.v1.test", t_ctx.c_str(), "num", "num",
                              nullptr, nullptr, nullptr, &out) == 1);
    auto auto_link = json::parse(take_str(out));
    REQUIRE(anpm_link_resolve(tmp.c_str(), p_ctx.c_str(), "expr.v1.test", t_ctx.c_str(), "num", "num") == 0);
    REQUIRE(anpm_link_publish_active(tmp.c_str(), json::array({auto_link}).dump().c_str(),
                                    nullptr, nullptr, nullptr, &out) == 1);
    take_str(out);
    REQUIRE(anpm_link_resolve(tmp.c_str(), p_ctx.c_str(), "expr.v1.test", t_ctx.c_str(), "num", "num") == 1);
    REQUIRE(anpm_link_publish_active(tmp.c_str(), "[]", nullptr, nullptr, nullptr, &out) == 1);
    auto retired = json::parse(take_str(out));
    REQUIRE(retired.size() == 1);
    REQUIRE(anpm_link_resolve(tmp.c_str(), p_ctx.c_str(), "expr.v1.test", t_ctx.c_str(), "num", "num") == 0);

    // 2. Store admit, cold metadata, rollback on failed fsync_dir, flush, packed index
    fs::path sdir = tmp / "store";
    anpm_store *st = anpm_store_open(sdir.c_str(), 64ULL << 20, "manual", 16, nullptr, nullptr);
    REQUIRE(st != nullptr);
    const std::string ctx = R"({"domain":"percentage_change","operation":"amount_lost"})";
    const std::string g = R"({"schema":"anpm.expression-dag.v1","output":4,"nodes":[
        {"op":"base","inputs":[]},{"op":"rate","inputs":[]},
        {"op":"constant","inputs":[],"value":"100"},
        {"op":"divide","inputs":[1,2]},{"op":"multiply","inputs":[0,3]}]})";
    const std::string prog = R"(["base","rate","constant","divide","multiply"])";
    const std::string ev = R"({"teacher_request_id":"t1","proof":true,"teacher_equation":"x","teacher_answer_sha256":")" +
                           std::string(64, 'a') + R"("})";

    REQUIRE(anpm_store_admit(st, ctx.c_str(), prog.c_str(), ev.c_str(), g.c_str(), &out) == 1);
    REQUIRE(json::parse(take_str(out)) == json::parse(ev));
    REQUIRE(anpm_store_metadata_residency(st, ctx.c_str(), &out) == 1);
    REQUIRE(take_str(out) == "pending");
    int flushed = 0;
    REQUIRE(anpm_store_flush(st, nullptr, &flushed) == 1 && flushed == 1);
    REQUIRE(anpm_store_metadata_residency(st, ctx.c_str(), &out) == 1);
    REQUIRE(take_str(out) == "checkpoint");
    REQUIRE(anpm_store_measure(st, 0, &out) == 1);
    auto m = json::parse(take_str(out));
    REQUIRE(m["breakdown"]["contract"] == 0 && m["breakdown"]["provenance"] == 0);
    REQUIRE(m["resident_records"] == 1 && m["checkpoint_records"] == 1);

    REQUIRE(anpm_store_lookup_execution(st, ctx.c_str(), &out) == 1);
    auto exec = json::parse(take_str(out));
    REQUIRE(exec["numeric_qualified"] == true && exec["graph"] == json::parse(g));

    // Packed index build directly from C++ store
    anpm_index *idx = nullptr;
    REQUIRE(anpm_store_build_packed_index(st, &idx) == 1 && idx != nullptr);
    auto im = anpm_index_measure(idx);
    REQUIRE(im.count == 1 && im.requested_bytes > 0);
    anpm_index_destroy(idx);
    anpm_store_close(st);

    // Rollback on failed fsync_dir
    fs::path rdir = tmp / "rollback";
    anpm_store *rst = anpm_store_open(rdir.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    RollbackCtx rctx;
    anpm_store_hooks hooks{};
    hooks.fsync_dir = fail_first_fsync_dir;
    hooks.ctx = &rctx;
    anpm_store_set_hooks(rst, &hooks);
    REQUIRE(anpm_store_admit(rst, ctx.c_str(), prog.c_str(), ev.c_str(), g.c_str(), &out) == -1);
    REQUIRE(anpm_store_lookup(rst, ctx.c_str(), &out) == 0);
    anpm_store_set_hooks(rst, nullptr);
    REQUIRE(anpm_store_admit(rst, ctx.c_str(), prog.c_str(), ev.c_str(), g.c_str(), &out) == 1);
    take_str(out);
    REQUIRE(anpm_store_lookup(rst, ctx.c_str(), &out) == 1);
    take_str(out);
    anpm_store_close(rst);

    // SQLite non-destructive import
    fs::path db_path = tmp / "legacy.sqlite3";
    REQUIRE(anpm_sqlite_admit(db_path.c_str(), R"({"domain":"calendar"})", R"(["p"])", R"({"ok":1})", &out) == 1);
    take_str(out);
    fs::path idir = tmp / "imported";
    anpm_store *ist = anpm_store_open(idir.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    int imp = 0;
    REQUIRE(anpm_store_import_sqlite(ist, db_path.c_str(), &imp) == 1 && imp == 1);
    REQUIRE(anpm_store_lookup(ist, R"({"domain":"calendar"})", &out) == 1);
    REQUIRE(json::parse(take_str(out))["provenance"]["ok"] == 1);
    anpm_store_close(ist);

    fs::remove_all(tmp);
}

static void test_ram_guard() {
    fs::path tmp = fs::temp_directory_path() / ("anpm-ram-test-" + std::to_string(::getpid()));
    fs::remove_all(tmp);
    fs::create_directories(tmp / "proc/self");
    fs::create_directories(tmp / "cgroups/user.slice/session.scope");
    {
        std::ofstream(tmp / "proc/self/cgroup") << "0::/user.slice/session.scope\n";
        std::ofstream(tmp / "cgroups/memory.max") << "max";
        std::ofstream(tmp / "cgroups/user.slice/memory.max") << "128";
        std::ofstream(tmp / "cgroups/user.slice/memory.current") << "120";
        std::ofstream(tmp / "cgroups/user.slice/session.scope/memory.max") << "max";
    }
    char *out = nullptr;
    REQUIRE(anpm_ram_cgroup_limits((tmp / "proc").c_str(), (tmp / "cgroups").c_str(), &out) == 1);
    auto lims = json::parse(take_str(out));
    REQUIRE(lims["cgroup:user.slice"][0] == 8 && lims["cgroup:user.slice"][1] == 128);
    REQUIRE(anpm_ram_snapshot(0, &out) == 1);
    auto snap = json::parse(take_str(out));
    REQUIRE(snap.contains("linux") && snap["linux"]["total_bytes"] > 0);
    fs::remove_all(tmp);
}

static void test_live_personal_store_if_present() {
    const char *home = std::getenv("HOME");
    if (!home) return;
    fs::path personal = fs::path(home) / ".local/state/anpm/pathways";
    if (!fs::is_directory(personal)) return;
    anpm_store *st = anpm_store_open(personal.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    REQUIRE(st != nullptr);
    char *out = nullptr;
    REQUIRE(anpm_store_measure(st, 1, &out) == 1);
    auto m = json::parse(take_str(out));
    REQUIRE(m["checkpoint_errors"].empty());
    REQUIRE(m["resident_records"] == m["checkpoint_records"]);
    REQUIRE(m["checkpoint_records"].get<int>() >= 169);
    anpm_index *idx = nullptr;
    REQUIRE(anpm_store_build_packed_index(st, &idx) == 1 && idx != nullptr);
    auto im = anpm_index_measure(idx);
    REQUIRE(im.count == m["checkpoint_records"].get<uint32_t>());
    anpm_index_destroy(idx);
    anpm_store_close(st);

    REQUIRE(anpm_link_inventory(personal.c_str(), &out) == 1);
    auto inv = json::parse(take_str(out));
    REQUIRE(inv["errors"].empty());
}

int main() {
    test_graph_codec();
    test_goods_ir();
    test_links_and_store();
    test_ram_guard();
    test_live_personal_store_if_present();
    std::cout << "anpm_store_test passed\n";
    return 0;
}
