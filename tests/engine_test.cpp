#include "anpm/domains_core.h"
#include "anpm/engine.h"
#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/store.h"

#include <nlohmann/json.hpp>

#include <cmath>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <regex>
#include <sstream>
#include <string>
#include <vector>

using json = nlohmann::json;
namespace fs = std::filesystem;

namespace {

int g_checks = 0;
int g_tests = 0;

#define REQUIRE(cond)                                                                              \
    do {                                                                                           \
        ++g_checks;                                                                                \
        if (!(cond)) {                                                                             \
            std::cerr << "FAIL at " << __FILE__ << ":" << __LINE__ << ": " #cond                   \
                      << " | last_error='" << anpm_engine_last_error() << "'\n";                   \
            std::exit(1);                                                                          \
        }                                                                                          \
    } while (0)

char *c_strdup(const std::string &s) {
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    REQUIRE(p != nullptr);
    std::memcpy(p, s.data(), s.size() + 1);
    return p;
}

json take_engine_json(char *ptr) {
    REQUIRE(ptr != nullptr);
    json j = json::parse(ptr);
    anpm_engine_free(ptr);
    return j;
}

struct TempDir {
    fs::path path;
    explicit TempDir(const std::string &tag) {
        std::string tmpl = "/tmp/anpm_eng_test_" + tag + "_XXXXXX";
        std::vector<char> buf(tmpl.begin(), tmpl.end());
        buf.push_back('\0');
        char *made = ::mkdtemp(buf.data());
        REQUIRE(made != nullptr);
        path = made;
    }
    ~TempDir() {
        std::error_code ec;
        fs::remove_all(path, ec);
    }
};

std::string read_text_file(const fs::path &p) {
    std::ifstream in(p, std::ios::binary);
    REQUIRE(in.good());
    std::ostringstream ss;
    ss << in.rdbuf();
    return ss.str();
}

void write_bytes_file(const fs::path &p, const std::vector<uint8_t> &data) {
    fs::create_directories(p.parent_path());
    std::ofstream out(p, std::ios::binary);
    REQUIRE(out.good());
    out.write(reinterpret_cast<const char *>(data.data()), static_cast<std::streamsize>(data.size()));
    REQUIRE(out.good());
}

/* ============================================================================
 * 1. Conversation, Attachment & Execution Routes Tests
 * ============================================================================ */

struct ConvTeacherFixture {
    std::vector<std::string> seen;
    std::vector<json> histories;
};

int conv_fixture_dispatch(void *ctx, const char *req_json, char **resp_out, char **err_out) {
    (void)err_out;
    auto *f = static_cast<ConvTeacherFixture *>(ctx);
    json req = json::parse(req_json);
    std::string q = req.at("prompt").get<std::string>();
    f->seen.push_back(q);

    char *hm_out = nullptr;
    REQUIRE(anpm_conversation_teacher_messages(nullptr, q.c_str(), &hm_out) == 1);
    f->histories.push_back(take_engine_json(hm_out));

    /* Secondary probe must see empty history */
    char *probe_out = nullptr;
    REQUIRE(anpm_conversation_teacher_messages(nullptr, "changed inputs probe", &probe_out) == 1);
    REQUIRE(take_engine_json(probe_out).empty());

    json run = {{"id", std::to_string(f->seen.size())},
                {"prompt", q},
                {"route", "teacher"},
                {"teacher_provider", "research fixture"},
                {"prompt_rows", 19},
                {"decode_rows", 6},
                {"stages", json::array()},
                {"native", {{"id", "example"}}},
                {"program", json::array()},
                {"answer", "Please clarify the transfer."}};

    /* Parse simple test transfers for give / receive / hand */
    static const std::regex kObl(
        R"(^I have (\d+) ([a-z]+) and (give|receive|hand|offer) (\d+)(?: (?:of them|[a-z]+))? (?:to|from) (?:a|my) friend.*$)",
        std::regex::icase);
    static const std::regex kDbl(
        R"(^I have (\d+) ([a-z]+) and (give|receive|hand) (?:a|my) friend (\d+)(?: (?:of them|[a-z]+))?.*$)",
        std::regex::icase);
    std::smatch m;
    if (std::regex_match(q, m, kObl) || std::regex_match(q, m, kDbl)) {
        std::string cue = m[3].str();
        for (char &c : cue) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        if (cue == "give" || cue == "receive" || cue == "hand") {
            int64_t base = std::stoll(m[1].str());
            int64_t amt = std::stoll(m[4].str());
            std::string item = m[2].str();
            int64_t val = base + (cue == "receive" ? amt : -amt);
            run["answer"] = std::to_string(val) + " " + item + ".";
            run["learned_transfer"] = {{"value", val},
                                       {"unit", item},
                                       {"verified", true},
                                       {"owner", "speaker"}};
        }
    }
    *resp_out = c_strdup(run.dump());
    return 1;
}

void test_conversation_module() {
    ++g_tests;
    ConvTeacherFixture fx;
    std::string state = "{}";
    auto ask = [&](const std::string &q) -> json {
        char *res = nullptr;
        char *nst = nullptr;
        REQUIRE(anpm_conversation_resolve(state.c_str(), q.c_str(), R"({"save":false})",
                                          &conv_fixture_dispatch, &fx, &res, &nst) == 1);
        json out = take_engine_json(res);
        REQUIRE(nst != nullptr);
        state = nst;
        anpm_engine_free(nst);
        return out;
    };

    /* Exact original then follow-up with new numbers */
    std::string orig = "I have 11 apples and give 3 to a friend.";
    json r1 = ask(orig);
    REQUIRE(r1.at("answer") == "8 apples.");
    REQUIRE(fx.seen.size() == 1 && fx.seen[0] == orig);

    json r2 = ask("Then I give 2 of them to a friend.");
    REQUIRE(fx.seen.back() == "I have 8 apples and give 2 of them to a friend.");
    const auto &step0 = r2.at("conversation").at("steps").at(0);
    REQUIRE(step0.at("previous") == 8);
    REQUIRE(step0.at("source_turn") == 1);
    REQUIRE(step0.at("value") == 6);

    json r3 = ask("How many do I still have?");
    REQUIRE(r3.at("answer").get<std::string>().find("6 apples") != std::string::npos);
    REQUIRE(fx.seen.size() == 2);
    REQUIRE(fx.histories[0].empty() && fx.histories[1].empty());

    /* Reset, two items, ambiguity, grouped transfer, uncertainty, peer guard */
    fx = {};
    state = "{}";
    ask("I have 10 apples.");
    ask("I have 8 pears.");
    json amb = ask("Then I give a friend 1 of them.");
    REQUIRE(!amb.at("conversation").at("clarification").is_null());
    REQUIRE(fx.seen.empty());

    json grp = ask("I have 12 apples and give 3 to a friend, then I receive 4 pears from a friend.");
    REQUIRE(grp.at("route") == "teacher");
    REQUIRE(grp.at("teacher_provider") == "research fixture");
    REQUIRE(grp.at("answer") == "You have 9 apples and 12 pears.");
    REQUIRE(grp.at("prompt_rows") == 38);
    REQUIRE(ask("How many pears do I have now?").at("prompt_rows") == 0);

    json unc = ask("I might give a friend 2 apples tomorrow. How many do I have?");
    REQUIRE(unc.at("conversation").at("committed") == false);
    REQUIRE(unc.at("answer").get<std::string>().find('?') != std::string::npos);

    /* Peer total guard */
    json peer = ask("I have 19 stones and give 4 to Kim. How many stones does Kim hold now?");
    REQUIRE(!peer.at("conversation").at("clarification").is_null());

    /* Unverified second step rolls back first */
    fx = {};
    state = "{}";
    ask("I have 12 pears.");
    json before_st = json::parse(state).at("holdings");
    json fail_step = ask("Then I give 3 to a friend, then I offer 2 to my friend.");
    REQUIRE(fail_step.at("conversation").at("committed") == false);
    REQUIRE(json::parse(state).at("holdings") == before_st);
    REQUIRE(fail_step.at("conversation").at("steps").at(0).at("verified") == true);
    REQUIRE(fail_step.at("conversation").at("steps").at(1).at("verified") == false);

    /* Ordinary turn supplies bounded history to teacher for exact prompt */
    fx = {};
    state = "{}";
    ask("I have 7 apples.");
    json ord = ask("A friend gave someone else 9 apples. Does that change my count?");
    REQUIRE(!ord.at("conversation").at("prior_turns_sent_to_teacher").empty());
    REQUIRE(!fx.histories.back().empty());
    REQUIRE(fx.histories.back().size() == 2);
    REQUIRE(fx.histories.back()[0].at("role") == "user");
    REQUIRE(fx.histories.back()[1].at("role") == "assistant");
    REQUIRE(fx.histories.back()[1].at("content").get<std::string>().find("7 apples") !=
            std::string::npos);

    /* Double-object recipient-first */
    fx = {};
    state = "{}";
    ask("I have 14 stamps.");
    json dbl = ask("Then I hand a friend 5 stamps.");
    REQUIRE(dbl.at("conversation").at("steps").at(0).at("value") == 9);
    REQUIRE(dbl.at("conversation").at("steps").at(0).at("source_turn") == 1);
}

void test_attachment_and_execution_routes() {
    ++g_tests;
    TempDir tmp("att");
    /* Minimal valid PNG signature + 13-byte IHDR (width=16, height=8, bit_depth=8, color=2) */
    std::vector<uint8_t> png = {
        0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,
        0x00, 0x00, 0x00, 0x0D, 'I',  'H',  'D',  'R',
        0x00, 0x00, 0x00, 0x10, 0x00, 0x00, 0x00, 0x08,
        0x08, 0x02, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00};
    fs::path long_png = tmp.path / "very_long_oven_display_photograph_name.png";
    write_bytes_file(long_png, png);

    char *out = nullptr;
    REQUIRE(anpm_attachment_inspect(long_png.c_str(), &out) == 1);
    json info = take_engine_json(out);
    REQUIRE(info.at("valid_png") == true);
    REQUIRE(info.at("width") == 16 && info.at("height") == 8);
    REQUIRE(info.at("bit_depth") == 8 && info.at("color_type") == 2);
    REQUIRE(info.at("sha256").get<std::string>().size() == 64);
    REQUIRE(info.at("display_label").get<std::string>().find("\xe2\x80\xa6" "png") !=
            std::string::npos);

    fs::path bad_png = tmp.path / "not_a_png.png";
    write_bytes_file(bad_png, {'H', 'e', 'l', 'l', 'o'});
    REQUIRE(anpm_attachment_inspect(bad_png.c_str(), &out) == 0);
    json bad_info = take_engine_json(out);
    REQUIRE(bad_info.at("valid_png") == false);

    REQUIRE(anpm_attachment_inspect((tmp.path / "missing.png").c_str(), &out) == 0);
    json miss_info = take_engine_json(out);
    REQUIRE(miss_info.at("exists") == false);

    /* Execution routes */
    REQUIRE(anpm_execution_route_classify(R"({"action":"route_label","arm":{"elapsed_ms":0.001}})",
                                          &out) == 1);
    REQUIRE(take_engine_json(out).at("route_label") == "Unrecorded route");

    REQUIRE(anpm_execution_route_classify(
                R"({"action":"trace_label","trace":{"route":"inkling","admission":{"decision":"admitted"}}})",
                &out) == 1);
    REQUIRE(take_engine_json(out).at("trace_label") == "Inkling + pathway learning");

    REQUIRE(anpm_execution_route_classify(
                R"({"action":"route_groups","observations":[
                    {"series":"S1","route":"ANPM only","scope":"Full request","reference_scope":"Full ordinary request","id":"1","prompt":"p1","elapsed_ms":2.0,"reference_ms":20.0},
                    {"series":"S1","route":"ANPM only","scope":"Full request","reference_scope":"Full ordinary request","id":"2","prompt":"p2","elapsed_ms":4.0,"reference_ms":40.0},
                    {"series":"S1","route":"ANPM only","scope":"Full request","reference_scope":"Full ordinary request","id":"3","prompt":"p3","elapsed_ms":10.0,"reference_ms":100.0}
                ]})",
                &out) == 1);
    json grp = take_engine_json(out);
    REQUIRE(grp.size() == 1);
    REQUIRE(grp[0].at("count") == 3);
    REQUIRE(std::fabs(grp[0].at("median_ms").get<double>() - 4.0) < 1e-9);
    REQUIRE(std::fabs(grp[0].at("ref_median_ms").get<double>() - 40.0) < 1e-9);
    REQUIRE(std::fabs(grp[0].at("total_ms").get<double>() - 16.0) < 1e-9);

    /* Negative duration must fail */
    REQUIRE(anpm_execution_route_classify(
                R"({"action":"observation","series":"S","route":"R","scope":"Sc","id":"1","prompt":"p","ms":-1.0})",
                &out) == -1);
}

/* ============================================================================
 * 2. Request Plan, Conditional Plan & Plan Inspector Tests
 * ============================================================================ */

void test_request_plan_and_inspector() {
    ++g_tests;
    /* Only selected branch executes even when result is 0 */
    for (bool cond : {true, false}) {
        json plan = {
            {"steps", json::array({
                          {{"name", "result"},
                           {"output", "Count"},
                           {"select", json::array({"pred", "left", "right"})}},
                          {{"name", "right"},
                           {"output", "Count"},
                           {"when", json::array({"pred", false})}},
                          {{"name", "left"},
                           {"output", "Count"},
                           {"when", json::array({"pred", true})}},
                      })},
            {"seeds", {{"pred", json::array({"Boolean", cond})}}},
            {"step_outputs", {{"left", 7}, {"right", 0}}},
        };
        char *out = nullptr;
        REQUIRE(anpm_request_plan_parse(plan.dump().c_str(), &out) == 1);
        json res = take_engine_json(out);
        REQUIRE(res.at("values").at("result") == (cond ? 7 : 0));
        REQUIRE(res.at("executed") == json::array({cond ? "left" : "right"}));
        REQUIRE(res.at("events").at(cond ? "left" : "right") == "executed");
        REQUIRE(res.at("events").at(cond ? "right" : "left") == "skipped");
    }

    /* UNKNOWN never becomes else */
    {
        json plan = {
            {"steps", json::array({
                          {{"name", "result"},
                           {"output", "Count"},
                           {"select", json::array({"pred", "left", "right"})}},
                          {{"name", "right"},
                           {"output", "Count"},
                           {"when", json::array({"pred", false})}},
                          {{"name", "left"},
                           {"output", "Count"},
                           {"when", json::array({"pred", true})}},
                      })},
            {"seeds", {{"pred", json::array({"Boolean", {{"__unknown__", true}}})}}},
            {"step_outputs", {{"left", 7}, {"right", 0}}},
        };
        char *out = nullptr;
        REQUIRE(anpm_request_plan_parse(plan.dump().c_str(), &out) == 1);
        json res = take_engine_json(out);
        REQUIRE(res.at("values").at("result").at("__unknown__") == true);
        REQUIRE(res.at("executed").empty());
        REQUIRE(res.at("events").at("left") == "blocked");
        REQUIRE(res.at("events").at("right") == "blocked");
        REQUIRE(res.at("events").at("result") == "blocked");
    }

    /* Non-boolean predicate rejected */
    {
        json bad = {
            {"steps", json::array({{{"name", "left"},
                                    {"output", "Count"},
                                    {"when", json::array({"pred", true})}}})},
            {"seeds", {{"pred", json::array({"Boolean", 1})}}},
            {"execute", true},
        };
        char *out = nullptr;
        REQUIRE(anpm_request_plan_parse(bad.dump().c_str(), &out) == -1);
    }

    /* Type mismatch, missing ref, duplicate, cycle all rejected before execution */
    for (const json &bad_steps : std::vector<json>{
             json::array({{{"name", "value"}, {"output", "Price"}},
                          {{"name", "read"},
                           {"output", "Count"},
                           {"inputs", json::array({json::array({"value", "Count"})})}}}),
             json::array({{{"name", "read"},
                           {"output", "Count"},
                           {"inputs", json::array({json::array({"z", "Count"})})}}}),
             json::array({{{"name", "value"}, {"output", "Price"}},
                          {{"name", "value"}, {"output", "Price"}}}),
             json::array({{{"name", "loop"},
                           {"output", "Count"},
                           {"inputs", json::array({json::array({"loop", "Count"})})}}}),
         }) {
        json p = {{"steps", bad_steps}, {"seeds", json::object()}};
        char *out = nullptr;
        REQUIRE(anpm_request_plan_parse(p.dump().c_str(), &out) == -1);
    }

    /* Conditional bind coverage */
    std::string cond_prompt =
        "Read the oven temperature in Fahrenheit. If it is above 400 \xc2\xb0"
        "F, I need seven bags of oats. Otherwise I need three. "
        "At $6.55 per bag, what is the temperature, bag count and subtotal?";
    char *out = nullptr;
    REQUIRE(anpm_conditional_plan_handle(nullptr, cond_prompt.c_str(), R"({"action":"bind"})",
                                         nullptr, nullptr, &out) == 1);
    json bound = take_engine_json(out);
    REQUIRE(bound.at("kind") == "conditional");
    REQUIRE(bound.at("binding").at("unit") == "F");
    REQUIRE(bound.at("binding").at("yes") == 7);
    REQUIRE(bound.at("binding").at("no") == 3);
    REQUIRE(bound.at("binding").at("price") == "6.55");

    /* Invalid conditional variants must abstain */
    REQUIRE(anpm_conditional_plan_handle(
                nullptr,
                "Read the oven temperature in Fahrenheit. If it is above 400 \xc2\xb0"
                "C, I need seven bags of oats. Otherwise I need three. "
                "At $6.55 per bag, what is the temperature, bag count and subtotal?",
                R"({"action":"bind"})", nullptr, nullptr, &out) == 0);
    REQUIRE(out == nullptr);

    /* Plan inspector */
    json row = {{"name", "warm_dendrite_hit"},
                {"prompt", cond_prompt},
                {"answer", "399 \xc2\xb0" "F, 3 bags of oats, USD 6.33 before tax."},
                {"route", "moc"},
                {"execution_route", "ANPM + OCR"},
                {"wall_ms", 12.345},
                {"prompt_rows", 0},
                {"decode_rows", 0},
                {"passed", true},
                {"planner",
                 {{"directory_lookups", 0},
                  {"dendrite_hits", 1},
                  {"steps", json::array({{{"op", "resolve_subtotal"},
                                          {"status", "executed"},
                                          {"method", "dendrite"},
                                          {"value", "abc/2"}}})}}}};
    REQUIRE(anpm_plan_inspect(json{{"action", "planner_row"}, {"row", row}}.dump().c_str(), &out) ==
            1);
    json prow = take_engine_json(out);
    REQUIRE(prow.at("values").at(5) == "Pass");
    REQUIRE(prow.at("steps").at(0).at(2) == "Followed saved dendrite");
}

void test_conditional_plan_execution() {
    ++g_tests;
    fs::path seed_tar = "/home/david/projects/anpm/docs/experiments/2026-12-12-oven-retail-probe/execution-seed.tar.gz";
    if (!fs::is_regular_file(seed_tar)) return;

    TempDir tmp("cplan");
    std::string cmd = "tar -xzf \"" + seed_tar.string() + "\" -C \"" + tmp.path.string() + "\"";
    REQUIRE(std::system(cmd.c_str()) == 0);

    std::string prompt =
        "Read the oven temperature in Fahrenheit. If it is above 400 \xc2\xb0"
        "F, I need seven bags of oats. Otherwise I need three. "
        "At $6.55 per bag, what is the temperature, bag count and subtotal?";

    auto make_ocr = [](const std::string &val) {
        return json::array({{{"text", "OVEN"}, {"left", 0}, {"right", 180}, {"top", 0}, {"bottom", 15}},
                            {{"text", "SET TEMPERATURE"}, {"left", 50}, {"right", 250}, {"top", 20}, {"bottom", 40}},
                            {{"text", val}, {"left", 100}, {"right", 200}, {"top", 60}, {"bottom", 80}}});
    };

    /* First run discovers retail port via directory lookup and publishes dendrite */
    json opts1 = {{"reference", "2026-12-12T12:00:00+00:00"},
                  {"default_zone", "Asia/Tokyo"},
                  {"image", make_ocr("205 \xc2\xb0" "C")}};
    char *out = nullptr;
    REQUIRE(anpm_conditional_plan_handle(tmp.path.c_str(), prompt.c_str(), opts1.dump().c_str(),
                                         nullptr, nullptr, &out) == 1);
    json first = take_engine_json(out);
    REQUIRE(first.at("accepted") == true);
    REQUIRE(first.at("answer") == "401 \xc2\xb0" "F, 7 bags of oats, USD 45.85 before tax.");
    REQUIRE(first.at("planner").at("directory_lookups") == 1);
    REQUIRE(first.at("planner").at("dendrite_hits") == 0);
    REQUIRE(first.at("planner").at("dendrite_publication") == "qualified");

    /* Second run follows persisted dendrite without scanning directory */
    std::string prompt2 =
        "Read the oven temperature in Fahrenheit. If it is above 400 \xc2\xb0"
        "F, I need seven bags of oats. Otherwise I need three. "
        "At $2.11 per bag, what is the temperature, bag count and subtotal?";
    json opts2 = {{"reference", "2026-12-12T12:00:00+00:00"},
                  {"default_zone", "Asia/Tokyo"},
                  {"image", make_ocr("399 \xc2\xb0" "F")}};
    REQUIRE(anpm_conditional_plan_handle(tmp.path.c_str(), prompt2.c_str(), opts2.dump().c_str(),
                                         nullptr, nullptr, &out) == 1);
    json second = take_engine_json(out);
    REQUIRE(second.at("accepted") == true);
    REQUIRE(second.at("answer") == "399 \xc2\xb0" "F, 3 bags of oats, USD 6.33 before tax.");
    REQUIRE(second.at("planner").at("directory_lookups") == 0);
    REQUIRE(second.at("planner").at("dendrite_hits") == 1);
    REQUIRE(second.at("prompt_rows") == 0 && second.at("decode_rows") == 0);

    /* Missing image triggers clarification pathway with blocked steps */
    json opts_none = {{"reference", "2026-12-12T12:00:00+00:00"},
                      {"default_zone", "Asia/Tokyo"},
                      {"image", nullptr}};
    REQUIRE(anpm_conditional_plan_handle(tmp.path.c_str(), prompt.c_str(), opts_none.dump().c_str(),
                                         nullptr, nullptr, &out) == 1);
    json miss = take_engine_json(out);
    REQUIRE(miss.at("route_kind") == "anpm_clarification");
}

/* ============================================================================
 * 3. Next Concept Tests (Pure C++20 Ridge Fit & Nomination, ZERO numpy!)
 * ============================================================================ */

void test_next_concept_module() {
    ++g_tests;
    fs::path study = "/home/david/projects/anpm/docs/experiments/2026-12-12-next-concept";
    fs::path training_path = study / "training.json";
    fs::path model_path = study / "model.json";
    REQUIRE(fs::is_regular_file(training_path));
    REQUIRE(fs::is_regular_file(model_path));

    /* Fit in pure C++20 and verify exact parity with Python numpy model.json! */
    json training = json::parse(read_text_file(training_path));
    json expected_env = json::parse(read_text_file(model_path));

    char *out = nullptr;
    REQUIRE(anpm_next_concept_rank(
                json{{"action", "fit"}, {"examples", training.at("examples")}}.dump().c_str(),
                &out) == 1);
    json fit_res = take_engine_json(out);
    json got_model = fit_res.at("model");
    const json &exp_model = expected_env.at("model");
    REQUIRE(got_model.at("schema") == exp_model.at("schema"));
    REQUIRE(got_model.at("labels") == exp_model.at("labels"));
    REQUIRE(got_model.at("dimensions") == exp_model.at("dimensions"));
    REQUIRE(got_model.at("witnessed") == exp_model.at("witnessed"));
    REQUIRE(got_model.at("modifiers") == exp_model.at("modifiers"));
    REQUIRE(got_model.at("qualified_examples") == exp_model.at("qualified_examples"));
    REQUIRE(got_model.at("weights") == exp_model.at("weights"));
    REQUIRE(std::fabs(got_model.at("scale").get<double>() - exp_model.at("scale").get<double>()) <
            1e-12);

    auto make_q = [](const std::string &cue, const std::string &unit = "F",
                     const std::string &item = "oats", const std::string &extra = "") {
        return "Read the oven temperature in Fahrenheit. If it " + cue + " 375 \xc2\xb0" + unit +
               ", I need four bags of " + item +
               ". Otherwise I need two. Each bag costs $3.75. "
               "Report the temperature, bag count and subtotal." +
               extra;
    };

    /* 4 witnessed comparisons */
    for (auto [cue, exp_cmp] : std::vector<std::pair<std::string, std::string>>{
             {"exceeds", "above"},
             {"is colder than", "below"},
             {"meets or exceeds", "at least"},
             {"does not exceed", "at most"}}) {
        json req = {{"prompt", make_q(cue)}, {"model_path", model_path.string()}};
        REQUIRE(anpm_next_concept_rank(req.dump().c_str(), &out) == 1);
        json nom = take_engine_json(out);
        REQUIRE(nom.at("decision") == "accepted");
        REQUIRE(nom.at("comparison") == exp_cmp);
        REQUIRE(nom.at("binding").at("price") == "3.75");
        REQUIRE(nom.at("binding").at("yes") == 4);
    }

    /* 4 composed modifier combinations */
    for (auto [cue, exp_lbl] : std::vector<std::pair<std::string, std::string>>{
             {"is hotter than or equal to", "GE"},
             {"is no colder than", "GE"},
             {"is not warmer than", "LE"},
             {"is cooler than or equal to", "LE"}}) {
        json req = {{"prompt", make_q(cue)}, {"model_path", model_path.string()}};
        REQUIRE(anpm_next_concept_rank(req.dump().c_str(), &out) == 1);
        json nom = take_engine_json(out);
        REQUIRE(nom.at("witnessed") == false);
        REQUIRE(nom.at("composed") == true);
        REQUIRE(nom.at("label") == exp_lbl);
    }

    /* Unsafe or uncovered requests must abstain */
    for (const std::string &p : std::vector<std::string>{
             make_q("is strictly at least"),
             make_q("is near"),
             make_q("does not not exceed"),
             make_q("is almost warmer than"),
             make_q("is below", "C"),
             make_q("exceeds", "F", "rice"),
             make_q("exceeds", "F", "oats", " Place the order now."),
             make_q("is not almost above")}) {
        json req = {{"prompt", p}, {"model_path", model_path.string()}};
        REQUIRE(anpm_next_concept_rank(req.dump().c_str(), &out) == 0);
        json nom = take_engine_json(out);
        REQUIRE(nom.at("decision") == "abstained");
    }

    /* Corrupt model file must abstain */
    TempDir tmp("nc");
    fs::path corrupt = tmp.path / "bad.json";
    {
        std::ofstream os(corrupt);
        os << R"({"sha256":"invalid","model":{}})";
    }
    REQUIRE(anpm_next_concept_rank(
                json{{"prompt", make_q("exceeds")}, {"model_path", corrupt.string()}}.dump().c_str(),
                &out) == 0);
    REQUIRE(take_engine_json(out).at("decision") == "abstained");
}

/* ============================================================================
 * 4. Phrase Memory, Learning & Probe Tests
 * ============================================================================ */

int phrase_probe_lt_cb(void *ctx, const char *req_json, char **resp_out, char **err_out) {
    (void)err_out;
    auto *calls = static_cast<int *>(ctx);
    ++(*calls);
    json req = json::parse(req_json);
    std::string prompt = req.at("prompt").get<std::string>();
    static const std::regex kPair(R"(is (\d+) \xc2\xb0[FC]\. Evaluate:.*? (\d+) \xc2\xb0[FC]\.)");
    json bits = json::array();
    for (std::sregex_iterator it(prompt.begin(), prompt.end(), kPair), end; it != end; ++it) {
        int a = std::stoi((*it)[1].str());
        int b = std::stoi((*it)[2].str());
        bits.push_back(a < b ? 1 : 0);
    }
    REQUIRE(bits.size() == 3);
    json resp = {{"id", "probe-" + std::to_string(*calls)},
                 {"route", "inkling"},
                 {"finish_reason", "eos"},
                 {"answer", bits.dump()},
                 {"prompt_rows", 17},
                 {"decode_rows", 5}};
    *resp_out = c_strdup(resp.dump());
    return 1;
}

void test_phrase_memory_and_learning() {
    ++g_tests;
    TempDir tmp("phrase");
    fs::path store = tmp.path / "growing";
    const char *frame = "oven-temperature-to-bags|F|v1";
    const char *cue = "north of";

    /* Read-only empty store creates NO directories */
    char *out = nullptr;
    REQUIRE(anpm_phrase_memory_match(store.c_str(), frame, cue, &out) == 0);
    REQUIRE(take_engine_json(out).at("status") == "unseen");
    REQUIRE(anpm_phrase_memory_save(store.c_str(), R"({"action":"stats"})", &out) == 1);
    REQUIRE(take_engine_json(out).at("packed_binding_bytes") == 0);
    REQUIRE(!fs::exists(store));

    /* Publish, verify packed bytes == 33, receipt valid, hot hit, scoping */
    json pub = {{"context", frame},
                {"cue", cue},
                {"label", "GT"},
                {"observation", {{"request_id", "example"}}},
                {"qualification", {{"label", "GT"}, {"probes", json::array({true, true, false})}}}};
    REQUIRE(anpm_phrase_memory_save(store.c_str(), pub.dump().c_str(), &out) == 1);
    json rec = take_engine_json(out);
    REQUIRE(rec.at("status") == "admitted");
    REQUIRE(rec.at("label") == "GT");

    REQUIRE(anpm_phrase_memory_match(store.c_str(), frame, cue, &out) == 1);
    json hit = take_engine_json(out);
    REQUIRE(hit.at("label") == "GT");
    REQUIRE(hit.at("comparison") == "above");
    REQUIRE(anpm_phrase_memory_match(store.c_str(), "other-frame", cue, &out) == 0);
    anpm_engine_free(out);
    REQUIRE(anpm_phrase_memory_match(store.c_str(), frame, "south of", &out) == 0);
    anpm_engine_free(out);

    REQUIRE(anpm_phrase_memory_save(store.c_str(), R"({"action":"stats"})", &out) == 1);
    json st = take_engine_json(out);
    REQUIRE(st.at("packed_binding_bytes") == 33);
    REQUIRE(st.at("admitted") == 1 && st.at("rejected") == 0);

    /* Conflicting decision must fail */
    json conflict = pub;
    conflict["label"] = "LT";
    conflict["qualification"]["label"] = "LT";
    REQUIRE(anpm_phrase_memory_save(store.c_str(), conflict.dump().c_str(), &out) == -1);

    /* Rejection is durable and never a serving match */
    json rej = {{"context", frame},
                {"cue", "vague cue"},
                {"label", nullptr},
                {"observation", {{"request_id", "r2"}}},
                {"qualification", {{"label", nullptr}}}};
    REQUIRE(anpm_phrase_memory_save(store.c_str(), rej.dump().c_str(), &out) == 1);
    anpm_engine_free(out);
    REQUIRE(anpm_phrase_memory_match(store.c_str(), frame, "vague cue", &out) == 0);
    REQUIRE(take_engine_json(out).at("status") == "rejected");

    /* Phrase learning candidate, branch_witness, probe_rows, parse_probe, qualify & publish */
    std::string prompt =
        "Read the oven temperature in Fahrenheit. If the reading falls below 400 \xc2\xb0"
        "F, I need 2 bags of oats. Otherwise I need 5. "
        "At $6.09 per bag, what is the temperature, bag count and subtotal?";
    REQUIRE(anpm_phrase_learn(nullptr, json{{"action", "candidate"}, {"prompt", prompt}}.dump().c_str(),
                              nullptr, nullptr, &out) == 1);
    json cand = take_engine_json(out);
    REQUIRE(cand.at("cue") == "falls below");

    /* Negated vs vague cues */
    std::string vague =
        "Read the oven temperature in Fahrenheit. If the reading is roughly below 400 \xc2\xb0"
        "F, I need 2 bags of oats. Otherwise I need 5. "
        "At $6.09 per bag, what is the temperature, bag count and subtotal?";
    REQUIRE(anpm_phrase_learn(nullptr, json{{"action", "candidate"}, {"prompt", vague}}.dump().c_str(),
                              nullptr, nullptr, &out) == 0);

    /* Gate metadata branch_witness verification */
    std::string ex_prompt =
        "Read the oven temperature in Fahrenheit. If the reading exceeds 412 \xc2\xb0"
        "F, I need 2 bags of oats. Otherwise I need 5. "
        "At $6.09 per bag, what is the temperature, bag count and subtotal?";
    REQUIRE(anpm_phrase_learn(nullptr,
                              json{{"action", "candidate"}, {"prompt", ex_prompt}}.dump().c_str(),
                              nullptr, nullptr, &out) == 1);
    json ex_cand = take_engine_json(out);
    std::string good_ans =
        "Oven reading: 410 \xc2\xb0" "F\n"
        "Gate check: one setting (\xe2\x80\x9cSET TEMPERATURE\xe2\x80\x9d) and one unit (\xe2\x80\x9c" "F\xe2\x80\x9d) \xe2\x80\x94 identified.\n"
        "Since 410 \xc2\xb0" "F does not exceed 412 \xc2\xb0" "F, bag count: 5\n"
        "Subtotal: 5 \xc3\x97 $6.09 = $30.45";
    REQUIRE(anpm_phrase_learn(nullptr,
                              json{{"action", "branch_witness"},
                                   {"answer", good_ans},
                                   {"binding", ex_cand.at("binding")},
                                   {"measured", "410"},
                                   {"observed_units", json::array({"F"})}}
                                  .dump()
                                  .c_str(),
                              nullptr, nullptr, &out) == 1);
    REQUIRE(take_engine_json(out).at("branch") == false);

    /* Wrong observed_units rejected */
    REQUIRE(anpm_phrase_learn(nullptr,
                              json{{"action", "branch_witness"},
                                   {"answer", good_ans},
                                   {"binding", ex_cand.at("binding")},
                                   {"measured", "410"},
                                   {"observed_units", json::array({"C"})}}
                                  .dump()
                                  .c_str(),
                              nullptr, nullptr, &out) == 0);

    /* Full qualify + publish + lookup */
    std::string ord_ans = "400 \xc2\xb0" "F, 5 bags of oats, $30.45 before tax.";
    REQUIRE(anpm_phrase_learn(nullptr,
                              json{{"action", "branch_witness"},
                                   {"answer", ord_ans},
                                   {"binding", cand.at("binding")},
                                   {"measured", "400"}}
                                  .dump()
                                  .c_str(),
                              nullptr, nullptr, &out) == 1);
    json bw = take_engine_json(out);
    json obs = {{"prompt", prompt},
                {"request_id", "req1"},
                {"binding", cand.at("binding")},
                {"cue", cand.at("cue")},
                {"context_key", cand.at("context")},
                {"ordinary",
                 {{"id", "ord1"},
                  {"answer", ord_ans},
                  {"finish_reason", "eos"},
                  {"prompt_rows", 17},
                  {"decode_rows", 5},
                  {"branch_witness", bw},
                  {"observed_units", json::array({"F"})}}}};
    int probe_calls = 0;
    REQUIRE(anpm_phrase_learn(store.c_str(),
                              json{{"action", "qualify"}, {"observation", obs}, {"publish", true}}
                                  .dump()
                                  .c_str(),
                              &phrase_probe_lt_cb, &probe_calls, &out) == 1);
    json qres = take_engine_json(out);
    REQUIRE(probe_calls == 2);
    REQUIRE(qres.at("label") == "LT");
    REQUIRE(qres.at("probe_positions") == 44);
    REQUIRE(qres.at("teacher_positions") == 66);

    /* Lookup now hits LT -> "below" */
    REQUIRE(anpm_phrase_learn(store.c_str(),
                              json{{"action", "lookup"}, {"prompt", prompt}}.dump().c_str(),
                              nullptr, nullptr, &out) == 1);
    json lres = take_engine_json(out);
    REQUIRE(lres.at("matched") == true);
    REQUIRE(lres.at("binding").at("comparison") == "below");

    /* Direct anpm_phrase_probe smoke */
    int pcalls = 0;
    REQUIRE(anpm_phrase_probe(
                "1. The current oven reading is 100 \xc2\xb0" "F. Evaluate: the reading falls below 200 \xc2\xb0" "F.\n"
                "2. The current oven reading is 200 \xc2\xb0" "F. Evaluate: the reading falls below 200 \xc2\xb0" "F.\n"
                "3. The current oven reading is 250 \xc2\xb0" "F. Evaluate: the reading falls below 200 \xc2\xb0" "F.",
                nullptr, &phrase_probe_lt_cb, &pcalls, &out) == 1);
    REQUIRE(take_engine_json(out).at("answer") == "[1,0,0]");
    REQUIRE(pcalls == 1);

    /* Corrupt index gracefully defers */
    fs::path idx_path = store / "phrase-lessons-v1" / "bindings.bin";
    std::string raw_idx = read_text_file(idx_path);
    REQUIRE(raw_idx.size() > 33);
    raw_idx[raw_idx.size() - 33] = 4; /* corrupt decision byte without updating sha256 */
    std::ofstream ofs(idx_path, std::ios::binary);
    ofs.write(raw_idx.data(), static_cast<std::streamsize>(raw_idx.size()));
    ofs.close();
    REQUIRE(anpm_phrase_memory_match(store.c_str(), frame, cue, &out) == 0);
    anpm_engine_free(out);
}

/* ============================================================================
 * 5. Router Text & Live ARTR1 Binary Plist Tests
 * ============================================================================ */

void test_router_text_module() {
    ++g_tests;
    char *out = nullptr;
    REQUIRE(anpm_router_text_frame("Quick question: convert 10 C to F?", &out) == 1);
    json fr = take_engine_json(out);
    REQUIRE(fr.at("prefix") == "quick question");
    REQUIRE(fr.at("core") == "convert 10 C to F?");

    REQUIRE(anpm_router_text_frame("Do not convert this: what is 30 C in F?", &out) == 0);
    REQUIRE(out == nullptr);

    /* Nomination scoring & malformed rule handling */
    REQUIRE(anpm_router_text_nomination(
                "this is a question",
                R"([null, {"schema":"router-text.v1","use":"nomination","label":"x","features":[[]]}])",
                &out) == 0);
    REQUIRE(out == nullptr);

    json nom_rules = json::array({
        {{"schema", "router-text.v1"},
         {"use", "nomination"},
         {"label", "calendar"},
         {"features", json::array({"^what", "^what day", "day", "day tomorrow", "tomorrow", "what", "what day"})}},
    });
    REQUIRE(anpm_router_text_nomination("What day is tomorrow?", nom_rules.dump().c_str(), &out) == 1);
    json nom = take_engine_json(out);
    REQUIRE(nom.at("domain") == "calendar");
    REQUIRE(nom.at("authority") == "candidate only");
    REQUIRE(nom.at("score").get<double>() >= 0.65);

    /* Router text serve with admitted temperature pathway + scoped intro rule */
    TempDir tmp("rtext");
    anpm_store *st = anpm_store_open(tmp.path.c_str(), 64ULL * 1024ULL * 1024ULL, "always", 1,
                                     nullptr, nullptr);
    REQUIRE(st != nullptr);

    char *tb = nullptr, *tc = nullptr, *tcomp = nullptr;
    REQUIRE(anpm_temp_bind("Convert 20 \xc2\xb0" "C to \xc2\xb0" "F.", &tb) == 1);
    REQUIRE(anpm_temp_contract(tb, &tc) == 1);
    REQUIRE(anpm_temp_compose(tb, &tcomp) == 1);
    char cid[65]{};
    REQUIRE(anpm_contract_id(tc, cid) == 1);
    char *prov = nullptr;
    REQUIRE(anpm_store_admit(st, tc, tcomp, R"({"source":"test fixture"})", nullptr, &prov) == 1);
    anpm_store_free(prov);
    anpm_domains_core_free(tb);
    anpm_domains_core_free(tc);
    anpm_domains_core_free(tcomp);
    anpm_store_close(st);

    json model_ok = {
        {"store", tmp.path.string()},
        {"model",
         {{"schema", "anpm.router.rules.v1"},
          {"generation", 2},
          {"conflicts", json::array()},
          {"rules",
           json::array({{{"schema", "router-text.v1"},
                         {"use", "intro"},
                         {"prefix", "quick question"},
                         {"label", "temperature_conversion"},
                         {"scope_contract", std::string(cid)}}})}}}};
    REQUIRE(anpm_router_text_serve(model_ok.dump().c_str(), "Quick question: convert 10 C to F?",
                                   "2026-12-12T02:30:00+00:00", "UTC", &out) == 1);
    json srv = take_engine_json(out);
    REQUIRE(srv.at("run").at("answer") == "10 \xc2\xb0" "C = 50 \xc2\xb0" "F.");
    REQUIRE(srv.at("proof").at("domain") == "temperature_conversion");

    /* Opposite direction or missing scope_contract must abstain */
    REQUIRE(anpm_router_text_serve(model_ok.dump().c_str(), "Quick question: convert 68 F to C?",
                                   "2026-12-12T02:30:00+00:00", "UTC", &out) == 0);
    json model_unscoped = model_ok;
    model_unscoped["model"]["rules"][0].erase("scope_contract");
    REQUIRE(anpm_router_text_serve(model_unscoped.dump().c_str(),
                                   "Quick question: convert 20 C to F?",
                                   "2026-12-12T02:30:00+00:00", "UTC", &out) == 0);

    /* Read-only decode of live ARTR1 bplist00 router bank (if present) */
    const char *home = std::getenv("HOME");
    if (home && *home) {
        fs::path live = fs::path(home) / ".local/state/anpm/pathways";
        if (fs::is_regular_file(live / "router-teaching-v1/model.bin")) {
            /* Must not crash or fail on real bplist00 ARTR1 bank */
            int rc = anpm_router_text_nomination("What day is tomorrow?", live.c_str(), &out);
            REQUIRE(rc == 0 || rc == 1);
            if (out) anpm_engine_free(out);
        }
    }
}

/* ============================================================================
 * 6. Interval Binding & Induction Tests
 * ============================================================================ */

struct IntervalTeacherMock {
    bool reject_roles = false;
    bool bad_unit_read = false;
    int call_count = 0;
};

int interval_teacher_cb(void *ctx, const char *req_json, char **resp_out, char **err_out) {
    (void)err_out;
    auto *m = static_cast<IntervalTeacherMock *>(ctx);
    json req = json::parse(req_json);
    std::string kind = req.value("kind", "");
    json cfg = {{"adapter", "native"}, {"model", "mock-teacher"}};

    if (kind == "teacher_config") {
        *resp_out = c_strdup(cfg.dump());
        return 1;
    }
    ++m->call_count;
    if (kind == "structured") {
        std::string name = req.value("name", "");
        json ans_obj;
        if (name.find("-roles") != std::string::npos) {
            ans_obj = m->reject_roles
                          ? json{{"goal", "unclear"}, {"periods", "unknown"}}
                          : json{{"goal", "time outside both periods"},
                                 {"periods", "successive, disjoint durations"}};
        } else if (name == "unit-inherited") {
            ans_obj = {{"unit", "minutes"}, {"reading", "inherited"}};
        } else if (name == "unit-explicit") {
            ans_obj = m->bad_unit_read
                          ? json{{"unit", "minutes"}, {"reading", "explicit"}}
                          : json{{"unit", "seconds"}, {"reading", "explicit"}};
        } else {
            ans_obj = {{"short", "copy"}, {"plain", "copy"}, {"reordered", "copy"}};
        }
        json resp = {{"id", "struct-" + std::to_string(m->call_count)},
                     {"route", "inkling"},
                     {"finish_reason", "eos"},
                     {"prompt_rows", 10},
                     {"decode_rows", 5},
                     {"teacher_identity", cfg},
                     {"answer", ans_obj.dump()}};
        *resp_out = c_strdup(resp.dump());
        return 1;
    }
    if (kind == "worked") {
        std::string p = req.at("prompt").get<std::string>();
        std::string name = req.value("name", "");
        static const std::regex kNum(R"(\d+)");
        std::vector<int64_t> nums;
        for (std::sregex_iterator it(p.begin(), p.end(), kNum), end; it != end; ++it) {
            nums.push_back(std::stoll(it->str()));
        }
        REQUIRE(nums.size() == 3);
        int64_t mx = std::max({nums[0], nums[1], nums[2]});
        int64_t sum = nums[0] + nums[1] + nums[2];
        int64_t result = (name.find("-opposite") != std::string::npos) ? (sum - mx) : (2 * mx - sum);
        json resp = {{"id", "work-" + std::to_string(m->call_count)},
                     {"route", "inkling"},
                     {"finish_reason", "eos"},
                     {"prompt_rows", 12},
                     {"decode_rows", 6},
                     {"teacher_identity", cfg},
                     {"answer", "Calculation done.\nRESULT = " + std::to_string(result)}};
        *resp_out = c_strdup(resp.dump());
        return 1;
    }
    return -1;
}

void test_interval_induction_module() {
    ++g_tests;
    std::string source =
        "Lena used 20 minutes and then 20 minutes from a 60-minute break. How long was left?";
    std::string answer = "Lena had 20 minutes left. (60 - 20 - 20 = 20)";

    /* Literal lifting for both equation forms */
    char *out = nullptr;
    REQUIRE(anpm_interval_induction_qualify(
                nullptr,
                json{{"action", "literal"}, {"source", answer}, {"prompt", source}}.dump().c_str(),
                nullptr, nullptr, &out) == 1);
    json lit = take_engine_json(out);
    REQUIRE(lit.at("perm").at(0) == 2);
    REQUIRE(lit.at("value") == 20);

    REQUIRE(anpm_interval_induction_qualify(
                nullptr,
                json{{"action", "literal"},
                     {"source", "20 minutes (60 - (20 + 20) = 20)"},
                     {"prompt", source}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out) == 1);
    json lit2 = take_engine_json(out);
    REQUIRE(lit2.at("perm") == lit.at("perm"));
    REQUIRE(lit2.at("value") == 20);

    /* Bad answers rejected */
    for (const std::string &bad : std::vector<std::string>{
             "60 - 20 - 20 = 20", "20 minutes", "20 seconds (60 - 20 - 20 = 20)",
             "20 minutes (60 - 20 - 20 = 21)", answer + " 40 minutes",
             "20 minutes (3 / 60 - 20 - 20 = 20)"}) {
        REQUIRE(anpm_interval_induction_qualify(
                    nullptr,
                    json{{"action", "literal"}, {"source", bad}, {"prompt", source}}.dump().c_str(),
                    nullptr, nullptr, &out) == 0);
    }

    /* Full qualify -> serve -> boundaries */
    TempDir tmp("iv");
    REQUIRE(anpm_interval_serve(tmp.path.c_str(), source.c_str(), &out) == 0);

    /* Rejected roles audit writes zero .apm files */
    {
        TempDir tmp_rej("iv_rej");
        IntervalTeacherMock mock_rej;
        mock_rej.reject_roles = true;
        json req = {{"item",
                     {{"prompt", source},
                      {"teacher_id", "example"},
                      {"teacher_answer", answer},
                      {"teacher_finish", "eos"}}},
                    {"guess", "interval"},
                    {"skip_variants", true}};
        REQUIRE(anpm_interval_induction_qualify(tmp_rej.path.c_str(), req.dump().c_str(),
                                                &interval_teacher_cb, &mock_rej, &out) == 1);
        REQUIRE(take_engine_json(out).at("decision") == "withheld");
        REQUIRE(anpm_interval_serve(tmp_rej.path.c_str(), source.c_str(), &out) == 0);
    }

    /* Successful induction & serve */
    IntervalTeacherMock mock_ok;
    json qreq = {{"item",
                  {{"prompt", source},
                   {"teacher_id", "example"},
                   {"teacher_answer", answer},
                   {"teacher_finish", "eos"}}},
                 {"guess", "basic_math"},
                 {"skip_variants", true}};
    REQUIRE(anpm_interval_induction_qualify(tmp.path.c_str(), qreq.dump().c_str(),
                                            &interval_teacher_cb, &mock_ok, &out) == 1);
    REQUIRE(take_engine_json(out).at("decision") == "admitted");

    std::string sub_q =
        "Lena used 12 minutes and then 21 minutes from a 34-minute break. How long was left?";
    REQUIRE(anpm_interval_serve(tmp.path.c_str(), sub_q.c_str(), &out) == 1);
    json served = take_engine_json(out);
    REQUIRE(served.at("answer") == "1 minute");
    REQUIRE(served.at("prompt_rows") == 0 && served.at("decode_rows") == 0);

    /* Mutated wording or over-budget fails closed */
    REQUIRE(anpm_interval_serve(
                tmp.path.c_str(),
                "Lena used 20 minutes and simultaneously 20 minutes from a 60-minute break. How long was left?",
                &out) == 0);
    REQUIRE(anpm_interval_serve(
                tmp.path.c_str(),
                "Lena used 41 minutes and then 20 minutes from a 60-minute break. How long was left?",
                &out) == 0);

    /* Elliptical unit binding (moc_interval_binding.py) */
    std::string ellip =
        "During 62 minutes Rob ran for 15 minutes and later another 21 more. How long was left?";
    json ereq = {{"item",
                  {{"prompt", ellip},
                   {"teacher_id", "seen"},
                   {"teacher_answer", "26 minutes."},
                   {"teacher_finish", "eos"}}},
                 {"guess", "basic_math"}};

    /* Bad contrast unit read vetoes admission */
    {
        IntervalTeacherMock mock_bad;
        mock_bad.bad_unit_read = true;
        REQUIRE(anpm_interval_bind_qualify(tmp.path.c_str(), ereq.dump().c_str(),
                                           &interval_teacher_cb, &mock_bad, &out) == 1);
        REQUIRE(take_engine_json(out).at("decision") == "withheld");
        REQUIRE(anpm_interval_serve(tmp.path.c_str(), ellip.c_str(), &out) == 0);
    }

    /* Fresh store copy with valid elliptical binding */
    {
        TempDir tmp2("iv_ellip");
        IntervalTeacherMock m1;
        REQUIRE(anpm_interval_induction_qualify(tmp2.path.c_str(), qreq.dump().c_str(),
                                                &interval_teacher_cb, &m1, &out) == 1);
        anpm_engine_free(out);

        REQUIRE(anpm_interval_bind_qualify(tmp2.path.c_str(), ereq.dump().c_str(),
                                           &interval_teacher_cb, &m1, &out) == 1);
        REQUIRE(take_engine_json(out).at("decision") == "admitted");

        std::string ellip2 =
            "During 62 minutes Rob ran for 15 minutes and later another 15 more. How long was left?";
        REQUIRE(anpm_interval_serve(tmp2.path.c_str(), ellip2.c_str(), &out) == 1);
        REQUIRE(take_engine_json(out).at("answer") == "32 minutes");

        /* Zero remainder on positive-only linked wording must fail closed */
        std::string ellip_zero =
            "During 36 minutes Rob ran for 15 minutes and later another 21 more. How long was left?";
        REQUIRE(anpm_interval_serve(tmp2.path.c_str(), ellip_zero.c_str(), &out) == 0);
    }

    /* Concatenated RESULT markers test */
    {
        TempDir tmp_w("iv_worked");
        struct MarkerMock {
            std::string ans;
        };
        auto mcb = [](void *c, const char *req_j, char **resp_o, char **) -> int {
            auto *mm = static_cast<MarkerMock *>(c);
            json r = json::parse(req_j);
            json cfg = {{"adapter", "native"}, {"model", "mock"}};
            if (r.value("kind", "") == "teacher_config") {
                *resp_o = c_strdup(cfg.dump());
                return 1;
            }
            json resp = {{"id", "p1"},
                         {"route", "inkling"},
                         {"finish_reason", "eos"},
                         {"prompt_rows", 4},
                         {"decode_rows", 3},
                         {"teacher_identity", cfg},
                         {"answer", mm->ans}};
            *resp_o = c_strdup(resp.dump());
            return 1;
        };
        MarkerMock ok_m{"RESULT = 13RESULT = 13"};
        REQUIRE(anpm_interval_induction_qualify(
                    nullptr,
                    json{{"action", "worked"},
                         {"folder", tmp_w.path.string()},
                         {"label", "w0"},
                         {"prompt", source}}
                        .dump()
                        .c_str(),
                    +mcb, &ok_m, &out) == 1);
        REQUIRE(take_engine_json(out).at("value") == 13);

        MarkerMock bad_m{"RESULT = 31RESULT = 13"};
        REQUIRE(anpm_interval_induction_qualify(
                    nullptr,
                    json{{"action", "worked"},
                         {"folder", tmp_w.path.string()},
                         {"label", "w1"},
                         {"prompt", source}}
                        .dump()
                        .c_str(),
                    +mcb, &bad_m, &out) == -1);
    }
}

/* ============================================================================
 * 7. Top-Level Request Engine & Plugin Registration Tests
 * ============================================================================ */

struct EngineTeacherMock {
    int calls = 0;
    std::string answer = "Saturday, 2027-01-02";
    std::string finish = "eos";
    bool force_exhaust_once = false;
    bool inject_stale_clock = false;
};

int engine_teacher_cb(void *ctx, const char *req_json, char **resp_out, char **err_out) {
    (void)err_out;
    auto *m = static_cast<EngineTeacherMock *>(ctx);
    ++m->calls;
    json req = json::parse(req_json);
    std::string sys = req.at("messages").at(0).at("content").get<std::string>();
    std::string rendered =
        m->inject_stale_clock ? ("Current local calendar date in Asia/Tokyo: stale\n" + sys) : sys;

    if (m->force_exhaust_once && req.value("assistant_prefix", json(nullptr)).is_null()) {
        json resp = {{"id", "empty"},
                     {"rendered_prompt", rendered},
                     {"finish_reason", "limit"},
                     {"answer", ""},
                     {"engine_timings", {{"predicted_n", 10}}},
                     {"route", "inkling"},
                     {"prompt_rows", 42},
                     {"decode_rows", 10},
                     {"elapsed_ms", 13.0},
                     {"token_budget", {{"requested", nullptr}, {"effective", 10}, {"sampled", 10}}}};
        *resp_out = c_strdup(resp.dump());
        return 1;
    }

    json resp = {{"id", m->force_exhaust_once ? "complete" : "native-teacher"},
                 {"rendered_prompt", rendered},
                 {"finish_reason", m->finish},
                 {"answer", m->answer},
                 {"engine_timings", {{"predicted_n", 10}}},
                 {"route", "inkling"},
                 {"prompt_rows", 42},
                 {"decode_rows", 10},
                 {"elapsed_ms", 13.0}};
    *resp_out = c_strdup(resp.dump());
    return 1;
}

int test_plugin_handler(void *ctx, const char *store_path, const char *req_json,
                        char **run_patch_out) {
    (void)store_path;
    auto *hits = static_cast<int *>(ctx);
    json req = json::parse(req_json);
    if (req.at("prompt").get<std::string>() == "plugin magic trigger") {
        ++(*hits);
        json patch = {{"route", "moc"},
                      {"accepted", true},
                      {"variant", "custom_plugin"},
                      {"answer", "Plugin answered 42."},
                      {"prompt_rows", 0},
                      {"decode_rows", 0},
                      {"stages", json::array({{{"name", "custom_plugin"},
                                               {"label", "Custom plugin"},
                                               {"status", "ok"},
                                               {"details", {{"hit", true}}}}})}};
        *run_patch_out = c_strdup(patch.dump());
        return 1;
    }
    return 0;
}

void test_request_engine_module() {
    ++g_tests;
    TempDir tmp("engine");
    fs::path hist = tmp.path / "moc-runs.jsonl";
    const std::string query = "Give me tomorrow\xe2\x80\x99s weekday and ISO date in Tokyo.";

    /* 1. Calendar first encounter -> admission -> hit on Los Angeles / shifted instant */
    EngineTeacherMock mock;
    json opts = {{"instant", "2026-12-31T15:30:00+00:00"},
                 {"default_zone", "Asia/Tokyo"},
                 {"save", true},
                 {"history_path", hist.string()}};
    char *out = nullptr;
    REQUIRE(anpm_engine_ask(tmp.path.c_str(), query.c_str(), opts.dump().c_str(),
                            &engine_teacher_cb, &mock, nullptr, nullptr, &out) == 1);
    json first = take_engine_json(out);
    REQUIRE(mock.calls == 1);
    REQUIRE(first.at("route") == "inkling");
    REQUIRE(first.at("admission").at("decision") == "admitted");
    REQUIRE(first.at("candidate_program") ==
            json::array({"local_date", "shift_days", "weekday_iso"}));

    /* Second request on Los Angeles hits locally with 0 teacher calls (even with offline=true) */
    std::string la_query = "Give me tomorrow\xe2\x80\x99s weekday and ISO date in Los Angeles.";
    json opts_la = {{"instant", "2026-12-31T15:30:00+00:00"},
                    {"default_zone", "Asia/Tokyo"},
                    {"offline", true},
                    {"save", true},
                    {"history_path", hist.string()}};
    REQUIRE(anpm_engine_ask(tmp.path.c_str(), la_query.c_str(), opts_la.dump().c_str(),
                            &engine_teacher_cb, &mock, nullptr, nullptr, &out) == 1);
    json second = take_engine_json(out);
    REQUIRE(mock.calls == 1);
    REQUIRE(second.at("route") == "moc");
    REQUIRE(second.at("accepted") == true);
    REQUIRE(second.at("admission").at("decision") == "hit");
    REQUIRE(second.at("answer") == "Friday, 2027-01-01");
    REQUIRE(second.at("prompt_rows") == 0 && second.at("decode_rows") == 0);

    /* History JSONL has 2 lines */
    std::string htext = read_text_file(hist);
    REQUIRE(std::count(htext.begin(), htext.end(), '\n') == 2);

    /* 2. Temperature first encounter -> admission -> second hit */
    {
        EngineTeacherMock tmock;
        tmock.answer = "68 \xc2\xb0" "F";
        json topts = {{"instant", "2026-12-31T15:30:00+00:00"}, {"save", false}};
        REQUIRE(anpm_engine_ask(tmp.path.c_str(), "Convert 20 C to F.", topts.dump().c_str(),
                                &engine_teacher_cb, &tmock, nullptr, nullptr, &out) == 1);
        json tf = take_engine_json(out);
        REQUIRE(tf.at("admission").at("decision") == "admitted");
        REQUIRE(tmock.calls == 1);

        REQUIRE(anpm_engine_ask(tmp.path.c_str(), "Convert 10 C to F.", topts.dump().c_str(),
                                &engine_teacher_cb, &tmock, nullptr, nullptr, &out) == 1);
        json ts = take_engine_json(out);
        REQUIRE(tmock.calls == 1);
        REQUIRE(ts.at("route") == "moc");
        REQUIRE(ts.at("answer") == "10 \xc2\xb0" "C = 50 \xc2\xb0" "F.");
    }

    /* 3. Percentage teacher-graph compile -> admission -> second hit */
    {
        EngineTeacherMock pmock;
        pmock.answer = "9 litres\n60 * (15/100) = 9";
        json popts = {{"instant", "2026-12-31T15:30:00+00:00"}, {"save", false}};
        REQUIRE(anpm_engine_ask(tmp.path.c_str(), "What is 15% of 60 litres?", popts.dump().c_str(),
                                &engine_teacher_cb, &pmock, nullptr, nullptr, &out) == 1);
        json pf = take_engine_json(out);
        REQUIRE(pf.at("admission").at("decision") == "admitted");
        REQUIRE(pmock.calls == 1);

        REQUIRE(anpm_engine_ask(tmp.path.c_str(), "What is 3% of 90 litres?", popts.dump().c_str(),
                                &engine_teacher_cb, &pmock, nullptr, nullptr, &out) == 1);
        json ps = take_engine_json(out);
        REQUIRE(pmock.calls == 1);
        REQUIRE(ps.at("route") == "moc");
        REQUIRE(ps.at("answer").get<std::string>().rfind("2.7 litres.", 0) == 0);

        // A same-version roundtrip hid divergent keys between worker, CLI and
        // historical APMs. Pin the wire format, then restart on each old key.
        const auto canonical = pf.at("admission").at("contract");
        REQUIRE(canonical.at("policy") == "percentage-equation-v1");
        REQUIRE(canonical.at("graph_schema") == "anpm.expression-dag.v1");
        auto open = [](const TempDir &dir) {
            return anpm_store_open(dir.path.c_str(), 64ULL << 20, "always", 1, nullptr, nullptr);
        };
        auto *st = open(tmp);
        REQUIRE(st);
        char *row = nullptr;
        REQUIRE(anpm_store_lookup_execution(st, canonical.dump().c_str(), &row) == 1);
        auto record = json::parse(row);
        anpm_store_free(row);
        anpm_store_close(st);
        for (const char *schema : {"numeric-dag-v1", "moc.numeric-graph.v1"}) {
            auto prior = canonical;
            prior["policy"] = "teacher-graph-v1";
            prior["graph_schema"] = schema;
            TempDir saved("legacy-pct");
            st = open(saved);
            REQUIRE(st);
            char *receipt = nullptr;
            REQUIRE(anpm_store_admit(st, prior.dump().c_str(), record.at("program").dump().c_str(),
                                     R"({"source":"graph key regression"})",
                                     record.at("graph").dump().c_str(), &receipt) == 1);
            anpm_store_free(receipt);
            anpm_store_close(st);
            REQUIRE(anpm_engine_ask(saved.path.c_str(), "What is 3% of 90 litres?",
                                    R"({"offline":true,"read_only":true})", nullptr, nullptr,
                                    nullptr, nullptr, &out) == 1);
            const auto restored = take_engine_json(out);
            REQUIRE(restored.at("answer") == ps.at("answer"));
            REQUIRE(restored.at("admission").at("contract") == prior);
            REQUIRE(restored.at("foreground_teacher_calls").empty());
        }
    }

    /* 4. Auto-slot visible recovery runs once and accounts for both calls */
    {
        EngineTeacherMock rmock;
        rmock.answer = "408";
        rmock.force_exhaust_once = true;
        REQUIRE(anpm_engine_ask(tmp.path.c_str(), "What is 17 times 24?", R"({"save":false})",
                                &engine_teacher_cb, &rmock, nullptr, nullptr, &out) == 1);
        json rec = take_engine_json(out);
        REQUIRE(rmock.calls == 2);
        REQUIRE(rec.at("answer") == "408");
        REQUIRE(rec.at("prompt_rows") == 84 && rec.at("decode_rows") == 20);
        REQUIRE(rec.at("foreground_teacher_calls").size() == 2);
        REQUIRE(rec.at("native").at("visible_recovery").at("status") == "completed");
    }

    /* 5. Mixed wall-clock contamination is caught and returns error route */
    {
        EngineTeacherMock smock;
        smock.inject_stale_clock = true;
        REQUIRE(anpm_engine_ask(tmp.path.c_str(), "Describe the weather.",
                                R"({"instant":"2026-12-31T15:30:00+00:00","save":false})",
                                &engine_teacher_cb, &smock, nullptr, nullptr, &out) == 1);
        json bad = take_engine_json(out);
        REQUIRE(bad.at("route") == "error");
        REQUIRE(bad.at("answer").is_null());
        REQUIRE(bad.at("prompt_rows").is_null());
    }

    /* 6. Invalid clock / zone / prompt rejected cleanly before teacher */
    {
        EngineTeacherMock never;
        REQUIRE(anpm_engine_ask(tmp.path.c_str(), query.c_str(),
                                R"({"instant":"2026-12-31T15:30"})", &engine_teacher_cb, &never,
                                nullptr, nullptr, &out) == -1);
        REQUIRE(anpm_engine_ask(tmp.path.c_str(), query.c_str(),
                                R"({"instant":"2026-12-31T15:30:00+00:00","default_zone":"unknown/place"})",
                                &engine_teacher_cb, &never, nullptr, nullptr, &out) == -1);
        REQUIRE(anpm_engine_ask(tmp.path.c_str(), "   ", R"({"instant":"2026-12-31T15:30:00+00:00"})",
                                &engine_teacher_cb, &never, nullptr, nullptr, &out) == -1);
        REQUIRE(never.calls == 0);
    }

    /* 7. Plugin handler registration & unregistration */
    {
        int plugin_hits = 0;
        REQUIRE(anpm_engine_register_handler("test_plugin", ANPM_PRIO_PURCHASE_ROLES,
                                             &test_plugin_handler, &plugin_hits) == 1);
        REQUIRE(anpm_engine_ask(tmp.path.c_str(), "plugin magic trigger", R"({"offline":true})",
                                nullptr, nullptr, nullptr, nullptr, &out) == 1);
        json prun = take_engine_json(out);
        REQUIRE(plugin_hits == 1);
        REQUIRE(prun.at("route") == "moc");
        REQUIRE(prun.at("accepted") == true);
        REQUIRE(prun.at("answer") == "Plugin answered 42.");

        /* Unregister and verify it no longer fires */
        REQUIRE(anpm_engine_register_handler("test_plugin", 0, nullptr, nullptr) == 1);
        REQUIRE(anpm_engine_register_handler("test_plugin", 0, nullptr, nullptr) == 0);
        REQUIRE(anpm_engine_ask(tmp.path.c_str(), "plugin magic trigger", R"({"offline":true})",
                                nullptr, nullptr, nullptr, nullptr, &out) == 1);
        json after_unreg = take_engine_json(out);
        REQUIRE(plugin_hits == 1);
        REQUIRE(after_unreg.at("route") == "error");
        REQUIRE(after_unreg.at("foreground_teacher_calls").empty());
        for(int priority:{100,110,140,150,160,190,210,220,260,270,280,310,400,410,420,430,440,450,500}){
            plugin_hits=0;
            REQUIRE(anpm_engine_register_handler("audit",priority,&test_plugin_handler,&plugin_hits)==1);
            REQUIRE(anpm_engine_ask(tmp.path.c_str(),"plugin magic trigger",R"({"offline":true,"semantic_mode":"off"})",
                                    nullptr,nullptr,nullptr,nullptr,&out)==1);
            auto result=take_engine_json(out);
            REQUIRE(plugin_hits==1);
            REQUIRE(result.at("handler_attempts").at(0).at("priority")==priority);
            REQUIRE(!result.contains("semantic"));
            REQUIRE(anpm_engine_register_handler("audit",0,nullptr,nullptr)==1);
        }
        REQUIRE(anpm_engine_ask(tmp.path.c_str(),"example",R"({"semantic_mode":"invalid"})",nullptr,nullptr,nullptr,nullptr,&out)==-1);
        REQUIRE(anpm_engine_ask(tmp.path.c_str(),"example",R"({"read_only":true,"offline":true,"semantic_mode":"shadow","semantic_model":"/no/artifact"})",
                                nullptr,nullptr,nullptr,nullptr,&out)==1);
        auto unavailable=take_engine_json(out);
        REQUIRE(unavailable.at("semantic").at("decision")=="backend_failure");
        REQUIRE(unavailable.at("foreground_teacher_calls").empty());
    }
}

} // namespace

int main() {
    auto run_suite = [](const char *name, void (*fn)()) {
        std::cout << "[RUN ] " << name << std::endl;
        try {
            fn();
        } catch (const std::exception &e) {
            std::cerr << "[FAIL] " << name << ": uncaught exception: " << e.what() << "\n";
            std::exit(1);
        }
        std::cout << "[PASS] " << name << " (checks=" << g_checks << ")" << std::endl;
    };
    run_suite("conversation", test_conversation_module);
    run_suite("attachment_and_execution_routes", test_attachment_and_execution_routes);
    run_suite("request_plan_and_inspector", test_request_plan_and_inspector);
    run_suite("conditional_plan_execution", test_conditional_plan_execution);
    run_suite("next_concept", test_next_concept_module);
    run_suite("phrase_memory_and_learning", test_phrase_memory_and_learning);
    run_suite("router_text", test_router_text_module);
    run_suite("interval_induction", test_interval_induction_module);
    run_suite("request_engine", test_request_engine_module);

    std::cout << "engine_test: ALL " << g_tests << " suites (" << g_checks
              << " checks) PASSED!\n";
    return 0;
}
