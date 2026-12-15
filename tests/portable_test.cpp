#include "anpm/goods_ir.h"
#include "anpm/graph_codec.h"
#include "anpm/portable.h"
#include "anpm/store.h"
#include "anpm/teaching_claims.h"

#include <nlohmann/json.hpp>
#include <openssl/sha.h>
#include <zlib.h>

#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <cctype>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

using json = nlohmann::json;
namespace fs = std::filesystem;

#define REQUIRE(cond)                                                                              \
    do {                                                                                           \
        if (!(cond)) {                                                                             \
            std::cerr << "FAIL at " << __FILE__ << ":" << __LINE__ << ": " #cond                   \
                      << " (portable_err='" << anpm_portable_last_error()                          \
                      << "', claims_err='" << anpm_claims_last_error()                             \
                      << "', store_err='" << anpm_store_last_error() << "')\n";                    \
            std::exit(1);                                                                          \
        }                                                                                          \
    } while (0)

namespace {

struct TempDir {
    fs::path path;
    TempDir() {
        std::string tmpl = "/tmp/anpm_portable_test_XXXXXX";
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

std::string take_portable_str(char *p) {
    REQUIRE(p != nullptr);
    std::string s(p);
    anpm_portable_free(p);
    return s;
}

std::string take_claims_str(char *p) {
    REQUIRE(p != nullptr);
    std::string s(p);
    anpm_claims_free(p);
    return s;
}

std::string take_store_str(char *p) {
    REQUIRE(p != nullptr);
    std::string s(p);
    anpm_store_free(p);
    return s;
}

std::vector<uint8_t> read_raw(const fs::path &p) {
    std::ifstream in(p, std::ios::binary);
    REQUIRE(in.good());
    return std::vector<uint8_t>((std::istreambuf_iterator<char>(in)),
                                std::istreambuf_iterator<char>());
}

void write_raw(const fs::path &p, const std::vector<uint8_t> &data) {
    fs::create_directories(p.parent_path());
    std::ofstream out(p, std::ios::binary | std::ios::trunc);
    REQUIRE(out.good());
    out.write(reinterpret_cast<const char *>(data.data()),
              static_cast<std::streamsize>(data.size()));
    REQUIRE(out.good());
}

void write_text(const fs::path &p, const std::string &text) {
    write_raw(p, std::vector<uint8_t>(text.begin(), text.end()));
}

const json kModel = {{"adapter", "test"}, {"model", "unit-test-model"}};
const json kSubtotal = {{"implementation", "def extend(a,b):\n return a*b"}};
const json kLevy = {
    {"implementation", "def levy(a,b):\n tax=(a*b+5000)//10000\n return tax,a+tax"},
};

json make_receipt(const json &proposal, const std::string &req_id = "test-only-1") {
    return json{
        {"id", req_id},
        {"teacher_identity", kModel},
        {"structured", proposal},
        {"answer", proposal.dump()},
        {"finish_reason", "eos"},
        {"usage", {{"kind", "unavailable"}}},
        {"elapsed_ms", nullptr},
    };
}

json submit_helper(const fs::path &store, const std::string &cap, const std::string &lesson,
                   const json &proposal, const json &rcpt,
                   const json &expected_gen = nullptr) {
    json req = {
        {"capability", cap},
        {"lesson_id", lesson},
        {"proposal", proposal},
        {"receipt", rcpt},
    };
    if (!expected_gen.is_null()) req["expected_generation"] = expected_gen;
    char *out = nullptr;
    REQUIRE(anpm_portable_submit_lesson(store.c_str(), req.dump().c_str(), &out) == 1);
    return json::parse(take_portable_str(out));
}

/* ---------- 1. Teaching Claims Tests ---------- */

void test_teaching_claims() {
    TempDir tmp;
    const std::string store = tmp.path.string();
    const char *dom = "scene";
    const char *rel = "exterior paint";
    const json good = {{"target", true}, {"control", true}};
    const json target_pred = {{"mesh", 8}};

    // Source hash is 32 bytes and deterministic
    uint8_t h1[32]{}, h2[32]{};
    REQUIRE(anpm_claims_source_hash("first", h1) == 1);
    REQUIRE(anpm_claims_source_hash("first", h2) == 1);
    REQUIRE(std::memcmp(h1, h2, 32) == 0);
    REQUIRE(anpm_claims_source_hash("   ", h2) == -1);

    // Witness ID is 64-char hex
    char *wid = nullptr;
    REQUIRE(anpm_claims_witness_id(R"({"b":2,"a":1})", &wid) == 1);
    std::string wid1 = take_claims_str(wid);
    REQUIRE(wid1.size() == 64);
    REQUIRE(anpm_claims_witness_id(R"({"a": 1, "b": 2})", &wid) == 1);
    REQUIRE(take_claims_str(wid) == wid1);

    // Cannot freeze challenge before any local lesson
    char *cid = nullptr;
    REQUIRE(anpm_claims_freeze_challenge(store.c_str(), dom, rel, "first",
                                         target_pred.dump().c_str(), &cid) == -1);

    // Record local trial
    auto record = [&](const std::string &src, const json &checks,
                      const json &challenge = nullptr, const json &ev = json::object()) -> json {
        json req = {
            {"domain", dom},
            {"relation", rel},
            {"source_id", src},
            {"teacher_id", "real-request-" + src},
            {"checks", checks},
            {"challenge", challenge},
            {"evidence", ev},
        };
        char *out = nullptr;
        REQUIRE(anpm_claims_record_trial(store.c_str(), req.dump().c_str(), &out) == 1);
        return json::parse(take_claims_str(out));
    };

    auto status = [&](const std::string &src) -> json {
        char *out = nullptr;
        REQUIRE(anpm_claims_status(store.c_str(), dom, rel, src.c_str(), &out) == 1);
        return json::parse(take_claims_str(out));
    };

    json r1 = record("first", good);
    REQUIRE(r1["scope"] == "local");
    REQUIRE(r1["active"] == true);
    REQUIRE(r1["local_count"] == 1);
    REQUIRE(r1["generalization"] == "local");

    // Verify exact binary index.bin layout: 13 (header) + 1*65 (entry) + 4 (crc) = 82 bytes
    char *claim_id_c = nullptr, *claim_dir_c = nullptr;
    REQUIRE(anpm_claims_where(store.c_str(), dom, rel, &claim_id_c, &claim_dir_c) == 1);
    std::string claim_id = take_claims_str(claim_id_c);
    fs::path claim_dir(take_claims_str(claim_dir_c));
    REQUIRE(r1["claim_id"] == claim_id);
    auto idx_bytes = read_raw(claim_dir / "index.bin");
    REQUIRE(idx_bytes.size() == 13 + 65 + 4);
    REQUIRE(std::memcmp(idx_bytes.data(), "ATC1", 4) == 0);
    REQUIRE(idx_bytes[4] == 0); // flags = 0

    // Cannot freeze already-recorded source
    REQUIRE(anpm_claims_freeze_challenge(store.c_str(), dom, rel, "first",
                                         target_pred.dump().c_str(), &cid) == -1);

    // Freeze unseen source "second" (idempotent on same prediction, rejected on different)
    REQUIRE(anpm_claims_freeze_challenge(store.c_str(), dom, rel, "second",
                                         target_pred.dump().c_str(), &cid) == 1);
    std::string ch = take_claims_str(cid);
    REQUIRE(anpm_claims_freeze_challenge(store.c_str(), dom, rel, "second",
                                         target_pred.dump().c_str(), &cid) == 1);
    REQUIRE(take_claims_str(cid) == ch);
    REQUIRE(anpm_claims_freeze_challenge(store.c_str(), dom, rel, "second",
                                         R"({"mesh":7})", &cid) == -1);

    // Mismatched prediction rejected
    {
        json bad_trial = {
            {"domain", dom}, {"relation", rel}, {"source_id", "second"},
            {"teacher_id", "real-request-second"}, {"checks", good},
            {"challenge", ch}, {"evidence", {{"prediction", {{"mesh", 5}}}}},
        };
        char *out = nullptr;
        REQUIRE(anpm_claims_record_trial(store.c_str(), bad_trial.dump().c_str(), &out) == -1);
    }
    REQUIRE(status("second")["active"] == false);

    // Passing challenge promotes claim
    json r2 = record("second", good, ch, {{"prediction", target_pred}});
    REQUIRE(r2["scope"] == "promoted");
    REQUIRE(r2["local_count"] == 2);
    // Idempotent repeat of same trial
    json r2_again = record("second", good, ch, {{"prediction", target_pred}});
    REQUIRE(r2_again["scope"] == "promoted");
    REQUIRE(r2_again["local_count"] == 2);

    // Unseen third house is not active
    REQUIRE(status("unseen third house")["active"] == false);

    // Failing challenge quarantines claim while preserving first source as local
    REQUIRE(anpm_claims_freeze_challenge(store.c_str(), dom, rel, "third",
                                         target_pred.dump().c_str(), &cid) == 1);
    std::string ch3 = take_claims_str(cid);
    json neg = record("third", {{"target", true}, {"control", false}}, ch3,
                      {{"prediction", target_pred}});
    REQUIRE(neg["scope"] == "quarantined");
    REQUIRE(neg["active"] == false);
    REQUIRE(status("first")["scope"] == "local");
    REQUIRE(status("second")["local_count"] == 2);

    // Recent claims summary
    char *rec_c = nullptr;
    REQUIRE(anpm_claims_recent(store.c_str(), 8, &rec_c) == 1);
    json rec = json::parse(take_claims_str(rec_c));
    REQUIRE(rec.size() == 1);
    REQUIRE(rec[0]["domain"] == dom);
    REQUIRE(rec[0]["sources"] == 3);
    REQUIRE(rec[0]["active"] == 2);
    REQUIRE(rec[0]["scope"] == "quarantined");

    // Bad checks rejected (empty, missing control, int instead of bool)
    for (const char *bad_checks : {"{}", R"({"target":true})", R"({"target":true,"control":1})"}) {
        json t = {{"domain", dom}, {"relation", rel}, {"source_id", "one"},
                  {"teacher_id", "t1"}, {"checks", json::parse(bad_checks)}};
        char *out = nullptr;
        REQUIRE(anpm_claims_record_trial(store.c_str(), t.dump().c_str(), &out) == -1);
    }

    // Corrupt index.bin CRC rejected
    auto corrupt = read_raw(claim_dir / "index.bin");
    corrupt.back() ^= 1;
    write_raw(claim_dir / "index.bin", corrupt);
    char *out = nullptr;
    REQUIRE(anpm_claims_status(store.c_str(), dom, rel, "first", &out) == -1);
}

/* ---------- 2. Capabilities, Bare Expressions, Diagnostics & Native CLI Check ---------- */

void test_capabilities_and_diagnostics() {
    char *reg_c = nullptr;
    REQUIRE(anpm_portable_registry_json(&reg_c) == 1);
    json reg = json::parse(take_portable_str(reg_c));
    REQUIRE(reg.is_array() && reg.size() == 3);
    REQUIRE(reg[0]["capability"] == "line_subtotal");
    REQUIRE(reg[0]["version"] == "goods-integer-v1");
    REQUIRE(reg[0]["proposal_schema"].contains("anyOf"));
    REQUIRE(reg[1]["capability"] == "exclusive_tax");
    REQUIRE(reg[1]["teaching_examples"].size() == 2);
    REQUIRE(reg[2]["capability"] == "receipt_cli");
    REQUIRE(reg[2]["version"] == "goods-cli-v1");

    // Compile & check line_subtotal (one-line def without trailing newline + bare expression)
    uint8_t *blob = nullptr;
    size_t blen = 0;
    REQUIRE(anpm_portable_compile("line_subtotal",
                                  R"({"implementation":"def extend(price, count): return price * count"})",
                                  &blob, &blen) == 1);
    char *chk_c = nullptr;
    REQUIRE(anpm_portable_check("line_subtotal", blob, blen, &chk_c) == 1);
    json chk = json::parse(take_portable_str(chk_c));
    REQUIRE(chk["target"] == true && chk["control"] == true);
    anpm_portable_free(blob);

    // Compile & check exclusive_tax two-expression format matches function format length
    uint8_t *b1 = nullptr, *b2 = nullptr;
    size_t n1 = 0, n2 = 0;
    REQUIRE(anpm_portable_compile("exclusive_tax", kLevy.dump().c_str(), &b1, &n1) == 1);
    json two_expr = {
        {"tax_cents", "(subtotal_cents * rate_bps + 5000) // 10000"},
        {"total_cents", "subtotal_cents + tax_cents"},
    };
    REQUIRE(anpm_portable_compile("exclusive_tax", two_expr.dump().c_str(), &b2, &n2) == 1);
    REQUIRE(n1 == n2);
    REQUIRE(anpm_portable_check("exclusive_tax", b2, n2, &chk_c) == 1);
    chk = json::parse(take_portable_str(chk_c));
    REQUIRE(chk["target"] == true && chk["control"] == true);
    anpm_portable_free(b1);
    anpm_portable_free(b2);

    // Statement injection in bare expressions rejected
    REQUIRE(anpm_portable_compile("exclusive_tax",
                                  R"({"tax_cents":"subtotal_cents = 3","total_cents":"subtotal_cents + tax_cents"})",
                                  &blob, &blen) == -1);
    REQUIRE(anpm_portable_compile("exclusive_tax",
                                  R"({"tax_cents":"(subtotal_cents * rate_bps + 5000) // 10000","total_cents":"subtotal_cents + 3; ignored = 0"})",
                                  &blob, &blen) == -1);

    // Native C++20 check_actions on receipt_cli (zero Python!)
    for (const char *valid_cli : {
             R"({"implementation":"ARGS ARITY PARSE NATURAL APPLY LABEL"})",
             R"({"implementation":"ARGS PARSE ARITY NATURAL APPLY LABEL"})",
             R"({"implementation":"ARGS PARSE NATURAL ARITY APPLY LABEL"})",
         }) {
        REQUIRE(anpm_portable_compile("receipt_cli", valid_cli, &blob, &blen) == 1);
        REQUIRE(anpm_portable_check("receipt_cli", blob, blen, &chk_c) == 1);
        chk = json::parse(take_portable_str(chk_c));
        REQUIRE(chk["target"] == true && chk["control"] == true);
        anpm_portable_free(blob);
    }
    // Invalid CLI action ordering fails static precedence
    REQUIRE(anpm_portable_compile("receipt_cli",
                                  R"({"implementation":"ARGS PARSE APPLY NATURAL ARITY LABEL"})",
                                  &blob, &blen) == 1);
    REQUIRE(anpm_portable_check("receipt_cli", blob, blen, &chk_c) == 1);
    chk = json::parse(take_portable_str(chk_c));
    REQUIRE(chk["target"] == false && chk["control"] == false);
    anpm_portable_free(blob);

    // Diagnostics
    char *diag = nullptr;
    REQUIRE(anpm_portable_diagnose("exclusive_tax",
                                   R"JSON({"tax_cents":"round(subtotal_cents * rate_bps / 10000)","total_cents":"subtotal_cents + tax_cents"})JSON",
                                   &diag) == 1);
    std::string d1 = take_portable_str(diag);
    REQUIRE(d1.find("Div") != std::string::npos);
    REQUIRE(d1.find("calls a function") != std::string::npos);

    REQUIRE(anpm_portable_diagnose("exclusive_tax",
                                   R"JSON({"tax_cents":"subtotal_cents * rate_bps // 10000","total_cents":"subtotal_cents + tax_cents"})JSON",
                                   &diag) == 1);
    std::string d2 = take_portable_str(diag);
    REQUIRE(d2.find("(10, 2500)") != std::string::npos);

    REQUIRE(anpm_portable_diagnose("line_subtotal",
                                   R"JSON({"implementation":"def extend(a, b):\n    return int(a / b)"})JSON",
                                   &diag) == 1);
    std::string d3 = take_portable_str(diag);
    REQUIRE(d3.find("Single slash /") != std::string::npos);
    REQUIRE(d3.find("conversion calls") != std::string::npos);

    diag = reinterpret_cast<char *>(1);
    REQUIRE(anpm_portable_diagnose("receipt_cli", R"({"implementation":"ARGS"})", &diag) == 0);
    REQUIRE(diag == nullptr);
}

/* ---------- 3. Teaching Lifecycle, Answers, CSE Sharing, Recovery, Concurrency, Plugins ---------- */

struct CustomCapState {
    int calls = 0;
};

int custom_compile(const char *proposal_json, void *ctx, uint8_t **out_bytes, size_t *out_len,
                   char **err_out) {
    (void)err_out;
    auto *st = static_cast<CustomCapState *>(ctx);
    ++st->calls;
    json p = json::parse(proposal_json);
    int v = p.at("value").get<int>();
    uint8_t *b = static_cast<uint8_t *>(std::malloc(1));
    b[0] = static_cast<uint8_t>(v & 0xff);
    *out_bytes = b;
    *out_len = 1;
    return 1;
}

int custom_check(const uint8_t *blob, size_t blob_len, void *, char **checks_json_out,
                 char **err_out) {
    (void)err_out;
    json c = {
        {"target", blob_len == 1 && blob[0] == static_cast<uint8_t>('*')},
        {"control", blob_len == 1},
    };
    std::string s = c.dump();
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    std::memcpy(p, s.c_str(), s.size() + 1);
    *checks_json_out = p;
    return 1;
}

struct MockTeacher {
    std::mutex mu;
    std::vector<json> replies;
    size_t idx = 0;
    std::vector<std::string> seen_schemas;
    std::vector<std::string> seen_messages;
};

int mock_teacher_cb(const char *messages_json, const char *schema_json, int, void *raw_ctx,
                    char **receipt_json_out) {
    auto *mt = static_cast<MockTeacher *>(raw_ctx);
    std::lock_guard g(mt->mu);
    mt->seen_messages.emplace_back(messages_json);
    mt->seen_schemas.emplace_back(schema_json);
    if (mt->idx >= mt->replies.size()) return -1;
    std::string s = mt->replies[mt->idx++].dump();
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    std::memcpy(p, s.c_str(), s.size() + 1);
    *receipt_json_out = p;
    return 1;
}

void test_teaching_lifecycle_and_answers() {
    TempDir tmp;
    const std::string query =
        "How much tax and total for 3 pencils at $2.75 each with 7.25% sales tax?";

    // Bind purchase direct tests
    char *out = nullptr;
    REQUIRE(anpm_portable_bind_purchase(query.c_str(), &out) == 1);
    json bp = json::parse(take_portable_str(out));
    REQUIRE(bp["quantity"] == 3 && bp["unit_price_cents"] == 275 && bp["rate_bps"] == 725 &&
            bp["show_tax"] == true && bp["item"] == "pencils");
    REQUIRE(anpm_portable_bind_purchase("What is the total for 2 exempt pens at $1.00 each with 5% sales tax?",
                                        &out) == 0);
    REQUIRE(out == nullptr);

    // Reversed admission order: exclusive_tax first, then line_subtotal
    REQUIRE(anpm_portable_offline_answer(tmp.path.c_str(), query.c_str(), &out) == 1);
    REQUIRE(json::parse(take_portable_str(out))["status"] == "deferred");

    json r_tax = submit_helper(tmp.path, "exclusive_tax", "second", kLevy, make_receipt(kLevy));
    REQUIRE(r_tax["status"] == "admitted");
    REQUIRE(anpm_portable_verify_installed(tmp.path.c_str(), "second") == 1);

    // Still deferred while line_subtotal is missing
    REQUIRE(anpm_portable_offline_answer(tmp.path.c_str(), query.c_str(), &out) == 1);
    json mid = json::parse(take_portable_str(out));
    REQUIRE(mid["status"] == "deferred");
    REQUIRE(mid["reason"].get<std::string>().find("line_subtotal") != std::string::npos);

    json r_sub = submit_helper(tmp.path, "line_subtotal", "first", kSubtotal, make_receipt(kSubtotal));
    REQUIRE(r_sub["status"] == "admitted");
    REQUIRE(anpm_portable_verify_installed(tmp.path.c_str(), "first") == 1);

    // Now offline_answer succeeds with exact outputs, answer, pathways & connection trace!
    REQUIRE(anpm_portable_offline_answer(tmp.path.c_str(), query.c_str(), &out) == 1);
    json ans = json::parse(take_portable_str(out));
    REQUIRE(ans["status"] == "answered");
    REQUIRE(ans["outputs"] == json({{"subtotal_cents", 825}, {"tax_cents", 60}, {"total_cents", 885}}));
    REQUIRE(ans["connections"].size() == 1);
    REQUIRE(ans["connections"][0]["port"] == "subtotal_cents");
    REQUIRE(ans["connections"][0]["value"] == 825);
    REQUIRE(ans["pathways"].size() == 2);
    REQUIRE(ans["pathways"][0]["capability"] == "line_subtotal");
    REQUIRE(ans["pathways"][1]["capability"] == "exclusive_tax");
    REQUIRE(ans["teacher_calls"] == 0);
    REQUIRE(ans["answer"] == "Sales tax is $0.60. The total is $8.85.");

    // Unbound variants defer
    for (const std::string &bad_q : {
             query + " plus shipping",
             std::string("How much tax and total for 3 pencils at $2.75 each with 107.25% sales tax?"),
             std::string("How much tax and total for 3 pencils at $2.75 each with 7.25% sales tax included?"),
         }) {
        REQUIRE(anpm_portable_offline_answer(tmp.path.c_str(), bad_q.c_str(), &out) == 1);
        REQUIRE(json::parse(take_portable_str(out))["status"] == "deferred");
    }

    // Verify CSE-rewritten program equivalence via libanpm_store.so
    {
        anpm_store *st = anpm_store_open(tmp.path.c_str(), 0, "always", 16, nullptr, nullptr);
        REQUIRE(st != nullptr);
        json econ_contract = {
            {"domain", "basic_economics"},
            {"operation", "exclusive_transaction_levy"},
            {"policy", "typed-component-v1"},
        };
        char *rec_c = nullptr;
        REQUIRE(anpm_store_lookup(st, econ_contract.dump().c_str(), &rec_c) == 1);
        json rec = json::parse(take_store_str(rec_c));
        char *cands_c = nullptr;
        REQUIRE(anpm_goods_iter_candidates(econ_contract.dump().c_str(),
                                           rec["program"].dump().c_str(), &cands_c) == 1);
        json cands = json::parse(take_store_str(cands_c));
        REQUIRE(cands.is_array() && !cands.empty());
        REQUIRE(anpm_goods_verify_program(econ_contract.dump().c_str(),
                                          rec["program"].dump().c_str(),
                                          cands[0][1].dump().c_str()) == 1);
        anpm_store_close(st);
    }

    // Stale expected_generation withheld & modified resubmission rejected
    json stale = submit_helper(tmp.path, "receipt_cli", "stale-1",
                               {{"implementation", "ARGS ARITY PARSE NATURAL APPLY LABEL"}},
                               make_receipt({{"implementation", "ARGS ARITY PARSE NATURAL APPLY LABEL"}}),
                               0);
    REQUIRE(stale["status"] == "withheld");
    REQUIRE(stale["reason"] == "Stale ANPM generation");

    {
        json bad_resub = {
            {"capability", "line_subtotal"},
            {"lesson_id", "first"},
            {"proposal", {{"implementation", "other"}}},
            {"receipt", make_receipt({{"implementation", "other"}})},
        };
        REQUIRE(anpm_portable_submit_lesson(tmp.path.c_str(), bad_resub.dump().c_str(), &out) == -1);
        REQUIRE(std::string(anpm_portable_last_error()).find("different teacher observation") !=
                std::string::npos);
    }

    // Receipt integrity checks (duplicate keys in answer, boolean-vs-int mismatch, disk tamper)
    {
        TempDir t2;
        json rcpt_bad = make_receipt(kSubtotal);
        rcpt_bad["answer"] = "{}";
        json sub = {{"capability", "line_subtotal"}, {"lesson_id", "new-1"},
                    {"proposal", kSubtotal}, {"receipt", rcpt_bad}};
        REQUIRE(anpm_portable_submit_lesson(t2.path.c_str(), sub.dump().c_str(), &out) == -1);
        REQUIRE(anpm_portable_get_result(t2.path.c_str(), "new-1", &out) == 1);
        REQUIRE(json::parse(take_portable_str(out))["status"] == "unknown");

        // Duplicate key in receipt answer rejected
        json rcpt_dup = make_receipt(kSubtotal);
        rcpt_dup["answer"] = R"({"implementation":"a","implementation":"b"})";
        sub["receipt"] = rcpt_dup;
        REQUIRE(anpm_portable_submit_lesson(t2.path.c_str(), sub.dump().c_str(), &out) == -1);

        // Absent answer is accepted, spaced answer is accepted
        json rcpt_spaced = {
            {"id", "ext-1"}, {"teacher_identity", kModel}, {"finish_reason", "eos"},
            {"answer", "\n" + kSubtotal.dump(2)},
        };
        json ok_r = submit_helper(t2.path, "line_subtotal", "new-1", kSubtotal, rcpt_spaced);
        REQUIRE(ok_r["status"] == "admitted");
        REQUIRE(anpm_portable_verify_installed(t2.path.c_str(), "new-1") == 1);

        // Tamper observation.json on disk -> verify_installed rejects
        fs::path obs_path = t2.path / "portable-teaching-v1/jobs/new-1/observation.json";
        auto obs_bytes = read_raw(obs_path);
        auto obs_j = json::parse(std::string(obs_bytes.begin(), obs_bytes.end()));
        obs_j["receipt"]["answer"] = "{}";
        write_text(obs_path, obs_j.dump(2));
        REQUIRE(anpm_portable_verify_installed(t2.path.c_str(), "new-1") == -1);
    }

    // Revision loop via teacher_cb + reuse on repeat call
    {
        TempDir t3;
        json wrong = {{"implementation", "def extend(a,b):\n return a + b"}};
        json fixed = {{"subtotal_cents", "unit_price_cents * quantity"}};
        MockTeacher mt;
        mt.replies = {make_receipt(wrong, "req-1"), make_receipt(fixed, "req-2")};
        json req = {
            {"capability", "line_subtotal"},
            {"lesson_id", "lesson"},
            {"teacher_identity", kModel},
            {"attempts", 3},
        };
        REQUIRE(anpm_portable_teach_capability(t3.path.c_str(), req.dump().c_str(),
                                               mock_teacher_cb, &mt, &out) == 1);
        json res = json::parse(take_portable_str(out));
        REQUIRE(res["status"] == "admitted");
        REQUIRE(res["attempts"].size() == 2);
        REQUIRE(res["attempts"][0]["status"] == "withheld");
        REQUIRE(res["attempts"][1]["status"] == "admitted");
        REQUIRE(mt.idx == 2);
        json second_schema = json::parse(mt.seen_schemas[1]);
        REQUIRE(second_schema["required"] == json::array({"subtotal_cents"}));
        json second_msgs = json::parse(mt.seen_messages[1]);
        REQUIRE(second_msgs.back()["content"].get<std::string>().find("independent checks") !=
                std::string::npos);

        // Repeat call reuses saved responses without invoking teacher again
        REQUIRE(anpm_portable_teach_capability(t3.path.c_str(), req.dump().c_str(),
                                               mock_teacher_cb, &mt, &out) == 1);
        json res2 = json::parse(take_portable_str(out));
        REQUIRE(res2 == res);
        REQUIRE(mt.idx == 2);
    }

    // Concurrent teach calls on same lesson_id invoke teacher only ONCE
    {
        TempDir t4;
        MockTeacher mt;
        mt.replies = {make_receipt(kSubtotal, "conc-1")};
        json req = {
            {"capability", "line_subtotal"},
            {"lesson_id", "same-id"},
            {"teacher_identity", kModel},
            {"attempts", 1},
        };
        std::vector<json> results(3);
        std::vector<std::thread> threads;
        for (int i = 0; i < 3; ++i) {
            threads.emplace_back([&, i]() {
                char *r_c = nullptr;
                REQUIRE(anpm_portable_teach_capability(t4.path.c_str(), req.dump().c_str(),
                                                       mock_teacher_cb, &mt, &r_c) == 1);
                results[i] = json::parse(take_portable_str(r_c));
            });
        }
        for (auto &th : threads) th.join();
        REQUIRE(mt.idx == 1);
        REQUIRE(results[0] == results[1] && results[1] == results[2]);
        REQUIRE(anpm_portable_describe(t4.path.c_str(), &out) == 1);
        REQUIRE(json::parse(take_portable_str(out))["generation"] == 1);
    }

    // Interrupted publication recovery via installing.json
    {
        TempDir t5;
        // First admit normally, then simulate crash right before result.json & catalog.json
        json ok = submit_helper(t5.path, "line_subtotal", "crash", kSubtotal, make_receipt(kSubtotal));
        REQUIRE(ok["status"] == "admitted");
        fs::path root = t5.path / "portable-teaching-v1";
        fs::remove(root / "jobs/crash/result.json");
        fs::remove(root / "catalog.json");
        json intent = {
            {"lesson_id", "crash"},
            {"observation_sha256", ok["observation_sha256"]},
            {"generation", 1},
        };
        write_text(root / "installing.json", intent.dump(2));

        // describe() triggers recovery automatically
        REQUIRE(anpm_portable_describe(t5.path.c_str(), &out) == 1);
        json desc = json::parse(take_portable_str(out));
        REQUIRE(desc["generation"] == 1);
        REQUIRE(!fs::exists(root / "installing.json"));
        REQUIRE(anpm_portable_verify_installed(t5.path.c_str(), "crash") == 1);
    }

    // Custom plugin capability registration & unregistration
    {
        TempDir t6;
        CustomCapState st;
        anpm_portable_capability_def def{};
        def.name = "new_domain";
        def.version = "test-v1";
        def.contract_json = R"({"domain":"test","operation":"constant"})";
        def.claim_domain = "test_claim";
        def.inputs_json = "[]";
        def.outputs_json = R"(["answer"])";
        def.instruction = "Teach a one-byte constant";
        def.proposal_schema_json =
            R"({"type":"object","properties":{"value":{"type":"integer"}},"required":["value"],"additionalProperties":false})";
        def.compile = custom_compile;
        def.check = custom_check;
        def.ctx = &st;
        REQUIRE(anpm_portable_register_capability(&def) == 1);

        json prop = {{"value", 42}};
        json r = submit_helper(t6.path, "new_domain", "other-contract", prop, make_receipt(prop));
        REQUIRE(r["status"] == "admitted");
        REQUIRE(r["code_bytes"] == 1);
        REQUIRE(anpm_portable_verify_installed(t6.path.c_str(), "other-contract") == 1);
        REQUIRE(anpm_portable_describe(t6.path.c_str(), &out) == 1);
        REQUIRE(json::parse(take_portable_str(out))["lessons"] ==
                json({{"other-contract", "new_domain"}}));

        REQUIRE(anpm_portable_unregister_capability("new_domain") == 1);
        REQUIRE(anpm_portable_verify_installed(t6.path.c_str(), "other-contract") == -1);
        REQUIRE(std::string(anpm_portable_last_error()).find("Unknown registered capability") !=
                std::string::npos);
    }
}

/* ---------- 4. Bundle Export / Import & Tampering Tests ---------- */

// Minimal helper to amend an entry inside a ZIP-STORED file for negative tests
void amend_zip_entry(const fs::path &zip_path, const std::string &target_name,
                     const std::vector<uint8_t> &new_payload, bool update_manifest) {
    auto buf = read_raw(zip_path);
    REQUIRE(buf.size() >= 22);
    auto r16 = [&](size_t o) -> uint16_t { return uint16_t(buf[o]) | (uint16_t(buf[o + 1]) << 8); };
    auto r32 = [&](size_t o) -> uint32_t {
        return uint32_t(buf[o]) | (uint32_t(buf[o + 1]) << 8) | (uint32_t(buf[o + 2]) << 16) |
               (uint32_t(buf[o + 3]) << 24);
    };
    size_t eocd = buf.size() - 22;
    uint16_t count = r16(eocd + 10);
    uint32_t cd_off = r32(eocd + 16);

    std::map<std::string, std::vector<uint8_t>> files;
    size_t pos = cd_off;
    for (uint16_t i = 0; i < count; ++i) {
        uint32_t sz = r32(pos + 20);
        uint16_t nlen = r16(pos + 28);
        uint16_t elen = r16(pos + 30);
        uint16_t clen = r16(pos + 32);
        uint32_t loff = r32(pos + 42);
        std::string name(reinterpret_cast<const char *>(buf.data() + pos + 46), nlen);
        uint16_t lf_nlen = r16(loff + 26);
        uint16_t lf_elen = r16(loff + 28);
        size_t doff = loff + 30 + lf_nlen + lf_elen;
        files[name] = std::vector<uint8_t>(buf.data() + doff, buf.data() + doff + sz);
        pos += 46 + nlen + elen + clen;
    }

    files[target_name] = new_payload;
    if (update_manifest) {
        auto &mf = files.at("manifest.json");
        json m = json::parse(std::string(mf.begin(), mf.end()));
        unsigned char digest[32];
        SHA256(new_payload.data(), new_payload.size(), digest);
        static const char *hex = "0123456789abcdef";
        std::string h;
        for (int i = 0; i < 32; ++i) { h += hex[digest[i] >> 4]; h += hex[digest[i] & 15]; }
        m["files"][target_name] = {{"bytes", new_payload.size()}, {"sha256", h}};
        std::string ms = m.dump() + "\n";
        mf.assign(ms.begin(), ms.end());
    }

    // Re-serialize ZIP-STORED
    std::vector<uint8_t> out;
    auto p16 = [&](uint16_t v) { out.push_back(v & 0xff); out.push_back((v >> 8) & 0xff); };
    auto p32 = [&](uint32_t v) {
        out.push_back(v & 0xff); out.push_back((v >> 8) & 0xff);
        out.push_back((v >> 16) & 0xff); out.push_back((v >> 24) & 0xff);
    };
    struct Cd { std::string name; uint32_t crc, sz, off; };
    std::vector<Cd> cds;
    for (const auto &[name, data] : files) {
        uint32_t off = static_cast<uint32_t>(out.size());
        uint32_t crc = static_cast<uint32_t>(::crc32(0L, data.data(), static_cast<uInt>(data.size())));
        uint32_t sz = static_cast<uint32_t>(data.size());
        p32(0x04034b50u); p16(20); p16(0); p16(0); p16(0); p16(0x0021);
        p32(crc); p32(sz); p32(sz); p16(static_cast<uint16_t>(name.size())); p16(0);
        out.insert(out.end(), name.begin(), name.end());
        out.insert(out.end(), data.begin(), data.end());
        cds.push_back({name, crc, sz, off});
    }
    uint32_t new_cd_off = static_cast<uint32_t>(out.size());
    for (const auto &c : cds) {
        p32(0x02014b50u); p16(0x0314); p16(20); p16(0); p16(0); p16(0); p16(0x0021);
        p32(c.crc); p32(c.sz); p32(c.sz); p16(static_cast<uint16_t>(c.name.size()));
        p16(0); p16(0); p16(0); p16(0); p32((0100600u) << 16); p32(c.off);
        out.insert(out.end(), c.name.begin(), c.name.end());
    }
    uint32_t new_cd_len = static_cast<uint32_t>(out.size()) - new_cd_off;
    p32(0x06054b50u); p16(0); p16(0);
    p16(static_cast<uint16_t>(cds.size())); p16(static_cast<uint16_t>(cds.size()));
    p32(new_cd_len); p32(new_cd_off); p16(0);
    write_raw(zip_path, out);
}

void test_bundle_export_import() {
    TempDir tmp;
    fs::path orig = tmp.path / "original";
    fs::path bundle = tmp.path / "lessons.zip";
    fs::path target = tmp.path / "relocated";

    // Secret screening API
    REQUIRE(anpm_portable_no_transport_secrets(R"({"a":1,"nested":[{"ok":"yes"}]})") == 1);
    REQUIRE(anpm_portable_no_transport_secrets(R"({"nested":{"API-Key":"x"}})") == -1);
    REQUIRE(anpm_portable_no_transport_secrets(R"({"Authorization":"Bearer x"})") == -1);

    json prop = {
        {"implementation", "def extend(unit_price_cents, quantity):\n    return unit_price_cents * quantity"},
    };
    json identity = {{"model", "test teacher"}, {"adapter", "submitted"}};
    json rcpt = {
        {"id", "observed-1"}, {"teacher_identity", identity}, {"finish_reason", "stop"},
        {"answer", prop.dump()}, {"usage", {{"prompt_tokens", 9}, {"completion_tokens", 11}}},
        {"elapsed_ms", 5},
    };
    json r1 = submit_helper(orig, "line_subtotal", "arithmetic-1", prop, rcpt);
    REQUIRE(r1["status"] == "admitted");

    // Add unrelated private file & unpublished claim row -> must NOT enter bundle
    write_text(orig / "unrelated-private-file.txt", "privacy fixture");
    {
        json extra_trial = {
            {"domain", "goods_app_component"},
            {"relation", r1["graph_id"]},
            {"source_id", "unpublished"},
            {"teacher_id", "unused"},
            {"checks", {{"target", true}, {"control", true}}},
            {"evidence", json::object()},
        };
        char *t_c = nullptr;
        REQUIRE(anpm_claims_record_trial(orig.c_str(), extra_trial.dump().c_str(), &t_c) == 1);
        anpm_claims_free(t_c);
    }

    // Export twice -> deterministic identical SHA-256
    char *exp1_c = nullptr, *exp2_c = nullptr;
    REQUIRE(anpm_portable_export_store(orig.c_str(), bundle.c_str(), &exp1_c) == 1);
    json exp1 = json::parse(take_portable_str(exp1_c));
    REQUIRE(exp1["status"] == "exported");
    REQUIRE(exp1["lessons"] == json::array({"arithmetic-1"}));

    fs::path repeat_bundle = tmp.path / "repeat.zip";
    REQUIRE(anpm_portable_export_store(orig.c_str(), repeat_bundle.c_str(), &exp2_c) == 1);
    json exp2 = json::parse(take_portable_str(exp2_c));
    REQUIRE(exp1["sha256"] == exp2["sha256"]);

    // Import into existing empty directory, verify, then idempotent second import
    fs::create_directory(target);
    char *imp_c = nullptr;
    REQUIRE(anpm_portable_import_store(bundle.c_str(), target.c_str(), &imp_c) == 1);
    json imp = json::parse(take_portable_str(imp_c));
    REQUIRE(imp["status"] == "imported");
    REQUIRE(imp["sha256"] == exp1["sha256"]);
    REQUIRE(anpm_portable_verify_installed(target.c_str(), "arithmetic-1") == 1);

    REQUIRE(anpm_portable_import_store(bundle.c_str(), target.c_str(), &imp_c) == 1);
    REQUIRE(json::parse(take_portable_str(imp_c))["status"] == "already_installed");

    // Second lesson ID for identical program exports both witnesses
    json rcpt2 = rcpt;
    rcpt2["id"] = "observed-2";
    json r2 = submit_helper(orig, "line_subtotal", "arithmetic-2", prop, rcpt2);
    REQUIRE(r2["status"] == "admitted");
    fs::path bundle2 = tmp.path / "both.zip";
    fs::path target2 = tmp.path / "relocated2";
    REQUIRE(anpm_portable_export_store(orig.c_str(), bundle2.c_str(), &exp1_c) == 1);
    json eboth = json::parse(take_portable_str(exp1_c));
    REQUIRE(eboth["lessons"].size() == 2);
    REQUIRE(anpm_portable_import_store(bundle2.c_str(), target2.c_str(), &imp_c) == 1);
    REQUIRE(json::parse(take_portable_str(imp_c))["status"] == "imported");
    REQUIRE(anpm_portable_verify_installed(target2.c_str(), "arithmetic-1") == 1);
    REQUIRE(anpm_portable_verify_installed(target2.c_str(), "arithmetic-2") == 1);

    // installing.json blocks export
    fs::path marker = orig / "portable-teaching-v1/installing.json";
    write_text(marker, "{}");
    fs::path blocked = tmp.path / "blocked.zip";
    REQUIRE(anpm_portable_export_store(orig.c_str(), blocked.c_str(), &exp1_c) == -1);
    REQUIRE(std::string(anpm_portable_last_error()).find("in progress") != std::string::npos);
    REQUIRE(!fs::exists(blocked));
    fs::remove(marker);

    // Occupied destination & symlink destination rejected without clobbering
    fs::path occupied = tmp.path / "occupied";
    fs::create_directory(occupied);
    write_text(occupied / "existing", "keep-me");
    REQUIRE(anpm_portable_import_store(bundle.c_str(), occupied.c_str(), &imp_c) == -1);
    REQUIRE(std::string(anpm_portable_last_error()).find("fresh destination") != std::string::npos);
    auto kept = read_raw(occupied / "existing");
    REQUIRE(std::string(kept.begin(), kept.end()) == "keep-me");

    fs::path linked = tmp.path / "link";
    fs::create_directory_symlink(occupied, linked);
    REQUIRE(anpm_portable_import_store(bundle.c_str(), linked.c_str(), &imp_c) == -1);
    REQUIRE(std::string(anpm_portable_last_error()).find("canonical") != std::string::npos);

    // Tampered bundle cases: unclaimed file, checksum mismatch, wrong verifier version
    fs::path tam1 = tmp.path / "tam1.zip";
    fs::copy_file(bundle, tam1);
    amend_zip_entry(tam1, "portable-teaching-v1/jobs/ghost/request.json", {'{', '}'}, true);
    fs::path dst_bad = tmp.path / "dst_bad";
    REQUIRE(anpm_portable_import_store(tam1.c_str(), dst_bad.c_str(), &imp_c) == -1);
    REQUIRE(std::string(anpm_portable_last_error()).find("unclaimed") != std::string::npos);
    REQUIRE(!fs::exists(dst_bad));

    fs::path tam2 = tmp.path / "tam2.zip";
    fs::copy_file(bundle, tam2);
    amend_zip_entry(tam2, "portable-teaching-v1/catalog.json", {'{', '}'}, false);
    REQUIRE(anpm_portable_import_store(tam2.c_str(), dst_bad.c_str(), &imp_c) == -1);
    REQUIRE(std::string(anpm_portable_last_error()).find("checksum") != std::string::npos);

    fs::path tam3 = tmp.path / "tam3.zip";
    fs::copy_file(bundle, tam3);
    {
        json bad_man = {
            {"schema", "anpm.portable-bundle.v1"},
            {"capabilities", {{"line_subtotal", "future-verifier"}}},
            {"files", json::object()},
        };
        // Read existing manifest to preserve files map
        auto bbytes = read_raw(tam3);
        // Find manifest.json bytes via simple amend preserving files
        // Actually reuse amend_zip_entry by reading manifest from orig export:
        // Easier: parse manifest directly from tam3
        auto r16 = [&](size_t o) -> uint16_t { return uint16_t(bbytes[o]) | (uint16_t(bbytes[o + 1]) << 8); };
        auto r32 = [&](size_t o) -> uint32_t {
            return uint32_t(bbytes[o]) | (uint32_t(bbytes[o + 1]) << 8) |
                   (uint32_t(bbytes[o + 2]) << 16) | (uint32_t(bbytes[o + 3]) << 24);
        };
        uint32_t m_sz = r32(18);
        uint16_t m_nlen = r16(26);
        uint16_t m_elen = r16(28);
        size_t m_off = 30 + m_nlen + m_elen;
        json orig_man = json::parse(std::string(bbytes.begin() + m_off, bbytes.begin() + m_off + m_sz));
        orig_man["capabilities"]["line_subtotal"] = "future-verifier";
        std::string s = orig_man.dump() + "\n";
        amend_zip_entry(tam3, "manifest.json", std::vector<uint8_t>(s.begin(), s.end()), false);
    }
    REQUIRE(anpm_portable_import_store(tam3.c_str(), dst_bad.c_str(), &imp_c) == -1);
    REQUIRE(std::string(anpm_portable_last_error()).find("different version") != std::string::npos);

    // Transport secret inside stored observation blocks export
    fs::path obs = orig / "portable-teaching-v1/jobs/arithmetic-1/observation.json";
    auto obs_raw = read_raw(obs);
    json obs_j = json::parse(std::string(obs_raw.begin(), obs_raw.end()));
    obs_j["receipt"]["authorization"] = "redacted-secret-fixture";
    write_text(obs, obs_j.dump(2));
    fs::path bad_sec_bundle = tmp.path / "sec.zip";
    REQUIRE(anpm_portable_export_store(orig.c_str(), bad_sec_bundle.c_str(), &exp1_c) == -1);
    REQUIRE(std::string(anpm_portable_last_error()).find("credentials") != std::string::npos);
    REQUIRE(!fs::exists(bad_sec_bundle));
}

/* ---------- 5. HTTP/1.0 Loopback Server Tests ---------- */

struct HttpResponse {
    int status = 0;
    std::map<std::string, std::string> headers;
    std::string body;
};

HttpResponse http_request(const std::string &ip, uint16_t port, bool ipv6,
                          const std::string &method, const std::string &path,
                          const std::map<std::string, std::string> &extra_headers,
                          const std::string &body = "", bool send_content_length = true) {
    int fd = ::socket(ipv6 ? AF_INET6 : AF_INET, SOCK_STREAM, 0);
    REQUIRE(fd >= 0);
    int rc = 0;
    if (ipv6) {
        struct sockaddr_in6 sa {};
        sa.sin6_family = AF_INET6;
        sa.sin6_port = htons(port);
        REQUIRE(::inet_pton(AF_INET6, ip.c_str(), &sa.sin6_addr) == 1);
        rc = ::connect(fd, reinterpret_cast<struct sockaddr *>(&sa), sizeof(sa));
    } else {
        struct sockaddr_in sa {};
        sa.sin_family = AF_INET;
        sa.sin_port = htons(port);
        REQUIRE(::inet_pton(AF_INET, ip.c_str(), &sa.sin_addr) == 1);
        rc = ::connect(fd, reinterpret_cast<struct sockaddr *>(&sa), sizeof(sa));
    }
    REQUIRE(rc == 0);

    std::map<std::string, std::string> hdrs;
    std::string default_host = (ipv6 ? ("[" + ip + "]") : ip) + ":" + std::to_string(port);
    hdrs["Host"] = default_host;
    if (!body.empty() || method == "POST") {
        hdrs["Content-Type"] = "application/json";
        if (send_content_length) hdrs["Content-Length"] = std::to_string(body.size());
    }
    for (const auto &[k, v] : extra_headers) hdrs[k] = v;

    std::ostringstream req;
    req << method << " " << path << " HTTP/1.0\r\n";
    for (const auto &[k, v] : hdrs) req << k << ": " << v << "\r\n";
    req << "\r\n" << body;
    std::string raw_req = req.str();
    size_t sent = 0;
    while (sent < raw_req.size()) {
        ssize_t n = ::send(fd, raw_req.data() + sent, raw_req.size() - sent, MSG_NOSIGNAL);
        if (n <= 0) break;
        sent += static_cast<size_t>(n);
    }

    std::string resp;
    char buf[4096];
    while (true) {
        ssize_t n = ::recv(fd, buf, sizeof(buf), 0);
        if (n <= 0) break;
        resp.append(buf, static_cast<size_t>(n));
    }
    ::close(fd);

    HttpResponse out;
    size_t hend = resp.find("\r\n\r\n");
    REQUIRE(hend != std::string::npos);
    out.body = resp.substr(hend + 4);
    std::istringstream iss(resp.substr(0, hend));
    std::string status_line;
    std::getline(iss, status_line);
    size_t sp1 = status_line.find(' ');
    REQUIRE(sp1 != std::string::npos);
    out.status = std::stoi(status_line.substr(sp1 + 1));
    std::string line;
    while (std::getline(iss, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        size_t col = line.find(':');
        if (col != std::string::npos) {
            std::string k = line.substr(0, col);
            for (char &c : k) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
            std::string v = line.substr(col + 1);
            while (!v.empty() && (v.front() == ' ' || v.front() == '\t')) v.erase(v.begin());
            out.headers[k] = v;
        }
    }
    return out;
}

int test_discover_hook(const char *, const char *method, const char *path, const char *body_json,
                       void *, int *status_out, char **resp_out) {
    if (std::strcmp(path, "/v1/discover") == 0 && std::strcmp(method, "POST") == 0) {
        json b = json::parse(body_json);
        if (b["lesson_id"] == "leak-test") {
            std::string s = R"({"leaked":"test-only-inbound-secret"})";
            char *p = static_cast<char *>(std::malloc(s.size() + 1));
            std::memcpy(p, s.c_str(), s.size() + 1);
            *status_out = 200;
            *resp_out = p;
            return 1;
        }
        json r = {{"status", "discovered"}, {"lesson_id", b["lesson_id"]}};
        std::string s = r.dump();
        char *p = static_cast<char *>(std::malloc(s.size() + 1));
        std::memcpy(p, s.c_str(), s.size() + 1);
        *status_out = 200;
        *resp_out = p;
        return 1;
    }
    return 0;
}

int test_concepts_hook(const char *, void *, char **concepts_out) {
    std::string s = R"([{"id":"c1","aliases":["box"],"input_port":"boxes","output_port":"items","domain":"scalar"}])";
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    std::memcpy(p, s.c_str(), s.size() + 1);
    *concepts_out = p;
    return 1;
}

void test_http_server() {
    TempDir tmp;
    ::setenv("ANPM_TEACHING_SERVER_TOKEN", "test-only-inbound-secret", 1);
    ::setenv("ANPM_TEACHER_API_KEY", "", 1);

    // Non-loopback host rejected
    anpm_portable_server *bad_srv = nullptr;
    REQUIRE(anpm_portable_server_start(tmp.path.c_str(), "0.0.0.0", 0, nullptr, &bad_srv, nullptr) == -1);
    REQUIRE(std::string(anpm_portable_last_error()).find("loopback") != std::string::npos);
    REQUIRE(anpm_portable_server_start(tmp.path.c_str(), "localhost", 0, nullptr, &bad_srv, nullptr) == -1);

    // Start IPv4 server with hooks on ephemeral port
    anpm_portable_server_hooks hooks{};
    hooks.on_discover = test_discover_hook;
    hooks.on_describe_concepts = test_concepts_hook;
    anpm_portable_server *srv = nullptr;
    uint16_t port = 0;
    REQUIRE(anpm_portable_server_start(tmp.path.c_str(), "127.0.0.1", 0, &hooks, &srv, &port) == 1);
    REQUIRE(port > 0);

    const std::map<std::string, std::string> auth = {
        {"Authorization", "Bearer test-only-inbound-secret"},
    };

    // GET /v1/describe + security headers + concepts hook
    {
        auto r = http_request("127.0.0.1", port, false, "GET", "/v1/describe", auth);
        REQUIRE(r.status == 200);
        REQUIRE(r.headers["cache-control"] == "no-store");
        REQUIRE(r.headers["x-content-type-options"] == "nosniff");
        REQUIRE(r.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'");
        REQUIRE(r.body.find("test-only-inbound-secret") == std::string::npos);
        json d = json::parse(r.body);
        REQUIRE(d["generation"] == 0);
        REQUIRE(d["example_induction"]["concepts"].size() == 1);
    }

    // Security rejections (Host, Origin, Sec-Fetch-Site, Bearer, Content-Type, dup JSON, 413, secret, traversal, method)
    {
        auto r = http_request("127.0.0.1", port, false, "POST", "/v1/ask",
                              {{"Authorization", "Bearer test-only-inbound-secret"}, {"Host", "foreign.invalid"}},
                              R"({"prompt":"x"})");
        REQUIRE(r.status == 403);
    }
    {
        auto r = http_request("127.0.0.1", port, false, "POST", "/v1/ask",
                              {{"Authorization", "Bearer test-only-inbound-secret"}, {"Origin", "https://foreign.invalid"}},
                              R"({"prompt":"x"})");
        REQUIRE(r.status == 403);
    }
    {
        auto r = http_request("127.0.0.1", port, false, "POST", "/v1/ask",
                              {{"Authorization", "Bearer test-only-inbound-secret"}, {"Sec-Fetch-Site", "cross-site"}},
                              R"({"prompt":"x"})");
        REQUIRE(r.status == 403);
    }
    {
        auto r = http_request("127.0.0.1", port, false, "POST", "/v1/ask",
                              {{"Authorization", "Bearer wrong"}}, R"({"prompt":"x"})");
        REQUIRE(r.status == 401);
    }
    {
        auto r = http_request("127.0.0.1", port, false, "POST", "/v1/ask",
                              {{"Authorization", "Bearer test-only-inbound-secret"}, {"Content-Type", "text/plain"}},
                              R"({"prompt":"x"})");
        REQUIRE(r.status == 415);
    }
    {
        auto r = http_request("127.0.0.1", port, false, "POST", "/v1/ask", auth,
                              R"({"prompt":"x","prompt":"other"})");
        REQUIRE(r.status == 400);
    }
    {
        std::string huge(192 * 1024 + 1, ' ');
        auto r = http_request("127.0.0.1", port, false, "POST", "/v1/ask", auth, huge);
        REQUIRE(r.status == 413);
    }
    {
        auto r = http_request("127.0.0.1", port, false, "POST", "/v1/ask", auth,
                              R"({"prompt":"test-only-inbound-secret"})");
        REQUIRE(r.status == 400);
    }
    {
        auto r = http_request("127.0.0.1", port, false, "GET", "/v1/lessons/../bad", auth);
        REQUIRE(r.status == 400);
    }
    {
        auto r = http_request("127.0.0.1", port, false, "DELETE", "/v1/describe", auth);
        REQUIRE(r.status == 501);
    }

    // End-to-end POST /v1/lessons (idempotent) + GET /v1/lessons/<id> + POST /v1/ask
    json sub_payload = {
        {"capability", "line_subtotal"},
        {"lesson_id", "local-1"},
        {"expected_generation", 0},
        {"proposal", {{"implementation", "def extend(unit_price_cents, quantity):\n    return unit_price_cents * quantity"}}},
        {"receipt", {{"id", "external-1"},
                     {"teacher_identity", {{"adapter", "script"}, {"model", "study-model"}}},
                     {"finish_reason", "eos"},
                     {"usage", {{"kind", "unavailable"}, {"input", nullptr}, {"output", nullptr}, {"total", nullptr}}}}},
    };
    {
        auto r1 = http_request("127.0.0.1", port, false, "POST", "/v1/lessons", auth, sub_payload.dump());
        REQUIRE(r1.status == 200);
        json j1 = json::parse(r1.body);
        REQUIRE(j1["status"] == "admitted");
        REQUIRE(j1["receipt_origin"] == "client_asserted");

        auto r2 = http_request("127.0.0.1", port, false, "POST", "/v1/lessons", auth, sub_payload.dump());
        REQUIRE(r2.status == 200);
        REQUIRE(json::parse(r2.body) == j1);

        auto rg = http_request("127.0.0.1", port, false, "GET", "/v1/lessons/local-1", auth);
        REQUIRE(rg.status == 200);
        REQUIRE(json::parse(rg.body)["status"] == "admitted");

        auto r404 = http_request("127.0.0.1", port, false, "GET", "/v1/lessons/never", auth);
        REQUIRE(r404.status == 404);

        auto rask = http_request("127.0.0.1", port, false, "POST", "/v1/ask", auth,
                                 R"({"prompt":"What do these goods cost?"})");
        REQUIRE(rask.status == 200);
        json jask = json::parse(rask.body);
        REQUIRE(jask["status"] == "deferred" && jask["teacher_calls"] == 0);
    }

    // Discover hook + response secret suppression
    {
        auto r = http_request("127.0.0.1", port, false, "POST", "/v1/discover", auth,
                              R"({"lesson_id":"d1","lesson":{"a":1}})");
        REQUIRE(r.status == 200);
        REQUIRE(json::parse(r.body)["status"] == "discovered");

        auto rleak = http_request("127.0.0.1", port, false, "POST", "/v1/discover", auth,
                                  R"({"lesson_id":"leak-test","lesson":{"a":1}})");
        REQUIRE(rleak.status == 500);
        REQUIRE(rleak.body.find("test-only-inbound-secret") == std::string::npos);
        REQUIRE(rleak.body.find("Sensitive response suppressed") != std::string::npos);
    }

    anpm_portable_server_stop(srv);

    // Base library users can opt out of discovery hooks. Fail explicitly.
    anpm_portable_server *bare = nullptr;
    uint16_t bare_port = 0;
    REQUIRE(anpm_portable_server_start(tmp.path.c_str(), "127.0.0.1", 0, nullptr, &bare, &bare_port) == 1);
    auto unavailable = http_request("127.0.0.1", bare_port, false, "POST", "/v1/discover",
                                    auth, R"({"lesson_id":"sample","lesson":"No hook"})");
    REQUIRE(unavailable.status == 503);
    anpm_portable_server_stop(bare);

    // IPv6 loopback test (::1) if kernel IPv6 loopback is available
    ::unsetenv("ANPM_TEACHING_SERVER_TOKEN");
    anpm_portable_server *srv6 = nullptr;
    uint16_t port6 = 0;
    if (anpm_portable_server_start(tmp.path.c_str(), "::1", 0, nullptr, &srv6, &port6) == 1) {
        auto r6 = http_request("::1", port6, true, "GET", "/v1/describe", {});
        REQUIRE(r6.status == 200);
        REQUIRE(json::parse(r6.body)["generation"] == 1);
        anpm_portable_server_stop(srv6);
    }
}

} // namespace

int main() {
    ::setenv("ANPM_RAM_GUARD", "off", 1);
    test_teaching_claims();
    std::cout << "[PASS] test_teaching_claims\n";
    test_capabilities_and_diagnostics();
    std::cout << "[PASS] test_capabilities_and_diagnostics\n";
    test_teaching_lifecycle_and_answers();
    std::cout << "[PASS] test_teaching_lifecycle_and_answers\n";
    test_bundle_export_import();
    std::cout << "[PASS] test_bundle_export_import\n";
    test_http_server();
    std::cout << "[PASS] test_http_server\n";
    std::cout << "ALL PORTABLE TESTS PASSED\n";
    return 0;
}
