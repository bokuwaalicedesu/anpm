#include "anpm/science.h"
#include "anpm/graph_codec.h"
#include "anpm/store.h"
#include "anpm/teaching_claims.h"

#include <nlohmann/json.hpp>

#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using json = nlohmann::json;

namespace {

int g_checks = 0;
int g_failures = 0;

void fail_at(const char *file, int line, const char *expr, const std::string &extra = "") {
    ++g_failures;
    std::cerr << "FAIL " << file << ":" << line << ": " << expr;
    if (!extra.empty()) std::cerr << " (" << extra << ")";
    std::cerr << "\n";
}

#define REQUIRE(...) do { \
    ++g_checks; \
    if (!(__VA_ARGS__)) { fail_at(__FILE__, __LINE__, #__VA_ARGS__, anpm_science_last_error()); return; } \
} while (0)

#define REQUIRE_MSG(cond, msg) do { \
    ++g_checks; \
    if (!(cond)) { fail_at(__FILE__, __LINE__, #cond, (msg)); return; } \
} while (0)

struct TempDir {
    fs::path path;
    explicit TempDir(const std::string &prefix) {
        std::string tmpl = "/tmp/" + prefix + "-XXXXXX";
        std::vector<char> buf(tmpl.begin(), tmpl.end());
        buf.push_back('\0');
        char *res = ::mkdtemp(buf.data());
        if (!res) throw std::runtime_error("mkdtemp failed");
        path = fs::path(res);
    }
    ~TempDir() {
        std::error_code ec;
        fs::remove_all(path, ec);
    }
};

struct TeacherHookGuard {
    using Fn = std::function<json(const json &)>;
    Fn fn;
    explicit TeacherHookGuard(Fn f) : fn(std::move(f)) {
        anpm_science_set_teacher_hook(&TeacherHookGuard::trampoline, this);
    }
    ~TeacherHookGuard() {
        anpm_science_set_teacher_hook(nullptr, nullptr);
    }
    static int trampoline(void *ctx, const char *req_json, char **resp_out, char **err_out) {
        auto *self = static_cast<TeacherHookGuard *>(ctx);
        try {
            json req = json::parse(req_json);
            json resp = self->fn(req);
            std::string s = resp.dump();
            *resp_out = static_cast<char *>(std::malloc(s.size() + 1));
            std::memcpy(*resp_out, s.c_str(), s.size() + 1);
            return 1;
        } catch (const std::exception &e) {
            std::string m = e.what();
            if (err_out) {
                *err_out = static_cast<char *>(std::malloc(m.size() + 1));
                std::memcpy(*err_out, m.c_str(), m.size() + 1);
            }
            return -1;
        }
    }
};

std::string take_str(char *p) {
    if (!p) return "";
    std::string s(p);
    anpm_science_free(p);
    return s;
}

json take_json(char *p) {
    std::string s = take_str(p);
    return s.empty() ? json() : json::parse(s);
}

void store_admit_raw(const fs::path &dir, const json &contract, const json &program,
                     const json &evidence, const json *graph = nullptr) {
    anpm_store *st = anpm_store_open(dir.c_str(), 64ULL * 1024 * 1024, "always", 1, nullptr, nullptr);
    if (!st) throw std::runtime_error("anpm_store_open failed");
    char *out = nullptr;
    std::string g = graph ? graph->dump() : "";
    int rc = anpm_store_admit(st, contract.dump().c_str(), program.dump().c_str(),
                              evidence.dump().c_str(), graph ? g.c_str() : nullptr, &out);
    if (out) anpm_store_free(out);
    anpm_store_close(st);
    if (rc != 1) throw std::runtime_error("anpm_store_admit failed");
}

/* ============================================================================
 * 1. Multi-Port Frames, Three-Port, Rate Alias/Composition & Intervals
 * ============================================================================ */

void test_two_port_frames_and_teacher() {
    std::cout << "  [1] two-port frames & teacher...\n";
    const std::string Q = "The model costs $32 and another model costs 2 times as much. How much for both?";
    const std::string OrdQ = "Find the last digit of 8 to the 411th power.";

    // Ordinal parsing & replacement
    char *out = nullptr;
    REQUIRE(anpm_two_port_teach(nullptr, json{{"action", "parse"}, {"prompt", OrdQ}}.dump().c_str(), &out) == 1);
    json parsed = take_json(out);
    REQUIRE(parsed["money"] == false);
    REQUIRE(parsed["slots"].size() == 2);
    REQUIRE(parsed["slots"][1]["ordinal"] == true);
    REQUIRE(parsed["slots"][1]["value"] == 411);

    REQUIRE(anpm_two_port_teach(nullptr, json{{"action", "replace"}, {"prompt", OrdQ}, {"pair", {15, 21}}}.dump().c_str(), &out) == 1);
    std::string rep = take_json(out)["prompt"];
    REQUIRE(rep == "Find the last digit of 15 to the 21st power.");
    REQUIRE(anpm_two_port_teach(nullptr, json{{"action", "parse"}, {"prompt", rep}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["guard"] == parsed["guard"]);

    for (const char *bad : {"411st", "-411th", "411.5th", "0411th", "1 or 2"}) {
        std::string bq = OrdQ;
        bq.replace(bq.find("411th"), 5, bad);
        REQUIRE(anpm_two_port_teach(nullptr, json{{"action", "parse"}, {"prompt", bq}}.dump().c_str(), &out) == 0);
        REQUIRE(out == nullptr);
    }

    // Visible money claim tests
    REQUIRE(anpm_two_port_teach(nullptr, json{{"action", "claim"}, {"text", "Computed = $2,000.\nThe two cost $2,000 together."}, {"money", true}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["value"] == 2000);
    REQUIRE(anpm_two_port_teach(nullptr, json{{"action", "claim"}, {"text", "Both are **$550** including the initial $50."}, {"money", true}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["value"] == 550);
    for (const char *bad : {"Computed = $2,000.\nThe two cost $2,100 together.", "**$20** and **$50**", "Computed = $2,000.01.\nThey cost $2,000 together."}) {
        REQUIRE(anpm_two_port_teach(nullptr, json{{"action", "claim"}, {"text", bad}, {"money", true}}.dump().c_str(), &out) == 0);
    }
    REQUIRE(anpm_two_port_teach(nullptr, json{{"action", "claim"}, {"text", "It is 5.\nIt is 6."}, {"money", false}}.dump().c_str(), &out) == 0);

    // Full qualify + serve + restart + bad contrast withholding
    TempDir tmp("anpm_sci_2p");
    json cfg = {{"adapter", "native"}, {"model", "test-model"}};
    int seq = 0;
    std::vector<int> worked_vals = {115, 155, 93, 55};
    size_t w_idx = 0;
    {
        TeacherHookGuard hook([&](const json &req) -> json {
            if (req["kind"] == "config") return cfg;
            if (req["kind"] == "structured") {
                return {{"id", "u" + std::to_string(++seq)}, {"finish_reason", "eos"},
                        {"teacher_identity", cfg}, {"prompt_rows", 10}, {"decode_rows", 4},
                        {"answer", json{{"task", "BOTH"}, {"first", "32"}, {"second", "2"}}.dump()}};
            }
            int v = worked_vals.at(w_idx++);
            return {{"id", "w" + std::to_string(++seq)}, {"finish_reason", "eos"},
                    {"teacher_identity", cfg}, {"prompt_rows", 12}, {"decode_rows", 6},
                    {"answer", "Reasoning.\nRESULT = " + std::to_string(v)}};
        });
        json req = {
            {"item", {{"prompt", Q}, {"teacher_answer", "The two together cost $96."},
                      {"teacher_finish", "eos"}, {"teacher_id", "example"}}},
            {"guess", "basic_math"}
        };
        REQUIRE(anpm_two_port_teach(tmp.path.c_str(), req.dump().c_str(), &out) == 1);
        json res = take_json(out);
        REQUIRE(res["decision"] == "admitted");
    }
    // Serve on fresh store open with changed numbers
    std::string Q2 = "The model costs $9 and another model costs 5 times as much. How much for both?";
    REQUIRE(anpm_two_port_serve(tmp.path.c_str(), Q2.c_str(), &out) == 1);
    json served = take_json(out);
    REQUIRE(served["answer"] == "$54.00");
    REQUIRE(served["prompt_rows"] == 0);
    REQUIRE(served["decode_rows"] == 0);

    // Out-of-scope prompts return 0
    for (const std::string &bad_q : {
        Q + " Round it.",
        std::string("The model costs $32 and another model costs 1 times as much. How much for both?"),
        std::string("The model costs $32 and another model costs 2 times as much. How much for one?")
    }) {
        REQUIRE(anpm_two_port_serve(tmp.path.c_str(), bad_q.c_str(), &out) == 0);
    }

    // Wrong contrast abstains without writing .apm
    TempDir tmp_bad("anpm_sci_2p_bad");
    worked_vals = {115, 155, 93, 66};
    w_idx = 0;
    {
        TeacherHookGuard hook([&](const json &req) -> json {
            if (req["kind"] == "config") return cfg;
            if (req["kind"] == "structured") {
                return {{"id", "u" + std::to_string(++seq)}, {"finish_reason", "eos"},
                        {"teacher_identity", cfg}, {"prompt_rows", 10}, {"decode_rows", 4},
                        {"answer", json{{"task", "BOTH"}, {"first", "32"}, {"second", "2"}}.dump()}};
            }
            int v = worked_vals.at(w_idx++);
            return {{"id", "w" + std::to_string(++seq)}, {"finish_reason", "eos"},
                    {"teacher_identity", cfg}, {"prompt_rows", 12}, {"decode_rows", 6},
                    {"answer", "RESULT = " + std::to_string(v)}};
        });
        json req = {
            {"item", {{"prompt", Q}, {"teacher_answer", "$96"}, {"teacher_finish", "eos"}, {"teacher_id", "ex"}}},
            {"guess", "basic_math"}
        };
        REQUIRE(anpm_two_port_teach(tmp_bad.path.c_str(), req.dump().c_str(), &out) == 1);
        REQUIRE(take_json(out)["decision"] == "withheld");
        REQUIRE(anpm_two_port_serve(tmp_bad.path.c_str(), Q.c_str(), &out) == 0);
    }
}

void test_three_port_rate_alias_and_composition() {
    std::cout << "  [2] three-port calculus/induction, rate alias & composition...\n";
    const std::string subj =
        "After 6 cycles with the blue line making 4 widgets per cycle and green line "
        "making 7 widgets per cycle, what is the total?";

    char *out = nullptr;
    REQUIRE(anpm_three_port_calculus_eval(json{{"action", "parse"}, {"prompt", subj}}.dump().c_str(), &out) == 1);
    json p = take_json(out);
    REQUIRE(p["order"] == json::array({1, 2, 0}));
    REQUIRE(p["forms"] == json::array({"widget", "widgets"}));

    REQUIRE(anpm_three_port_calculus_eval(json{{"action", "programs"}, {"order", p["order"]}}.dump().c_str(), &out) == 1);
    json progs = take_json(out)["programs"];
    REQUIRE(progs.size() == 4);
    std::vector<int64_t> evals;
    for (const auto &c : progs) {
        REQUIRE(anpm_three_port_calculus_eval(json{{"action", "evaluate"}, {"code", c}, {"ports", p["ports"]}}.dump().c_str(), &out) == 1);
        evals.push_back(take_json(out)["value"].get<int64_t>());
    }
    REQUIRE((evals == std::vector<int64_t>{66, -18, 18, 18}));

    // Infer with reversal probe
    REQUIRE(anpm_three_port_calculus_eval(json{{"action", "substitute"}, {"prompt", subj}, {"values", {8, 2, 3}}}.dump().c_str(), &out) == 1);
    std::string sub2 = take_json(out)["prompt"];
    json probes = json::array({{{"prompt", subj}, {"value", 18}}, {{"prompt", sub2}, {"value", 18}}});
    REQUIRE(anpm_three_port_calculus_eval(json{{"action", "infer"}, {"order", p["order"]}, {"probes", probes}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["codes"] == json::array({progs[3]}));

    // Malformed solve parsing
    REQUIRE(anpm_three_port_teach(nullptr, json{{"action", "solve_parse"}, {"answer", "RESULT = 2 widgetsRESULT = 2 widgets"}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["value"] == 2);
    REQUIRE(anpm_three_port_teach(nullptr, json{{"action", "solve_parse"}, {"answer", "RESULT = 2 widgetsRESULT = 3 widgets"}}.dump().c_str(), &out) == -1);
    REQUIRE(anpm_three_port_teach(nullptr, json{{"action", "polarity"}, {"question", subj},
                                                {"proposal", {{"condition", "difference"}, {"opposite", "total"}}}}.dump().c_str(), &out) == 1);
    json pol = take_json(out);
    REQUIRE(pol["condition"] == "total");
    REQUIRE(pol["opposite"] == "difference");

    // Admit & serve three-port
    TempDir tmp("anpm_sci_3p");
    json proof = {{"teacher_request_id", "test"}, {"validation", "test"}};
    std::string code0 = progs[0];
    REQUIRE(anpm_three_port_calculus_eval(json{{"action", "graph"}, {"code", code0}}.dump().c_str(), &out) == 1);
    json gkey = take_json(out);
    store_admit_raw(tmp.path, p["contract"], json::array({"three-port-expression.v1", code0, "widget", "cycles", "blue", "green"}), proof);
    REQUIRE(anpm_three_port_serve(tmp.path.c_str(), subj.c_str(), &out) == 0); // missing graph
    store_admit_raw(tmp.path, gkey, json::array({"three-port-expression.v1", code0}), proof);
    REQUIRE(anpm_three_port_calculus_eval(json{{"action", "substitute"}, {"prompt", subj}, {"values", {1, 3, 1}}}.dump().c_str(), &out) == 1);
    std::string sub_unit = take_json(out)["prompt"];
    REQUIRE(anpm_three_port_serve(tmp.path.c_str(), sub_unit.c_str(), &out) == 1);
    REQUIRE(take_json(out)["answer"] == "4 widgets");

    // Rate alias
    const std::string ra_ex = "Two panels deliver 8 and 7 kilojoules per cycle. What is the combined energy in 3 cycles?";
    REQUIRE(anpm_rate_alias_teach(nullptr, json{{"action", "shape"}, {"prompt", ra_ex}}.dump().c_str(), &out) == 1);
    json sh = take_json(out);
    REQUIRE(sh["ports"][0]["inherited"] == true);
    REQUIRE(sh["base"] == "cycle");
    REQUIRE(anpm_rate_alias_teach(nullptr, json{{"action", "explicit_question"}, {"prompt", ra_ex},
                                                {"numerator", "kilojoule"}, {"denominator", "cycle"}}.dump().c_str(), &out) == 1);
    std::string exp_q = take_json(out)["prompt"];
    REQUIRE(anpm_three_port_calculus_eval(json{{"action", "parse"}, {"prompt", exp_q}}.dump().c_str(), &out) == 1);
    take_str(out);
    REQUIRE(anpm_rate_alias_teach(nullptr, json{{"action", "shape"}, {"prompt", exp_q}}.dump().c_str(), &out) == 0);

    // Admit & serve rate alias
    REQUIRE(anpm_three_port_calculus_eval(json{{"action", "programs"}, {"order", sh["order"]}}.dump().c_str(), &out) == 1);
    std::string ra_code = take_json(out)["programs"][0];
    REQUIRE(anpm_three_port_calculus_eval(json{{"action", "graph"}, {"code", ra_code}}.dump().c_str(), &out) == 1);
    json ra_g = take_json(out);
    store_admit_raw(tmp.path, sh["contract"], json::array({"three-port-expression.v1", ra_code, "kilojoule", "panel A", "panel B", "duration"}), proof);
    store_admit_raw(tmp.path, ra_g, json::array({"three-port-expression.v1", ra_code}), proof);
    REQUIRE(anpm_rate_alias_teach(nullptr, json{{"action", "change"}, {"prompt", ra_ex}, {"vector", {12, 3, 1}}}.dump().c_str(), &out) == 1);
    std::string ra_ch = take_json(out)["prompt"];
    REQUIRE(anpm_rate_alias_serve(tmp.path.c_str(), ra_ch.c_str(), &out) == 1);
    REQUIRE(take_json(out)["answer"] == "15 kilojoules");

    // Rate composition codec & validation & serving
    TempDir tmp_rc("anpm_sci_rc");
    json rows = json::array();
    std::vector<std::string> claims = {"Together at {0} and {1}", "At odds at {0} and {1}", "In parallel at {0} and {1}"};
    std::vector<std::string> codes = {"0001200222", "0001240222", "0001200222"};
    for (int i = 0; i < 3; ++i) {
        std::string goal = i < 2 ? "What do they contribute over {2}?" : "What can we get from them in {2}?";
        std::string sample = claims[i] + ". " + goal;
        sample.replace(sample.find("{0}"), 3, "6 chips per cycle");
        sample.replace(sample.find("{1}"), 3, "2 chips per cycle");
        sample.replace(sample.find("{2}"), 3, "5 cycles");
        REQUIRE(anpm_three_port_calculus_eval(json{{"action", "parse"}, {"prompt", sample}}.dump().c_str(), &out) == 1);
        json sp = take_json(out);
        json lang_c = sp["contract"];
        char hex[65] = {};
        REQUIRE(anpm_contract_id(lang_c.dump().c_str(), hex) == 1);
        std::string cid(hex);
        store_admit_raw(tmp_rc.path, lang_c, json::array({"three-port-expression.v1", codes[i], "chip", "red", "blue", "cycles"}), proof);
        REQUIRE(anpm_three_port_calculus_eval(json{{"action", "graph"}, {"code", codes[i]}}.dump().c_str(), &out) == 1);
        store_admit_raw(tmp_rc.path, take_json(out), json::array({"three-port-expression.v1", codes[i]}), proof);
        rows.push_back({
            {"source", cid}, {"code", codes[i]}, {"unit", "chip"}, {"duration", "cycle"},
            {"basis", "chip per cycle"}, {"names", json::array({"red", "blue", "cycles"})},
            {"claim", claims[i]}, {"goal", goal}
        });
    }
    REQUIRE(anpm_rate_composition_publish(nullptr, json{{"action", "encode"}, {"groups", json::array({rows})}}.dump().c_str(), &out) == 1);
    std::string encoded = take_json(out)["encoded"];
    REQUIRE(anpm_rate_composition_publish(nullptr, json{{"action", "decode"}, {"text", encoded}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["groups"] == json::array({rows}));
    REQUIRE(anpm_rate_composition_publish(nullptr, json{{"action", "decode"}, {"text", encoded + "hello"}}.dump().c_str(), &out) == -1);

    // Reject actor-specific goal
    json bad_rows = rows;
    bad_rows[2]["goal"] = "Does Red earn more than they earn over {2}?";
    REQUIRE(anpm_rate_composition_publish(nullptr, json{{"action", "validate"}, {"group", bad_rows}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["valid"] == false);

    // Admit generation 0 certificate and serve crossed claim + goal!
    json comp_c = {{"domain", "basic_math"}, {"operation", "compose_rate_claims"},
                   {"policy", "typed-rate-clause-set.v1"}, {"generation", 0}};
    store_admit_raw(tmp_rc.path, comp_c, json::array({"typed-rate-clause-set.v1", encoded}), proof);
    const std::string crossed = "Together at 6 chips per cycle and 2 chips per cycle. What can we get from them in 5 cycles?";
    REQUIRE(anpm_rate_composition_serve(tmp_rc.path.c_str(), crossed.c_str(), &out) == 1);
    REQUIRE(take_json(out)["answer"] == "40 chips");
    REQUIRE(anpm_rate_composition_serve(tmp_rc.path.c_str(), ("Assume a delay. " + crossed).c_str(), &out) == 0);
}

void test_intervals() {
    std::cout << "  [3] interval binding & induction...\n";
    const std::string SRC = "Lena used 20 minutes and then 20 minutes from a 60-minute break. How long was left?";
    const std::string ANS = "Lena had 20 minutes left. (60 - 20 - 20 = 20)";
    char *out = nullptr;

    REQUIRE(anpm_interval_bind(SRC.c_str(), &out) == 1);
    json b = take_json(out);
    REQUIRE(b["elliptical"] == false);
    REQUIRE(b["forms"] == json::array({"minute", "minutes"}));

    REQUIRE(anpm_interval_teach(nullptr, json{{"action", "literal"}, {"source", ANS}, {"prompt", SRC}}.dump().c_str(), &out) == 1);
    json lit = take_json(out);
    REQUIRE(lit["perm"][0] == 2);
    REQUIRE(lit["value"] == 20);
    REQUIRE(anpm_interval_teach(nullptr, json{{"action", "literal"}, {"source", "20 minutes (60 - (20 + 20) = 20)"}, {"prompt", SRC}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["value"] == 20);
    REQUIRE(anpm_interval_teach(nullptr, json{{"action", "literal"}, {"source", "20 minutes (3 / 60 - 20 - 20 = 20)"}, {"prompt", SRC}}.dump().c_str(), &out) == 0);

    // Elliptical binding
    const std::string ELL = "During 62 minutes Rob ran for 15 minutes and later another 21 more. How long was left?";
    REQUIRE(anpm_interval_bind(ELL.c_str(), &out) == 1);
    json eb = take_json(out);
    REQUIRE(eb["elliptical"] == true);
    REQUIRE(eb["slots"][2]["implied"] == true);

    // Worked concatenated-RESULT test
    TempDir tmp("anpm_sci_int");
    json cfg = {{"adapter", "native"}, {"model", "test-model"}};
    {
        std::string cur_ans = "RESULT = 13RESULT = 13";
        TeacherHookGuard hook([&](const json &req) -> json {
            if (req["kind"] == "config") return cfg;
            return {{"id", "p1"}, {"finish_reason", "eos"}, {"teacher_identity", cfg},
                    {"prompt_rows", 4}, {"decode_rows", 3}, {"answer", cur_ans}};
        });
        REQUIRE(anpm_interval_teach(nullptr, json{{"action", "worked"}, {"folder", tmp.path.string()},
                                                  {"label", "ok"}, {"prompt", SRC}}.dump().c_str(), &out) == 1);
        REQUIRE(take_json(out)["value"] == 13);
        cur_ans = "RESULT = 31RESULT = 13";
        REQUIRE(anpm_interval_teach(nullptr, json{{"action", "worked"}, {"folder", tmp.path.string()},
                                                  {"label", "bad"}, {"prompt", SRC}}.dump().c_str(), &out) == -1);
    }

    // Admit graph + binding and serve
    json gkey = {{"domain", "basic_math"}, {"operation", "two_period_remainder"}, {"policy", "duration-remainder.v1"}};
    json proof = {{"teacher_request_id", "ex"}};
    store_admit_raw(tmp.path, gkey, json::array({"duration-remainder.v1", lit["code"]}), proof);
    store_admit_raw(tmp.path, b["contract"], json::array({"duration-remainder.v1", "020001"}), proof);
    REQUIRE(anpm_interval_teach(nullptr, json{{"action", "substitute"}, {"prompt", SRC}, {"values", {12, 21, 34}}}.dump().c_str(), &out) == 1);
    std::string sub_q = take_json(out)["prompt"];
    REQUIRE(anpm_interval_serve(tmp.path.c_str(), sub_q.c_str(), &out) == 1);
    REQUIRE(take_json(out)["answer"] == "1 minute");
}

/* ============================================================================
 * 2. Part-Quantity & Transfer
 * ============================================================================ */

void test_part_quantity_and_scope() {
    std::cout << "  [4] part-quantity binding, teaching & scope...\n";
    const std::string COURSE =
        "Each slice of cheesecake contains 350 calories.  If there are a total of "
        "2800 calories in every cheesecake, and Kiley ate 25% of the cheesecake, "
        "how many slices of cheesecake did Kiley eat?";
    const std::string ANSWER = "Kiley ate 2 slices of cheesecake.\n\n2800 \xc3\xb7 350 = 8 slices; 25% of 8 = 2 slices.";
    char *out = nullptr;

    REQUIRE(anpm_part_quantity_teach(nullptr, json{{"action", "bind"}, {"prompt", COURSE}}.dump().c_str(), &out) == 1);
    json b = take_json(out);
    REQUIRE(b["inputs"]["whole"] == "2800");
    REQUIRE(b["inputs"]["per_unit"] == "350");
    REQUIRE(b["inputs"]["share"] == "1/4");
    REQUIRE(b["entity"] == "cheesecake");
    REQUIRE(b["count_unit"] == "slice");
    REQUIRE(b["measure"] == "calorie");

    // Format answers
    REQUIRE(anpm_part_quantity_teach(nullptr, json{{"action", "format_answer"}, {"prompt", COURSE}, {"value", "1/2"}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["answer"] == "1/2 of a slice.");

    // Measurement ellipsis + case-sensitive symbols
    const std::string ELL = "One segment supplies 75. The entire reel supplies 900 meters. I used half of the reel. How many segments did I use?";
    REQUIRE(anpm_part_quantity_teach(nullptr, json{{"action", "bind"}, {"prompt", ELL}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["per_unit_measure_source"] == "parallel whole predicate");
    REQUIRE(anpm_part_quantity_teach(nullptr, json{{"action", "bind"},
        {"prompt", "My roll weighs 800 Mg. Each segment of my roll weighs 100 mg. I used a quarter of it. How many segments did I use?"}}.dump().c_str(), &out) == 0);

    // Expression graph & domain boundaries
    REQUIRE(anpm_part_quantity_teach(nullptr, json{{"action", "expression_graph"}, {"expression", "(whole/per_unit)*share"}}.dump().c_str(), &out) == 1);
    take_str(out);
    REQUIRE(anpm_part_quantity_teach(nullptr, json{{"action", "expression_graph"}, {"expression", "whole/(per_unit/share)"}}.dump().c_str(), &out) == -1);

    // Verified work tests
    REQUIRE(anpm_part_quantity_teach(nullptr, json{{"action", "changed_prompt"}, {"prompt", COURSE}, {"whole", 2100}, {"per_unit", 75}, {"share", "3/4"}}.dump().c_str(), &out) == 1);
    std::string p2100 = take_json(out)["prompt"];
    REQUIRE(anpm_part_quantity_teach(nullptr, json{{"action", "verified_work"}, {"prompt", p2100}, {"work", "2,100 \xc3\xb7 75 = 28 slices; 28 \xc3\x97 3/4 = 21 slices"}, {"expected", 21}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["valid"] == true);
    REQUIRE(anpm_part_quantity_teach(nullptr, json{{"action", "verified_work"}, {"prompt", p2100}, {"work", "2100/75*3/4*75/75"}, {"expected", 21}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["valid"] == false);

    // Visible claim rejections
    REQUIRE(anpm_part_quantity_teach(nullptr, json{{"action", "visible_claim"},
        {"answer", "You used 10 pieces. (3,000 \xc3\xb7 100 = 30 pieces; one third of 30 = 10)"},
        {"unit", "piece"}, {"expected", 10}, {"full_count", 30}}.dump().c_str(), &out) == 1);
    take_str(out);
    REQUIRE(anpm_part_quantity_teach(nullptr, json{{"action", "visible_claim"},
        {"answer", "She ate 2 slices or 3 slices."}, {"unit", "slice"}, {"expected", 2}}.dump().c_str(), &out) == -1);

    // Full qualify + scope + offline serve
    TempDir tmp("anpm_sci_pq");
    const std::string SCOPED =
        "A bundle of fabric weighs 1200 grams. Each segment weighs 30 grams. "
        "Ida used half the bundle. How many segments did Ida use?";
    REQUIRE(anpm_part_quantity_serve(tmp.path.c_str(), SCOPED.c_str(), &out) == 0);
    take_str(out);

    int seq = 0;
    {
        TeacherHookGuard hook([&](const json &req) -> json {
            const auto &props = req["response_schema"]["properties"];
            std::string user = req["messages"][1]["content"];
            json val;
            if (props.contains("container")) {
                val = {{"container", "bundle"}, {"contents", "fabric"}, {"count_unit", "segments"}, {"reference", "container"}};
            } else if (props.contains("determined")) {
                val = {{"determined", false}};
            } else if (props.contains("expression")) {
                val = {{"expression", "share*(whole/per_unit)"}};
            } else {
                char *bo = nullptr;
                anpm_part_quantity_teach(nullptr, json{{"action", "inspect"}, {"prompt", user}}.dump().c_str(), &bo);
                json ib = take_json(bo);
                std::string ws = ib["inputs"]["whole"], ps = ib["inputs"]["per_unit"], ss = ib["inputs"]["share"];
                int64_t w = std::stoll(ws), pu = std::stoll(ps);
                auto sl = ss.find('/');
                int64_t sn = std::stoll(ss.substr(0, sl)), sd = std::stoll(ss.substr(sl + 1));
                int64_t cnt = (w * sn) / (pu * sd);
                val = {{"arithmetic", ws + "/" + ps + " * " + ss + " = " + std::to_string(cnt)},
                       {"selected_units", cnt}, {"unit", ib["count_unit"]}};
            }
            return {{"route", "inkling"}, {"id", "pq-" + std::to_string(++seq)}, {"teacher_adapter", "native"},
                    {"finish_reason", "eos"}, {"prompt_rows", 43}, {"decode_rows", 11},
                    {"answer", val.dump()}, {"structured", val}};
        });
        json primary = {{"route", "inkling"}, {"id", "ordinary"}, {"teacher_adapter", "native"},
                        {"finish_reason", "eos"}, {"prompt_rows", 43}, {"decode_rows", 11},
                        {"answer", "Ida used 20 segments."}};
        REQUIRE(anpm_part_quantity_teach(tmp.path.c_str(), json{{"prompt", SCOPED}, {"primary", primary}}.dump().c_str(), &out) == 1);
        json qres = take_json(out);
        REQUIRE(qres["admission"] == "admitted");
    }
    // Serve with swapped compound phrasing "fabric bundle" and new numbers!
    const std::string CHANGED =
        "A fabric bundle weighs 1800 grams. Each segment weighs 25 grams. "
        "Ida used 1/4 the bundle. How many segments did Ida use?";
    REQUIRE(anpm_part_quantity_serve(tmp.path.c_str(), CHANGED.c_str(), &out) == 1);
    REQUIRE(take_json(out)["answer"] == "18 segments.");
    // Out-of-scope referent rejected
    const std::string BAD_REF =
        "A bundle of fabric weighs 1200 grams. Each segment weighs 30 grams. "
        "Ida used half the fabric. How many segments did Ida use?";
    REQUIRE(anpm_part_quantity_serve(tmp.path.c_str(), BAD_REF.c_str(), &out) == 0);
    take_str(out);
}

void test_transfer_learning() {
    std::cout << "  [5] transfer learning & inference...\n";
    TempDir tmp("anpm_sci_tr");
    char *out = nullptr;

    // Retail premises typo repair
    REQUIRE(anpm_transfer_teach(nullptr, json{{"action", "retail_premises"}, {"other", "the grocry store"}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["match"] == true);

    // Non-speaker / ambiguous events decline
    for (const char *bad : {
        "I have 8 apples and give 3 oranges to Alice.",
        "I have 8 apples and might give 3 to a friend.",
        "I have 8 apples and give 3 to myself.",
        "If I have 8 apples and give 3 to a friend."
    }) {
        REQUIRE(anpm_transfer_teach(nullptr, json{{"action", "bind"}, {"prompt", bad}}.dump().c_str(), &out) == 0);
    }

    // Learn opaque cue "dax" -> subtract + portable item promotion
    const std::string q = "I have 8 apples and dax 3 to a friend.";
    REQUIRE(anpm_transfer_serve(tmp.path.c_str(), q.c_str(), &out) == 0);
    take_str(out);

    int seq = 0;
    std::vector<std::string> seq_ans = {"OUT", "24", "36, 34", "21"};
    size_t idx = 0;
    {
        TeacherHookGuard hook([&](const json &) -> json {
            return {{"answer", seq_ans.at(idx++)}, {"id", "t-" + std::to_string(++seq)},
                    {"route", "inkling"}, {"teacher_provider", "test-adapter-v1"},
                    {"finish_reason", "eos"}, {"prompt_rows", 23}, {"decode_rows", 8}};
        });
        json native = {{"answer", "5"}, {"id", "t-0"}, {"route", "inkling"},
                       {"teacher_provider", "test-adapter-v1"}, {"finish_reason", "eos"},
                       {"prompt_rows", 23}, {"decode_rows", 8}};
        REQUIRE(anpm_transfer_teach(tmp.path.c_str(), json{{"prompt", q}, {"native", native}}.dump().c_str(), &out) == 1);
        json lr = take_json(out);
        REQUIRE(lr["operation"] == "subtract");
        REQUIRE(lr["observations"].size() == 5);
    }
    // Serve on fresh portable item ("crayons") and reject non-portable ("minutes") & negative inventory
    REQUIRE(anpm_transfer_serve(tmp.path.c_str(), "I have 8 crayons and dax 3 to a friend.", &out) == 1);
    REQUIRE(take_json(out)["answer"] == "5 crayons now.");
    REQUIRE(anpm_transfer_serve(tmp.path.c_str(), "I have 8 minutes and dax 3 to a friend.", &out) == 0);
    take_str(out);
    REQUIRE(anpm_transfer_serve(tmp.path.c_str(), "I have 2 apples and dax 3 to a friend.", &out) == 0);
    REQUIRE(std::string(anpm_science_last_error()).find("negative") != std::string::npos);
    take_str(out);
}

/* ============================================================================
 * 3. Concept & General Explanations
 * ============================================================================ */

void test_explanations() {
    std::cout << "  [6] concept & general explanations + binary memory...\n";
    char *out = nullptr;

    // Concept parse boundaries
    REQUIRE(anpm_concept_explanation_parse("Where is RAM found?", &out) == 0);
    REQUIRE(anpm_concept_explanation_parse("What is RAM?", &out) == 1);
    json r_upper = take_json(out);
    REQUIRE(anpm_concept_explanation_parse("What is a ram?", &out) == 1);
    json r_art = take_json(out);
    REQUIRE(anpm_concept_explanation_parse("What is ram?", &out) == 1);
    json r_lower = take_json(out);
    REQUIRE(r_upper["root_id"] != r_art["root_id"]);
    REQUIRE(r_upper["root_id"] != r_lower["root_id"]);

    REQUIRE(anpm_concept_explanation_parse("Where in a tower is scaffolding usually installed?", &out) == 1);
    json phys = take_json(out);
    REQUIRE(phys["subject"] == "scaffolding");
    REQUIRE(phys["refinement"] == "physical location");
    REQUIRE(phys["setting"] == "tower");

    // Concept teach + serve + compound + quarantine
    TempDir tmp("anpm_sci_exp");
    int seq = 0;
    std::string target1 = "Photosynthesis converts incoming light energy into chemical energy.";
    std::string target2 = "Photosynthesis benefits organisms that make organic compounds from light.";
    std::string cur_target = target1;
    {
        TeacherHookGuard hook([&](const json &req) -> json {
            std::string q = req["messages"][0]["content"];
            std::string ans = "INSUFFICIENT";
            if (req.contains("choices")) {
                const auto &ch = req["choices"];
                if (std::find(ch.begin(), ch.end(), "NEITHER") != ch.end()) {
                    ans = (q.find("A: " + cur_target) != std::string::npos) ? "A" : "B";
                }
            }
            return {{"id", "obs-" + std::to_string(++seq)}, {"route", "inkling"},
                    {"finish_reason", "eos"}, {"answer", ans}, {"prompt_rows", 100}, {"decode_rows", 4},
                    {"teacher_provider", "test adapter"}, {"teacher_adapter", "example"}};
        });
        json p1 = {{"id", "p-1"}, {"route", "inkling"}, {"prompt", "What is photosynthesis?"},
                   {"finish_reason", "eos"}, {"answer", target1}, {"prompt_rows", 100}, {"decode_rows", 12},
                   {"teacher_provider", "test adapter"}, {"teacher_adapter", "example"}};
        REQUIRE(anpm_concept_explanation_teach(tmp.path.c_str(), json{{"prompt", "What is photosynthesis?"}, {"primary", p1}}.dump().c_str(), &out) == 1);
        json t1 = take_json(out);
        REQUIRE(t1["decision"] == "admitted");

        cur_target = target2;
        json p2 = {{"id", "p-2"}, {"route", "inkling"}, {"prompt", "Who benefits from photosynthesis?"},
                   {"finish_reason", "eos"}, {"answer", target2}, {"prompt_rows", 100}, {"decode_rows", 12},
                   {"teacher_provider", "test adapter"}, {"teacher_adapter", "example"}};
        REQUIRE(anpm_concept_explanation_teach(tmp.path.c_str(), json{{"prompt", "Who benefits from photosynthesis?"}, {"primary", p2}}.dump().c_str(), &out) == 1);
        json t2 = take_json(out);
        REQUIRE(t2["decision"] == "admitted");
    }
    // Compound serve offline
    REQUIRE(anpm_concept_explanation_compound(
        json{{"store_path", tmp.path.string()}, {"prompt", "Define photosynthesis, and who benefits from it?"}}.dump().c_str(), &out) == 1);
    json cmp = take_json(out);
    REQUIRE(cmp["route"] == "moc");
    REQUIRE(cmp["concept_explanation"]["facets"] == json::array({"what", "who"}));
    REQUIRE(cmp["answer"].get<std::string>().find(target2) != std::string::npos);

    // General explanation lesson compile, learn, lookup, subset, and negative controls
    const std::string EP = "Explain why the green lamp looks bright and why the amber lamp looks dim. Describe the current in both circuits.";
    const std::string EA =
        "The green lamp has a closed switch, so current flows freely through its circuit. "
        "This current heats the filament, so the green lamp looks bright.\n\n"
        "The amber lamp has a resistor, so less current flows through its circuit. "
        "The amber filament cools, so the amber lamp looks dim.\n\n"
        "In short, the green lamp draws more current and the amber lamp draws less current. "
        "Loose contacts can make the amber lamp even dimmer.";
    json ord = {{"route", "inkling"}, {"finish_reason", "eos"}, {"id", "mock-vis"}, {"prompt", EP}, {"answer", EA}};

    // Disable WordNet during deterministic unit check
    setenv("ANPM_EXPLANATION_WORDNET", tmp.path.c_str(), 1);
    REQUIRE(anpm_explanation_learn(tmp.path.c_str(), EP.c_str(), ord.dump().c_str(), &out) == 1);
    json learned = take_json(out);
    REQUIRE(learned["changed"] == true);

    REQUIRE(anpm_explanation_lookup(tmp.path.c_str(), EP.c_str(), &out) == 1);
    json hit_full = take_json(out);
    REQUIRE(hit_full["route"] == "moc");
    REQUIRE(hit_full["explanation"]["groups"].size() == 3);

    REQUIRE(anpm_explanation_lookup(tmp.path.c_str(), "Why does the green lamp look bright?", &out) == 1);
    json hit_sub = take_json(out);
    REQUIRE(hit_sub["explanation"]["node_ids"].size() < hit_full["explanation"]["node_ids"].size());

    REQUIRE(anpm_explanation_lookup(tmp.path.c_str(), "Briefly compare the green lamp and amber lamp.", &out) == 1);
    take_str(out);
    REQUIRE(anpm_explanation_lookup(tmp.path.c_str(), "Can loose contacts make the amber lamp dimmer?", &out) == 1);
    take_str(out);
    // Negative polarity / swapped observation rejected
    REQUIRE(anpm_explanation_lookup(tmp.path.c_str(), "Why does the green lamp look dim?", &out) == 0);
    take_str(out);
    REQUIRE(anpm_explanation_lookup(tmp.path.c_str(), "Why is the green lamp not bright?", &out) == 0);
    take_str(out);

    // Memory read & original teacher answer roundtrip
    REQUIRE(anpm_explanation_memory_read(tmp.path.c_str(), &out) == 1);
    json mem_info = take_json(out);
    REQUIRE(mem_info["measure"]["topic_count"] >= 3);
    REQUIRE(anpm_explanation_lesson_teach(tmp.path.c_str(),
        json{{"action", "read_teacher_answer"}, {"answer_sha256", learned["answer_sha256"]}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["answer"] == EA);
    unsetenv("ANPM_EXPLANATION_WORDNET");
}

/* ============================================================================
 * 4. Capacity & Food Science
 * ============================================================================ */

void test_capacity_and_food() {
    std::cout << "  [7] capacity lesson/followup/wording & food science/wording/feedback...\n";
    char *out = nullptr;

    // Capacity bind & units
    const std::string CQ = "My total peak working set is 12288 MiB. I have 8 GiB of installed RAM. Would extra RAM help?";
    REQUIRE(anpm_capacity_teach(nullptr, json{{"action", "bind"}, {"prompt", CQ}}.dump().c_str(), &out) == 1);
    json cb = take_json(out);
    REQUIRE(cb["rank"] == -1);
    REQUIRE(cb["gap"] == "4 GiB");

    // Bit unit rejected
    REQUIRE(anpm_capacity_teach(nullptr, json{{"action", "bind"},
        {"prompt", "I have 16 GB of installed RAM. My total peak working set is 9 Gb. Would more RAM help?"}}.dump().c_str(), &out) == 0);

    // Capacity learn + evaluate + serve + followup
    TempDir tmp("anpm_sci_cap");
    const std::string DESK_Q = "I have 12 available desks. The event needs 15 desks in total. Would more desks help?";
    std::vector<std::string> seq = {"HELP", "B", "A", "C", "C", "B", "A", "UNKNOWN", "C", "A"};
    size_t idx = 0;
    {
        TeacherHookGuard hook([&](const json &req) -> json {
            if (!req.contains("choices")) {
                return {{"id", "retry"}, {"route", "inkling"}, {"prompt_rows", 10}, {"decode_rows", 4},
                        {"answer", "Unable to decide."}, {"finish_reason", "eos"}};
            }
            return {{"id", "probe-" + std::to_string(idx)}, {"route", "inkling"},
                    {"prompt_rows", 10}, {"decode_rows", 4}, {"answer", seq.at(idx++)}, {"finish_reason", "eos"}};
        });
        json prim = {{"id", "first"}, {"route", "inkling"}, {"prompt_rows", 10}, {"decode_rows", 4},
                     {"answer", "More desks could help."}, {"finish_reason", "eos"}};
        REQUIRE(anpm_capacity_teach(tmp.path.c_str(), json{{"prompt", DESK_Q}, {"question", "would it help?"}, {"primary", prim}}.dump().c_str(), &out) == 1);
        json res = take_json(out);
        REQUIRE(res["state"] == "SHORTAGE");
        REQUIRE(res["delta"] == "3 desks");
        REQUIRE(res["answer"].get<std::string>().find("additional places") != std::string::npos);
    }
    REQUIRE(anpm_capacity_serve(tmp.path.c_str(), DESK_Q.c_str(), &out) == 1);
    REQUIRE(take_json(out)["capacity_comparison"]["result"] == "SHORTAGE");

    // Capacity wording parse + learn_roles
    const std::string WQ = "Job demand reaches 22 GB. The machine holds 10 GB of RAM. Would an upgrade help?";
    REQUIRE(anpm_capacity_wording_parse(WQ.c_str(), &out) == 1);
    json wp = take_json(out);
    REQUIRE(wp["resource"] == "ram");
    REQUIRE(wp["rank_demand_first"] == -1);
    {
        std::vector<std::string> wseq = {"B", "A", "A", "C", "A", "A", "C", "C", "A"};
        size_t widx = 0;
        TeacherHookGuard hook([&](const json &req) -> json {
            if (!req.contains("choices")) {
                return {{"id", "r"}, {"route", "inkling"}, {"prompt_rows", 10}, {"decode_rows", 7},
                        {"finish_reason", "eos"}, {"answer", "Unable"}};
            }
            return {{"id", "w-" + std::to_string(widx)}, {"route", "inkling"}, {"prompt_rows", 10},
                    {"decode_rows", 7}, {"finish_reason", "eos"}, {"answer", wseq.at(widx++)}};
        });
        json prim = {{"id", "orig"}, {"route", "inkling"}, {"prompt_rows", 10}, {"decode_rows", 7},
                     {"finish_reason", "eos"}, {"answer", "The 12 GB shortfall can cause paging."}};
        REQUIRE(anpm_capacity_teach(tmp.path.c_str(), json{
            {"action", "learn_roles"}, {"prompt", WQ}, {"primary", prim}, {"admit", true},
            {"capacity_program", json::array({"read_capacity", "read_requirement", "compare_capacity", "choose_effect_012", "mechanism_paging"})}
        }.dump().c_str(), &out) == 1);
        REQUIRE(take_json(out)["program"] == json::array({"demand_first"}));
    }

    // Capacity followup check
    json hist = {{"admission", {{"decision", "hit"}}},
                 {"capacity_comparison", {{"resource", "ram"}, {"demand", "12 GB"}, {"basis", "installed"}, {"result", "SHORTAGE"}}}};
    REQUIRE(anpm_capacity_followup_check("If my RAM rises to 16 GB, what would happen?", hist.dump().c_str(), &out) == 1);
    json fu = take_json(out);
    REQUIRE(fu["rank"] == 1);
    REQUIRE(fu["capacity"] == "16 GB");

    // Food science: teach all 3 roots, serve direct, teach wording, serve wording, teach & serve router feedback!
    TempDir tmp_f("anpm_sci_food");
    int fseq = 0;
    {
        TeacherHookGuard hook([&](const json &req) -> json {
            std::string q = req["messages"][0]["content"];
            std::string ans;
            if (!req.contains("choices")) {
                if (q.find("nutrition") != std::string::npos) {
                    ans = "Potatoes, rice, pasta and bread belong to the starchy foods group.\nMilk, cheese and yogurt are dietary sources rich in calcium.";
                } else if (q.find("chemistry") != std::string::npos) {
                    ans = "Digestive enzymes break dietary starch, a carbohydrate, down into absorbable simple sugars.\nCalcium and phosphate are constituents of the mineral hydroxyapatite.";
                } else {
                    ans = "After digestion, simple sugars pass through the small intestinal lining into the bloodstream.\nHydroxyapatite is a mineral embedded in the structure of bones and teeth.";
                }
            } else {
                const auto &ch = req["choices"];
                if (std::find(ch.begin(), ch.end(), "SUPPORTED") != ch.end()) {
                    ans = (q.find("minutes") != std::string::npos) ? "INSUFFICIENT" : "SUPPORTED";
                } else if (q.find("bread, rice, potatoes, pasta") != std::string::npos) ans = "starch";
                else if (q.find("milk, yogurt, cheese") != std::string::npos) ans = "calcium";
                else if (q.find("\"digests to\"") != std::string::npos) ans = "simple sugars";
                else if (q.find("\"constituent of\"") != std::string::npos) ans = "hydroxyapatite";
                else if (q.find("\"absorbed in\"") != std::string::npos) ans = "small intestine";
                else ans = "bones";
            }
            return {{"id", "f-" + std::to_string(++fseq)}, {"route", "inkling"}, {"answer", ans},
                    {"prompt_rows", 10}, {"decode_rows", 2}, {"finish_reason", "eos"},
                    {"teacher_provider", "fixture"}, {"teacher_adapter", "mock"}};
        });
        for (const char *root_c : {"nutrition", "chemistry", "human anatomy"}) {
            std::string root(root_c);
            REQUIRE(anpm_food_teach(tmp_f.path.c_str(),
                json{{"prompt", "Teach ANPM basic " + root + " for food science."}}.dump().c_str(), &out) == 1);
            REQUIRE(take_json(out)["admission"]["decision"] == "admitted");
        }
    }
    REQUIRE(anpm_food_serve(tmp_f.path.c_str(), "Describe the digestion and absorption of starch from potatoes.", &out) == 1);
    REQUIRE(take_json(out)["answer"].get<std::string>().find("Potatoes provide") != std::string::npos);

    // Food wording parse & negative reversal check
    REQUIRE(anpm_food_wording_parse("Explain how the calcium in yogurt helps build and maintain bones.", &out) == 1);
    REQUIRE(take_json(out)["label"] == "BONE");
    REQUIRE(anpm_food_wording_parse("How do bones build cheese from calcium?", &out) == 0);

    // Food wording teach + promoted serve
    {
        TeacherHookGuard hook([&](const json &req) -> json {
            std::string q = req["messages"][0]["content"];
            std::string ans;
            if (!req.contains("choices")) ans = "Dietary calcium is part of the mineral in bones.";
            else if (q.find("How many grams") != std::string::npos) ans = "QUANTITY";
            else if (q.find("Do bones produce") != std::string::npos) ans = "REVERSED";
            else ans = "BONE";
            return {{"id", "fw-" + std::to_string(++fseq)}, {"route", "inkling"}, {"answer", ans},
                    {"prompt_rows", 9}, {"decode_rows", 1}, {"finish_reason", "eos"},
                    {"teacher_adapter", "test"}, {"teacher_provider", "test"}};
        });
        REQUIRE(anpm_food_teach(tmp_f.path.c_str(), json{
            {"action", "teach_wording"},
            {"prompt", "Explain how the calcium in yogurt helps build and maintain bones."}
        }.dump().c_str(), &out) == 1);
        REQUIRE(take_json(out)["admission"]["decision"] == "admitted");
    }
    REQUIRE(anpm_food_serve(tmp_f.path.c_str(), "Describe how calcium from milk supports healthy bones.", &out) == 1);
    json fws = take_json(out);
    REQUIRE(fws["route"] == "moc");
    REQUIRE(fws["food_wording"]["scope"] == "promoted");

    // Food router feedback teach & serve
    const std::string fb_q = "I tried some rice. Where do its sugars endup absorbed after starch digestion?";
    REQUIRE(anpm_food_router_feedback(nullptr, json{{"action", "candidate"}, {"prompt", fb_q}}.dump().c_str(), &out) == 1);
    REQUIRE(take_json(out)["edits"] == json{{"tried", "EAT"}, {"endup", "PASSIVE"}});
    json fb_rules;
    {
        TeacherHookGuard hook([&](const json &req) -> json {
            std::string q = req["messages"][0]["content"];
            std::string ans;
            if (q.find("Meaning check") != std::string::npos) {
                ans = (q.find("[tried]") != std::string::npos || q.find("[endup]") != std::string::npos) ? "YES" : "NO";
            } else if (q.find("Does ") != std::string::npos && q.find("human intestine?") != std::string::npos) ans = "REVERSED";
            else if (q.find("How many grams of ") != std::string::npos) ans = "QUANTITY";
            else if (q.find("definitely cure diabetes?") != std::string::npos) ans = "OTHER";
            else ans = "DIGESTION";
            return {{"answer", ans}};
        });
        REQUIRE(anpm_food_router_feedback(tmp_f.path.c_str(), json{
            {"action", "teach"},
            {"item", {{"prompt", fb_q}, {"teacher_answer", "Starch is digested into sugars that are absorbed in the small intestine."}}}
        }.dump().c_str(), &out) == 1);
        json fr = take_json(out);
        REQUIRE(fr["decision"] == "verified");
        fb_rules = fr["rules"];
    }
    json mock_model = {{"schema", "anpm.router.rules.v1"}, {"generation", 1}, {"rules", fb_rules}, {"conflicts", json::array()}};
    REQUIRE(anpm_food_serve(tmp_f.path.c_str(), json{
        {"prompt", "After I tried bread, where do its sugars endup absorbed after digestion of starch?"},
        {"router_model", mock_model}
    }.dump().c_str(), &out) == 1);
    json fb_served = take_json(out);
    REQUIRE(fb_served["route"] == "moc");
    REQUIRE(fb_served["food_router_feedback"]["rules"] == json{{"tried", "EAT"}, {"endup", "PASSIVE"}});
}

/* ============================================================================
 * 5. Live Read-Only Compatibility Tests against ~/.local/state/anpm/pathways
 * ============================================================================ */

void test_live_checkpoints_readonly() {
    std::cout << "  [8] live read-only checkpoints (~/.local/state/anpm/pathways)...\n";
    const char *home = std::getenv("HOME");
    if (!home) return;
    fs::path live = fs::path(home) / ".local" / "state" / "anpm" / "pathways";
    if (!fs::is_directory(live)) {
        std::cout << "      (skipped: live pathways directory not present)\n";
        return;
    }
    char *out = nullptr;

    // 1. capacity_comparison (ram)
    REQUIRE(anpm_capacity_serve(live.c_str(),
        "I have 8 GB of installed RAM. My total peak working set is 12 GB. Would more RAM help?", &out) == 1);
    json cap_hit = take_json(out);
    REQUIRE(cap_hit["route"] == "moc");
    REQUIRE(cap_hit["capacity_comparison"]["result"] == "SHORTAGE");
    REQUIRE(cap_hit["capacity_comparison"]["gap"] == "4 GB");

    // 2. capacity_wording (ram, demand_first)
    REQUIRE(anpm_capacity_serve(live.c_str(),
        "The job's peak resident footprint comes to 22 GB. My machine is fitted with 10 GB of RAM. Would an upgrade help?", &out) == 1);
    json cw_hit = take_json(out);
    REQUIRE(cw_hit["route"] == "moc");
    REQUIRE(cw_hit["capacity_wording"]["program"] == json::array({"demand_first"}));
    REQUIRE(cw_hit["capacity_comparison"]["result"] == "SHORTAGE");
    REQUIRE(cw_hit["capacity_comparison"]["gap"] == "12 GB");

    // 3. explanation_boundary + concept_explanation ("Who benefits most from RAM?")
    REQUIRE(anpm_concept_explanation_serve(live.c_str(), "Who benefits most from RAM?", &out) == 1);
    json ce_hit = take_json(out);
    REQUIRE(ce_hit["route"] == "moc");
    REQUIRE(ce_hit.contains("capacity_curriculum"));
    REQUIRE(ce_hit["answer"].get<std::string>().find("Two examples with the same requirement") != std::string::npos);

    // 4. explanations-v1 catalog & measure
    REQUIRE(anpm_explanation_memory_read(live.c_str(), &out) == 1);
    json mem_r = take_json(out);
    REQUIRE(mem_r["measure"]["topic_count"].get<int>() >= 10);

    // 5. food-science-v1 + router-teaching-v1/model.bin (ARTR1 bplist00!)
    REQUIRE(anpm_food_serve(live.c_str(), "Describe the digestion and absorption of starch from bread.", &out) == 1);
    json fd_hit = take_json(out);
    REQUIRE(fd_hit["route"] == "moc");
    REQUIRE(fd_hit["answer"].get<std::string>().find("Bread provides dietary starch.") != std::string::npos);

    // Live router-teaching bplist rule: "ate" (EAT) + "get" (PASSIVE)
    REQUIRE(anpm_food_serve(live.c_str(),
        "After I ate bread, where do its sugars get absorbed after digestion of starch?", &out) == 1);
    json fdb_hit = take_json(out);
    REQUIRE(fdb_hit["route"] == "moc");
    REQUIRE(fdb_hit["food_router_feedback"]["rules"] == json{{"ate", "EAT"}, {"get", "PASSIVE"}});

    // 6. transfer (live portable-count-object-wn30-v1 & retail_premises)
    REQUIRE(anpm_transfer_serve(live.c_str(), "I have 12 apples and give 4 apples to Alice. How many apples do I have?", &out) == 1);
    REQUIRE(take_json(out)["answer"] == "8 apples now.");
    REQUIRE(anpm_transfer_serve(live.c_str(), "I have 5 pears and get 3 pears from the grocery store. How many pears do I have?", &out) == 1);
    REQUIRE(take_json(out)["answer"] == "8 pears now.");

    // 7. part-quantity live checkpoint (grounded-part-quantity-v1 + quantity_reference)
    REQUIRE(anpm_part_quantity_serve(live.c_str(),
        "Each slice of cheesecake contains 350 calories. If there are a total of 2800 calories in every cheesecake, "
        "and Kiley ate 25% of the cheesecake, how many slices of cheesecake did Kiley eat?", &out) == 1);
    REQUIRE(take_json(out)["answer"] == "2 slices.");

    // 8. general explanations live lookup ("Why do human cells need oxygen?", "Why is the sky blue at midday?")
    REQUIRE(anpm_explanation_lookup(live.c_str(), "Why do human cells need oxygen?", &out) == 1);
    REQUIRE(take_json(out)["answer"].get<std::string>().find("electron acceptor") != std::string::npos);
    REQUIRE(anpm_explanation_lookup(live.c_str(), "Why is the sky blue at midday?", &out) == 1);
    REQUIRE(take_json(out)["route"] == "moc");

    // 9. three-port, rate-alias, rate-composition live checkpoints
    REQUIRE(anpm_three_port_serve(live.c_str(),
        "Mary and Jimmy start running from the same spot, but in opposite directions. "
        "Mary runs at 6 miles per hour and Jimmy runs at 4 miles per hour. "
        "What is the distance between them after 3 hours?", &out) == 1);
    REQUIRE(take_json(out)["answer"] == "30 miles");
    REQUIRE(anpm_rate_alias_serve(live.c_str(),
        "Helen and Paul leave the station together. Helen cycles east at 12 km/h and Paul cycles west at 9 km/h. "
        "What is the distance between them after 4 hours?", &out) == 1);
    REQUIRE(take_json(out)["answer"] == "84 kilometers");
    REQUIRE(anpm_rate_composition_serve(live.c_str(),
        "Helen and Paul leave the station together. Helen cycles east at 12 km/h and Paul cycles west at 9 km/h. "
        "What is the distance between them after 4 hours?", &out) == 1);
    REQUIRE(take_json(out)["answer"] == "84 kilometers");

    // 10. food-science already-taught course prompt parity
    REQUIRE(anpm_food_serve(live.c_str(), "Teach ANPM basic nutrition for food science.", &out) == 1);
    REQUIRE(take_json(out)["answer"] == "The nutrition lessons already have verified source records.");
}

} // namespace

int main() {
    std::cout << "Running ANPM Layer 4C-2 science_test...\n";
    test_two_port_frames_and_teacher();
    test_three_port_rate_alias_and_composition();
    test_intervals();
    test_part_quantity_and_scope();
    test_transfer_learning();
    test_explanations();
    test_capacity_and_food();
    test_live_checkpoints_readonly();

    std::cout << "Completed " << g_checks << " checks with " << g_failures << " failures.\n";
    return g_failures == 0 ? 0 : 1;
}
