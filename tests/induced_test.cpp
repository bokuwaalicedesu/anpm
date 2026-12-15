#include "anpm/graph_codec.h"
#include "anpm/induced.h"
#include "anpm/portable.h"
#include "anpm/store.h"
#include "anpm/teaching_claims.h"

#include <nlohmann/json.hpp>

#include <atomic>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <unistd.h>
#include <vector>

using json = nlohmann::json;
namespace fs = std::filesystem;

namespace {

int g_failures = 0;

#define REQUIRE(cond)                                                                         \
    do {                                                                                      \
        if (!(cond)) {                                                                        \
            std::cerr << "FAIL [" << __FILE__ << ":" << __LINE__ << "] " #cond;               \
            const char *err__ = anpm_induced_last_error();                                    \
            if (err__ && *err__) std::cerr << " (last_error: " << err__ << ")";               \
            std::cerr << "\n";                                                                \
            ++g_failures;                                                                     \
            std::exit(1);                                                                     \
        }                                                                                     \
    } while (0)

struct TempDir {
    fs::path path;
    TempDir() {
        std::string tmpl = "/tmp/anpm_induced_test_XXXXXX";
        std::vector<char> buf(tmpl.begin(), tmpl.end());
        buf.push_back('\0');
        char *d = ::mkdtemp(buf.data());
        REQUIRE(d != nullptr);
        path = d;
    }
    ~TempDir() {
        std::error_code ec;
        fs::remove_all(path, ec);
    }
};

std::string take_str(char *p) {
    REQUIRE(p != nullptr);
    std::string s(p);
    anpm_induced_free(p);
    return s;
}

json take_json(char *p) { return json::parse(take_str(p)); }

char *alloc_cstr(const std::string &s) {
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    REQUIRE(p != nullptr);
    std::memcpy(p, s.data(), s.size() + 1);
    return p;
}

void submit_portable_math(const fs::path &store_dir, const json &identity) {
    json req = {
        {"capability", "line_subtotal"},
        {"lesson_id", "arithmetic"},
        {"proposal", {{"implementation", "def extend(x,y): return x*y"}}},
        {"receipt", {{"id", "math-fixture"}, {"teacher_identity", identity}, {"finish_reason", "stop"}}},
    };
    char *out = nullptr;
    int rc = anpm_portable_submit_lesson(store_dir.c_str(), req.dump().c_str(), &out);
    REQUIRE(rc == 1);
    json j = json::parse(out);
    anpm_portable_free(out);
    REQUIRE(j.at("status") == "admitted");
}

void admit_repeated_choices_graph(const fs::path &store_dir, const json &evidence) {
    anpm_store *st = anpm_store_open(store_dir.c_str(), 0, "always", 16, nullptr, nullptr);
    REQUIRE(st != nullptr);
    json contract = {
        {"domain", "basic_math"},
        {"operation", "count_ordered_independent_choices"},
        {"policy", "nonempty-positions-with-replacement-v1"},
    };
    json graph = {
        {"schema", "anpm.grounded-dag.v1"},
        {"nodes",
         json::array({
             json{{"op", "choices_per_position"}, {"inputs", json::array()}},
             json{{"op", "ordered_position_count"}, {"inputs", json::array()}},
             json{{"op", "integer_power"}, {"inputs", json::array({0, 1})}},
         })},
        {"output", 2},
    };
    json prog = json::array({"choices_per_position", "ordered_position_count", "integer_power"});
    char *prov = nullptr;
    int rc = anpm_store_admit(st, contract.dump().c_str(), prog.dump().c_str(),
                              evidence.dump().c_str(), graph.dump().c_str(), &prov);
    if (prov) anpm_store_free(prov);
    anpm_store_close(st);
    REQUIRE(rc == 1);
}

/* ============================================================================
 * 1. test_induced_program.py parity
 * ============================================================================ */

json make_pairs(std::function<int64_t(int64_t)> fn, const std::vector<int64_t> &xs) {
    json arr = json::array();
    for (int64_t x : xs) arr.push_back(json::array({x, fn(x)}));
    return arr;
}

void test_induced_program() {
    std::cout << "[test] induced_program..." << std::endl;

    // Affine family & compact encoding & order invariance
    struct Case { int64_t slope; int64_t offset; const char *op; };
    for (auto c : {Case{0, 153, "constant"}, Case{1, 0, "identity"}, Case{7, 0, "affine"},
                   Case{3, 19, "affine"}, Case{-2, 140, "affine"}}) {
        auto fn = [&](int64_t x) { return c.slope * x + c.offset; };
        json req = {
            {"demonstrations", make_pairs(fn, {0, 16, 41})},
            {"challenges", make_pairs(fn, {1, 63})},
            {"minimum", 0},
            {"maximum", 64},
        };
        char *out = nullptr;
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 1);
        json res = take_json(out);
        REQUIRE(res["program"] == (json{{"minimum", 0}, {"maximum", 64}, {"operation", c.op},
                                        {"factor", c.slope}, {"offset", c.offset}}));
        REQUIRE(res["stats"]["candidate_count"] == 127);
        REQUIRE(res["stats"]["demo_survivors"] == 1);
        REQUIRE(res["stats"]["program_bytes"].get<size_t>() <= 6);
        std::string prog_hex = res["program_hex"].get<std::string>();
        for (int64_t x = 0; x <= 64; ++x) {
            char *ev = nullptr;
            REQUIRE(anpm_induced_eval_program(json(prog_hex).dump().c_str(), x, &ev) == 1);
            REQUIRE(take_json(ev)["value"] == fn(x));
        }
        // Order independence
        json req2 = {
            {"demonstrations", make_pairs(fn, {41, 16, 0})},
            {"challenges", make_pairs(fn, {63, 1})},
            {"minimum", 0},
            {"maximum", 64},
        };
        REQUIRE(anpm_induced_synthesize(req2.dump().c_str(), &out) == 1);
        REQUIRE(take_json(out)["program_hex"] == prog_hex);
    }

    // Floor & ceil divide
    {
        auto floor_fn = [](int64_t x) { return x / 4; };
        json req = {{"demonstrations", make_pairs(floor_fn, {0, 3, 4})},
                    {"challenges", make_pairs(floor_fn, {7, 63})},
                    {"minimum", 0}, {"maximum", 64}};
        char *out = nullptr;
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 1);
        json res = take_json(out);
        REQUIRE(res["program"]["operation"] == "floor_divide");
        REQUIRE(res["stats"]["challenge_survivors"] == 1);
        for (int64_t x = 0; x <= 64; ++x) {
            char *ev = nullptr;
            REQUIRE(anpm_induced_eval_program(res["program_hex"].dump().c_str(), x, &ev) == 1);
            REQUIRE(take_json(ev)["value"] == floor_fn(x));
        }

        auto ceil_fn = [](int64_t x) { return (x + 3) / 4 + 120; };
        req = {{"demonstrations", make_pairs(ceil_fn, {0, 1, 4})},
               {"challenges", make_pairs(ceil_fn, {5, 64})},
               {"minimum", 0}, {"maximum", 64}};
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 1);
        res = take_json(out);
        REQUIRE(res["program"]["operation"] == "ceil_divide");
        for (int64_t x = 0; x <= 64; ++x) {
            char *ev = nullptr;
            REQUIRE(anpm_induced_eval_program(res["program_hex"].dump().c_str(), x, &ev) == 1);
            REQUIRE(take_json(ev)["value"] == ceil_fn(x));
        }
    }

    // Challenge refutes frozen demo candidate
    {
        auto ceil_fn = [](int64_t x) { return (x + 3) / 4; };
        json req = {{"demonstrations", make_pairs(ceil_fn, {0, 4, 32})},
                    {"challenges", make_pairs(ceil_fn, {1, 64})},
                    {"minimum", 0}, {"maximum", 64}};
        char *out = nullptr;
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 0);
        json err = take_json(out);
        REQUIRE(err["error"].get<std::string>().find("refuted") != std::string::npos);
        REQUIRE(err["stats"]["demo_candidate"]["operation"] == "floor_divide");
        REQUIRE(err["stats"]["challenge_survivors"] == 1);
    }

    // Surviving rules disagree inside domain
    {
        auto floor_fn = [](int64_t x) { return x / 4; };
        json req = {{"demonstrations", make_pairs(floor_fn, {0, 16, 32})},
                    {"challenges", make_pairs(floor_fn, {48, 64})},
                    {"minimum", 0}, {"maximum", 64}};
        char *out = nullptr;
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 0);
        json err = take_json(out);
        REQUIRE(err["error"].get<std::string>().find("disagree") != std::string::npos);
        REQUIRE(err["stats"]["challenge_survivors"] == 2);
        REQUIRE(err["stats"]["disagreement_input"] == 1);
    }

    // Equivalent rules over tiny full domain
    {
        auto const_fn = [](int64_t) { return int64_t{7}; };
        json req = {{"demonstrations", make_pairs(const_fn, {5, 7, 9})},
                    {"challenges", make_pairs(const_fn, {6, 8})},
                    {"minimum", 5}, {"maximum", 9}};
        char *out = nullptr;
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 1);
        json res = take_json(out);
        REQUIRE(res["stats"]["challenge_survivors"].get<int>() > 1);
        REQUIRE(res["program"]["operation"] == "constant");
    }

    // Unsupported rules, dict inputs, midpoint coverage, overflow, noncanonical bytes
    {
        char *out = nullptr;
        json req = {{"demonstrations", make_pairs([](int64_t x) { return x * x; }, {0, 16, 41})},
                    {"challenges", make_pairs([](int64_t x) { return x * x; }, {1, 63})},
                    {"minimum", 0}, {"maximum", 64}};
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 0);
        REQUIRE(take_json(out)["error"].get<std::string>().find("No bounded integer rule") != std::string::npos);

        // Dict observation format
        json train = json::array({{{"input", 0}, {"output", 1}}, {{"input", 4}, {"output", 5}}, {{"input", 32}, {"output", 33}}});
        req = {{"demonstrations", train}, {"challenges", json::array({{31, 32}, {64, 65}})}, {"minimum", 0}, {"maximum", 64}};
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 1);
        std::string hex = take_json(out)["program_hex"];
        REQUIRE(anpm_induced_eval_program(json(hex).dump().c_str(), 33, &out) == 1);
        REQUIRE(take_json(out)["value"] == 34);

        // Midpoint coverage failure
        auto id_fn = [](int64_t x) { return x; };
        req = {{"demonstrations", make_pairs(id_fn, {0, 20, 25})},
               {"challenges", make_pairs(id_fn, {31, 32})},
               {"minimum", 0}, {"maximum", 64}};
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 0);
        REQUIRE(take_json(out)["error"].get<std::string>().find("midpoint") != std::string::npos);

        // Bool rejected
        req = {{"demonstrations", train}, {"challenges", json::array({{31, 32}, {true, 5}})}, {"minimum", 0}, {"maximum", 64}};
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 0);
        anpm_induced_free(out);

        // Overflow at unseen extrema (LIMIT = 2147483647)
        constexpr int64_t kLimit = 2147483647LL;
        auto ov_fn = [&](int64_t x) { return kLimit - 31 + x; };
        req = {{"demonstrations", make_pairs(ov_fn, {0, 10, 20})},
               {"challenges", make_pairs(ov_fn, {29, 30})},
               {"minimum", 0}, {"maximum", 64}};
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 0);
        REQUIRE(take_json(out)["error"].get<std::string>().find("No bounded integer rule") != std::string::npos);

        // High domain up to LIMIT
        int64_t lo = kLimit - 100;
        req = {{"demonstrations", make_pairs(id_fn, {lo, lo + 5, kLimit})},
               {"challenges", make_pairs(id_fn, {lo + 3, kLimit - 3})},
               {"minimum", lo}, {"maximum", kLimit}};
        REQUIRE(anpm_induced_synthesize(req.dump().c_str(), &out) == 1);
        std::string hi_hex = take_json(out)["program_hex"];
        REQUIRE(anpm_induced_eval_program(json(hi_hex).dump().c_str(), kLimit, &out) == 1);
        REQUIRE(take_json(out)["value"] == kLimit);
        REQUIRE(anpm_induced_eval_program(json(hi_hex).dump().c_str(), lo - 1, &out) == -1);
        REQUIRE(anpm_induced_eval_program(json(hi_hex).dump().c_str(), kLimit + 1, &out) == -1);

        // Noncanonical packed bytes
        for (const char *bad_hex : {"", "10004000", "200040", "180040", "12004002",
                                    "13004000", "13ffffffff0f4005", "10800040"}) {
            REQUIRE(anpm_induced_describe_program(json(bad_hex).dump().c_str(), &out) == -1);
        }
    }
}

/* ============================================================================
 * 2. test_induced_scope.py parity
 * ============================================================================ */

void test_induced_scope() {
    std::cout << "[test] induced_scope..." << std::endl;

    struct ScopeCase { const char *src; const char *unit; const char *order; };
    for (auto c : {
             ScopeCase{"Each tray holds six pins. Every order includes four bonus pins.", "six pins", "four bonus pins"},
             ScopeCase{"Each tray holds six pins, and add four free pins once per order.", "six pins", "four free pins"},
             ScopeCase{"An order gets four extra pins; a tray consists of six regular pins.", "six regular pins", "four extra pins"},
             ScopeCase{"Twenty-one rods per kit, plus two extra rods per purchase.", "Twenty-one rods", "two extra rods"},
             ScopeCase{"For each package, pack eight pegs. Once per order, add two additional pegs.", "eight pegs", "two additional pegs"},
             ScopeCase{"The named container is a bundle of four wires. Each order gets a bonus of three wires.", "four wires", "three wires"},
             ScopeCase{"A dax contains five shapes.", "five shapes", ""},
             ScopeCase{"A driss is a basket of four pale clips.", "four pale clips", ""},
             ScopeCase{"A vum denotes a canister of nine marbles.", "nine marbles", ""},
             ScopeCase{"Five buttons in each packet.", "Five buttons", ""},
         }) {
        REQUIRE(anpm_induced_validate_scope(c.src, c.unit, c.order) == 1);
    }

    for (auto c : {
             ScopeCase{"Each tray holds six pins. Every order gets four bonus pins.", "four bonus pins", "six pins"},
             ScopeCase{"Every order gets four bonus nuts and each tray holds six long pins.", "four bonus nuts", "six long pins"},
             ScopeCase{"Per bag there are three green beads, plus three white beads per order.", "three white beads", "three green beads"},
             ScopeCase{"Each bundle has two rods. Include one bonus peg in each bundle.", "two rods", "one bonus peg"},
             ScopeCase{"A bundle has two rods. Orders are busy. Give three pegs.", "two rods", "three pegs"},
             ScopeCase{"A bundle has two rods. Each order contains seven rods.", "two rods", "seven rods"},
             ScopeCase{"Two rods exist. Add three pegs once per order.", "Two rods", "three pegs"},
             ScopeCase{"Each bag holds three bolts. Ship three bolts per order.", "three bolts", "three bolts"},
             ScopeCase{"Each crate is empty and the warehouse holds five rods.", "five rods", ""},
             ScopeCase{"A driss is a photograph of four pale clips.", "four pale clips", ""},
             ScopeCase{"A driss is a diagram of four pale clips.", "four pale clips", ""},
             ScopeCase{"A driss is a discount of four cents.", "four cents", ""},
             ScopeCase{"Per day a shipment has three pegs.", "three pegs", ""},
             ScopeCase{"A pum is a sketch of nine pins.", "nine pins", ""},
             ScopeCase{"A vek is a warranty of nine months.", "nine months", ""},
             ScopeCase{"Each parcel has five clips. Three extra tags arrive per buyer.", "five clips", "Three extra tags"},
             ScopeCase{"Each crate holds six bearings. Deduct two extra bearings per order.", "six bearings", "two extra bearings"},
             ScopeCase{"Each crate is empty whereas the warehouse holds seven bearings.", "seven bearings", ""},
         }) {
        REQUIRE(anpm_induced_validate_scope(c.src, c.unit, c.order) == 0);
    }

    for (const char *neg : {
             "remove three pins", "deduct three pins", "subtract three pins", "leave out three pins",
             "supply \xE2\x88\x92""3 pins", "supply -3 pins", "supply +3 pins", "supply three fewer pins",
             "add three pins unless it rains", "add three pins if it rains", "never add three pins",
         }) {
        std::string src = std::string("Each tray holds six pins. Per order, ") + neg + ".";
        std::string quote = "three pins";
        if (src.find("three fewer pins") != std::string::npos) quote = "three fewer pins";
        else if (src.find("3 pins") != std::string::npos) quote = "3 pins";
        REQUIRE(anpm_induced_validate_scope(src.c_str(), "six pins", quote.c_str()) == 0);
    }

    std::string long_q(520, 'x');
    for (const std::string &q : std::vector<std::string>{"four", "teen pins", "Fourteen pins", "fourteen pins.", "", long_q}) {
        REQUIRE(anpm_induced_validate_scope("A tray contains fourteen pins.", q.c_str(), "") == 0);
    }
}

/* ============================================================================
 * 3. test_induced_naming.py parity
 * ============================================================================ */

int run_check_source(const std::string &text, const std::string &unit, const std::string &extra,
                     int64_t factor, int64_t offset, const std::string &singular,
                     const std::vector<std::string> &aliases, json *out_json = nullptr) {
    auto fn = [&](int64_t x) { return factor * x + offset; };
    json sreq = {{"demonstrations", make_pairs(fn, {1, 4, 17, 41})},
                 {"challenges", make_pairs(fn, {2, 13, 59})},
                 {"minimum", 1}, {"maximum", 64}};
    char *sout = nullptr;
    REQUIRE(anpm_induced_synthesize(sreq.dump().c_str(), &sout) == 1);
    std::string prog_hex = take_json(sout)["program_hex"];

    json creq = {
        {"lesson", text},
        {"audit", {{"rule", "uniform"}, {"per_unit_quote", unit}, {"once_per_order_quote", extra}}},
        {"program", prog_hex},
        {"domain", {1, 64}},
        {"singular", singular},
        {"aliases", aliases},
    };
    char *cout = nullptr;
    int rc = anpm_induced_check_source(creq.dump().c_str(), &cout);
    if (rc == 1 && out_json) *out_json = take_json(cout);
    else if (cout) anpm_induced_free(cout);
    return rc;
}

void test_induced_naming() {
    std::cout << "[test] induced_naming..." << std::endl;

    {
        std::string text = "One packet is named a dopak, plural dopaks. Each dopak holds three pins. Every order includes one bonus pin.";
        json r;
        REQUIRE(run_check_source(text, "three pins", "one bonus pin", 3, 1, "dopak", {"dopak", "dopaks"}, &r) == 1);
        REQUIRE(r["per_unit"] == 3 && r["once_per_order"] == 1 && r["inputs_checked"] == 64);
        REQUIRE(r["naming_number_spans"].size() == 1);
        REQUIRE(r["naming_number_spans"][0]["start"] == 0);
        REQUIRE(r["naming_number_spans"][0]["end"] == 3);
        REQUIRE(r["naming_number_spans"][0]["text"] == "One");

        REQUIRE(run_check_source(text, "three pins", "", 3, 0, "dopak", {"dopak", "dopaks"}) == 0);
        REQUIRE(std::string(anpm_induced_last_error()).find("every explicitly stated count") != std::string::npos);

        REQUIRE(run_check_source(text, "three pins", "one bonus pin", 3, 0, "dopak", {"dopak", "dopaks"}) == 0);
        REQUIRE(std::string(anpm_induced_last_error()).find("Source audit failed") != std::string::npos);
    }

    {
        std::string text = "A dopak is a sealed roll containing three pins. Staff say dopak for one roll and dopaks for more than one.";
        json r;
        REQUIRE(run_check_source(text, "three pins", "", 3, 0, "dopak", {"dopak", "dopaks"}, &r) == 1);
        REQUIRE(r["naming_number_spans"].size() == 2);
        REQUIRE(r["naming_number_spans"][0]["role"] == "singular_alias");
        REQUIRE(r["naming_number_spans"][1]["role"] == "plural_alias_threshold");
        REQUIRE(r["naming_number_spans"][0]["carrier"] == "roll");
        REQUIRE(r["naming_number_spans"][1]["carrier"] == "roll");

        auto repl = [](std::string s, const std::string &a, const std::string &b) {
            s.replace(s.find(a), a.size(), b);
            return s;
        };
        REQUIRE(run_check_source(repl(text, "one roll", "one pin"), "three pins", "", 3, 0, "dopak", {"dopak", "dopaks"}) == 0);
        REQUIRE(run_check_source(repl(text, "one roll", "one crate"), "three pins", "", 3, 0, "dopak", {"dopak", "dopaks"}) == 0);
        REQUIRE(run_check_source(repl(text, "dopaks for", "othernames for"), "three pins", "", 3, 0, "dopak", {"dopak", "dopaks"}) == 0);
        REQUIRE(run_check_source(repl(text, "Staff say", "Staff send"), "three pins", "", 3, 0, "dopak", {"dopak", "dopaks"}) == 0);
    }

    {
        std::string text = "Each dopak holds three pins. One packet is named a dopak, plural dopaks, and every order also gets one bonus pin.";
        json r;
        REQUIRE(run_check_source(text, "three pins", "one bonus pin", 3, 1, "dopak", {"dopak", "dopaks"}, &r) == 1);
        REQUIRE(r["once_per_order"] == 1);
        REQUIRE(run_check_source(text, "three pins", "", 3, 0, "dopak", {"dopak", "dopaks"}) == 0);
    }

    {
        std::string body = "Each dopak holds three pins.";
        for (const std::string &bad : std::vector<std::string>{
                 "One packet is named a dax, plural daxen. " + body,
                 "One packet is named a dopak, plural fips. " + body,
                 "One packet is named a dopak, plural dopaks. Each dax holds three pins.",
                 "One buyer is named a dopak, plural dopaks. " + body,
                 "One packet might be named a dopak, plural dopaks. " + body,
                 "One packet is named a dopak, plural dopaks. " + body + " Send one extra in each case.",
                 "One packet is named a dopak, plural dopaks. " + body + " If local, each order has one free pin.",
                 "One packet is named a dopak, plural dopaks. " + body + " Subtract one per delivery.",
                 "One packet is named a dopak and also costs one token. " + body,
                 "Without three pins one packet is named a dopak; plural dopaks.",
                 "One packet is named a dopak, plural dopaks. Each dopak holds washers and each box holds three pins.",
                 "One packet is named a dopak, plural dopaks. Each dopak holds three pins per day.",
                 "One packet is named a dopak, plural dopaks, and every order gets a free pin. " + body,
             }) {
            REQUIRE(run_check_source(bad, "three pins", "", 3, 0, "dopak", {"dopak", "dopaks"}) == 0);
        }
    }

    {
        std::string text = "Each dopak holds three pins. Every order includes one bonus pin.";
        json r;
        REQUIRE(run_check_source(text, "three pins", "one bonus pin", 3, 1, "dopak", {"dopak", "dopaks"}, &r) == 1);
        REQUIRE(!r.contains("naming_number_spans"));
        REQUIRE(run_check_source(text, "one bonus pin", "three pins", 1, 3, "dopak", {"dopak", "dopaks"}) == 0);

        std::string named = "One packet is called a dopak. Each dopak holds one pin.";
        json r2;
        REQUIRE(run_check_source(named, "one pin", "", 1, 0, "dopak", {"dopak", "dopaks"}, &r2) == 1);
        REQUIRE(r2["per_unit"] == 1);
        REQUIRE(r2["naming_number_spans"].size() == 1);
        REQUIRE(r2["naming_number_spans"][0]["plural"].is_null());
    }
}

/* ============================================================================
 * 4. test_induced_teaching.py + test_induced_transfer.py + test_induced_route.py
 * ============================================================================ */

struct InducedMockTeacher {
    json identity;
    std::string singular;
    std::string plural;
    std::string per_unit_quote;
    std::string once_per_order_quote;
    int64_t factor = 3;
    int64_t offset = 2;
    bool flip_control = false;
    bool wrong_values = false;
    std::atomic<int> calls{0};
    json usage = {{"kind", "unavailable"}, {"input", nullptr}, {"output", nullptr}, {"total", nullptr}};
    std::string finish = "eos";
    double elapsed_ms = 1.0;

    InducedMockTeacher() = default;
    InducedMockTeacher(const InducedMockTeacher &o)
        : identity(o.identity), singular(o.singular), plural(o.plural),
          per_unit_quote(o.per_unit_quote), once_per_order_quote(o.once_per_order_quote),
          factor(o.factor), offset(o.offset), flip_control(o.flip_control),
          wrong_values(o.wrong_values), calls(0), usage(o.usage),
          finish(o.finish), elapsed_ms(o.elapsed_ms) {}

    static int callback(const char *messages_json, const char *schema_json, int /*max_tokens*/,
                        void *ctx, char **out) {
        auto *self = static_cast<InducedMockTeacher *>(ctx);
        self->calls.fetch_add(1);
        json msgs = json::parse(messages_json);
        json schema = json::parse(schema_json);
        const json &fields = schema.at("properties");
        json obj = json::object();
        std::string rid;
        if (fields.contains("per_unit_quote")) {
            obj = {
                {"rule", "uniform"},
                {"per_unit_quote", self->per_unit_quote},
                {"once_per_order_quote", self->once_per_order_quote},
            };
            rid = "source-audit";
        } else {
            std::string user = msgs.back().at("content").get<std::string>();
            for (auto it = fields.begin(); it != fields.end(); ++it) {
                const std::string &k = it.key();
                if (k == "port") {
                    obj[k] = "quantity";
                } else if (k.rfind("surface_", 0) == 0) {
                    int64_t n = std::stoll(k.substr(8));
                    obj[k] = std::to_string(n) + " " + (n == 1 ? self->singular : self->plural);
                } else if (k.rfind("value_", 0) == 0) {
                    int64_t n = std::stoll(k.substr(6));
                    obj[k] = self->wrong_values ? n : (n * self->factor + self->offset);
                } else if (k.rfind("applies_", 0) == 0) {
                    bool matched = (user.find(k + " = '" + self->singular + "'") != std::string::npos ||
                                    user.find(k + " = '" + self->plural + "'") != std::string::npos);
                    if (self->flip_control && k == "applies_0") matched = !matched;
                    obj[k] = matched;
                }
            }
            rid = fields.contains("applies_0") ? "challenge" : "demonstrations";
        }
        json resp = {
            {"id", rid},
            {"teacher_identity", self->identity},
            {"answer", obj.dump()},
            {"structured", obj},
            {"usage", self->usage},
            {"elapsed_ms", self->elapsed_ms},
            {"finish_reason", self->finish},
        };
        *out = alloc_cstr(resp.dump());
        return 1;
    }
};

void test_induced_teaching_transfer_and_route() {
    std::cout << "[test] induced_teaching, transfer & route..." << std::endl;

    TempDir tmp;
    fs::path donor = tmp.path / "donor";
    fs::path recipient = tmp.path / "recipient";
    fs::path empty_dir = tmp.path / "empty";
    fs::create_directories(donor);
    fs::create_directories(recipient);
    fs::create_directories(empty_dir);

    json identity = {{"adapter", "http"}, {"model", "offline fixture"}, {"revision", nullptr},
                     {"endpoint_sha256", std::string(64, 'c')}};
    submit_portable_math(donor, identity);
    submit_portable_math(recipient, identity);

    // Discovery status unknown before start
    {
        char *out = nullptr;
        REQUIRE(anpm_induced_discovery_status(donor.c_str(), "job", &out) == 1);
        REQUIRE(take_json(out)["status"] == "unknown");
    }

    // Concurrent 2-thread discover() -> exactly 3 teacher calls, identical admitted result
    std::string lesson = "A spall supplies three pieces. An order includes two extra pieces once. The unit names are spall and spalls.";
    InducedMockTeacher teacher;
    teacher.identity = identity;
    teacher.singular = "spall";
    teacher.plural = "spalls";
    teacher.per_unit_quote = "three pieces";
    teacher.once_per_order_quote = "two extra pieces";
    teacher.factor = 3;
    teacher.offset = 2;
    teacher.usage = {{"kind", "provider_tokens"}, {"input", 37}, {"output", 13}, {"total", 50}};
    teacher.finish = "stop";
    teacher.elapsed_ms = 1.5;

    json disc_req = {{"lesson", lesson}, {"teacher_identity", identity}};
    json r0, r1;
    {
        std::thread t0([&] {
            char *out = nullptr;
            REQUIRE(anpm_induced_discover(donor.c_str(), "job", disc_req.dump().c_str(),
                                          InducedMockTeacher::callback, &teacher, &out) == 1);
            r0 = take_json(out);
        });
        std::thread t1([&] {
            char *out = nullptr;
            REQUIRE(anpm_induced_discover(donor.c_str(), "job", disc_req.dump().c_str(),
                                          InducedMockTeacher::callback, &teacher, &out) == 1);
            r1 = take_json(out);
        });
        t0.join();
        t1.join();
    }
    REQUIRE(teacher.calls.load() == 3);
    REQUIRE(r0 == r1);
    REQUIRE(r0["status"] == "admitted");

    // Different lesson under same ID fails
    {
        char *out = nullptr;
        json bad_req = {{"lesson", lesson + " However another use exists."}, {"teacher_identity", identity}};
        REQUIRE(anpm_induced_discover(donor.c_str(), "job", bad_req.dump().c_str(),
                                      InducedMockTeacher::callback, &teacher, &out) == -1);
        REQUIRE(std::string(anpm_induced_last_error()).find("different lesson") != std::string::npos);
    }

    // Active records & program evaluation
    {
        char *out = nullptr;
        REQUIRE(anpm_induced_active_records(donor.c_str(), &out) == 1);
        json rows = take_json(out);
        REQUIRE(rows.size() == 1);
        REQUIRE(rows[0]["aliases"] == json::array({"spall", "spalls"}));
        REQUIRE(anpm_induced_eval_program(rows[0]["program"].dump().c_str(), 8, &out) == 1);
        REQUIRE(take_json(out)["value"] == 26);
    }

    // Withhold on wrong blind control & correlated wrong quantity
    {
        InducedMockTeacher bad = teacher;
        bad.flip_control = true;
        char *out = nullptr;
        REQUIRE(anpm_induced_discover(donor.c_str(), "wrong-ctrl", disc_req.dump().c_str(),
                                      InducedMockTeacher::callback, &bad, &out) == 1);
        REQUIRE(take_json(out)["status"] == "withheld");

        InducedMockTeacher wrong_q = teacher;
        wrong_q.wrong_values = true;
        REQUIRE(anpm_induced_discover(donor.c_str(), "wrong-qty", disc_req.dump().c_str(),
                                      InducedMockTeacher::callback, &wrong_q, &out) == 1);
        json wq = take_json(out);
        REQUIRE(wq["status"] == "withheld");
        REQUIRE(wq["reason"].get<std::string>().find("Source audit failed") != std::string::npos);
    }

    // Historical count requalification replays offline without contacting teacher
    {
        fs::path rjob = donor / "example-induction-v1" / "jobs" / "role-recheck";
        fs::create_directories(rjob);
        // Copy saved files from "job", write historical withheld result without source_verifier
        for (const char *f : {"request.json", "demonstrations-query.json", "demonstrations.json",
                              "challenges-query.json", "challenges.json", "source-audit-query.json", "source-audit.json"}) {
            fs::path src_f = donor / "example-induction-v1" / "jobs" / "job" / f;
            std::ifstream in(src_f);
            json d = json::parse(in);
            if (std::string_view(f) == "request.json") d["lesson_id"] = "role-recheck";
            std::ofstream out_f(rjob / f);
            out_f << d.dump(2);
        }
        // Use a fresh store for role-recheck so graph/aliases don't collide with "job"
        fs::path hist_store = tmp.path / "hist";
        fs::create_directories(hist_store);
        submit_portable_math(hist_store, identity);
        fs::path hjob = hist_store / "example-induction-v1" / "jobs" / "role-recheck";
        fs::create_directories(hjob);
        fs::copy(rjob, hjob, fs::copy_options::recursive | fs::copy_options::overwrite_existing);
        json hist_withheld = {
            {"status", "withheld"},
            {"lesson_id", "role-recheck"},
            {"reason", "The source audit did not account for every explicitly stated count"},
            {"search", json::object()},
        };
        {
            std::ofstream out_f(hjob / "result.json");
            out_f << hist_withheld.dump(2);
        }
        auto fail_cb = [](const char *, const char *, int, void *, char **) -> int {
            REQUIRE(false && "Offline replay must not contact teacher");
            return -1;
        };
        char *out = nullptr;
        REQUIRE(anpm_induced_discover(hist_store.c_str(), "role-recheck", disc_req.dump().c_str(),
                                      fail_cb, nullptr, &out) == 1);
        json replay_res = take_json(out);
        REQUIRE(replay_res["status"] == "admitted");
        REQUIRE(fs::exists(hjob / "before-count-roles-v1.json"));

        // Missing query in historical retry -> withheld without calling teacher
        fs::path hjob2 = hist_store / "example-induction-v1" / "jobs" / "role-missing";
        fs::create_directories(hjob2);
        fs::copy(rjob, hjob2, fs::copy_options::recursive | fs::copy_options::overwrite_existing);
        {
            std::ifstream in(hjob2 / "request.json");
            json d = json::parse(in);
            d["lesson_id"] = "role-missing";
            std::ofstream o(hjob2 / "request.json");
            o << d.dump(2);
        }
        hist_withheld["lesson_id"] = "role-missing";
        {
            std::ofstream o(hjob2 / "result.json");
            o << hist_withheld.dump(2);
        }
        fs::remove(hjob2 / "challenges-query.json");
        REQUIRE(anpm_induced_discover(hist_store.c_str(), "role-missing", disc_req.dump().c_str(),
                                      fail_cb, nullptr, &out) == 1);
        json miss_res = take_json(out);
        REQUIRE(miss_res["status"] == "withheld");
        REQUIRE(miss_res["reason"].get<std::string>().find("original query and response") != std::string::npos);
    }

    // Export & import evidence (transfer parity)
    {
        char *out = nullptr;
        REQUIRE(anpm_induced_export_evidence(donor.c_str(), "job", &out) == 1);
        json packet = take_json(out);
        REQUIRE(packet["format"] == "anpm.induced-evidence.v2");

        // Reject on empty recipient (no consumer interface)
        REQUIRE(anpm_induced_import_evidence(empty_dir.c_str(), packet.dump().c_str(), &out) == -1);
        REQUIRE(std::string(anpm_induced_last_error()).find("consumer") != std::string::npos);

        // Reject unsafe lesson_id
        {
            json bad = packet;
            bad["observations"]["request"]["lesson_id"] = "../escape";
            REQUIRE(anpm_induced_import_evidence(recipient.c_str(), bad.dump().c_str(), &out) == -1);
            REQUIRE(std::string(anpm_induced_last_error()).find("ID") != std::string::npos);
        }

        // Reject oversized answer
        {
            json bad = packet;
            bad["observations"]["demonstrations"]["answer"] = std::string(256 * 1024, 'a');
            REQUIRE(anpm_induced_import_evidence(recipient.c_str(), bad.dump().c_str(), &out) == -1);
            REQUIRE(std::string(anpm_induced_last_error()).find("checksum, version or size") != std::string::npos);
        }

        // Reject tampered packet with duplicate key in answer & wrong format/verifier
        {
            json bad = packet;
            bad["observations"]["challenges"]["answer"] = "{\"port\":\"quantity\",\"port\":\"quantity\"}";
            REQUIRE(anpm_induced_import_evidence(recipient.c_str(), bad.dump().c_str(), &out) == -1);
            REQUIRE(!fs::exists(recipient / "example-induction-v1" / "jobs" / "job" / "import-pending.json"));
        }

        // Concurrent 2-thread import on recipient
        json ir0, ir1;
        {
            std::thread t0([&] {
                char *o = nullptr;
                REQUIRE(anpm_induced_import_evidence(recipient.c_str(), packet.dump().c_str(), &o) == 1);
                ir0 = take_json(o);
            });
            std::thread t1([&] {
                char *o = nullptr;
                REQUIRE(anpm_induced_import_evidence(recipient.c_str(), packet.dump().c_str(), &o) == 1);
                ir1 = take_json(o);
            });
            t0.join();
            t1.join();
        }
        REQUIRE(ir0 == r0);
        REQUIRE(ir1 == r0);

        // Re-export from recipient matches donor packet exactly!
        REQUIRE(anpm_induced_export_evidence(recipient.c_str(), "job", &out) == 1);
        REQUIRE(take_json(out) == packet);

        // Verify imported-evidence.json marker
        std::ifstream min(recipient / "example-induction-v1" / "jobs" / "job" / "imported-evidence.json");
        json marker = json::parse(min);
        REQUIRE(marker["destination_teacher_calls"] == 0);
        REQUIRE(marker["teacher_identity_attestation"].get<std::string>().find("self-asserted") != std::string::npos);

        // Crash recovery via discover() after import-pending.json left on disk
        fs::path crash_dst = tmp.path / "crash_dst";
        fs::create_directories(crash_dst);
        submit_portable_math(crash_dst, identity);
        fs::path cjob = crash_dst / "example-induction-v1" / "jobs" / "job";
        fs::create_directories(cjob);
        {
            std::ofstream o(cjob / "import-pending.json");
            o << packet.dump(2);
        }
        auto no_call = [](const char *, const char *, int, void *, char **) -> int {
            REQUIRE(false && "Crash recovery must not call teacher");
            return -1;
        };
        REQUIRE(anpm_induced_discover(crash_dst.c_str(), "job",
                                      json{{"lesson", "Different lesson"}}.dump().c_str(),
                                      no_call, nullptr, &out) == -1);
        REQUIRE(anpm_induced_discover(crash_dst.c_str(), "job", disc_req.dump().c_str(),
                                      no_call, nullptr, &out) == 1);
        REQUIRE(take_json(out) == r0);
        REQUIRE(!fs::exists(cjob / "import-pending.json"));
    }

    // Route & bind & contains_quantity_unit parity (test_induced_route.py)
    {
        // Discover a second concept ("drim"/"drims", 5x) on recipient
        InducedMockTeacher t2 = teacher;
        t2.singular = "drim";
        t2.plural = "drims";
        t2.per_unit_quote = "five pins";
        t2.once_per_order_quote = "";
        t2.factor = 5;
        t2.offset = 0;
        std::string lesson2 = "Each drim holds five pins. The unit names are drim and drims.";
        char *out = nullptr;
        REQUIRE(anpm_induced_discover(recipient.c_str(), "drims-job",
                                      json{{"lesson", lesson2}, {"teacher_identity", identity}}.dump().c_str(),
                                      InducedMockTeacher::callback, &t2, &out) == 1);
        REQUIRE(take_json(out)["status"] == "admitted");

        // contains_quantity_unit
        REQUIRE(anpm_induced_contains_quantity_unit(recipient.c_str(), "drims") == 1);
        REQUIRE(anpm_induced_contains_quantity_unit(recipient.c_str(), "drims excluding one") == 1);
        REQUIRE(anpm_induced_contains_quantity_unit(recipient.c_str(), "shirts") == 0);

        // bind & route both word orders
        REQUIRE(anpm_induced_bind("How much do 4 drims cost at $2.15 per item?", &out) == 1);
        json b1 = take_json(out);
        REQUIRE(b1 == (json{{"count", 4}, {"alias", "drims"}, {"cents", 215}}));
        REQUIRE(anpm_induced_route(recipient.c_str(), b1.dump().c_str(), &out) == 1);
        json rr1 = take_json(out);
        REQUIRE(rr1["outputs"] == (json{{"quantity", 20}, {"subtotal_cents", 4300}}));
        REQUIRE(rr1["answer"] == "The total is $43.00.");
        REQUIRE(rr1["teacher_calls"] == 0);
        REQUIRE(rr1["connections"].size() == 1);
        REQUIRE(rr1["connections"][0]["port"] == "quantity");
        REQUIRE(rr1["connections"][0]["value"] == 20);

        REQUIRE(anpm_induced_bind("At $1.75 each, what is the total for 4 spalls?", &out) == 1);
        json b2 = take_json(out);
        REQUIRE(b2 == (json{{"count", 4}, {"alias", "spalls"}, {"cents", 175}}));
        REQUIRE(anpm_induced_route(recipient.c_str(), b2.dump().c_str(), &out) == 1);
        json rr2 = take_json(out);
        REQUIRE(rr2["outputs"] == (json{{"quantity", 14}, {"subtotal_cents", 2450}}));
        REQUIRE(rr2["answer"] == "The total is $24.50.");

        // Standalone quantity count & count_mention
        REQUIRE(anpm_induced_count_mention("How many items are in 2 spalls?", &out) == 1);
        REQUIRE(take_json(out) == (json{{"count", 2}, {"alias", "spalls"}}));
        REQUIRE(anpm_induced_bind("Count the items in 1 spall.", &out) == 1);
        json b3 = take_json(out);
        REQUIRE(anpm_induced_route(recipient.c_str(), b3.dump().c_str(), &out) == 1);
        json rr3 = take_json(out);
        REQUIRE(rr3["outputs"] == (json{{"quantity", 5}}));
        REQUIRE(rr3["answer"] == "5 items.");
        REQUIRE(rr3["connections"].empty());

        // Out of domain -> deferred (returns 0)
        REQUIRE(anpm_induced_route(recipient.c_str(),
                                   json{{"count", 99}, {"alias", "drims"}, {"cents", 130}}.dump().c_str(), &out) == 0);
        REQUIRE(take_json(out)["status"] == "deferred");

        // Scope controls must not bind
        for (const char *bad_q : {
                 "How much do 4 drims or spalls cost at $2 per unit?",
                 "What is the total for -2 spalls at $1 each?",
                 "How much do 4 drims cost at $2 per box?",
                 "How much do 4 drims cost at $2 per item plus fees?",
                 "At $1 each, what is the total for 2 drims excluding one?",
                 "Do not count the items in 4 spalls.",
             }) {
            REQUIRE(anpm_induced_bind(bad_q, &out) == 0);
            REQUIRE(out == nullptr);
        }
    }
}

/* ============================================================================
 * 5. test_repeated_choices.py parity
 * ============================================================================ */

void test_repeated_choices() {
    std::cout << "[test] repeated_choices..." << std::endl;
    std::string q = "A code has 5 positions and 4 letters. Letters may repeat. All positions must be filled. How many codes are possible?";
    char *out = nullptr;
    REQUIRE(anpm_repeated_choices_bind(q.c_str(), &out) == 1);
    REQUIRE(take_json(out) == (json{{"choices", 4}, {"slots", 5}}));

    std::string q2 = "A code has 4 letters and 5 positions. Repetition is permitted. All positions must be filled. How many codes are possible?";
    REQUIRE(anpm_repeated_choices_bind(q2.c_str(), &out) == 1);
    REQUIRE(take_json(out) == (json{{"choices", 4}, {"slots", 5}}));

    for (const char *bad : {
             "A code has 5 positions and 4 letters. Colours may repeat. All positions must be filled. How many codes are possible?",
             "A code has 5 positions and 4 letters. Letters may not repeat. All positions must be filled. How many codes are possible?",
             "A code has 5 positions and 4 letters. Letters may repeat. All positions may be empty. How many codes are possible?",
             "A code has 500 positions and 4 letters. Letters may repeat. All positions must be filled. How many codes are possible?",
             "A code has 5 positions and 4 letters. Letters may repeat. All positions must be filled. How many codes are possible? The middle letter is B.",
             "A code has 5 positions and 4 letters. Letters may repeat. All positions must be filled. How many codes are palindromes?",
             "A code has 5 groups and 4 letters. Letters may repeat. All positions must be filled. How many codes are possible?",
             "A code has 5 positions and 4 letters. All positions must be filled. How many codes are possible?",
             "A code has 3 positions. Each position must hold 4 symbols. Symbols can repeat. How many codes are possible?",
             "A code uses 3 positions and 4 colors. Colors can repeat. Each position contains one letter. How many codes are possible?",
             "A code has 3 slots. Each slot has 8 letters. Letters can repeat. All slots must be filled. How many codes are possible?",
         }) {
        REQUIRE(anpm_repeated_choices_bind(bad, &out) == 0);
        REQUIRE(out == nullptr);
    }

    REQUIRE(anpm_repeated_choices_bind(
                "A code has 3 positions. Each position must hold one of 4 symbols. Symbols can repeat. How many codes are possible?",
                &out) == 1);
    REQUIRE(take_json(out) == (json{{"choices", 4}, {"slots", 3}}));

    REQUIRE(anpm_repeated_choices_bind(
                "A code has 5 positions and 4 letters. Letters may repeat. Each position contains one letter. How many codes are possible?",
                &out) == 1);
    REQUIRE(take_json(out) == (json{{"choices", 4}, {"slots", 5}}));

    // Conclusion tests
    REQUIRE(anpm_repeated_choices_conclusion("RESULT = 1024\nFive choices give 5^4 = 625.\n\nRESULT = 625", &out) == 0);
    REQUIRE(anpm_repeated_choices_conclusion("RESULT = 36\nThere are six choices for two positions.\nRESULT = 36", &out) == 1);
    REQUIRE(take_json(out)["int"] == 36);
    REQUIRE(anpm_repeated_choices_conclusion("RESULT = 243Each position has three alternatives.\nRESULT = 243", &out) == 1);
    REQUIRE(take_json(out)["int"] == 243);
    REQUIRE(anpm_repeated_choices_conclusion("Number of codes = 3 \xC3\x97 3 = 9\nRESULT = 9", &out) == 1);
    REQUIRE(take_json(out)["int"] == 9);
    REQUIRE(anpm_repeated_choices_conclusion("Number of codes = 2 \xC3\x97 4 = 8\nRESULT = 9", &out) == 0);
    REQUIRE(anpm_repeated_choices_conclusion("RESULT = -9\nRESULT = 9", &out) == 0);
    REQUIRE(anpm_repeated_choices_conclusion("RESULT = 9.5\nRESULT = 9", &out) == 0);
    REQUIRE(anpm_repeated_choices_conclusion("Answer: 36. RESULT = 35", &out) == 0);
    REQUIRE(anpm_repeated_choices_conclusion("Maybe the answer is 8.", &out) == 0);
    REQUIRE(anpm_repeated_choices_conclusion("Number of codes = 12; RESULT = 13", &out) == 0);

    // Qualify + 32^16 exact 128-bit execution
    struct QualCtx { std::vector<json> responses; size_t idx = 0; };
    auto mk_w = [](int id, int total) {
        return json{
            {"id", std::to_string(id)},
            {"answer", "RESULT = " + std::to_string(total)},
            {"teacher_adapter", "native"},
            {"teacher_provider", "Inkling 2 Mini"},
            {"prompt_rows", 20},
            {"decode_rows", 9},
            {"finish_reason", "eos"},
        };
    };
    auto cb = [](const char *, const char *, int, void *ctx, char **res) -> int {
        auto *qc = static_cast<QualCtx *>(ctx);
        REQUIRE(qc->idx < qc->responses.size());
        *res = alloc_cstr(qc->responses[qc->idx++].dump());
        return 1;
    };

    json source = {
        {"prompt", q},
        {"teacher_answer", "The answer is 1024."},
        {"teacher_id", "source"},
        {"id", "job"},
        {"teacher_adapter", "native"},
        {"teacher_finish", "eos"},
    };

    // Case 1: admitted, then test serving 32^16
    {
        TempDir td;
        QualCtx qc{{mk_w(1, 9), mk_w(2, 16), mk_w(3, 64)}, 0};
        REQUIRE(anpm_repeated_choices_qualify(td.path.c_str(), source.dump().c_str(), cb, &qc, &out) == 1);
        json r = take_json(out);
        REQUIRE(r["decision"] == "admitted");
        REQUIRE(r["choice_selection"]["chosen_before_confirmation"] == "choices ** slots");

        std::string big_q = "A code has 16 positions and 32 symbols. Symbols may repeat. All positions must be filled. How many codes are possible?";
        REQUIRE(anpm_repeated_choices_serve(td.path.c_str(), big_q.c_str(), &out) == 1);
        json sr = take_json(out);
        REQUIRE(sr["answer"] == "1208925819614629174706176");
        REQUIRE(sr["accepted"] == true);
    }

    // Case 2: repeated witness ID -> withheld
    {
        TempDir td;
        QualCtx qc{{mk_w(1, 9), mk_w(2, 16), mk_w(2, 64)}, 0};
        REQUIRE(anpm_repeated_choices_qualify(td.path.c_str(), source.dump().c_str(), cb, &qc, &out) == 1);
        REQUIRE(take_json(out)["decision"] == "withheld");
    }

    // Case 3: wrong 3rd confirmation -> withheld
    {
        TempDir td;
        QualCtx qc{{mk_w(1, 9), mk_w(2, 16), mk_w(3, 65)}, 0};
        REQUIRE(anpm_repeated_choices_qualify(td.path.c_str(), source.dump().c_str(), cb, &qc, &out) == 1);
        REQUIRE(take_json(out)["decision"] == "withheld");
    }
}

/* ============================================================================
 * 6. test_choice_role_forms.py + test_choice_clauses.py + test_choice_role_teaching.py
 * ============================================================================ */

void test_choice_role_forms_clauses_and_teaching() {
    std::cout << "[test] choice_role_forms, choice_clauses & choice_role_teaching..." << std::endl;

    const std::string question = "There are three measures. Pick one of four tones in each, allowing repeats. How many riffs?";
    const json evidence = {
        {"teacher_request_id", "native-fixture"},
        {"proof", "independent changed-input checks"},
        {"teacher_equation", "choices ** slots"},
        {"teacher_answer_sha256", std::string(64, '2')},
    };

    char *out = nullptr;
    REQUIRE(anpm_choice_role_number_spans(question.c_str(), &out) == 1);
    json spans = take_json(out);
    REQUIRE(spans.size() == 3);
    json slots_sp = spans[0];   // three
    json choices_sp = spans[2]; // four

    // Role forms: admit, reopen, question reordering, guards, enumeration, pins, requalification, variable release
    {
        TempDir td;
        REQUIRE(anpm_repeated_choices_serve(td.path.c_str(), question.c_str(), &out) == 0);
        REQUIRE(out == nullptr);

        // Missing base graph -> fails
        json admit_req = {{"prompt", question}, {"choices_span", choices_sp}, {"slots_span", slots_sp}, {"evidence", evidence}};
        REQUIRE(anpm_choice_role_forms_admit(td.path.c_str(), admit_req.dump().c_str(), &out) == -1);

        admit_repeated_choices_graph(td.path, evidence);

        // Rejected dependent_roles without fixed_roles publishes nothing
        json bad_dep = admit_req;
        bad_dep["evidence"]["dependent_roles"] = json::array({"slots"});
        bad_dep["evidence"]["fixed_roles"] = json::array();
        REQUIRE(anpm_choice_role_forms_admit(td.path.c_str(), bad_dep.dump().c_str(), &out) == -1);
        REQUIRE(anpm_choice_role_forms_match(td.path.c_str(), question.c_str(), &out) == 0);
        REQUIRE(out == nullptr);

        // Admit form
        REQUIRE(anpm_choice_role_forms_admit(td.path.c_str(), admit_req.dump().c_str(), &out) == 1);
        json admitted = take_json(out);
        REQUIRE(admitted["decision"] == "admitted");

        // Reordered question + cardinal word + numeral
        std::string reordered = "HOW MANY RIFFS? There are 4 measures. Pick one of twenty-one tones in each, allowing repeats.";
        REQUIRE(anpm_repeated_choices_serve(td.path.c_str(), reordered.c_str(), &out) == 1);
        json sr = take_json(out);
        REQUIRE(sr["answer"] == "194481"); // 21^4
        REQUIRE(sr["router_binding"]["rule_id"] == admitted["contract_id"]);
        REQUIRE(sr["router_binding"]["choices"]["source"] == "twenty-one");
        REQUIRE(sr["router_binding"]["slots"]["source"] == "4");

        // Context link persisted
        size_t acl_count = 0;
        for (const auto &entry : fs::directory_iterator(td.path / "context-links")) {
            if (entry.path().extension() == ".acl") ++acl_count;
        }
        REQUIRE(acl_count == 1);

        // Idempotent re-admit -> verified
        REQUIRE(anpm_choice_role_forms_admit(td.path.c_str(), admit_req.dump().c_str(), &out) == 1);
        REQUIRE(take_json(out)["decision"] == "verified");

        // Monotonic dependency guard tightening
        std::string mut = "There are six measures. Pick one of four tones in each, allowing repeats. How many riffs?";
        REQUIRE(anpm_repeated_choices_serve(td.path.c_str(), mut.c_str(), &out) == 1);
        REQUIRE(take_json(out)["answer"] == "4096");

        json tight_req = admit_req;
        tight_req["evidence"]["teacher_request_id"] = "new";
        tight_req["evidence"]["fixed_roles"] = json::array({"slots"});
        tight_req["evidence"]["dependent_roles"] = json::array({"slots"});
        REQUIRE(anpm_choice_role_forms_admit(td.path.c_str(), tight_req.dump().c_str(), &out) == 1);
        REQUIRE(take_json(out)["tightened"] == (json{{"slots", 3}}));

        // Now mut MUST return 0 WITH choice_role_veto!
        REQUIRE(anpm_repeated_choices_serve(td.path.c_str(), mut.c_str(), &out) == 0);
        json veto_res = take_json(out);
        REQUIRE(veto_res["choice_role_veto"]["role"] == "slots");
        REQUIRE(veto_res["choice_role_veto"]["required"] == 3);
        REQUIRE(veto_res["choice_role_veto"]["observed"] == 6);

        // Stale broader receipt cannot remove guard
        REQUIRE(anpm_choice_role_forms_admit(td.path.c_str(), admit_req.dump().c_str(), &out) == 1);
        anpm_induced_free(out);
        REQUIRE(anpm_repeated_choices_serve(td.path.c_str(), mut.c_str(), &out) == 0);
        REQUIRE(take_json(out)["choice_role_veto"]["role"] == "slots");

        // Named alternatives enumeration ("fire or ice")
        std::string enum_src = "At three ordered stops select fire or ice, independently each time. How many tunes?";
        size_t pos = enum_src.find("fire or ice");
        json enum_c = {
            {"kind", "enumeration"}, {"start", pos}, {"end", pos + 11}, {"text", "fire or ice"},
            {"value", 2}, {"items", json::array({"fire", "ice"})},
        };
        REQUIRE(anpm_choice_role_number_spans(enum_src.c_str(), &out) == 1);
        json enum_s = take_json(out)[0];
        REQUIRE(anpm_choice_role_forms_admit(
                    td.path.c_str(),
                    json{{"prompt", enum_src}, {"choices_span", enum_c}, {"slots_span", enum_s}, {"evidence", evidence}}.dump().c_str(),
                    &out) == 1);
        anpm_induced_free(out);
        REQUIRE(anpm_repeated_choices_serve(
                    td.path.c_str(),
                    "At eight ordered stops select fire or ice, independently each time. How many tunes?",
                    &out) == 1);
        REQUIRE(take_json(out)["answer"] == "256");
    }

    // Requalification & symbolic variable-role release
    {
        TempDir td;
        admit_repeated_choices_graph(td.path, evidence);
        json init_ev = evidence;
        init_ev["fixed_roles"] = json::array({"choices"});
        REQUIRE(anpm_choice_role_forms_admit(
                    td.path.c_str(),
                    json{{"prompt", question}, {"choices_span", choices_sp}, {"slots_span", slots_sp}, {"evidence", init_ev}}.dump().c_str(),
                    &out) == 1);
        json parent = take_json(out);

        auto mk_wit = [](int n) {
            return json{{"value", n}, {"expected", n * n * n}, {"observed", n * n * n}, {"teacher_id", "native-" + std::to_string(n)}};
        };
        // Requalify 2 and 5
        json req_ev = evidence;
        req_ev["requalified_values"] = {{"choices", json::array({mk_wit(2), mk_wit(5)})}};
        REQUIRE(anpm_choice_role_forms_admit(
                    td.path.c_str(),
                    json{{"prompt", question}, {"choices_span", choices_sp}, {"slots_span", slots_sp}, {"evidence", req_ev}}.dump().c_str(),
                    &out) == 1);
        anpm_induced_free(out);
        REQUIRE(anpm_repeated_choices_serve(
                    td.path.c_str(),
                    "There are three measures. Pick one of 5 tones in each, allowing repeats. How many riffs?",
                    &out) == 1);
        REQUIRE(take_json(out)["answer"] == "125");
        REQUIRE(anpm_repeated_choices_serve(
                    td.path.c_str(),
                    "There are three measures. Pick one of seven tones in each, allowing repeats. How many riffs?",
                    &out) == 0);
        REQUIRE(take_json(out)["choice_role_veto"]["role"] == "choices");

        // Symbolic independence releases arithmetic pin
        json vproof = {
            {"target_contract_id", parent["target_contract_id"]},
            {"source_form_id", parent["contract_id"]},
            {"source_choices", 4},
            {"source_slots", 3},
            {"source_clause", "Pick one of four tones in each"},
            {"symbolic_request_id", "independent-judgment"},
            {"source_independent", true},
            {"no_secondary_dependency", true},
            {"contrasts", json::array({"reversal", "replacement"})},
            {"witnesses", json::array({mk_wit(2), mk_wit(5), mk_wit(7), mk_wit(8)})},
            {"heldback_value", 8},
        };
        // Bad override fails
        json bad_vp = vproof;
        bad_vp["heldback_value"] = 7;
        json var_ev = evidence;
        var_ev["variable_roles"] = {{"choices", bad_vp}};
        REQUIRE(anpm_choice_role_forms_admit(
                    td.path.c_str(),
                    json{{"prompt", question}, {"choices_span", choices_sp}, {"slots_span", slots_sp}, {"evidence", var_ev}}.dump().c_str(),
                    &out) == -1);

        // Good proof releases pin
        var_ev["variable_roles"] = {{"choices", vproof}};
        REQUIRE(anpm_choice_role_forms_admit(
                    td.path.c_str(),
                    json{{"prompt", question}, {"choices_span", choices_sp}, {"slots_span", slots_sp}, {"evidence", var_ev}}.dump().c_str(),
                    &out) == 1);
        REQUIRE(take_json(out)["variable"] == json::array({"choices"}));

        std::string changed = "There are two measures. Pick one of twelve tones in each, allowing repeats. How many riffs?";
        REQUIRE(anpm_repeated_choices_serve(td.path.c_str(), changed.c_str(), &out) == 1);
        REQUIRE(take_json(out)["answer"] == "144");
    }

    // Choice clauses teach + bind + complete-source veto overrides BOTH strict & composed routes!
    {
        TempDir td;
        admit_repeated_choices_graph(td.path, evidence);
        std::string src = "A code has 4 positions and 7 colors. Repetition is permitted, and no slot may be left empty. How many codes are possible?";
        std::string alt0 = "Seven colors are available in each of the four positions of a code.";
        std::string alt1 = "The same color can recur and all positions must be occupied.";

        REQUIRE(anpm_choice_clauses_parse(src.c_str(), &out) == 1);
        json parsed = take_json(out);
        REQUIRE(parsed["choices"] == 7 && parsed["slots"] == 4 && parsed["parts"].size() == 3);

        struct ClauseMock {
            std::vector<json> structured;
            size_t idx = 0;
            static int cb(const char *, const char *, int, void *ctx, char **res) {
                auto *m = static_cast<ClauseMock *>(ctx);
                REQUIRE(m->idx < m->structured.size());
                json st = m->structured[m->idx];
                json resp = {
                    {"id", "cl-" + std::to_string(m->idx++)},
                    {"teacher_adapter", "native"},
                    {"teacher_provider", "Inkling 2 Mini"},
                    {"answer", st.dump()},
                    {"structured", st},
                    {"finish_reason", "eos"},
                    {"prompt_rows", 20},
                    {"decode_rows", 10},
                };
                *res = alloc_cstr(resp.dump());
                return 1;
            }
        };
        ClauseMock cm;
        for (const std::string &alt : {alt0, alt1}) {
            cm.structured.push_back({{"replacement", alt}});
            cm.structured.push_back({{"same_facts", true}, {"same_referents", true}, {"same_constraints", true}});
            cm.structured.push_back({{"choices_per_position", 3}, {"positions", 2}, {"number_of_outcomes", 9}});
            cm.structured.push_back({{"choices_per_position", 2}, {"positions", 4}, {"number_of_outcomes", 16}});
        }
        json item = {
            {"prompt", src},
            {"teacher_id", "fixture"},
            {"teacher_finish", "eos"},
            {"teacher_answer", "RESULT = 2401"},
            {"teacher_adapter", "native"},
            {"store", td.path.string()},
        };
        REQUIRE(anpm_choice_clauses_teach(td.path.c_str(), item.dump().c_str(), ClauseMock::cb, &cm, &out) == 1);
        REQUIRE(take_json(out)["decision"] == "admitted");

        std::string composed = "5 colors are available in each of the 3 positions of a code. " + alt1 + " How many codes are possible?";
        REQUIRE(anpm_choice_clauses_bind(td.path.c_str(), composed.c_str(), &out) == 1);
        json cb_res = take_json(out);
        REQUIRE(cb_res["choices"] == 5 && cb_res["slots"] == 3);
        REQUIRE(cb_res["binding"]["choices"]["source"] == "5");
        REQUIRE(cb_res["binding"]["clauses"][0]["variant"] == 1);
        REQUIRE(cb_res["binding"]["clauses"][1]["variant"] == 1);
        REQUIRE(cb_res["binding"]["clauses"][2]["variant"] == 0);

        REQUIRE(anpm_repeated_choices_serve(td.path.c_str(), composed.c_str(), &out) == 1);
        json srv = take_json(out);
        REQUIRE(srv["answer"] == "125");
        REQUIRE(srv["router_binding"]["kind"] == "learned_choice_clauses");

        // Veto on composed route overrides bind_family
        std::string full_comp = alt0 + " " + alt1 + " How many codes are possible?";
        std::string mut_comp = "Seven colors are available in each of the three positions of a code. " + alt1 + " How many codes are possible?";
        REQUIRE(anpm_choice_role_number_spans(full_comp.c_str(), &out) == 1);
        json cspans = take_json(out);
        json ev_pin = evidence;
        ev_pin["fixed_roles"] = json::array({"slots"});
        ev_pin["dependent_roles"] = json::array({"slots"});
        REQUIRE(anpm_choice_role_forms_admit(
                    td.path.c_str(),
                    json{{"prompt", full_comp}, {"choices_span", cspans[0]}, {"slots_span", cspans[1]}, {"evidence", ev_pin}}.dump().c_str(),
                    &out) == 1);
        anpm_induced_free(out);

        REQUIRE(anpm_repeated_choices_serve(td.path.c_str(), full_comp.c_str(), &out) == 1);
        REQUIRE(take_json(out)["answer"] == "2401");
        REQUIRE(anpm_repeated_choices_serve(td.path.c_str(), mut_comp.c_str(), &out) == 0);
        REQUIRE(take_json(out)["choice_role_veto"]["role"] == "slots");
    }

    // Choice role teaching: incomplete probe retry, compatible, visible_count, end-to-end teach
    {
        // Incomplete structured probe retry doubles budget 440 -> 880
        struct RetryCtx { std::vector<int> budgets; bool fail_both = false; };
        auto retry_cb = [](const char *, const char *, int max_tok, void *ctx, char **res) -> int {
            auto *rc = static_cast<RetryCtx *>(ctx);
            rc->budgets.push_back(max_tok);
            if (rc->budgets.size() == 1 || rc->fail_both) {
                json inc = {{"id", "inc-" + std::to_string(rc->budgets.size())},
                            {"finish_reason", "limit"}, {"decode_rows", max_tok}};
                *res = alloc_cstr(inc.dump());
                return -2;
            }
            json ok = {{"id", "ok"}, {"structured", json::object()}};
            *res = alloc_cstr(ok.dump());
            return 1;
        };
        json pkt = {{"messages", json::array()}, {"budget", 440}, {"schema", {{"type", "object"}}}};
        RetryCtx rc1;
        REQUIRE(anpm_choice_role_probe(pkt.dump().c_str(), retry_cb, &rc1, &out) == 1);
        json pr1 = take_json(out);
        REQUIRE(rc1.budgets == (std::vector<int>{440, 880}));
        REQUIRE(pr1["incomplete_attempts"].size() == 1);
        REQUIRE(pr1["incomplete_attempts"][0]["budget"] == 440);

        RetryCtx rc2{{}, true};
        REQUIRE(anpm_choice_role_probe(pkt.dump().c_str(), retry_cb, &rc2, &out) == 1);
        json pr2 = take_json(out);
        REQUIRE(pr2["qualification_incomplete"] == true);
        REQUIRE(pr2["incomplete_attempts"].size() == 2);

        // visible_count & compatible
        REQUIRE(anpm_choice_role_visible_count("64 distinct patterns.", &out) == 1);
        REQUIRE(take_json(out)["int"] == 64);
        REQUIRE(anpm_choice_role_visible_count("64 patterns if repetitions are allowed.", &out) == 0);
        REQUIRE(anpm_choice_role_visible_count("ANSWER = 35\nThe total is 36.", &out) == 0);

        std::string tq = "A pattern has 3 places. Each independently takes one of 4 figures. Every place is used. How many patterns exist?";
        json tsrc = {
            {"prompt", tq}, {"teacher_answer", "64 different patterns."},
            {"teacher_id", "source"}, {"id", "lesson"}, {"curriculum", true},
            {"teacher_adapter", "native"},
        };
        REQUIRE(anpm_choice_role_compatible(tsrc.dump().c_str()) == 1);
        json bad_src = tsrc;
        bad_src["teacher_answer"] = "63 patterns.";
        REQUIRE(anpm_choice_role_compatible(bad_src.dump().c_str()) == 0);

        // End-to-end choice_role_teach with full intervention pass -> admits form & serves!
        TempDir td;
        admit_repeated_choices_graph(td.path, evidence);
        struct RoleTeachMock {
            int seq = 0;
            static int cb(const char *msgs_s, const char *schema_s, int, void *ctx, char **res) {
                auto *m = static_cast<RoleTeachMock *>(ctx);
                json msgs = json::parse(msgs_s);
                json props = json::parse(schema_s).at("properties");
                std::string user = msgs.back().at("content").get<std::string>();
                json st;
                if (props.contains("position_phrase")) {
                    st = {{"position_phrase", "3 places"}, {"positions", 3},
                          {"alternatives_phrase", "4 figures"}, {"alternatives", 4},
                          {"ordered", true}, {"all_filled", true},
                          {"independent_with_reuse", true}, {"asks_count", true}};
                } else if (props.contains("ordered_distinctions")) {
                    bool unord = user.find("unordered selections") != std::string::npos;
                    st = {{"ordered_distinctions", !unord}, {"may_reuse_freely", unord}};
                } else if (props.contains("implied_number")) {
                    st = {{"literal", ""}, {"implied_number", 0}};
                } else if (props.contains("determined") && props.contains("count")) {
                    // Extract the two digits from user prompt
                    int slots = 3, choices = 4;
                    if (user.find("4 places") != std::string::npos) slots = 4;
                    else if (user.find("2 places") != std::string::npos) slots = 2;
                    if (user.find("3 figures") != std::string::npos) choices = 3;
                    else if (user.find("2 figures") != std::string::npos) choices = 2;
                    int64_t ans = 1;
                    for (int k = 0; k < slots; ++k) ans *= choices;
                    st = {{"determined", true}, {"count", ans}};
                } else {
                    REQUIRE(false && "Unexpected schema in RoleTeachMock");
                }
                json resp = {
                    {"id", "rt-" + std::to_string(++m->seq)},
                    {"teacher_adapter", "native"},
                    {"teacher_provider", "Inkling 2 Mini"},
                    {"answer", st.dump()},
                    {"structured", st},
                    {"finish_reason", "eos"},
                    {"prompt_rows", 24},
                    {"decode_rows", 12},
                };
                *res = alloc_cstr(resp.dump());
                return 1;
            }
        };
        RoleTeachMock rtm;
        REQUIRE(anpm_choice_role_teach(td.path.c_str(), tsrc.dump().c_str(), RoleTeachMock::cb, &rtm, &out) == 1);
        json tres = take_json(out);
        REQUIRE(tres["decision"] == "admitted");

        // Now serve a new input using the newly learned role form!
        std::string novel = "A pattern has 5 places. Each independently takes one of 6 figures. Every place is used. How many patterns exist?";
        REQUIRE(anpm_repeated_choices_serve(td.path.c_str(), novel.c_str(), &out) == 1);
        REQUIRE(take_json(out)["answer"] == "7776"); // 6^5
    }
}

} // namespace

int main() {
    ::setenv("ANPM_ROUTER_TEACHING", "off", 1);
    ::setenv("ANPM_AUTO_SLEEP", "off", 1);

    test_induced_program();
    test_induced_scope();
    test_induced_naming();
    test_induced_teaching_transfer_and_route();
    test_repeated_choices();
    test_choice_role_forms_clauses_and_teaching();

    REQUIRE(g_failures == 0);
    std::cout << "ALL INDUCED & CHOICE ROLE TESTS PASSED!" << std::endl;
    return 0;
}
