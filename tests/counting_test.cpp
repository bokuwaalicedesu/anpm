#include "anpm/counting.h"
#include "anpm/graph_codec.h"
#include "anpm/store.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unistd.h>
#include <vector>

namespace fs = std::filesystem;
using json = nlohmann::json;

namespace {

int g_passed = 0;
int g_failed = 0;

void record_failure(const char *file, int line, const char *expr, const std::string &msg = "") {
    ++g_failed;
    std::cerr << "[FAIL] " << file << ":" << line << ": " << expr;
    if (!msg.empty()) std::cerr << " (" << msg << ")";
    std::cerr << "\n";
}

#define REQUIRE(cond)                                                \
    do {                                                             \
        if (cond) {                                                  \
            ++g_passed;                                              \
        } else {                                                     \
            record_failure(__FILE__, __LINE__, #cond);               \
            return;                                                  \
        }                                                            \
    } while (0)

#define REQUIRE_MSG(cond, msg)                                       \
    do {                                                             \
        if (cond) {                                                  \
            ++g_passed;                                              \
        } else {                                                     \
            record_failure(__FILE__, __LINE__, #cond, (msg));        \
            return;                                                  \
        }                                                            \
    } while (0)

struct TempDir {
    fs::path path;
    explicit TempDir(const std::string &tag) {
        static int seq = 0;
        std::string name = "anpm_counting_test_" + tag + "_" + std::to_string(::getpid()) + "_" +
                           std::to_string(++seq);
        path = fs::temp_directory_path() / name;
        fs::remove_all(path);
        fs::create_directories(path);
    }
    ~TempDir() {
        std::error_code ec;
        fs::remove_all(path, ec);
    }
    std::string str() const { return path.string(); }
};

struct JsonOut {
    char *raw = nullptr;
    ~JsonOut() {
        if (raw) anpm_counting_free(raw);
    }
    json parse() const {
        if (!raw) throw std::runtime_error("null json_out");
        return json::parse(raw);
    }
    void reset() {
        if (raw) {
            anpm_counting_free(raw);
            raw = nullptr;
        }
    }
};

char *heap_dup(const std::string &s) {
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    if (p) std::memcpy(p, s.c_str(), s.size() + 1);
    return p;
}

void store_admit_raw(const std::string &store_path, const json &contract, const json &program,
                     const json &provenance, const json *graph = nullptr) {
    anpm_store *st = anpm_store_open(store_path.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    if (!st) throw std::runtime_error(std::string("anpm_store_open failed: ") + anpm_store_last_error());
    std::string cj = contract.dump(-1, ' ', true);
    std::string pj = program.dump(-1, ' ', true);
    std::string prj = provenance.dump(-1, ' ', true);
    std::string gj = graph ? graph->dump(-1, ' ', true) : "";
    char *cid = nullptr;
    int rc = anpm_store_admit(st, cj.c_str(), pj.c_str(), prj.c_str(),
                              graph ? gj.c_str() : nullptr, &cid);
    if (cid) anpm_store_free(cid);
    anpm_store_close(st);
    if (rc < 0) {
        throw std::runtime_error(std::string("anpm_store_admit failed: ") + anpm_store_last_error());
    }
}

json store_lookup_raw(const std::string &store_path, const json &contract) {
    anpm_store *st = anpm_store_open(store_path.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    if (!st) throw std::runtime_error("anpm_store_open failed");
    std::string cj = contract.dump(-1, ' ', true);
    char *out = nullptr;
    int rc = anpm_store_lookup_execution(st, cj.c_str(), &out);
    anpm_store_close(st);
    if (rc <= 0 || !out) {
        if (out) anpm_store_free(out);
        return nullptr;
    }
    json j = json::parse(out);
    anpm_store_free(out);
    return j;
}

void admit_repeated_choices_graph(const std::string &store_path) {
    json contract = {{"domain", "basic_math"},
                     {"operation", "count_ordered_independent_choices"},
                     {"policy", "nonempty-positions-with-replacement-v1"}};
    json g = {{"schema", "anpm.grounded-dag.v1"},
              {"nodes",
               json::array({{{"op", "choices_per_position"}, {"inputs", json::array()}},
                            {{"op", "ordered_position_count"}, {"inputs", json::array()}},
                            {{"op", "integer_power"}, {"inputs", json::array({0, 1})}}})},
              {"output", 2}};
    json prog = json::array({"choices_per_position", "ordered_position_count", "integer_power"});
    json prov = {{"teacher_request_id", "source"},
                 {"proof", "enumerated"},
                 {"teacher_equation", "c**s"},
                 {"teacher_answer_sha256", std::string(64, '0')}};
    store_admit_raw(store_path, contract, prog, prov, &g);
}

std::string replace_first(std::string s, const std::string &from, const std::string &to) {
    size_t pos = s.find(from);
    if (pos != std::string::npos) s.replace(pos, from.size(), to);
    return s;
}

json get_number_spans(const std::string &prompt) {
    JsonOut out;
    json req = {{"action", "number_spans"}, {"prompt", prompt}};
    int rc = anpm_count_scope_parse(nullptr, req.dump().c_str(), &out.raw);
    if (rc != 1) throw std::runtime_error("number_spans failed");
    return out.parse();
}

json make_scope_fixture(const std::string &prompt, const std::string &choice_noun,
                        const std::string &slot_noun, const std::string &objective, int c, int s,
                        bool qual = true, const std::string &group = "fixture") {
    json ns = get_number_spans(prompt);
    json cs = ns.at(0), ss = ns.at(1);
    return {
        {"prompt", prompt},
        {"qualified", qual},
        {"source_group", group},
        {"label_id", group},
        {"solve_id", group + "-verified"},
        {"names",
         {{"choices_noun", choice_noun}, {"slots_noun", slot_noun}, {"outcomes_noun", objective}}},
        {"spans", {{"choices", cs}, {"slots", ss}}},
        {"fixed", {{"choices", false}, {"slots", false}}},
        {"annotation",
         {{"choices", c},
          {"slots", s},
          {"choices_span", cs.at("text")},
          {"slots_span", ss.at("text")},
          {"ordered", true},
          {"filled", true},
          {"independent_reuse", qual},
          {"total_count", true},
          {"ordered_evidence", "Order matters"},
          {"filled_evidence", "Occupy all places"},
          {"independent_reuse_evidence", qual ? "Reuse is free" : "Reuse is forbidden"},
          {"total_count_evidence", "How many records"}}}};
}

json make_native_resp(const std::string &prompt, const std::string &text,
                      const std::string &stop = "eos") {
    return {{"id", "test-" + prompt},
            {"route", "inkling"},
            {"finish_reason", stop},
            {"prompt_rows", 4},
            {"decode_rows", 7},
            {"answer", text},
            {"engine_timings", json::object()}};
}

/* ============================================================================
 * 1. test_count_correspondence.py
 * ============================================================================ */
void test_correspondence() {
    std::cout << "Running test_correspondence...\n";
    TempDir tmp("corr");
    std::string q = "A form has two places. Every wheel gets one of six settings. How many forms?";
    json ns = get_number_spans(q);
    json slot;
    for (const auto &n : ns) {
        if (n.at("value").get<int>() == 6) {
            slot = n;
            break;
        }
    }
    REQUIRE(slot.is_object());

    JsonOut out;
    json creq = {{"action", "contract"}, {"prompt", q}, {"slot", slot}};
    REQUIRE(anpm_count_correspondence_check(nullptr, creq.dump().c_str(), nullptr, nullptr, &out.raw) == 1);
    json contract = out.parse();
    out.reset();

    store_admit_raw(tmp.str(), contract,
                    json::array({"count-port-correspondence.v1", "2", "wheels", "places",
                                 "Does each wheel set one place?"}),
                    {{"teacher_request_id", "test"}, {"proof", "fixture"}});

    REQUIRE(anpm_count_correspondence_check(tmp.str().c_str(), q.c_str(), nullptr, nullptr, &out.raw) == 1);
    json bound = out.parse();
    out.reset();
    REQUIRE(bound.at("choices").get<int>() == 6);
    REQUIRE(bound.at("slots").get<int>() == 2);

    std::string q8 = replace_first(q, "six", "eight");
    REQUIRE(anpm_count_correspondence_check(tmp.str().c_str(), q8.c_str(), nullptr, nullptr, &out.raw) == 1);
    REQUIRE(out.parse().at("choices").get<int>() == 8);
    out.reset();

    REQUIRE(anpm_count_correspondence_check(tmp.str().c_str(), replace_first(q, "two", "eight").c_str(),
                                            nullptr, nullptr, &out.raw) == 0);
    REQUIRE(anpm_count_correspondence_check(tmp.str().c_str(), replace_first(q, "wheel", "button").c_str(),
                                            nullptr, nullptr, &out.raw) == 0);

    json pending = {{"source", q}, {"binding", bound}};
    REQUIRE(anpm_count_clarification_resolve_reply(pending.dump().c_str(), "yes", &out.raw) == 1);
    json r_yes = out.parse();
    out.reset();
    REQUIRE(r_yes.at("handoff").at("confirmed").get<bool>() == true);

    REQUIRE(anpm_count_clarification_resolve_reply(pending.dump().c_str(), "no", &out.raw) == 1);
    json r_no = out.parse();
    out.reset();
    REQUIRE(r_no.at("handoff").at("confirmed").get<bool>() == false);

    REQUIRE(anpm_count_clarification_resolve_reply(pending.dump().c_str(), "yes, but one is optional",
                                                   &out.raw) == 0);
    REQUIRE(anpm_count_clarification_resolve_reply("null", "yes", &out.raw) == 0);

    // Also test correspondence serve & numerical_handoff with confirmed=true/false
    admit_repeated_choices_graph(tmp.str());
    REQUIRE(anpm_count_clarification_serve(tmp.str().c_str(), q.c_str(), &out.raw) == 1);
    json served = out.parse();
    out.reset();
    REQUIRE(served.at("variant").get<std::string>() == "learned_count_clarification");
    REQUIRE(served.at("decode_rows").get<int>() == 0);

    json ho_req_yes = {{"prompt", r_yes.at("resolved")}, {"selected", r_yes.at("handoff")}};
    REQUIRE(anpm_count_numerical_handoff(tmp.str().c_str(), ho_req_yes.dump().c_str(), &out.raw) == 1);
    REQUIRE(out.parse().at("answer").get<std::string>() == "36");
    out.reset();

    json ho_req_no = {{"prompt", r_no.at("resolved")}, {"selected", r_no.at("handoff")}};
    REQUIRE(anpm_count_numerical_handoff(tmp.str().c_str(), ho_req_no.dump().c_str(), &out.raw) == 1);
    REQUIRE(out.parse().at("variant").get<std::string>() == "unbound_count_positions");
    out.reset();
}

/* ============================================================================
 * 2. test_count_credentials.py
 * ============================================================================ */
void test_credentials() {
    std::cout << "Running test_credentials...\n";
    json model = {
        {"types", {{"password", {{"plural", "passwords"}}}}},
        {"notation", json::array({"braces", "brackets"})},
        {"sets", {{"binary digits", {{"members", json::array({"0", "1"})}}}}},
        {"ranges", {{"to", json::array()}, {"through", json::array()}}},
        {"slots",
         {{"elem", json::array({"character", "symbol"})},
          {"pos", json::array({"position", "slot"})},
          {"allow", json::array({"allowed", "permitted"})},
          {"repeat_noun", json::array({"repetition"})},
          {"make", json::array({"make"})},
          {"total", json::array({"how many"})}}},
        {"marks", json::array({"digit", "digits"})}};

    auto read_cred = [&](const std::string &prompt, json &out_j) -> int {
        JsonOut out;
        json req = {{"action", "read"}, {"model", model}, {"prompt", prompt}};
        int rc = anpm_count_code_domain_eval(nullptr, req.dump().c_str(), nullptr, nullptr, &out.raw);
        if (rc == 1) out_j = out.parse();
        return rc;
    };

    // 1. alphabet supplies a population
    std::string query =
        "How many four-character passwords are possible using {A, B, C} with repetition allowed?";
    json res;
    REQUIRE(read_cred(query, res) == 1);
    REQUIRE(res.at("choices").get<int>() == 3);
    REQUIRE(res.at("slots").get<int>() == 4);
    json span = res.at("evidence").at("choices");
    int st = span.at("start").get<int>(), en = span.at("end").get<int>();
    REQUIRE(query.substr(static_cast<size_t>(st), static_cast<size_t>(en - st)) == "{A, B, C}");

    // 2. deny uncertain, restricted, or different task
    std::string base = "How many 3-digit passwords are possible using {2, 4}";
    for (const char *ending : {" if passwords may repeat?",
                               " if no digits may repeat?",
                               " if digits may repeat only on Tuesday?",
                               " with repetition allowed? Give one example.",
                               " if it is undecided whether digits may repeat?",
                               " if digits may repeat and the last digit must be 2?"}) {
        REQUIRE_MSG(read_cred(base + ending, res) == 0, std::string("ending=") + ending);
    }

    // 3. code name does not resolve leading zero
    std::string q = "How many 3-digit passwords are possible using binary digits with repetition allowed";
    REQUIRE(read_cred(q + "?", res) == 0);
    REQUIRE(read_cred(q + " and a leading zero is allowed?", res) == 1);
    REQUIRE(res.at("choices").get<int>() == 2);
    REQUIRE(res.at("slots").get<int>() == 3);
    REQUIRE(read_cred(q + " and a leading zero is forbidden?", res) == 0);

    // 4. range requires signed meaning
    auto set_pop = [&](const std::string &p, const json &know, json &out_j) -> int {
        JsonOut out;
        json req = {{"action", "set_population"}, {"prompt", p}, {"knowledge", know}};
        int rc = anpm_count_code_domain_eval(nullptr, req.dump().c_str(), nullptr, nullptr, &out.raw);
        if (rc == 1) out_j = out.parse();
        return rc;
    };
    REQUIRE(set_pop("2 to 8", {{"ranges", {{"to", json::array()}}}}, res) == 0);
    REQUIRE(set_pop("2 through 8", {{"ranges", json::object()}}, res) == 0);
    REQUIRE(set_pop("2 through 8", {{"ranges", {{"through", json::array()}}}}, res) == 1);
    REQUIRE(res.at("members") == json::array({"2", "3", "4", "5", "6", "7", "8"}));
    REQUIRE(set_pop("2 through 8 and 3 through 7", {{"ranges", {{"through", json::array()}}}}, res) == 0);

    // 5. unlearned credential and incompatible alphabet
    std::string q2 = "How many three-digit passwords are possible using {A, B} if digits may repeat?";
    REQUIRE(read_cred(q2, res) == 0);
    REQUIRE(read_cred(replace_first(replace_first(q2, "passwords", "passes"), "{A, B}", "{5, 7}"),
                      res) == 0);
}

/* ============================================================================
 * 3. test_count_equivalence.py
 * ============================================================================ */
void test_equivalence() {
    std::cout << "Running test_equivalence...\n";
    TempDir tmp("equiv");
    std::string source =
        "Eight fibers can supply three adjacent stripes. Which finishes are possible?";
    JsonOut out;
    json kreq = {{"action", "key"}, {"prompt", source}};
    REQUIRE(anpm_count_equivalence_check(nullptr, kreq.dump().c_str(), nullptr, nullptr, &out.raw) == 1);
    json key = out.parse();
    out.reset();

    store_admit_raw(tmp.str(), key,
                    json::array({"observed-classes.v1", "0803", "fibers", "color",
                                 "How many distinct colors should count?"}),
                    {{"proof", "fixture"}});

    // 1. digits and whole source are part of contract
    REQUIRE(anpm_count_equivalence_check(tmp.str().c_str(), source.c_str(), nullptr, nullptr, &out.raw) == 1);
    json b = out.parse();
    out.reset();
    REQUIRE(b.at("slots").get<int>() == 3);
    REQUIRE(b.at("choices").get<int>() == 8);

    for (const std::string &q : {source + " Except repeats.", replace_first(source, "Eight", "Six"),
                                 replace_first(source, "three", "two")}) {
        REQUIRE(anpm_count_equivalence_check(tmp.str().c_str(), q.c_str(), nullptr, nullptr, &out.raw) == 0);
    }

    // 2. reply must bind one class count
    for (const auto &[prompt, n] :
         std::vector<std::pair<std::string, int>>{{"1", 1}, {"Six distinct colors", 6}, {"8 colors.", 8}}) {
        json rreq = {{"action", "reply"}, {"source", source}, {"binding", b}, {"text", prompt}};
        REQUIRE(anpm_count_equivalence_check(nullptr, rreq.dump().c_str(), nullptr, nullptr, &out.raw) == 1);
        json got = out.parse();
        out.reset();
        REQUIRE(got.at("handoff").at("choices").get<int>() == n);
        REQUIRE(got.at("handoff").at("slots").get<int>() == 3);
    }
    for (const char *prompt : {"0", "9"}) {
        json rreq = {{"action", "reply"}, {"source", source}, {"binding", b}, {"text", prompt}};
        REQUIRE(anpm_count_equivalence_check(nullptr, rreq.dump().c_str(), nullptr, nullptr, &out.raw) == 1);
        json got = out.parse();
        out.reset();
        REQUIRE(got.at("resolved").get<std::string>() == source);
        REQUIRE(got.at("handoff").at("invalid_class_count").get<int>() == std::stoi(prompt));
    }
    for (const char *prompt :
         {"2 colors and 3 fibers", "6, but only use each once", "I meant 3 dollars"}) {
        json rreq = {{"action", "reply"}, {"source", source}, {"binding", b}, {"text", prompt}};
        REQUIRE(anpm_count_equivalence_check(nullptr, rreq.dump().c_str(), nullptr, nullptr, &out.raw) == 0);
    }

    // 3. inference reads the durable clarification
    json hreq = {{"action", "handle"}, {"prompt", source}};
    REQUIRE(anpm_count_equivalence_check(tmp.str().c_str(), hreq.dump().c_str(), nullptr, nullptr, &out.raw) == 1);
    json run = out.parse();
    out.reset();
    REQUIRE(run.at("variant").get<std::string>() == "learned_count_clarification");
    REQUIRE(run.at("decode_rows").get<int>() == 0);

    // 4. invalid_class_count re-prompts via clarification_serve
    json inv_req = {{"prompt", source}, {"selected", {{"prompt", source}, {"invalid_class_count", 9}}}};
    REQUIRE(anpm_count_clarification_serve(tmp.str().c_str(), inv_req.dump().c_str(), &out.raw) == 1);
    json inv_run = out.parse();
    out.reset();
    REQUIRE(inv_run.at("answer").get<std::string>().find("outside the possible range") != std::string::npos);
}

/* ============================================================================
 * 4. test_count_lesson.py
 * ============================================================================ */
struct LessonMockCtx {
    int calls = 0;
    int expected_budget = -1;
    std::string mode; // "add", "sub", "eq_sub", "apple_sub", "bad99", "fail_probe", "too_few"
    std::string first_prompt;
    bool forbid_call = false;
};

int lesson_mock_cb(void *vctx, const char *req_json, char **resp_json_out, char **err_out) {
    auto *ctx = static_cast<LessonMockCtx *>(vctx);
    if (ctx->forbid_call) {
        if (err_out) *err_out = heap_dup("Unexpected teacher call");
        return -1;
    }
    json req = json::parse(req_json);
    ++ctx->calls;
    if (ctx->expected_budget > 0 && req.value("max_tokens", -1) != ctx->expected_budget) {
        if (err_out) *err_out = heap_dup("wrong max_tokens");
        return -1;
    }
    std::string q = req.at("prompt").get<std::string>();
    JsonOut bo;
    int brc = anpm_count_lesson_teach(nullptr, json{{"action", "bind"}, {"prompt", q}}.dump().c_str(),
                                      nullptr, nullptr, &bo.raw);
    int64_t x = 0, y = 0;
    if (brc == 1) {
        json bj = bo.parse();
        x = bj.at("inputs").at(0).get<int64_t>();
        y = bj.at("inputs").at(1).get<int64_t>();
    }
    std::string ans;
    if (ctx->mode == "add") {
        ans = "You have " + std::to_string(x + y) + " pears left.";
    } else if (ctx->mode == "sub") {
        ans = "You have " + std::to_string(x - y) + " pears left.";
    } else if (ctx->mode == "eq_sub") {
        ans = std::to_string(x) + " \xe2\x88\x92 " + std::to_string(y) + " = " + std::to_string(x - y) + ".";
    } else if (ctx->mode == "apple_sub") {
        int64_t v = x - y;
        std::string u = (v == 1) ? "apple" : "apples";
        ans = "You have " + std::to_string(v) + " " + u + " left (" + std::to_string(x) +
              " \xe2\x88\x92 " + std::to_string(y) + " = " + std::to_string(v) + ").";
    } else if (ctx->mode == "bad99") {
        ans = "99 apples";
    } else if (ctx->mode == "fail_probe") {
        ans = (q == ctx->first_prompt) ? "16 pears" : "The result is unclear.";
    } else if (ctx->mode == "plain_sub") {
        ans = std::to_string(x - y) + " pears";
    } else if (ctx->mode == "too_few") {
        ans = "There are too few pears.";
    }
    *resp_json_out = heap_dup(make_native_resp(q, ans).dump());
    return 1;
}

void test_lesson() {
    std::cout << "Running test_lesson...\n";
    auto bind_q = [&](const std::string &p, json &out_j) -> int {
        JsonOut out;
        int rc = anpm_count_lesson_teach(nullptr, json{{"action", "bind"}, {"prompt", p}}.dump().c_str(),
                                         nullptr, nullptr, &out.raw);
        if (rc == 1) out_j = out.parse();
        return rc;
    };
    auto obs_val = [&](const std::string &p, const json &nat, int64_t &val) -> int {
        JsonOut out;
        int rc = anpm_count_lesson_teach(
            nullptr, json{{"action", "observed_value"}, {"prompt", p}, {"native", nat}}.dump().c_str(),
            nullptr, nullptr, &out.raw);
        if (rc == 1) val = out.parse().at("value").get<int64_t>();
        return rc;
    };

    // 1. unknown verb learns operation from teacher (add & subtract)
    std::string prompt = "If I have 20 pears and I quux 4 how many do I have left?";
    for (const auto &[mode, opname, want43] :
         std::vector<std::tuple<std::string, std::string, int>>{
             {"add", "add", 47}, {"sub", "subtract", 39}}) {
        TempDir td("lesson_" + opname);
        LessonMockCtx mctx;
        mctx.mode = mode;
        mctx.expected_budget = 555;
        JsonOut out;
        json hreq = {{"action", "handle"}, {"prompt", prompt}, {"budget", 555}};
        REQUIRE(anpm_count_lesson_teach(td.str().c_str(), hreq.dump().c_str(), lesson_mock_cb, &mctx,
                                        &out.raw) == 1);
        json first = out.parse();
        out.reset();
        REQUIRE(first.at("admission").at("decision").get<std::string>() == "admitted");
        REQUIRE(mctx.calls == 3);
        REQUIRE(first.at("qualification").at("decode_positions").get<int>() == 14);

        // Warm resident serve (zero teacher calls)
        std::string p43 = replace_first(prompt, "20", "43");
        REQUIRE(anpm_count_lesson_serve(td.str().c_str(), p43.c_str(), &out.raw) == 1);
        json warm = out.parse();
        out.reset();
        REQUIRE(warm.at("answer").get<std::string>() == std::to_string(want43) + " pears left.");
        REQUIRE(warm.at("route").get<std::string>() == "moc");
        REQUIRE(warm.at("program").back().get<std::string>() == opname);
        REQUIRE(warm.at("decode_rows").get<int>() == 0);
        int node_stages = 0;
        for (const auto &st : warm.at("stages")) {
            if (st.at("name").get<std::string>().rfind("node_count_", 0) == 0) ++node_stages;
        }
        REQUIRE(node_stages == 3);
    }

    // 2. unit guards read the entire prompt
    json bj;
    for (const char *bad :
         {"200 apples minus 3 pears", "200 - 3 apples",
          "if I have 10 pears and Sue ate 4, how many are left?",
          "I have 10 apples and I do not eat 4 how many do I have left?",
          "2 - 1 and double that", "2.5 - 1", "11 pears minus 2?", "200 mg - 3 kg",
          "I had 5 pears and I eat 4 apples how many pears remain?"}) {
        REQUIRE_MSG(bind_q(bad, bj) == 0, std::string("should reject: ") + bad);
    }

    // 3. explicit symbols and matched units share graph
    {
        TempDir td("lesson_expr");
        std::string p = "200 apples minus 3 apples";
        LessonMockCtx mctx;
        mctx.mode = "eq_sub";
        JsonOut out;
        json areq = {{"action", "admit"}, {"prompt", p}, {"teacher", make_native_resp(p, "197 apples")}};
        REQUIRE(anpm_count_lesson_teach(td.str().c_str(), areq.dump().c_str(), lesson_mock_cb, &mctx,
                                        &out.raw) == 1);
        REQUIRE(out.parse().at("changed").get<bool>() == true);
        out.reset();

        for (const auto &[q, expected] :
             std::vector<std::pair<std::string, int64_t>>{
                 {"200 - 3", 197}, {"What is 12 pears minus 14 pears?", -2}}) {
            REQUIRE(bind_q(q, bj) == 1);
            json rec = store_lookup_raw(td.str(), bj.at("context"));
            REQUIRE(rec.is_object());
            json vreq = {{"action", "value_of"}, {"prompt", q}, {"record", rec}};
            REQUIRE(anpm_count_lesson_teach(nullptr, vreq.dump().c_str(), nullptr, nullptr, &out.raw) == 1);
            REQUIRE(out.parse().at("value").get<int64_t>() == expected);
            out.reset();
        }
        LessonMockCtx forbid;
        forbid.forbid_call = true;
        json dup_req = {{"action", "admit"}, {"prompt", "8 - 4"}, {"teacher", make_native_resp("8 - 4", "4")}};
        REQUIRE(anpm_count_lesson_teach(td.str().c_str(), dup_req.dump().c_str(), lesson_mock_cb, &forbid,
                                        &out.raw) == 1);
        REQUIRE(out.parse().at("changed").get<bool>() == false);
        out.reset();

        json bad_req = {{"action", "admit"}, {"prompt", "8 - 4"}, {"teacher", make_native_resp("8 - 4", "5")}};
        REQUIRE(anpm_count_lesson_teach(td.str().c_str(), bad_req.dump().c_str(), lesson_mock_cb, &forbid,
                                        &out.raw) == -1);
    }

    // 4. invalid teacher does not persist
    {
        TempDir td("lesson_inv");
        std::string p = "25 apples minus 3 apples";
        int64_t val = 0;
        for (const auto &[txt, stop] : std::vector<std::pair<std::string, std::string>>{
                 {"25 \xe2\x88\x92 4 = 21.", "eos"},
                 {"22 oranges", "eos"},
                 {"22 apples, possibly 28 apples.", "eos"},
                 {"22 apples", "limit"}}) {
            REQUIRE_MSG(obs_val(p, make_native_resp(p, txt, stop), val) == -1, txt);
        }
        LessonMockCtx mctx;
        mctx.mode = "bad99";
        JsonOut out;
        json areq = {{"action", "admit"}, {"prompt", p}, {"teacher", make_native_resp(p, "22 apples")}};
        REQUIRE(anpm_count_lesson_teach(td.str().c_str(), areq.dump().c_str(), lesson_mock_cb, &mctx,
                                        &out.raw) == -1);
        REQUIRE(bind_q(p, bj) == 1);
        REQUIRE(store_lookup_raw(td.str(), bj.at("context")).is_null());
    }

    // 5. user word order shares admitted graph and formats singular
    {
        TempDir td("lesson_wordorder");
        std::string p = "if I have 3 apples and I eat 2 apples how many apples I have left ?";
        LessonMockCtx mctx;
        mctx.mode = "apple_sub";
        JsonOut out;
        REQUIRE(anpm_count_lesson_teach(td.str().c_str(),
                                        json{{"action", "handle"}, {"prompt", p}}.dump().c_str(),
                                        lesson_mock_cb, &mctx, &out.raw) == 1);
        REQUIRE(out.parse().at("admission").at("decision").get<std::string>() == "admitted");
        REQUIRE(mctx.calls == 3);
        out.reset();

        for (const auto &[q, want] : std::vector<std::pair<std::string, std::string>>{
                 {p, "1 apple left."},
                 {"I had 9 apples and eat 2 of them. How many do I still have left?", "7 apples left."},
                 {"I have 1 apple and I eat 1 apple. How many are left?", "0 apples left."}}) {
            REQUIRE(anpm_count_lesson_serve(td.str().c_str(), q.c_str(), &out.raw) == 1);
            json r = out.parse();
            out.reset();
            REQUIRE(r.at("answer").get<std::string>() == want);
            REQUIRE(r.at("prompt_rows").get<int>() == 0);
            REQUIRE(r.at("decode_rows").get<int>() == 0);
        }
    }

    // 6. quantity agreement keeps entities and checks equation witness
    {
        std::string p = "I have 3 apples and I eat 2 apples. How many apples I have left?";
        int64_t val = 0;
        REQUIRE(obs_val(p, make_native_resp(p, "There is 1 apple left."), val) == 1);
        REQUIRE(val == 1);
        REQUIRE(obs_val(p, make_native_resp(p, "You have 1 apple left (3 \xe2\x88\x92 2 = 1)."), val) == 1);
        REQUIRE(val == 1);
        for (const char *bad : {"You have 1 pear left.", "1 apple (3 + 2 = 1).", "1 apple (4 \xe2\x88\x92 3 = 1).",
                                "1 apple or 2 apples.", "0 apples (3 \xe2\x88\x92 2 = 1)."}) {
            REQUIRE_MSG(obs_val(p, make_native_resp(p, bad), val) == -1, bad);
        }
        for (const auto &[q, want] : std::vector<std::pair<std::string, std::string>>{
                 {"8 apples minus 1 apple", "7 apples."},
                 {"8 pears minus 7 pears", "1 pear."},
                 {"2 kg minus 1 kg", "1 kg."},
                 {"3 kg minus 1 kg", "2 kg."}}) {
            REQUIRE(bind_q(q, bj) == 1);
            int64_t a = bj.at("inputs").at(0).get<int64_t>(), b = bj.at("inputs").at(1).get<int64_t>();
            JsonOut out;
            REQUIRE(anpm_count_lesson_teach(
                        nullptr, json{{"action", "format_answer"}, {"prompt", q}, {"value", a - b}}.dump().c_str(),
                        nullptr, nullptr, &out.raw) == 1);
            REQUIRE(out.parse().at("answer").get<std::string>() == want);
        }
    }

    // 7. received count verifies owner, item, and direction
    {
        TempDir td("lesson_recv");
        std::string q =
            "If I have 2 apples and get 3 apples from another person, how many apples do I have now ?";
        REQUIRE(bind_q(q, bj) == 1);
        REQUIRE(bj.at("inputs") == json::array({2, 3}));
        JsonOut out;
        REQUIRE(anpm_count_lesson_teach(
                    nullptr, json{{"action", "format_answer"}, {"prompt", q}, {"value", 5}}.dump().c_str(),
                    nullptr, nullptr, &out.raw) == 1);
        REQUIRE(out.parse().at("answer").get<std::string>() == "5 apples now.");
        out.reset();

        int64_t val = 0;
        REQUIRE(obs_val(q, make_native_resp(q, "You have 5 apples now (2 + 3 = 5)."), val) == 1);
        REQUIRE(val == 5);

        std::string qone =
            "I have 1 apple and get 1 more apple from Alice. How many apples do I now have?";
        json bj_one;
        REQUIRE(bind_q(qone, bj_one) == 1);
        REQUIRE(bj.at("context") == bj_one.at("context"));
        REQUIRE(anpm_count_lesson_teach(
                    nullptr,
                    json{{"action", "changed_prompt"}, {"prompt", qone}, {"base", 31}, {"delta", 7}}.dump().c_str(),
                    nullptr, nullptr, &out.raw) == 1);
        REQUIRE(out.parse().at("prompt").get<std::string>() ==
                "I have 31 apples and get 7 more apples from Alice. How many apples do I now have?");
        out.reset();

        for (const auto &[old_s, new_s] : std::vector<std::pair<std::string, std::string>>{
                 {"another person", "myself"},
                 {"another person", "my own basket"},
                 {"get", "might get"},
                 {"from another person", "for another person"},
                 {"3 apples", "3 pears"},
                 {"3 apples", "3 bags of apples"},
                 {"and get", "and someone else gets"},
                 {"have now", "owe now"}}) {
            REQUIRE_MSG(bind_q(replace_first(q, old_s, new_s), bj_one) == 0, old_s + " -> " + new_s);
        }

        std::string wrong = replace_first(q, "2 apples", "8 apples");
        LessonMockCtx forbid;
        forbid.forbid_call = true;
        json wreq = {{"action", "admit"},
                     {"prompt", wrong},
                     {"teacher", make_native_resp(wrong, "5 apples now (8 - 3 = 5).")}};
        REQUIRE(anpm_count_lesson_teach(td.str().c_str(), wreq.dump().c_str(), lesson_mock_cb, &forbid,
                                        &out.raw) == -1);
        REQUIRE(std::string(anpm_counting_last_error()).find("decreased") != std::string::npos);
        REQUIRE(store_lookup_raw(td.str(), bj.at("context")).is_null());
    }

    // 8. old singular learner key is reused
    {
        TempDir td("lesson_legacy");
        std::string p = "I have 4 pears and I quux 1 pear. How many pears remain?";
        REQUIRE(bind_q(p, bj) == 1);
        json legacy_ctx = bj.at("context");
        legacy_ctx["unit"] = "pear";
        json g = {{"schema", "anpm.expression-dag.v1"},
                  {"nodes",
                   json::array({{{"op", "base"}, {"inputs", json::array()}},
                                {{"op", "rate"}, {"inputs", json::array()}},
                                {{"op", "subtract"}, {"inputs", json::array({0, 1})}}})},
                  {"output", 2}};
        store_admit_raw(td.str(), legacy_ctx, json::array({"base", "rate", "subtract"}),
                        {{"source", "legacy-fixture"}}, &g);
        JsonOut out;
        REQUIRE(anpm_count_lesson_serve(td.str().c_str(), p.c_str(), &out.raw) == 1);
        json run = out.parse();
        REQUIRE(run.at("route").get<std::string>() == "moc");
        REQUIRE(run.at("answer").get<std::string>() == "3 pears left.");
    }

    // 9. failed probe and negative inventory
    {
        TempDir td("lesson_neg");
        std::string p = "I have 20 pears and I quux 4 how many pears remain?";
        LessonMockCtx mctx;
        mctx.mode = "fail_probe";
        mctx.first_prompt = p;
        JsonOut out;
        REQUIRE(anpm_count_lesson_teach(td.str().c_str(),
                                        json{{"action", "handle"}, {"prompt", p}}.dump().c_str(),
                                        lesson_mock_cb, &mctx, &out.raw) == 1);
        json r = out.parse();
        out.reset();
        REQUIRE(r.at("answer").get<std::string>() == "16 pears");
        REQUIRE(r.at("admission").at("decision").get<std::string>() == "rejected");
        REQUIRE(r.at("qualification").at("teacher_calls").get<int>() == 1);
        REQUIRE(bind_q(p, bj) == 1);
        REQUIRE(store_lookup_raw(td.str(), bj.at("context")).is_null());

        // Now admit valid subtraction
        LessonMockCtx m2;
        m2.mode = "plain_sub";
        json areq = {{"action", "admit"}, {"prompt", p}, {"teacher", make_native_resp(p, "16 pears")}};
        REQUIRE(anpm_count_lesson_teach(td.str().c_str(), areq.dump().c_str(), lesson_mock_cb, &m2,
                                        &out.raw) == 1);
        out.reset();

        // Negative inventory: serve abstains (0), handle falls back to teacher (1 call, route="inkling")
        std::string p2 = replace_first(p, "20", "2");
        REQUIRE(anpm_count_lesson_serve(td.str().c_str(), p2.c_str(), &out.raw) == 0);
        LessonMockCtx m3;
        m3.mode = "too_few";
        REQUIRE(anpm_count_lesson_teach(td.str().c_str(),
                                        json{{"action", "handle"}, {"prompt", p2}}.dump().c_str(),
                                        lesson_mock_cb, &m3, &out.raw) == 1);
        json r2 = out.parse();
        REQUIRE(m3.calls == 1);
        REQUIRE(r2.at("route").get<std::string>() == "inkling");
    }
}

/* ============================================================================
 * 5. test_count_meaning_curriculum.py
 * ============================================================================ */
struct CurrMockCtx {
    bool role_error = false;
    bool counter_error = false;
};

int curr_mock_cb(void *vctx, const char *req_json, char **resp_json_out, char ** /*err_out*/) {
    auto *ctx = static_cast<CurrMockCtx *>(vctx);
    json req = json::parse(req_json);
    std::string name = req.value("name", "");
    const std::string yes_s =
        "Fill all 3 slots from 4 marks. Order matters. Reuse is free. Count the codes.";
    const std::string no_s =
        "Fill all 3 slots from 4 marks. Order matters. Reuse is forbidden. Count the codes.";
    json data;
    if (name == "writer") {
        data = {{"reusable", yes_s}, {"nonreusable", no_s}};
    } else if (name.size() >= 10 && name.substr(name.size() - 10) == "annotation") {
        bool pos = (name == "reusable-annotation");
        data = {{"choices", 4},
                {"slots", 3},
                {"choices_span", "4"},
                {"slots_span", "3"},
                {"ordered", true},
                {"filled", true},
                {"independent_reuse", pos},
                {"total_count", true},
                {"ordered_evidence", "Order matters"},
                {"filled_evidence", "Fill all"},
                {"total_count_evidence", "Count the codes"},
                {"independent_reuse_evidence", pos ? "Reuse is free" : "Reuse is forbidden"}};
    } else if (name == "nouns") {
        data = {{"choices_noun", "marks"}, {"slots_noun", "slots"}, {"outcomes_noun", "codes"}};
    } else if (name == "reusable-oracle") {
        data = {{"result", 64}};
    } else if (name == "nonreusable-oracle") {
        data = {{"result", ctx->counter_error ? 64 : 24}};
    } else if (name == "change-choices") {
        data = {{"result", ctx->role_error ? 64 : 125}};
    } else if (name == "change-slots") {
        data = {{"result", 256}};
    }
    json resp = {{"id", name}, {"structured", data}};
    *resp_json_out = heap_dup(resp.dump());
    return 1;
}

void test_meaning_curriculum() {
    std::cout << "Running test_meaning_curriculum...\n";
    auto run_q = [&](bool role_err, bool counter_err) -> json {
        TempDir td("curr");
        CurrMockCtx ctx{role_err, counter_err};
        JsonOut out;
        json req = {{"action", "curriculum_qualification"},
                    {"folder", td.str()},
                    {"choices", 4},
                    {"slots", 3},
                    {"topic", "fixture"}};
        int rc = anpm_count_meaning_eval(req.dump().c_str(), curr_mock_cb, &ctx, &out.raw);
        if (rc != 1) throw std::runtime_error("curriculum_qualification failed");
        return out.parse();
    };

    json ok = run_q(false, false);
    REQUIRE(ok.at("rows").size() == 2);
    REQUIRE(ok.at("rows").at(0).at("qualified").get<bool>() == true);
    REQUIRE(ok.at("rows").at(1).at("qualified").get<bool>() == false);
    REQUIRE(ok.at("rows").at(0).at("changes").at(0).at("actual").get<int>() == 125);
    REQUIRE(ok.at("rows").at(0).at("changes").at(1).at("actual").get<int>() == 256);
    REQUIRE(ok.at("rows").at(0).at("spans").at("slots").at("text").get<std::string>() == "3");

    json ce = run_q(false, true);
    REQUIRE(ce.at("rows").empty());
    REQUIRE(ce.at("receipt").at("checks").at("nonreusable").at("actual").get<int>() == 64);

    json re = run_q(true, false);
    REQUIRE(re.at("rows").empty());
    REQUIRE(re.at("receipt").at("reason").get<std::string>().find("intervention") != std::string::npos);
}

/* ============================================================================
 * 6. test_count_nonassertion.py
 * ============================================================================ */
void test_nonassertion() {
    std::cout << "Running test_nonassertion...\n";
    std::string q =
        "The arrangement is numbered. We have not decided whether items may be reused. How many can we make?";
    json row = {{"prompt", q},
                {"qualified", true},
                {"annotation",
                 {{"ordered", true}, {"filled", true}, {"independent_reuse", true}, {"total_count", true}}}};
    JsonOut out;
    json rreq = {{"action", "recheck"}, {"item", json::object()}, {"event", {{"source", q}, {"examples", json::array({row})}}}};
    REQUIRE(anpm_count_scope_parse(nullptr, rreq.dump().c_str(), &out.raw) == 1);
    json ex0 = out.parse().at("examples").at(0);
    out.reset();
    REQUIRE(ex0.at("qualified").get<bool>() == false);
    REQUIRE(ex0.contains("unasserted_scope"));

    json row2 = row;
    row2["prompt"] = "The instructions require reuse. How many?";
    json ereq = {{"action", "enforce_asserted_scope"}, {"row", row2}};
    REQUIRE(anpm_count_scope_parse(nullptr, ereq.dump().c_str(), &out.raw) == 1);
    REQUIRE(out.parse().at("qualified").get<bool>() == true);
}

/* ============================================================================
 * 7. test_count_operand_relations.py (+ softmax linear algebra tests)
 * ============================================================================ */
void test_operand_relations() {
    std::cout << "Running test_operand_relations...\n";
    auto verified = [&](const std::string &src, const std::string &grp) -> json {
        json n = get_number_spans(src);
        return {{"prompt", src},
                {"source_group", grp},
                {"label_id", grp},
                {"qualified", true},
                {"spans", {{"slots", n.front()}, {"choices", n.back()}}}};
    };

    json sources = json::array({
        verified("There are four named booths; choose from five colors.", "one"),
        verified("There are six named shelves; choose from three coatings.", "two"),
    });

    JsonOut out;
    // Duplicate source group -> empty anchors
    REQUIRE(anpm_count_operand_relations(
                json{{"action", "learn_anchors"}, {"rows", json::array({sources[0], sources[0]})}}.dump().c_str(),
                nullptr, nullptr, &out.raw) == 1);
    REQUIRE(out.parse().empty());
    out.reset();

    // Two independent source groups -> learns anchors
    REQUIRE(anpm_count_operand_relations(
                json{{"action", "learn_anchors"}, {"rows", sources}}.dump().c_str(),
                nullptr, nullptr, &out.raw) == 1);
    json m = out.parse();
    out.reset();
    REQUIRE(!m.empty());

    std::string q = "There are eight named baskets; choose from three labels.";
    REQUIRE(anpm_count_operand_relations(
                json{{"action", "anchored"}, {"anchors", m}, {"prompt", q}}.dump().c_str(),
                nullptr, nullptr, &out.raw) == 1);
    json hit = out.parse();
    out.reset();
    REQUIRE(hit.at("choices").get<int>() == 3);
    REQUIRE(hit.at("slots").get<int>() == 8);
    int cs = hit.at("spans").at("choices").at("start").get<int>();
    int ce = hit.at("spans").at("choices").at("end").get<int>();
    REQUIRE(q.substr(static_cast<size_t>(cs), static_cast<size_t>(ce - cs)) == "three");

    REQUIRE(anpm_count_operand_relations(
                json{{"action", "anchored"},
                     {"anchors", m},
                     {"prompt", q + " There are four more exceptions."}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out.raw) == 0);

    // Empty train -> rank returns 0
    std::string q2 = "There are seven named spaces; choose from three letters.";
    REQUIRE(anpm_count_operand_relations(
                json{{"action", "train"}, {"rows", json::array()}}.dump().c_str(),
                nullptr, nullptr, &out.raw) == 1);
    json empty_model = out.parse();
    out.reset();
    REQUIRE(anpm_count_operand_relations(
                json{{"action", "rank"}, {"model", empty_model}, {"prompt", q2}}.dump().c_str(),
                nullptr, nullptr, &out.raw) == 0);

    // Anchored binds spans independently of scope modifier
    REQUIRE(anpm_count_operand_relations(
                json{{"action", "anchored"}, {"anchors", m}, {"prompt", q2 + " No repeats."}}.dump().c_str(),
                nullptr, nullptr, &out.raw) == 1);
    hit = out.parse();
    out.reset();
    REQUIRE(hit.at("choices").get<int>() == 3);
    REQUIRE(hit.at("slots").get<int>() == 7);

    // Exercise C++20 softmax logistic regression in BOTH `train`/`rank` and `context_build`/`context_predict`
    json rich_rows = json::array({
        verified("There are 3 named booths; each gets 1 of 5 colors.", "g1"),
        verified("There are 4 named shelves; each gets 1 of 6 coatings.", "g2"),
        verified("There are 5 named trays; each gets 1 of 7 stickers.", "g3"),
        verified("There are 6 named slots; each gets 1 of 8 symbols.", "g4"),
        verified("There are 2 named boxes; each gets 1 of 9 stamps.", "g5"),
        verified("There are 3 named positions; each gets 1 of 4 letters.", "g6"),
        verified("There are 4 named stations; each gets 1 of 7 badges.", "g7"),
        verified("There are 5 named chambers; each gets 1 of 6 tokens.", "g8"),
    });
    std::string q3 = "There are seven named spaces; each gets 1 of three letters.";
    REQUIRE(anpm_count_operand_relations(
                json{{"action", "train"}, {"rows", rich_rows}}.dump().c_str(),
                nullptr, nullptr, &out.raw) == 1);
    json trained = out.parse();
    out.reset();
    REQUIRE(trained.contains("local"));

    REQUIRE(anpm_count_operand_relations(
                json{{"action", "rank"}, {"model", trained}, {"prompt", q3}}.dump().c_str(),
                nullptr, nullptr, &out.raw) == 1);
    hit = out.parse();
    out.reset();
    REQUIRE(hit.at("choices").get<int>() == 3);
    REQUIRE(hit.at("slots").get<int>() == 7);

    REQUIRE(anpm_count_operand_relations(
                json{{"action", "context_build"}, {"rows", rich_rows}}.dump().c_str(),
                nullptr, nullptr, &out.raw) == 1);
    json ctx_m = out.parse();
    out.reset();
    REQUIRE(!ctx_m.empty());

    REQUIRE(anpm_count_operand_relations(
                json{{"action", "context_predict"}, {"model", ctx_m}, {"prompt", q3}}.dump().c_str(),
                nullptr, nullptr, &out.raw) == 1);
    hit = out.parse();
    out.reset();
    REQUIRE(hit.at("choices").get<int>() == 3);
    REQUIRE(hit.at("slots").get<int>() == 7);
}

/* ============================================================================
 * 8. test_count_predicates.py
 * ============================================================================ */
void test_predicates() {
    std::cout << "Running test_predicates...\n";
    // 1. veto preserves pending qualification and literal pins
    std::string text = "Choose 6 marks for 3 bars. Occupy only one place. How many codes?";
    json row = make_scope_fixture(text, "marks", "bars", "codes", 6, 3, true);
    json deny = make_scope_fixture(replace_first(text, "only", "at most"), "marks", "bars", "codes",
                                   6, 3, false);
    JsonOut out;
    REQUIRE(anpm_count_scope_parse(
                nullptr, json{{"action", "compile_model"}, {"rows", json::array({row, deny})}}.dump().c_str(),
                &out.raw) == 1);
    json sm = out.parse();
    out.reset();

    REQUIRE(anpm_count_scope_parse(
                nullptr,
                json{{"action", "permits_new_reading"},
                     {"model", sm},
                     {"prompt", replace_first(text, "one", "two")}}
                    .dump()
                    .c_str(),
                &out.raw) == 0);
    out.reset();
    REQUIRE(anpm_count_scope_parse(
                nullptr,
                json{{"action", "permits_new_reading"},
                     {"model", sm},
                     {"prompt", replace_first(deny.at("prompt").get<std::string>(), "3 bars", "5 bars")}}
                    .dump()
                    .c_str(),
                &out.raw) == 0);
    out.reset();
    REQUIRE(anpm_count_scope_parse(
                nullptr,
                json{{"action", "permits_new_reading"},
                     {"model", sm},
                     {"prompt", "Count the possible outputs for 2 positions and 9 symbols."}}
                    .dump()
                    .c_str(),
                &out.raw) == 1);
    out.reset();

    // 2. teacher only runs after enough verified positives and negatives
    {
        TempDir td("pred_empty");
        int called = 0;
        auto cb = [](void *c, const char *, char **, char **err) -> int {
            ++(*static_cast<int *>(c));
            if (err) *err = heap_dup("should not call");
            return -1;
        };
        json ureq = {{"action", "update"},
                     {"rows", json::array()},
                     {"hints", json::array()},
                     {"calibration", json::array()}};
        REQUIRE(anpm_count_predicate_store_query(td.str().c_str(), ureq.dump().c_str(), cb, &called,
                                                 &out.raw) == 1);
        REQUIRE(out.parse().at("decision").get<std::string>() == "withheld");
        REQUIRE(called == 0);
        out.reset();
    }

    // 3. proposal without semantic witness stays offline
    {
        std::string t2 =
            "Choose 4 sounds for 3 beats. Order matters. Occupy all places with one mark. Reuse is free. How many records?";
        std::string other = replace_first(replace_first(t2, "4 sounds", "7 inks"), "3 beats", "5 boxes");
        json rows = json::array({make_scope_fixture(t2, "sounds", "beats", "records", 4, 3, true, "first"),
                                 make_scope_fixture(other, "inks", "boxes", "records", 7, 5, true, "second")});
        REQUIRE(anpm_count_predicate_store_query(
                    nullptr,
                    json{{"action", "compile_model"}, {"rows", rows}, {"hints", json::array()}, {"lex", json::object()}}
                        .dump()
                        .c_str(),
                    nullptr, nullptr, &out.raw) == 1);
        json pmodel = out.parse();
        out.reset();

        std::string denied =
            replace_first(t2, "Order matters.", "The relation between order and output is unclear.");
        REQUIRE(anpm_count_predicate_store_query(
                    nullptr, json{{"action", "read"}, {"model", pmodel}, {"prompt", denied}}.dump().c_str(),
                    nullptr, nullptr, &out.raw) == 0);
        out.reset();
        REQUIRE(anpm_count_predicate_store_query(
                    nullptr,
                    json{{"action", "read"},
                         {"model", pmodel},
                         {"prompt", t2 + " Take only the arrangements whose ends match."}}
                        .dump()
                        .c_str(),
                    nullptr, nullptr, &out.raw) == 0);
        out.reset();

        std::string query =
            "Choose 8 inks for 2 beats. Occupy all places with one mark. Order matters. Reuse is free. How many records?";
        REQUIRE(anpm_count_predicate_store_query(
                    nullptr, json{{"action", "read"}, {"model", pmodel}, {"prompt", query}}.dump().c_str(),
                    nullptr, nullptr, &out.raw) == 1);
        json got = out.parse();
        out.reset();
        REQUIRE(got.at("choices").get<int>() == 8);
        REQUIRE(got.at("slots").get<int>() == 2);
        std::set<std::string> guards;
        for (auto &[k, _] : got.at("receipt").at("verified_guards").items()) guards.insert(k);
        const std::set<std::string> want_guards{"total_count", "independent_reuse", "ordered", "filled"};
        REQUIRE(guards == want_guards);
    }
}

/* ============================================================================
 * 9. test_count_scope.py
 * ============================================================================ */
void test_scope() {
    std::cout << "Running test_scope...\n";
    const std::string A =
        "Choose 4 sounds for 3 beats. Order matters. Occupy all places. Reuse is free. How many records?";
    const std::string B =
        "Choose 7 paints for 2 rows. Order matters. Occupy all places. Reuse is free. How many records?";
    const std::string C =
        "Choose 5 textures for 4 cells. Order matters. Occupy all places. Reuse is free. How many records?";

    auto build_rows = [&]() -> json {
        json rows = json::array({
            make_scope_fixture(A, "sounds", "beats", "records", 4, 3, true, "0"),
            make_scope_fixture(B, "paints", "rows", "records", 7, 2, true, "1"),
            make_scope_fixture(C, "textures", "cells", "records", 5, 4, true, "2"),
        });
        for (size_t i = 0; i < 3; ++i) {
            json d = rows[i];
            d["prompt"] = replace_first(d["prompt"].get<std::string>(), "Reuse is free", "Reuse is forbidden");
            d["qualified"] = false;
            d["label_id"] = "deny" + d["label_id"].get<std::string>();
            d["annotation"]["independent_reuse"] = false;
            d["annotation"]["independent_reuse_evidence"] = "Reuse is forbidden";
            rows.push_back(d);
        }
        return rows;
    };

    // 1. complete frame reuses graph and typed units compose
    {
        TempDir td("scope_pub");
        admit_repeated_choices_graph(td.str());
        json rows = build_rows();
        JsonOut out;
        REQUIRE(anpm_count_scope_parse(td.str().c_str(),
                                       json{{"action", "publish"}, {"rows", rows}}.dump().c_str(),
                                       &out.raw) == 1);
        REQUIRE(out.parse().at("decision").get<std::string>() == "admitted");
        out.reset();

        std::string fresh = replace_first(replace_first(A, "4 sounds", "6 paints"), "3 beats", "2 cells");
        fresh = replace_first(fresh, "Order matters. Occupy all places.", "Occupy all places. Order matters.");
        REQUIRE(anpm_count_scope_parse(td.str().c_str(), fresh.c_str(), &out.raw) == 1);
        json got = out.parse();
        out.reset();
        REQUIRE(got.at("choices").get<int>() == 6);
        REQUIRE(got.at("slots").get<int>() == 2);

        REQUIRE(anpm_count_scope_parse(
                    td.str().c_str(),
                    json{{"action", "repeated_choices_handle"}, {"prompt", fresh}}.dump().c_str(),
                    &out.raw) == 1);
        REQUIRE(out.parse().at("answer").get<std::string>() == "36");
        out.reset();

        REQUIRE(anpm_count_scope_parse(
                    td.str().c_str(),
                    replace_first(A, "Reuse is free", "Reuse is forbidden").c_str(), &out.raw) == 0);
        REQUIRE(anpm_count_scope_parse(
                    td.str().c_str(), (fresh + " The first two must match.").c_str(), &out.raw) == 0);
    }

    // 2. authoritative learned cardinality and formula_matches
    {
        JsonOut out;
        auto fm = [&](const std::string &expr, int c, int s) -> int {
            out.reset();
            return anpm_count_scope_parse(
                nullptr,
                json{{"action", "formula_matches"}, {"expression", expr}, {"choices", c}, {"slots", s}}
                    .dump()
                    .c_str(),
                &out.raw);
        };
        REQUIRE(fm("4**3", 4, 3) == 1);
        REQUIRE(fm("4*4*4", 4, 3) == 1);
        for (const char *bad : {"4**3 + 1", "3**4", "1/4", "64", "abs(4)**3"}) {
            REQUIRE_MSG(fm(bad, 4, 3) == 0, bad);
        }
        out.reset();

        std::string other =
            replace_first(replace_first(A, "3 beats", "2 beats"), "Occupy all places", "Occupy both beats");
        json r = make_scope_fixture(other, "sounds", "beats", "records", 4, 2, true, "second");
        r["annotation"]["filled_evidence"] = "Occupy both beats";
        REQUIRE(anpm_count_scope_parse(
                    nullptr, json{{"action", "compile_model"}, {"rows", json::array({r})}}.dump().c_str(),
                    &out.raw) == 1);
        json mod = out.parse();
        out.reset();
        mod["cardinals"] = json::array({{{"role", "slots"}, {"cue", json::array({"both"})}, {"value", 2}}});

        REQUIRE(anpm_count_scope_parse(
                    nullptr, json{{"action", "predict"}, {"model", mod}, {"prompt", other}}.dump().c_str(),
                    &out.raw) == 1);
        REQUIRE(out.parse().at("slots").get<int>() == 2);
        out.reset();
        REQUIRE(anpm_count_scope_parse(
                    nullptr,
                    json{{"action", "predict"}, {"model", mod}, {"prompt", replace_first(other, "2 beats", "5 beats")}}
                        .dump()
                        .c_str(),
                    &out.raw) == 0);
    }

    // 3. qualified imperative reaches graph without a question mark
    {
        TempDir td("scope_imp");
        admit_repeated_choices_graph(td.str());
        std::string imp = replace_first(A, "How many records?", "Report the number of complete records.");
        json row = make_scope_fixture(imp, "sounds", "beats", "records", 4, 3, true, "imperative");
        row["annotation"]["total_count_evidence"] = "Report the number of complete records";
        json rows = build_rows();
        rows.push_back(row);
        JsonOut out;
        REQUIRE(anpm_count_scope_parse(td.str().c_str(),
                                       json{{"action", "publish"}, {"rows", rows}}.dump().c_str(),
                                       &out.raw) == 1);
        out.reset();
        REQUIRE(anpm_count_scope_parse(td.str().c_str(), imp.c_str(), &out.raw) == 1);
        REQUIRE(out.parse().at("choices").get<int>() == 4);
        out.reset();
        REQUIRE(anpm_count_scope_parse(
                    td.str().c_str(),
                    replace_first(imp, "Report the number of complete records.", "").c_str(), &out.raw) == 0);
    }

    // 4. unbound numeral keeps its value in every generation (modern + legacy stripped literal_pins)
    {
        std::string src = replace_first(A, "Occupy all places", "Occupy exactly one place per beat");
        json row = make_scope_fixture(src, "sounds", "beats", "records", 4, 3, true);
        row["annotation"]["filled_evidence"] = "Occupy exactly one place per beat";
        JsonOut out;
        REQUIRE(anpm_count_scope_parse(
                    nullptr, json{{"action", "compile_model"}, {"rows", json::array({row})}}.dump().c_str(),
                    &out.raw) == 1);
        json payload = out.parse();
        out.reset();
        for (bool legacy : {false, true}) {
            if (legacy) {
                payload.erase("literal_pins");
                payload["source_pins"] = json::array();
            }
            REQUIRE(anpm_count_scope_parse(
                        nullptr, json{{"action", "predict"}, {"model", payload}, {"prompt", src}}.dump().c_str(),
                        &out.raw) == 1);
            REQUIRE(out.parse().at("choices").get<int>() == 4);
            out.reset();
            REQUIRE(anpm_count_scope_parse(
                        nullptr,
                        json{{"action", "predict"},
                             {"model", payload},
                             {"prompt", replace_first(src, "4 sounds", "5 sounds")}}
                            .dump()
                            .c_str(),
                        &out.raw) == 1);
            REQUIRE(out.parse().at("choices").get<int>() == 5);
            out.reset();
            REQUIRE(anpm_count_scope_parse(
                        nullptr,
                        json{{"action", "predict"},
                             {"model", payload},
                             {"prompt", replace_first(src, "one place", "two place")}}
                            .dump()
                            .c_str(),
                        &out.raw) == 0);
        }
    }

    // 5. enqueue_scope deduplication and self-review suppression
    {
        TempDir td("scope_enq");
        admit_repeated_choices_graph(td.str());
        ::setenv("ANPM_ROUTER_TEACHING", "manual", 1);
        json item = {{"kind", "request"},
                     {"id", "original"},
                     {"teacher_id", "fixture"},
                     {"teacher_finish", "eos"},
                     {"prompt", A},
                     {"teacher_answer", "64"},
                     {"image_present", false}};
        json packet = {{"role_form", {{"decision", "verified"}}}, {"proposed_domain", "basic_math"}};
        json item_later = item;
        item_later["id"] = "later";
        item_later["review_of"] = "original";
        item_later["review_key"] = "choice-role-source-review-v4/original";
        item_later["curriculum"] = true;

        JsonOut out;
        REQUIRE(anpm_count_scope_parse(
                    td.str().c_str(),
                    json{{"action", "enqueue_scope"}, {"item", item_later}, {"decision", packet}}.dump().c_str(),
                    &out.raw) == 1);
        json job = out.parse();
        out.reset();
        REQUIRE(job.at("decision").get<std::string>() == "queued");

        REQUIRE(anpm_count_scope_parse(
                    td.str().c_str(),
                    json{{"action", "enqueue_scope"}, {"item", item}, {"decision", packet}}.dump().c_str(),
                    &out.raw) == 1);
        json dup = out.parse();
        out.reset();
        REQUIRE(dup.at("id") == job.at("id"));
        REQUIRE(dup.at("decision").get<std::string>() == "duplicate");

        json self_rev = item;
        self_rev["review_key"] = "ordered-count-scope-v1/original";
        self_rev["curriculum"] = true;
        REQUIRE(anpm_count_scope_parse(
                    td.str().c_str(),
                    json{{"action", "enqueue_scope"}, {"item", self_rev}, {"decision", packet}}.dump().c_str(),
                    &out.raw) == 0);
        ::unsetenv("ANPM_ROUTER_TEACHING");
    }

    // 6. wrong boundary refuses publication and partial data cannot replace
    {
        TempDir td("scope_val");
        admit_repeated_choices_graph(td.str());
        json rows = build_rows();
        json adverse = rows[0];
        adverse["qualified"] = false;
        adverse["label_id"] = "adversary";
        JsonOut out;
        REQUIRE(anpm_count_scope_parse(
                    td.str().c_str(),
                    json{{"action", "publish"}, {"rows", rows}, {"validation", json::array({adverse})}}.dump().c_str(),
                    &out.raw) == 1);
        REQUIRE(out.parse().at("decision").get<std::string>() == "withheld");
        out.reset();
        REQUIRE(anpm_count_scope_parse(td.str().c_str(), A.c_str(), &out.raw) == 0);

        REQUIRE(anpm_count_scope_parse(td.str().c_str(),
                                       json{{"action", "publish"}, {"rows", rows}}.dump().c_str(),
                                       &out.raw) == 1);
        REQUIRE(out.parse().at("decision").get<std::string>() == "admitted");
        out.reset();

        json incomplete = json::array();
        for (const auto &x : rows) {
            if (x.at("label_id").get<std::string>() != "2") incomplete.push_back(x);
        }
        REQUIRE(anpm_count_scope_parse(
                    td.str().c_str(),
                    json{{"action", "publish"}, {"rows", incomplete}}.dump().c_str(), &out.raw) == 1);
        REQUIRE(out.parse().at("decision").get<std::string>() == "withheld");
    }

    // 7. LexicalScope classifier build + predict + literals
    {
        JsonOut out;
        REQUIRE(anpm_count_scope_classify(
                    json{{"action", "literals"}, {"text", "Order matters. Reuse is free."}}.dump().c_str(),
                    &out.raw) == 1);
        REQUIRE(out.parse().is_array());
        out.reset();
        json rows = build_rows();
        REQUIRE(anpm_count_scope_classify(
                    json{{"action", "build"}, {"rows", rows}}.dump().c_str(), &out.raw) == 1);
        json lexm = out.parse();
        out.reset();
        REQUIRE(lexm.is_object());
        // Predict returns 0 or 1 cleanly without crashing
        int prc = anpm_count_scope_classify(
            json{{"action", "predict"}, {"model", lexm}, {"prompt", A}}.dump().c_str(), &out.raw);
        REQUIRE(prc == 0 || prc == 1);
    }
}

/* ============================================================================
 * 10. test_count_scope_clarification.py
 * ============================================================================ */
struct ClarMockCtx {
    bool wrong = false;
    int idx = 0;
};

int clar_mock_cb(void *vctx, const char * /*req_json*/, char **resp_json_out, char ** /*err_out*/) {
    auto *ctx = static_cast<ClarMockCtx *>(vctx);
    std::vector<json> rows = {
        {{"state", "contradictory"}, {"clause_index", 0}, {"answer_line", 0}},
        {{"first", 125}, {"second", 60}},
        {{"undetermined", true}},
        {{"yes", true}},
        {{"yes", ctx->wrong ? true : false}},
    };
    json data = (ctx->idx < static_cast<int>(rows.size()))
                    ? rows[static_cast<size_t>(ctx->idx)]
                    : json{{"derivation", "Unresolved."}, {"countable", false}, {"outcomes", 0}};
    json resp = {{"id", std::to_string(ctx->idx)}, {"structured", data}};
    ++ctx->idx;
    *resp_json_out = heap_dup(resp.dump());
    return 1;
}

void test_scope_clarification() {
    std::cout << "Running test_scope_clarification...\n";
    const std::string SOURCE =
        "I fill 3 numbered fields using 5 distinct marks. The instructions allow the same mark again "
        "but also forbid it. How many codes are possible?";
    const std::string ANSWER =
        "Allowing repetition yields 125. Forbidding repetition yields 60. These instructions conflict.";
    json ITEM = {{"prompt", SOURCE},
                 {"teacher_id", "native-source"},
                 {"teacher_answer", ANSWER},
                 {"teacher_finish", "eos"},
                 {"store", "unused"},
                 {"image_present", false}};

    // 1. grounded rule and changed values
    {
        TempDir td("clar_ok");
        admit_repeated_choices_graph(td.str());
        ClarMockCtx mctx{false, 0};
        JsonOut out;
        REQUIRE(anpm_count_clarification_qualify(
                    td.str().c_str(), json{{"item", ITEM}, {"guess", "basic_math"}}.dump().c_str(),
                    clar_mock_cb, &mctx, &out.raw) == 1);
        REQUIRE(out.parse().at("decision").get<std::string>() == "admitted");
        out.reset();

        std::string altered = replace_first(replace_first(SOURCE, "3 numbered", "4 numbered"),
                                            "5 distinct", "7 distinct");
        REQUIRE(anpm_count_clarification_serve(td.str().c_str(), altered.c_str(), &out.raw) == 1);
        json run = out.parse();
        out.reset();
        json b = run.at("clarification_binding");
        REQUIRE(b.at("rule").get<std::string>() == "reuse");
        REQUIRE(b.at("state").get<std::string>() == "contradictory");
        REQUIRE(b.at("choices").get<int>() == 7);
        REQUIRE(b.at("slots").get<int>() == 4);

        REQUIRE(anpm_count_clarification_serve(
                    td.str().c_str(),
                    replace_first(altered, "but also forbid it", "and confirm it").c_str(), &out.raw) == 0);
        REQUIRE(anpm_count_clarification_serve(
                    td.str().c_str(), (altered + " I need a list of the codes.").c_str(), &out.raw) == 0);

        // Reply "1" -> handoff -> numerical_handoff computes 7^4 = 2401
        json pending = {{"source", altered}, {"binding", b}};
        REQUIRE(anpm_count_clarification_resolve_reply(pending.dump().c_str(), "1", &out.raw) == 1);
        json rr = out.parse();
        out.reset();
        REQUIRE(rr.at("handoff").at("choices").get<int>() == 7);
        REQUIRE(rr.at("handoff").at("slots").get<int>() == 4);

        // Test BOTH explicit selected JSON and thread-local SELECTED state
        REQUIRE(anpm_count_clarification_set_selected(rr.at("handoff").dump().c_str()) == 1);
        REQUIRE(anpm_count_numerical_handoff(
                    td.str().c_str(), rr.at("resolved").get<std::string>().c_str(), &out.raw) == 1);
        REQUIRE(out.parse().at("answer").get<std::string>() == "2401");
        out.reset();
        REQUIRE(anpm_count_clarification_set_selected(nullptr) == 1);
    }

    // 2. wrong counterfactual withholds
    {
        TempDir td("clar_bad");
        ClarMockCtx mctx{true, 0};
        JsonOut out;
        REQUIRE(anpm_count_clarification_qualify(
                    td.str().c_str(), json{{"item", ITEM}, {"guess", "basic_math"}}.dump().c_str(),
                    clar_mock_cb, &mctx, &out.raw) == 1);
        REQUIRE(out.parse().at("decision").get<std::string>() == "withheld");
        out.reset();
        REQUIRE(anpm_count_clarification_serve(td.str().c_str(), SOURCE.c_str(), &out.raw) == 0);
    }

    // 3. qualified reply retains every word and cannot force an arithmetic handoff
    {
        json pending = {{"source", SOURCE},
                        {"binding",
                         {{"rule", "reuse"},
                          {"clause_index", 0},
                          {"choices", 5},
                          {"slots", 3},
                          {"contract_id", "ref"}}}};
        JsonOut out;
        REQUIRE(anpm_count_clarification_resolve_reply(
                    pending.dump().c_str(), "Yes, repeats are allowed except in the last field.",
                    &out.raw) == 1);
        json r1 = out.parse();
        out.reset();
        REQUIRE(r1.at("resolved").get<std::string>().find("except in the last field") != std::string::npos);
        REQUIRE(r1.at("resolved").get<std::string>().find("How many codes") != std::string::npos);
        REQUIRE(r1.at("handoff").is_null());

        REQUIRE(anpm_count_clarification_resolve_reply(pending.dump().c_str(), "Yes.", &out.raw) == 1);
        REQUIRE(out.parse().at("handoff").at("choices").get<int>() == 5);
        out.reset();

        REQUIRE(anpm_count_clarification_resolve_reply(pending.dump().c_str(), "Yes, allow reuse.",
                                                       &out.raw) == 1);
        REQUIRE(out.parse().at("handoff").at("choices").get<int>() == 5);
        out.reset();

        REQUIRE(anpm_count_clarification_resolve_reply(
                    pending.dump().c_str(),
                    "Order matters and repetition is allowed. Each position independently selects from the entire original set.",
                    &out.raw) == 1);
        REQUIRE(!out.parse().at("handoff").is_null());
        out.reset();

        for (const char *phrase : {"No, allow reuse.",
                                   "Yes, allow reuse except at the last position.",
                                   "Yes, repeats are allowed.",
                                   "Allow reuse except in the last field."}) {
            REQUIRE_MSG(anpm_count_clarification_resolve_reply(pending.dump().c_str(), phrase,
                                                               &out.raw) == 1,
                        phrase);
            json rp = out.parse();
            out.reset();
            REQUIRE(rp.at("handoff").is_null());
            REQUIRE(rp.at("resolved").get<std::string>().find(phrase) != std::string::npos);
        }

        REQUIRE(anpm_count_clarification_resolve_reply(pending.dump().c_str(), "No.", &out.raw) == 1);
        REQUIRE(out.parse().at("handoff").is_null());
        out.reset();

        REQUIRE(anpm_count_clarification_resolve_reply(pending.dump().c_str(), "What is RAM?",
                                                       &out.raw) == 0);
    }
}

/* ============================================================================
 * 11. test_count_set_language.py
 * ============================================================================ */
void test_set_language() {
    std::cout << "Running test_set_language...\n";
    json model = {
        {"formal",
         {{"types", {{"string", {{"plural", "strings"}}}}},
          {"slots",
           {{"alphabet", json::array({"alphabet"})},
            {"pos", json::array({"position"})},
            {"elem", json::array({"symbol"})},
            {"make", json::array({"form"})},
            {"total", json::array({"how many"})},
            {"repeat_noun", json::array({"repetition", "repeat"})},
            {"allow", json::array({"allowed"})}}},
          {"vocab",
           {{"length", json::array({"length"})},
            {"permit", json::array()},
            {"auxgoal", json::array({"be formed"})}}},
          {"elements", json::object()}}},
        {"notation", {{"braces", json::array({"example"})}}},
        {"coordinate",
         {{"ordered pair",
           {{"plural", "ordered pairs"}, {"arity", 2}, {"receipts", json::array({"example"})}}}}},
        {"letters", json::object()}};

    auto read_sl = [&](const std::string &p, json &out_j) -> int {
        JsonOut out;
        json req = {{"action", "read"}, {"model", model}, {"prompt", p}};
        int rc = anpm_count_set_language_parse(nullptr, req.dump().c_str(), nullptr, nullptr, &out.raw);
        if (rc == 1) out_j = out.parse();
        return rc;
    };

    json res;
    // 1. members are not cardinal operands
    REQUIRE(read_sl("How many strings of length 4 over {1,3,0} are possible?", res) == 1);
    REQUIRE(res.at("choices").get<int>() == 3);
    REQUIRE(res.at("slots").get<int>() == 4);
    REQUIRE(res.at("evidence").at("choices").at("members") == json::array({"1", "3", "0"}));

    // 2. fixed arity without any numerals
    REQUIRE(read_sl("How many ordered pairs over {A,M,R} are possible?", res) == 1);
    REQUIRE(res.at("choices").get<int>() == 3);
    REQUIRE(res.at("slots").get<int>() == 2);

    // 3. whole question qualifies
    for (const char *sfx : {" The entries have to differ.",
                            " Only count pairs beginning with M.",
                            " Can you list them as well?"}) {
        REQUIRE_MSG(read_sl(std::string("How many ordered pairs over {A,M,R} are possible?") + sfx,
                            res) == 0,
                    sfx);
    }

    // 4. ambiguous alphabets
    JsonOut out;
    for (const char *bad : {"A, A", "A, a", "A..Z", "A, B, ...", "A, Beta"}) {
        REQUIRE_MSG(anpm_count_set_language_parse(
                        nullptr, json{{"action", "atoms"}, {"text", bad}}.dump().c_str(), nullptr,
                        nullptr, &out.raw) == 0,
                    bad);
    }
    REQUIRE(anpm_count_set_language_parse(
                nullptr,
                json{{"action", "population"},
                     {"prompt", "over {A,B} or over {B,C}"},
                     {"verified", {{"braces", true}}}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out.raw) == 0);
}

/* ============================================================================
 * 12. Submodule C ABI coverage: tiles, narratives, finite_relations, sequence,
 *     relational_scope, constructors, slot_interventions
 * ============================================================================ */
void test_remaining_submodules() {
    std::cout << "Running test_remaining_submodules...\n";
    JsonOut out;

    // 1. Tiles: tokens + template + from_sources + read
    {
        REQUIRE(anpm_count_tiles_eval(
                    nullptr,
                    json{{"action", "tokens"}, {"prompt", "Choose 4 marks for 3 slots."}}.dump().c_str(),
                    nullptr, nullptr, &out.raw) == 1);
        REQUIRE(out.parse().is_array());
        out.reset();

        std::string tp = "Choose 4 colors for 3 slots. Order matters. Reuse is free. How many codes?";
        json row = make_scope_fixture(tp, "colors", "slots", "codes", 4, 3, true, "t1");
        row["annotation"]["ordered_evidence"] = "Order matters";
        row["annotation"]["filled_evidence"] = "3 slots";
        row["annotation"]["independent_reuse_evidence"] = "Reuse is free";
        row["annotation"]["total_count_evidence"] = "How many codes";
        REQUIRE(anpm_count_tiles_eval(
                    nullptr,
                    json{{"action", "from_sources"}, {"rows", json::array({row})}}.dump().c_str(),
                    nullptr, nullptr, &out.raw) == 1);
        json tmod = out.parse();
        out.reset();
        REQUIRE(tmod.contains("head"));
        REQUIRE(tmod.contains("claims"));
    }

    // 2. Narratives: reverse_permission + compile_model + read
    {
        REQUIRE(anpm_count_narrative_eval(
                    nullptr,
                    json{{"action", "reverse_permission"},
                         {"prompt", "The same digit may be used more than once."}}
                        .dump()
                        .c_str(),
                    nullptr, nullptr, &out.raw) == 1);
        REQUIRE(out.parse().at("reversed").get<std::string>().find("cannot") != std::string::npos ||
                out.parse().at("reversed").get<std::string>().find("not") != std::string::npos);
        out.reset();

        std::string free_p =
            "Make 3-slot tags using 5 colors, where repeats can be used. How many tags?";
        std::string rest_p =
            "Make 3-slot tags using 5 colors, where repeats cannot be used. How many tags?";
        json stories = json::array({
            {{"qualified", true},
             {"free", free_p},
             {"restricted", rest_p},
             {"choices", 5},
             {"slots", 3},
             {"checks",
              json::array({{{"id", "c1"}, {"prompt", free_p}, {"expected", 125}, {"actual", 125}},
                           {{"id", "c2"}, {"prompt", rest_p}, {"expected", 60}, {"actual", 60}},
                           {{"id", "c3"}, {"prompt", "alt1"}, {"expected", 216}, {"actual", 216}},
                           {{"id", "c4"}, {"prompt", "alt2"}, {"expected", 625}, {"actual", 625}}})}},
        });
        REQUIRE(anpm_count_narrative_eval(
                    nullptr, json{{"action", "compile_model"}, {"stories", stories}}.dump().c_str(),
                    nullptr, nullptr, &out.raw) == 1);
        json nmod = out.parse();
        out.reset();
        REQUIRE(anpm_count_narrative_eval(
                    nullptr,
                    json{{"action", "read"},
                         {"model", nmod},
                         {"prompt", "Make 4-slot tags using 6 colors, where repeats can be used. How many tags?"}}
                        .dump()
                        .c_str(),
                    nullptr, nullptr, &out.raw) == 1);
        json nhit = out.parse();
        out.reset();
        REQUIRE(nhit.at("choices").get<int>() == 6);
        REQUIRE(nhit.at("slots").get<int>() == 4);
    }

    // 3. Constructors: result_types_propose
    {
        std::string tp = "Choose 4 colors for 3 slots. Order matters. Occupy all places. Reuse is free. How many records?";
        json row = make_scope_fixture(tp, "colors", "slots", "records", 4, 3, true, "rt1");
        REQUIRE(anpm_count_constructors_eval(
                    nullptr,
                    json{{"action", "result_types_propose"}, {"rows", json::array({row})}}.dump().c_str(),
                    nullptr, nullptr, &out.raw) == 1);
        REQUIRE(out.parse().is_array());
        out.reset();
    }

    // 4. Error handling & last_error
    {
        REQUIRE(anpm_count_scope_parse(nullptr, "{bad json", &out.raw) == -1);
        REQUIRE(std::strlen(anpm_counting_last_error()) > 0);
        REQUIRE(anpm_count_lesson_serve(nullptr, "", &out.raw) == -1);
        REQUIRE(std::strlen(anpm_counting_last_error()) > 0);
    }
}

/* ============================================================================
 * 13. Read-only live checkpoint verification on ~/.local/state/anpm/pathways
 * ============================================================================ */
void test_live_pathways_readonly() {
    const char *home = std::getenv("HOME");
    if (!home || !*home) return;
    fs::path live = fs::path(home) / ".local" / "state" / "anpm" / "pathways";
    if (!fs::is_directory(live)) {
        std::cout << "Skipping live pathways checks (directory not present).\n";
        return;
    }
    std::cout << "Running test_live_pathways_readonly on " << live << "...\n";
    std::string sp = live.string();
    JsonOut out;

    // A. Live inventory_count & integer_expression serving
    for (const auto &[q, want] : std::vector<std::pair<std::string, std::string>>{
             {"I have 5 apples and I eat 2 apples. How many apples are left?", "3 apples left."},
             {"If I have 2 apples and get 3 apples from another person, how many apples do I have now?",
              "5 apples now."},
             {"I have 5 peaches and get 1 peach from Alex. How many peaches do I have now?",
              "6 peaches now."},
             {"10 - 3", "7."},
         }) {
        int rc = anpm_count_lesson_serve(sp.c_str(), q.c_str(), &out.raw);
        REQUIRE_MSG(rc == 1, q + " err=" + anpm_counting_last_error());
        json r = out.parse();
        out.reset();
        REQUIRE_MSG(r.at("answer").get<std::string>() == want,
                    q + " got=" + r.at("answer").get<std::string>());
        REQUIRE(r.at("route").get<std::string>() == "moc");
        REQUIRE(r.at("decode_rows").get<int>() == 0);
    }

    // B. Live set_language + math_language (finite-language-facts.v1 / finite-language-grammar.v1)
    {
        int rc = anpm_count_set_language_parse(
            sp.c_str(), "How many strings of length 4 over {A, B, C} are possible?", nullptr, nullptr,
            &out.raw);
        REQUIRE_MSG(rc == 1, std::string("set_language lookup failed: ") + anpm_counting_last_error());
        json r = out.parse();
        out.reset();
        REQUIRE(r.at("choices").get<int>() == 3);
        REQUIRE(r.at("slots").get<int>() == 4);

        rc = anpm_count_set_language_parse(
            sp.c_str(), "How many ordered pairs over {A, B, C} are possible?", nullptr, nullptr,
            &out.raw);
        REQUIRE(rc == 1);
        r = out.parse();
        out.reset();
        REQUIRE(r.at("choices").get<int>() == 3);
        REQUIRE(r.at("slots").get<int>() == 2);

        // Restricted suffix must abstain
        REQUIRE(anpm_count_set_language_parse(
                    sp.c_str(),
                    "How many ordered pairs over {A, B, C} are possible? Only count pairs beginning with A.",
                    nullptr, nullptr, &out.raw) == 0);
    }

    // C. Live code_domain (ordered-code-types.v1)
    {
        int rc = anpm_count_code_domain_eval(
            sp.c_str(),
            "How many 4-character passwords are possible using {A, B, C} with repetition allowed?",
            nullptr, nullptr, &out.raw);
        REQUIRE_MSG(rc == 1, std::string("code_domain lookup failed: ") + anpm_counting_last_error());
        json r = out.parse();
        out.reset();
        REQUIRE(r.at("choices").get<int>() == 3);
        REQUIRE(r.at("slots").get<int>() == 4);

        // Leading zero unspecified -> abstains
        REQUIRE(anpm_count_code_domain_eval(
                    sp.c_str(),
                    "How many 3-digit PINs are possible using binary digits with repetition allowed?",
                    nullptr, nullptr, &out.raw) == 0);
        // Leading zero allowed -> hits
        rc = anpm_count_code_domain_eval(
            sp.c_str(),
            "How many 3-digit PINs are possible using binary digits with repetition allowed and a leading zero is allowed?",
            nullptr, nullptr, &out.raw);
        REQUIRE(rc == 1);
        r = out.parse();
        out.reset();
        REQUIRE(r.at("choices").get<int>() == 2);
        REQUIRE(r.at("slots").get<int>() == 3);
    }

    // D. Live repeated_choices_handle + bind_scope end-to-end on live checkpoints
    {
        std::string p = "How many strings of length 4 over {A, B, C} are possible?";
        int rc = anpm_count_scope_parse(
            sp.c_str(), json{{"action", "repeated_choices_handle"}, {"prompt", p}}.dump().c_str(),
            &out.raw);
        REQUIRE_MSG(rc == 1, std::string("repeated_choices_handle failed: ") + anpm_counting_last_error());
        json r = out.parse();
        out.reset();
        REQUIRE(r.at("answer").get<std::string>() == "81");
        REQUIRE(r.at("decode_rows").get<int>() == 0);
    }

    // E. Live tiles, predicate_store, relational_scope, sequence, finite_relation, narrative
    //    all load & decode live checkpoints cleanly with zero errors (rc == 0 or 1, never -1)
    {
        std::string probe = "How many 4-digit codes are possible using {A, B, C} with no repeats?";
        REQUIRE(anpm_count_tiles_eval(sp.c_str(), probe.c_str(), nullptr, nullptr, &out.raw) >= 0);
        out.reset();
        REQUIRE(anpm_count_predicate_store_query(sp.c_str(), probe.c_str(), nullptr, nullptr, &out.raw) >= 0);
        out.reset();
        REQUIRE(anpm_count_relational_scope_eval(sp.c_str(), probe.c_str(), nullptr, nullptr, &out.raw) >= 0);
        out.reset();
        REQUIRE(anpm_count_sequence_eval(sp.c_str(), probe.c_str(), nullptr, nullptr, &out.raw) >= 0);
        out.reset();
        REQUIRE(anpm_count_finite_relation_eval(sp.c_str(), probe.c_str(), nullptr, nullptr, &out.raw) >= 0);
        out.reset();
        REQUIRE(anpm_count_narrative_eval(sp.c_str(), probe.c_str(), nullptr, nullptr, &out.raw) >= 0);
        out.reset();
    }

    // F. Live 128-bit exactness check via live set_language + count_ordered_independent_choices graph:
    //    32^16 = 1208925819614629174706176 (exceeds uint64_t!)
    {
        std::string p128 =
            "How many strings of length 16 over {0,1,2,3,4,5,6,7,8,9,A,B,C,D,E,F,G,H,I,J,K,L,M,N,O,P,Q,R,S,T,U,V} are possible?";
        REQUIRE(anpm_count_scope_parse(
                    sp.c_str(), json{{"action", "repeated_choices_handle"}, {"prompt", p128}}.dump().c_str(),
                    &out.raw) == 1);
        REQUIRE(out.parse().at("answer").get<std::string>() == "1208925819614629174706176");
        out.reset();

        // Unverified / forged selected handoff must be rejected cleanly (returns 0)
        json forged = {{"prompt", "Resolved prompt."},
                       {"selected",
                        {{"prompt", "Resolved prompt."},
                         {"source", "Nonexistent source."},
                         {"choices", 5},
                         {"slots", 3},
                         {"source_contract", "forged"}}}};
        REQUIRE(anpm_count_numerical_handoff(sp.c_str(), forged.dump().c_str(), &out.raw) == 0);
    }

    // G. Live clarification_serve + resolve_reply + numerical_handoff on real live
    //    `counting_clarification` / `position_correspondence` checkpoint!
    {
        REQUIRE(anpm_count_clarification_serve(sp.c_str(), "What is the capital of France?", &out.raw) == 0);

        std::string live_corr =
            "Every badge has two mandatory numbered fields. Both wheels can independently receive any of eleven symbols. "
            "Using one symbol leaves the other wheel's options intact. How many finished badges are there?";
        REQUIRE(anpm_count_clarification_serve(sp.c_str(), live_corr.c_str(), &out.raw) == 1);
        json cl = out.parse();
        out.reset();
        REQUIRE(cl.at("variant").get<std::string>() == "learned_count_clarification");
        REQUIRE(cl.at("decode_rows").get<int>() == 0);
        json b = cl.at("clarification_binding");
        REQUIRE(b.at("choices").get<int>() == 11);
        REQUIRE(b.at("slots").get<int>() == 2);

        json pending = {{"source", live_corr}, {"binding", b}};
        REQUIRE(anpm_count_clarification_resolve_reply(pending.dump().c_str(), "yes", &out.raw) == 1);
        json rr = out.parse();
        out.reset();
        REQUIRE(rr.at("handoff").at("confirmed").get<bool>() == true);

        json ho_live = {{"prompt", rr.at("resolved")}, {"selected", rr.at("handoff")}};
        REQUIRE(anpm_count_numerical_handoff(sp.c_str(), ho_live.dump().c_str(), &out.raw) == 1);
        json hr = out.parse();
        out.reset();
        REQUIRE(hr.at("answer").get<std::string>() == "121");
        REQUIRE(hr.at("decode_rows").get<int>() == 0);

        // Changed alternative count (nine instead of eleven) -> 9^2 = 81
        std::string live_corr9 = replace_first(live_corr, "eleven", "nine");
        REQUIRE(anpm_count_clarification_serve(sp.c_str(), live_corr9.c_str(), &out.raw) == 1);
        json b9 = out.parse().at("clarification_binding");
        out.reset();
        REQUIRE(b9.at("choices").get<int>() == 9);
        json p9 = {{"source", live_corr9}, {"binding", b9}};
        REQUIRE(anpm_count_clarification_resolve_reply(p9.dump().c_str(), "yes", &out.raw) == 1);
        json rr9 = out.parse();
        out.reset();
        REQUIRE(anpm_count_numerical_handoff(
                    sp.c_str(),
                    json{{"prompt", rr9.at("resolved")}, {"selected", rr9.at("handoff")}}.dump().c_str(),
                    &out.raw) == 1);
        REQUIRE(out.parse().at("answer").get<std::string>() == "81");
        out.reset();
    }
}

} // namespace

int main() {
    auto run = [](const char *name, void (*fn)()) {
        std::cout << std::flush;
        try {
            fn();
        } catch (const std::exception &e) {
            record_failure(__FILE__, __LINE__, name, std::string("UNCAUGHT: ") + e.what());
        }
        std::cout << std::flush;
    };
    run("test_correspondence", test_correspondence);
    run("test_credentials", test_credentials);
    run("test_equivalence", test_equivalence);
    run("test_lesson", test_lesson);
    run("test_meaning_curriculum", test_meaning_curriculum);
    run("test_nonassertion", test_nonassertion);
    run("test_operand_relations", test_operand_relations);
    run("test_predicates", test_predicates);
    run("test_scope", test_scope);
    run("test_scope_clarification", test_scope_clarification);
    run("test_set_language", test_set_language);
    run("test_remaining_submodules", test_remaining_submodules);
    run("test_live_pathways_readonly", test_live_pathways_readonly);

    std::cout << "========================================\n";
    std::cout << "counting_test: " << g_passed << " checks passed, " << g_failed << " failed.\n";
    std::cout << "========================================\n";
    return g_failed == 0 ? 0 : 1;
}
