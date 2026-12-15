#include "anpm/graph_codec.h"
#include "anpm/grounded.h"
#include "anpm/links.h"
#include "anpm/store.h"

#include <nlohmann/json.hpp>

#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <unistd.h>
#include <vector>

using json = nlohmann::json;
namespace fs = std::filesystem;

namespace {

int g_checks = 0;
int g_failures = 0;

#define REQUIRE(cond)                                                                             \
    do {                                                                                          \
        ++g_checks;                                                                               \
        if (!(cond)) {                                                                            \
            ++g_failures;                                                                         \
            std::cerr << "FAIL [" << __FILE__ << ":" << __LINE__ << "]: " #cond << "\n";          \
        }                                                                                         \
    } while (0)

struct CStr {
    char *p = nullptr;
    ~CStr() { anpm_grounded_free(p); }
    std::string str() const { return p ? std::string(p) : std::string(); }
    json parse() const { return p ? json::parse(p) : json(); }
};

struct TempDir {
    fs::path path;
    TempDir() {
        std::string tmpl = "/tmp/anpm_grounded_test_XXXXXX";
        std::vector<char> buf(tmpl.begin(), tmpl.end());
        buf.push_back('\0');
        char *d = ::mkdtemp(buf.data());
        REQUIRE(d != nullptr);
        if (d) path = d;
    }
    ~TempDir() {
        if (!path.empty()) {
            std::error_code ec;
            fs::remove_all(path, ec);
        }
    }
};

json make_dag(std::initializer_list<std::pair<const char *, std::vector<int>>> rows) {
    json nodes = json::array();
    for (const auto &[op, refs] : rows) {
        nodes.push_back({{"op", op}, {"inputs", refs}});
    }
    return json{{"schema", "anpm.grounded-dag.v1"},
                {"nodes", nodes},
                {"output", static_cast<int>(nodes.size()) - 1}};
}

json make_oven_obs(const std::vector<std::string> &labels, const std::string &title = "OVEN") {
    json arr = json::array();
    arr.push_back({{"text", title}, {"left", 0}, {"right", 150}, {"top", 0}, {"bottom", 10}});
    arr.push_back({{"text", "SET TEMPERATURE"}, {"left", 50}, {"right", 250}, {"top", 20}, {"bottom", 40}});
    for (size_t i = 0; i < labels.size(); ++i) {
        int top = 60 + 30 * static_cast<int>(i);
        arr.push_back({{"text", labels[i]}, {"left", 100}, {"right", 200}, {"top", top}, {"bottom", top + 20}});
    }
    return arr;
}

void admit_record(anpm_store *store, const json &contract, const json &graph,
                  const json &prov = {{"source", "unit-test"}}) {
    json prog = json::array();
    for (const auto &n : graph["nodes"]) prog.push_back(n["op"]);
    std::string cs = contract.dump();
    std::string ps = prog.dump();
    std::string es = prov.dump();
    std::string gs = graph.dump();
    char *out = nullptr;
    int rc = anpm_store_admit(store, cs.c_str(), ps.c_str(), es.c_str(), gs.c_str(), &out);
    if (out) anpm_store_free(out);
    REQUIRE(rc == 1);
}

void test_bind_and_contract() {
    std::cout << "Running test_bind_and_contract...\n";
    /* Temperature C->F worked */
    {
        CStr out;
        int rc = anpm_grounded_bind(
            "The dial reads 175 Celsius. Give the Fahrenheit equivalent and explain how you converted it.",
            nullptr, &out.p);
        REQUIRE(rc == 1);
        json b = out.parse();
        REQUIRE(b["domain"] == "temperature");
        REQUIRE(b["number"] == "175");
        CStr cout;
        REQUIRE(anpm_grounded_contract(out.p, &cout.p) == 1);
        json c = cout.parse();
        REQUIRE(c["operation"] == "worked_celsius_conversion");
        REQUIRE(c["format"] == "Conversion");
        REQUIRE(c["policy"] == "grounded-typed-v1");
    }
    /* Temperature F->C worked */
    {
        CStr out;
        int rc = anpm_grounded_bind("Convert 99 °F to Celsius and show your work.", nullptr, &out.p);
        REQUIRE(rc == 1);
        json b = out.parse();
        REQUIRE(b["domain"] == "temperature");
        REQUIRE(b["source_unit"] == "F");
        REQUIRE(b["number"] == "99");
        CStr cout;
        REQUIRE(anpm_grounded_contract(out.p, &cout.p) == 1);
        json c = cout.parse();
        REQUIRE(c["operation"] == "worked_fahrenheit_conversion");
        REQUIRE(c["format"] == "Reverse conversion");
    }
    /* Retail with word quantity and numeric quantity */
    {
        CStr out;
        int rc = anpm_grounded_bind(
            "For a shopping comparison, get the latest quoted price for oats and calculate the subtotal for three bags.",
            "{\"source\":\"fixture\"}", &out.p);
        REQUIRE(rc == 1);
        json b = out.parse();
        REQUIRE(b["domain"] == "retail");
        REQUIRE(b["count"] == 3);
        REQUIRE(b["observations"]["source"] == "fixture");
    }
    /* Calendar with curly apostrophe */
    {
        CStr out;
        int rc = anpm_grounded_bind(
            "Give tomorrow\xe2\x80\x99s weekday in Los Angeles and make an SVG ticket showing it",
            nullptr, &out.p);
        REQUIRE(rc == 1);
        json b = out.parse();
        REQUIRE(b["domain"] == "calendar");
        REQUIRE(b["zone"] == "America/Los_Angeles");
    }
    /* Oven, museum, radio */
    {
        CStr o1, o2, o3;
        REQUIRE(anpm_grounded_bind(
                    "In the attached picture, read the oven dial and explain why it is marked in two units.",
                    nullptr, &o1.p) == 1);
        REQUIRE(o1.parse()["domain"] == "oven");
        REQUIRE(anpm_grounded_bind(
                    "Turn the attached museum sketch into an interactive webpage and explain how the controls work.",
                    nullptr, &o2.p) == 1);
        REQUIRE(o2.parse()["domain"] == "museum");
        REQUIRE(anpm_grounded_bind(
                    "From the attached image of a radio panel, read its two scales, subtract the displayed values and write a script that logs the difference.",
                    nullptr, &o3.p) == 1);
        REQUIRE(o3.parse()["domain"] == "radio");
    }
    /* Extended domains: oven composition, linear factor, repeated choices */
    {
        CStr o1, o2, o3;
        REQUIRE(anpm_grounded_bind("What is the oven setting in Fahrenheit?", nullptr, &o1.p) == 1);
        REQUIRE(o1.parse()["target_unit"] == "F");
        REQUIRE(anpm_grounded_bind("Factor completely: 12x + 18.", nullptr, &o2.p) == 1);
        REQUIRE(o2.parse()["a"] == 12 && o2.parse()["b"] == 18 && o2.parse()["x"] == "x");
        REQUIRE(anpm_grounded_bind(
                    "A code has 4 positions and 6 symbols. Symbols can repeat. Every position must be filled. How many codes are possible?",
                    nullptr, &o3.p) == 1);
        REQUIRE(o3.parse()["choices"] == 6 && o3.parse()["slots"] == 4);
    }
    /* Out-of-scope prompts must return 0 */
    {
        CStr out;
        REQUIRE(anpm_grounded_bind("Convert -12.5 Celsius to Fahrenheit and email the results",
                                   nullptr, &out.p) == 0);
        REQUIRE(out.p == nullptr);
        REQUIRE(anpm_grounded_bind("What is the oven setting in C or F?", nullptr, &out.p) == 0);
        REQUIRE(anpm_grounded_bind("What is the oven's timer in F?", nullptr, &out.p) == 0);
        REQUIRE(anpm_grounded_bind("Return tomorrow's weekday in Paris and make an SVG ticket showing it.",
                                   nullptr, &out.p) == 0);
    }
}

void test_compile_validate_and_all_38_ops() {
    std::cout << "Running test_compile_validate_and_all_38_ops...\n";

    /* 1. Temperature C->F compile + validate + execute */
    json conv_graph = make_dag({{"source_celsius", {}},
                                {"scale_nine_fifths", {0}},
                                {"plus_32", {1}},
                                {"worked_conversion", {0, 2}}});
    {
        CStr bind_out;
        REQUIRE(anpm_grounded_bind(
                    "The dial reads 175 Celsius. Give the Fahrenheit equivalent and explain how you converted it.",
                    nullptr, &bind_out.p) == 1);
        /* Build compiler request payload */
        CStr req_out;
        REQUIRE(anpm_grounded_compile(bind_out.p, "{\"answer\":\"347 °F using C × 9/5 + 32\"}",
                                      &req_out.p) == 1);
        json req = req_out.parse();
        REQUIRE(req["target"] == "Conversion");
        REQUIRE(req["payload"]["temperature"] == 0);
        REQUIRE(req["payload"]["seed"] == 42);
        REQUIRE(req["payload"]["response_format"]["json_schema"]["schema"]["properties"]["nodes"]
                   ["items"]["properties"]["op"]["enum"]
                       .size() == 30);

        /* Compile from OpenAI teacher response */
        json openai_resp = {
            {"choices",
             json::array({{{"finish_reason", "stop"},
                           {"message", {{"content", json{{"nodes", conv_graph["nodes"]}}.dump()}}}}})}};
        CStr comp_out;
        REQUIRE(anpm_grounded_compile(bind_out.p, openai_resp.dump().c_str(), &comp_out.p) == 1);
        REQUIRE(comp_out.parse()["nodes"] == conv_graph["nodes"]);

        /* Validate teacher agreement: wrong answer rejected, unverified rejected, correct accepted */
        CStr ev_bad, ev_unv, ev_ok;
        REQUIRE(anpm_grounded_validate(conv_graph.dump().c_str(), bind_out.p,
                                       "{\"answer\":\"344 °F using C × 9/5 + 32\",\"verified\":true}",
                                       &ev_bad.p) == 0);
        REQUIRE(ev_bad.parse()["admitted"] == false);
        REQUIRE(anpm_grounded_validate(conv_graph.dump().c_str(), bind_out.p,
                                       "{\"answer\":\"347 °F using C × 9/5 + 32\",\"verified\":false}",
                                       &ev_unv.p) == 0);
        REQUIRE(anpm_grounded_validate(conv_graph.dump().c_str(), bind_out.p,
                                       "{\"answer\":\"347 °F using C × 9/5 + 32\",\"verified\":true}",
                                       &ev_ok.p) == 1);
        json okj = ev_ok.parse();
        REQUIRE(okj["admitted"] == true);
        REQUIRE(okj["provenance"]["teacher_sha256"].get<std::string>().size() == 64);

        /* Execute on changed input -12.5 C -> 9.5 F */
        CStr bind_neg, exec_out;
        REQUIRE(anpm_grounded_bind("Convert -12.5 Celsius to Fahrenheit and show the calculation",
                                   nullptr, &bind_neg.p) == 1);
        REQUIRE(anpm_grounded_execute(conv_graph.dump().c_str(), bind_neg.p, &exec_out.p) == 1);
        json ex = exec_out.parse();
        REQUIRE(ex["answer"].get<std::string>().find("9.5 \xc2\xb0" "F") != std::string::npos);
        REQUIRE(ex["trace"].size() == 4);
        REQUIRE(ex["trace"][3]["inputs"] == json::array({0, 2}));
    }

    /* 2. Negative DAG validation guards */
    {
        for (const json &bad : {make_dag({{"source_celsius", {}}, {"plus_32", {0}}}),
                                make_dag({{"source_celsius", {}}, {"source_png", {}}}),
                                make_dag({{"source_celsius", {}}, {"scale_nine_fifths", {2}}}),
                                make_dag({{"read_ocr", {}}})}) {
            CStr ev;
            REQUIRE(anpm_grounded_validate(bad.dump().c_str(), "\"Conversion\"", nullptr, &ev.p) == 0);
            REQUIRE(ev.parse()["valid"] == false);
        }
        json extra_field = make_dag({{"source_celsius", {}}});
        extra_field["nodes"][0]["value"] = "175";
        CStr ev;
        REQUIRE(anpm_grounded_validate(extra_field.dump().c_str(), "\"Celsius\"", nullptr, &ev.p) == 0);
    }

    /* 3. Temperature F->C (exact fraction + display + teacher equation verifier) */
    {
        json rev = make_dag({{"source_fahrenheit", {}},
                             {"minus_32", {0}},
                             {"scale_five_ninths", {1}},
                             {"worked_reverse_conversion", {0, 2}}});
        CStr b, ex, ev;
        REQUIRE(anpm_grounded_bind("Convert 99 °F to Celsius and show your work.", nullptr, &b.p) == 1);
        REQUIRE(anpm_grounded_execute(rev.dump().c_str(), b.p, &ex.p) == 1);
        REQUIRE(ex.parse()["answer"] == "(99 \xc2\xb0" "F \xe2\x88\x92 32) \xc3\x97 5/9 = 335/9 \xc2\xb0" "C.");
        REQUIRE(anpm_grounded_validate(rev.dump().c_str(), b.p,
                                       "\"(99 - 32) * 5 / 9 = 335/9; 335/9 °C\"", &ev.p) == 1);
        CStr ev_bad;
        REQUIRE(anpm_grounded_validate(rev.dump().c_str(), b.p,
                                       "\"(99 - 32) * 5 / 9 = 37; 37 °C\"", &ev_bad.p) == 0);
    }

    /* 4. Calendar timezone rebinding across UTC midnight */
    {
        json cal = make_dag({{"request_zone", {}},
                             {"reference_instant", {}},
                             {"local_date", {1, 0}},
                             {"add_one_day", {2}},
                             {"weekday", {3}},
                             {"svg_ticket", {0, 4}}});
        CStr b_seoul, ev_seoul;
        REQUIRE(anpm_grounded_bind(
                    "Return tomorrow's weekday in Seoul and create an SVG ticket displaying it.",
                    nullptr, &b_seoul.p) == 1);
        json spec_s = {{"binding", b_seoul.parse()}, {"instant", "2026-12-07T12:00:00+00:00"}};
        REQUIRE(anpm_grounded_validate(cal.dump().c_str(), spec_s.dump().c_str(), "\"Tuesday\"",
                                       &ev_seoul.p) == 1);

        CStr b_la, ex_la, ex_naive;
        REQUIRE(anpm_grounded_bind(
                    "Give tomorrow\xe2\x80\x99s weekday in Los Angeles and make an SVG ticket showing it",
                    nullptr, &b_la.p) == 1);
        json inp_la = {{"binding", b_la.parse()}, {"instant", "2026-12-07T00:05:00+00:00"}};
        REQUIRE(anpm_grounded_execute(cal.dump().c_str(), inp_la.dump().c_str(), &ex_la.p) == 1);
        std::string ans = ex_la.parse()["answer"].get<std::string>();
        REQUIRE(ans.find("Monday") != std::string::npos);
        REQUIRE(ans.find("Los Angeles") != std::string::npos);
        REQUIRE(ans.find("<svg") != std::string::npos);

        json inp_naive = {{"binding", b_la.parse()}, {"instant", "2026-12-07"}};
        REQUIRE(anpm_grounded_execute(cal.dump().c_str(), inp_naive.dump().c_str(), &ex_naive.p) == 0);
    }

    /* 5. Retail 5 ops */
    {
        json ret = make_dag({{"bag_count", {}},
                             {"retail_quote", {}},
                             {"unit_price", {1}},
                             {"multiply_price", {2, 0}},
                             {"quote_receipt", {1, 0, 3}}});
        json quote = {{"merchant", "North Mill"},
                      {"product", "Rolled Oats"},
                      {"currency", "USD"},
                      {"size", "2 lb bag"},
                      {"page", "https://example.org/oats"},
                      {"price", "4.75"},
                      {"fetched_utc", "2026-12-07T10:00:00+00:00"}};
        json inp = {{"binding", {{"domain", "retail"}, {"count", 4}}}, {"quote", quote}};
        CStr ex, ev;
        REQUIRE(anpm_grounded_execute(ret.dump().c_str(), inp.dump().c_str(), &ex.p) == 1);
        std::string ans = ex.parse()["answer"].get<std::string>();
        REQUIRE(ans.find("USD 19.00") != std::string::npos);
        REQUIRE(ans.find("North Mill") != std::string::npos);
        REQUIRE(anpm_grounded_validate(ret.dump().c_str(), inp.dump().c_str(),
                                       "\"North Mill sells oats at 4.75 each, subtotal 19.00.\"",
                                       &ev.p) == 1);
    }

    /* 6. Oven, Museum, Radio ops via inline OCR */
    {
        json oven_g = make_dag({{"source_png", {}},
                                {"read_ocr", {0}},
                                {"oven_readout", {1}},
                                {"equivalent_scales", {2}}});
        json inp = {{"binding", {{"domain", "oven"}}}, {"ocr", make_oven_obs({"200 °C", "392 °F"})}};
        CStr ex;
        REQUIRE(anpm_grounded_execute(oven_g.dump().c_str(), inp.dump().c_str(), &ex.p) == 1);
        REQUIRE(ex.parse()["answer"].get<std::string>().find("392") != std::string::npos);
    }
    {
        json mus_g = make_dag({{"source_png", {}},
                               {"read_ocr", {0}},
                               {"sketch_tabs", {1}},
                               {"render_tabs", {2}}});
        json ocr = json::array({
            {{"text", "Coastal Archive"}, {"left", 0}, {"right", 300}, {"top", 10}, {"bottom", 30}},
            {{"text", "Interaction notes"}, {"left", 0}, {"right", 300}, {"top", 50}, {"bottom", 70}},
            {{"text", "Boats tab -> Boathouse - Oak & cedar canoe"},
             {"left", 0}, {"right", 500}, {"top", 90}, {"bottom", 110}},
            {{"text", "Maps tab -> Chart Room - Sea atlas"},
             {"left", 0}, {"right", 500}, {"top", 120}, {"bottom", 140}},
        });
        json inp = {{"binding", {{"domain", "museum"}}}, {"ocr", ocr}};
        CStr ex;
        REQUIRE(anpm_grounded_execute(mus_g.dump().c_str(), inp.dump().c_str(), &ex.p) == 1);
        std::string ans = ex.parse()["answer"].get<std::string>();
        REQUIRE(ans.find("Oak &amp; cedar canoe") != std::string::npos);
        REQUIRE(ans.find("aria-controls=\"panel-1\"") != std::string::npos);
    }
    {
        json rad_g = make_dag({{"source_png", {}},
                               {"read_ocr", {0}},
                               {"tuner_readouts", {1}},
                               {"first_operand", {2}},
                               {"second_operand", {2}},
                               {"subtract_mhz", {3, 4}},
                               {"render_logger", {2, 5}}});
        json ocr = json::array({
            {{"text", "Tuner A"}, {"left", 20}, {"right", 180}, {"top", 10}, {"bottom", 30}},
            {{"text", "88.5 MHz"}, {"left", 40}, {"right", 160}, {"top", 40}, {"bottom", 60}},
            {{"text", "Tuner B"}, {"left", 220}, {"right", 380}, {"top", 10}, {"bottom", 30}},
            {{"text", "101.2 MHz"}, {"left", 240}, {"right", 360}, {"top", 40}, {"bottom", 60}},
            {{"text", "Difference = Tuner B - Tuner A"},
             {"left", 20}, {"right", 380}, {"top", 90}, {"bottom", 110}},
        });
        json inp = {{"binding", {{"domain", "radio"}}}, {"ocr", ocr}};
        CStr ex, ev;
        REQUIRE(anpm_grounded_execute(rad_g.dump().c_str(), inp.dump().c_str(), &ex.p) == 1);
        std::string ans = ex.parse()["answer"].get<std::string>();
        REQUIRE(ans.find("12.7 MHz") != std::string::npos);
        REQUIRE(ans.find("logDifference(101.2, 88.5);") != std::string::npos);
        REQUIRE(anpm_grounded_validate(
                    rad_g.dump().c_str(), inp.dump().c_str(),
                    "\"Tuner B is 101.2 MHz, Tuner A is 88.5 MHz, difference 12.7 MHz.\"",
                    &ev.p) == 1);
    }

    /* 7. Linear factor (5 ops) & Repeated choices (3 ops) = completing all 38 ops */
    {
        CStr b, comp, ex;
        REQUIRE(anpm_grounded_bind("Factor -14j+21.", nullptr, &b.p) == 1);
        REQUIRE(anpm_grounded_compile(b.p, "{\"divisor\":\"gcd(a,b)\",\"ordering\":\"(g,a/g,b/g)\"}",
                                      &comp.p) == 1);
        REQUIRE(anpm_grounded_execute(comp.p, b.p, &ex.p) == 1);
        REQUIRE(ex.parse()["answer"] == "7(-2j + 3)");
    }
    {
        CStr b, comp, ex;
        REQUIRE(anpm_grounded_bind(
                    "A code has 16 positions and 32 symbols. Symbols can repeat. Every position must be filled. How many codes are possible?",
                    nullptr, &b.p) == 1);
        REQUIRE(anpm_grounded_compile(b.p, "{\"hypothesis\":\"choices ** slots\"}", &comp.p) == 1);
        REQUIRE(anpm_grounded_execute(comp.p, b.p, &ex.p) == 1);
        REQUIRE(ex.parse()["answer"] == "1208925819614629174706176");
    }
}

void test_vision_and_museum_perception() {
    std::cout << "Running test_vision_and_museum_perception...\n";
    /* Vision parse oven & negative device checks */
    {
        CStr out;
        REQUIRE(anpm_grounded_vision_parse(make_oven_obs({"150 °C"}).dump().c_str(),
                                           "What is the oven setting in Fahrenheit?", &out.p) == 1);
        REQUIRE(out.parse()["values"]["C"] == "150");
        CStr bad1, bad2;
        REQUIRE(anpm_grounded_vision_parse(make_oven_obs({"150 °C"}, "WATER HEATER").dump().c_str(),
                                           "What is the oven setting in Fahrenheit?", &bad1.p) == 0);
        REQUIRE(anpm_grounded_vision_parse(make_oven_obs({"150 °C", "315 °F"}).dump().c_str(),
                                           "oven", &bad2.p) == 0);
    }
    /* Museum right_arrow pixel geometry */
    {
        /* Construct a clean 16x9 right-pointing arrow */
        json arrow = json::array();
        for (int x = 0; x <= 15; ++x) arrow.push_back({x, 4}); /* shaft across full width */
        arrow.push_back({10, 0});
        arrow.push_back({11, 1});
        arrow.push_back({12, 2});
        arrow.push_back({13, 3});
        arrow.push_back({13, 5});
        arrow.push_back({12, 6});
        arrow.push_back({11, 7});
        arrow.push_back({10, 8});
        CStr ok;
        REQUIRE(anpm_museum_perceive(json{{"pixels", arrow}}.dump().c_str(), &ok.p) == 1);
        REQUIRE(ok.parse()["right_arrow"] == true);

        /* Left-pointing arrow must fail */
        json left_arrow = json::array();
        for (int x = 0; x <= 15; ++x) left_arrow.push_back({x, 4});
        left_arrow.push_back({5, 0});
        left_arrow.push_back({4, 1});
        left_arrow.push_back({3, 2});
        left_arrow.push_back({2, 3});
        left_arrow.push_back({2, 5});
        left_arrow.push_back({3, 6});
        left_arrow.push_back({4, 7});
        left_arrow.push_back({5, 8});
        CStr no;
        REQUIRE(anpm_museum_perceive(json{{"pixels", left_arrow}}.dump().c_str(), &no.p) == 0);
        REQUIRE(no.parse()["right_arrow"] == false);
    }
    /* Real heldout museum PNG perception if present on host */
    fs::path museum_png = "/home/david/projects/anpm/docs/experiments/2026-12-07-grounded-pairs/heldout/museum.png";
    if (fs::is_regular_file(museum_png)) {
        CStr out;
        int rc = anpm_museum_perceive(json{{"image", museum_png.string()}}.dump().c_str(), &out.p);
        REQUIRE(rc == 1);
        json res = out.parse();
        REQUIRE(res["title"] == "Coastal Archive");
        REQUIRE(res["tabs"].size() == 2);
        REQUIRE(res["diagnostics"].size() == 2);
        REQUIRE(res["diagnostics"][0]["right_arrow"] == true);
        REQUIRE(res["diagnostics"][1]["right_arrow"] == true);
    }
}

void test_oven_composition_and_dendrite_discovery() {
    std::cout << "Running test_oven_composition_and_dendrite_discovery...\n";
    json oven_c = {{"domain", "oven"},
                   {"operation", "explain_dual_scale"},
                   {"format", "Oven report"},
                   {"policy", "grounded-typed-v1"}};
    json c2f_c = {{"domain", "temperature"},
                  {"operation", "worked_celsius_conversion"},
                  {"format", "Conversion"},
                  {"policy", "grounded-typed-v1"}};
    json f2c_c = {{"domain", "temperature"},
                  {"operation", "worked_fahrenheit_conversion"},
                  {"format", "Reverse conversion"},
                  {"policy", "grounded-typed-v1"}};
    json oven_g = make_dag({{"source_png", {}},
                            {"read_ocr", {0}},
                            {"oven_readout", {1}},
                            {"equivalent_scales", {2}}});
    json c2f_g = make_dag({{"source_celsius", {}},
                           {"scale_nine_fifths", {0}},
                           {"plus_32", {1}},
                           {"worked_conversion", {0, 2}}});
    json f2c_g = make_dag({{"source_fahrenheit", {}},
                           {"minus_32", {0}},
                           {"scale_five_ninths", {1}},
                           {"worked_reverse_conversion", {0, 2}}});

    /* 1. Oven composition guards & direction checks (test_oven_context.py parity) */
    {
        TempDir td;
        {
            CStr out;
            REQUIRE(anpm_oven_compose(td.path.c_str(), "What is the oven setting in Fahrenheit?",
                                      json{{"ocr", make_oven_obs({"10 °C"})}}.dump().c_str(),
                                      &out.p) == 0);
            REQUIRE(out.parse()["reason"].get<std::string>().find("Missing admitted") !=
                    std::string::npos);
        }
        anpm_store *s = anpm_store_open(td.path.c_str(), 16ULL << 20, "always", 1, nullptr, nullptr);
        REQUIRE(s != nullptr);
        admit_record(s, oven_c, oven_g);
        admit_record(s, c2f_c, c2f_g);
        admit_record(s, f2c_c, f2c_g);
        anpm_store_close(s);

        /* Without link -> rejected */
        {
            CStr out;
            REQUIRE(anpm_oven_compose(td.path.c_str(), "What is the oven setting in Fahrenheit?",
                                      json{{"ocr", make_oven_obs({"10 °C"})}}.dump().c_str(),
                                      &out.p) == 0);
            REQUIRE(out.parse()["reason"].get<std::string>().find("No validated") !=
                    std::string::npos);
        }

        /* Remember both links and verify C->F, F->C (exact fraction 335/9), disagreeing readout, and allow_direct */
        char *lout = nullptr;
        REQUIRE(anpm_link_remember(td.path.c_str(), oven_c.dump().c_str(), "convert_oven_C_to_F",
                                   c2f_c.dump().c_str(), "Celsius", "Fahrenheit", nullptr, nullptr,
                                   nullptr, &lout) == 1);
        anpm_store_free(lout);
        lout = nullptr;
        REQUIRE(anpm_link_remember(td.path.c_str(), oven_c.dump().c_str(), "convert_oven_F_to_C",
                                   f2c_c.dump().c_str(), "Fahrenheit", "Celsius", nullptr, nullptr,
                                   nullptr, &lout) == 1);
        anpm_store_free(lout);

        struct Case {
            const char *prompt;
            const char *printed;
            const char *expected;
        };
        for (const auto &tc : {Case{"What is the oven setting in C?", "113 °F", "45"},
                               Case{"How hot is the oven in F?", "10 °C", "50"},
                               Case{"Convert the oven setting to Celsius.", "99 °F", "335/9"}}) {
            CStr out;
            REQUIRE(anpm_oven_compose(td.path.c_str(), tc.prompt,
                                      json{{"ocr", make_oven_obs({tc.printed})}}.dump().c_str(),
                                      &out.p) == 1);
            json r = out.parse();
            REQUIRE(r["trace"]["result"] == tc.expected);
            REQUIRE(r["trace"]["link"]["registered"] == true);
            REQUIRE(r["trace"]["link"]["used"] == true);
            REQUIRE(r["trace"]["nodes"].size() == 6);
            REQUIRE(r["trace"]["nodes"][0]["op"] == "source_png");
            REQUIRE(r["trace"]["nodes"][1]["op"] == "read_ocr");
            REQUIRE(r["trace"]["edges"].back()["to"] == r["trace"]["nodes"][2]["id"]);
        }

        /* Disagreeing dual readout fails AFTER child execution */
        {
            CStr out;
            REQUIRE(anpm_oven_compose(td.path.c_str(), "What is the oven setting in Fahrenheit?",
                                      json{{"ocr", make_oven_obs({"150 °C", "315 °F"})}}.dump().c_str(),
                                      &out.p) == 0);
            json r = out.parse();
            REQUIRE(r["answer"].is_null());
            REQUIRE(r["reason"].get<std::string>().find("disagree") != std::string::npos);
            REQUIRE(r["trace"]["link"]["used"] == true);
            REQUIRE(r["trace"]["nodes"].size() == 6);
        }

        /* allow_direct when already in requested unit */
        {
            CStr out;
            REQUIRE(anpm_oven_compose(
                        td.path.c_str(), "What is the oven setting in Fahrenheit?",
                        json{{"ocr", make_oven_obs({"350 °F"})}, {"allow_direct", true}}.dump().c_str(),
                        &out.p) == 1);
            REQUIRE(out.parse()["answer"] == "350 \xc2\xb0" "F");
        }
    }

    /* 2. Archived dendrite discovery tests (test_grounded_dendrite_discovery.py parity) */
    fs::path study_dir = "/home/david/projects/anpm/docs/experiments/2026-12-07-dendrite-discovery/grounded";
    if (fs::is_regular_file(study_dir / "development.json")) {
        std::ifstream ifs(study_dir / "development.json");
        json dev = json::parse(ifs);
        auto make_lesson = [&](const std::string &id) -> json {
            for (const auto &c : dev) {
                if (c["id"] == id) {
                    std::ifstream tf(study_dir / "teacher" / (id + ".json"));
                    json t = json::parse(tf);
                    return json{{"schema", "anpm.oven-dendrite-observation.v1"},
                                {"image", (study_dir / "assets" / (id + ".png")).string()},
                                {"truth", c["truth"]},
                                {"prompt", c["prompt"]},
                                {"teacher", t}};
                }
            }
            return json();
        };
        json copper = make_lesson("copper");
        json brass = make_lesson("brass");

        /* Alternate target contract + restart + existing recovery */
        {
            TempDir td;
            CStr d1, d2, d3, d4;
            REQUIRE(anpm_grounded_dendrites_discover(
                        json{{"store_path", td.path.string()}, {"lesson", copper}}.dump().c_str(),
                        &d1.p) == 1);
            REQUIRE(anpm_grounded_dendrites_discover(
                        json{{"store_path", td.path.string()}, {"lesson", brass}}.dump().c_str(),
                        &d2.p) == 1);
            REQUIRE(d2.parse()["registered"].empty());

            anpm_store *s =
                anpm_store_open(td.path.c_str(), 16ULL << 20, "always", 1, nullptr, nullptr);
            admit_record(s, oven_c, oven_g);
            json alt_c = c2f_c;
            alt_c["operation"] = "independently-admitted-celsius";
            admit_record(s, alt_c, c2f_g);
            anpm_store_close(s);

            REQUIRE(anpm_grounded_dendrites_discover(td.path.c_str(), &d3.p) == 1);
            REQUIRE(d3.parse()["registered"].size() == 1);

            /* Resolve & compose using alternate endpoint */
            CStr res_out, comp_out;
            REQUIRE(anpm_grounded_dendrites_resolve(
                        td.path.c_str(), "{\"target_unit\":\"F\"}", &res_out.p) == 1);
            REQUIRE(res_out.parse()["target"]["operation"] == "independently-admitted-celsius");
            REQUIRE(anpm_oven_compose(td.path.c_str(), "What is the oven setting in Fahrenheit?",
                                      json{{"image", copper["image"]}}.dump().c_str(),
                                      &comp_out.p) == 1);
            REQUIRE(comp_out.parse()["trace"]["result"] == "185");
            REQUIRE(comp_out.parse()["trace"]["pathways"][1]["contract"]["operation"] ==
                    "independently-admitted-celsius");

            REQUIRE(anpm_grounded_dendrites_discover(td.path.c_str(), &d4.p) == 1);
            REQUIRE(d4.parse()["existing"].size() == 1);
        }

        /* Duplicate indistinguishable targets abstain */
        {
            TempDir td;
            anpm_store *s =
                anpm_store_open(td.path.c_str(), 16ULL << 20, "always", 1, nullptr, nullptr);
            admit_record(s, oven_c, oven_g);
            admit_record(s, c2f_c, c2f_g);
            json alt_c = c2f_c;
            alt_c["operation"] = "independently-admitted-celsius";
            admit_record(s, alt_c, c2f_g);
            anpm_store_close(s);

            CStr d1, d2;
            REQUIRE(anpm_grounded_dendrites_discover(
                        json{{"store_path", td.path.string()}, {"lesson", copper}}.dump().c_str(),
                        &d1.p) == 1);
            REQUIRE(anpm_grounded_dendrites_discover(
                        json{{"store_path", td.path.string()}, {"lesson", brass}}.dump().c_str(),
                        &d2.p) == 1);
            json d2j = d2.parse();
            REQUIRE(d2j["registered"].empty());
            int indist = 0;
            for (const auto &r : d2j["rejected"]) {
                if (r["reason"].get<std::string>().find("indistinguishable") != std::string::npos) {
                    ++indist;
                }
            }
            REQUIRE(indist == 2);
        }

        /* Repeated identical teacher call does not count as 2 changed readings; unrelated contract filtered */
        {
            TempDir td;
            anpm_store *s =
                anpm_store_open(td.path.c_str(), 16ULL << 20, "always", 1, nullptr, nullptr);
            admit_record(s, oven_c, oven_g);
            admit_record(s, c2f_c, c2f_g);
            anpm_store_close(s);

            for (int rep = 0; rep < 2; ++rep) {
                CStr r;
                REQUIRE(anpm_grounded_dendrites_discover(
                            json{{"store_path", td.path.string()}, {"lesson", copper}}.dump().c_str(),
                            &r.p) == 1);
                json rj = r.parse();
                REQUIRE(rj["registered"].empty());
                REQUIRE(rj["candidates"].size() == 1);
                REQUIRE(rj["candidates"][0]["observations"].size() == 1);
            }
            CStr filt;
            REQUIRE(anpm_grounded_dendrites_discover(
                        json{{"store_path", td.path.string()},
                             {"changed_contract", {{"domain", "weekday"}}}}
                            .dump()
                            .c_str(),
                        &filt.p) == 1);
            json fj = filt.parse();
            REQUIRE(fj["candidates"].empty() && fj["registered"].empty() &&
                    fj["existing"].empty() && fj["rejected"].empty());
            CStr acc;
            REQUIRE(anpm_grounded_dendrites_discover(
                        json{{"store_path", td.path.string()}, {"lesson", brass}}.dump().c_str(),
                        &acc.p) == 1);
            REQUIRE(acc.parse()["registered"].size() == 1);
        }

        /* Corrupt / tampered lesson variants rejected */
        {
            TempDir td;
            for (const char *kind : {"unit", "source", "image", "eos", "answer", "identity", "missing"}) {
                json v = copper;
                if (std::string(kind) == "unit") v["truth"]["target_unit"] = "C";
                else if (std::string(kind) == "source") v["truth"]["source_value"] = "15";
                else if (std::string(kind) == "image") v["image"] = brass["image"];
                else if (std::string(kind) == "eos") v["teacher"]["finish_reason"] = "limit";
                else if (std::string(kind) == "answer") v["teacher"]["answer"] = "It is 185 °C.";
                else if (std::string(kind) == "identity") v["teacher"]["id"] = "other";
                else v["image"] = (td.path / "no-image.png").string();
                CStr d;
                REQUIRE(anpm_grounded_dendrites_discover(
                            json{{"store_path", td.path.string()}, {"lesson", v}}.dump().c_str(),
                            &d.p) == 1);
                REQUIRE(!d.parse()["rejected"].empty());
            }
            REQUIRE(!fs::exists(td.path / "grounded-lessons" / "receipts"));
        }
    }
}

void test_scene_edit_intent_and_roundtrip() {
    std::cout << "Running test_scene_edit_intent_and_roundtrip...\n";
    /* 1. Edit intent parity */
    for (const char *yes : {"Please make it blue!", "paint this house #123456",
                            "make it blue and add a door", "paint the roof blue",
                            "make both blue", "Keep the sphere unchanged and paint the ring blue.",
                            "Leave the ball as it is, recolour the ring green"}) {
        CStr out;
        REQUIRE(anpm_scene_edit_intent(yes, &out.p) == 1);
        REQUIRE(out.parse()["is_edit"] == true);
    }
    for (const char *no : {"make it more concise", "generate a red house", "what is RAM?",
                           "Make the same studio still life: a red sphere on a floor.",
                           "Render a blue cone and make the cube green."}) {
        CStr out;
        REQUIRE(anpm_scene_edit_intent(no, &out.p) == 0);
        REQUIRE(out.parse()["is_edit"] == false);
    }

    /* 2. Synthetic ASG1 scene admit + lookup + constraints + bridge handle */
    TempDir td;
    json scene_nodes = json::array({
        {{"op", "Scene"}, {"label", "scene"}, {"args", json::array()}},
        {{"op", "PerspectiveCamera"}, {"label", "camera"}, {"args", {42, 1.3333333333333333, 0.1, 100}}},
        {{"op", "CylinderGeometry"}, {"args", {1, 1, 2, 24}}},
        {{"op", "MeshStandardMaterial"}, {"args", {{{"color", 0xffe122}, {"roughness", 0.5}}}}},
        {{"op", "Mesh"}, {"label", "body"}, {"args", {{{"ref", 2}}, {{"ref", 3}}}}},
        {{"op", "SphereGeometry"}, {"args", {0.6, 24, 16}}},
        {{"op", "MeshBasicMaterial"}, {"args", {{{"color", 0xda2222}}}}},
        {{"op", "Mesh"}, {"label", "ball"}, {"args", {{{"ref", 5}}, {{"ref", 6}}}}},
        {{"op", "add"}, {"args", {{{"ref", 0}}, {{"ref", 4}}, {{"ref", 7}}}}},
        {{"op", "output"}, {"args", {{{"ref", 0}}, {{"ref", 1}}}}},
    });
    std::string source_prompt =
        "Create a studio scene: a big vertical yellow cylinder sits on a white platform. "
        "Position a smaller red sphere behind the cylinder and to its left. "
        "View both objects from a slight angle. Use hard shadows and a warm backdrop.";
    std::string paraphrase_prompt =
        "Render a studio scene with a vertical large blue cylinder on a white platform. "
        "Set a smaller green ball to the left of the cylinder and behind it. "
        "Use a slightly angled view, a warm background and a hard shadow.";

    CStr adm_out;
    json spec = {{"prompt", source_prompt}, {"width", 1024}, {"height", 768}};
    int arc = anpm_scene_memory_admit(td.path.c_str(), spec.dump().c_str(),
                                      json{{"nodes", scene_nodes}}.dump().c_str(),
                                      "{\"source\":\"unit-test\"}", &adm_out.p);
    REQUIRE(arc == 1);
    json adm = adm_out.parse();
    std::string gid = adm["graph_id"].get<std::string>();
    REQUIRE(gid.size() == 64);
    REQUIRE(adm["binding"]["ports"].size() == 2);

    /* Exact lookup */
    {
        CStr lout;
        REQUIRE(anpm_scene_memory_lookup(td.path.c_str(), spec.dump().c_str(), &lout.p) == 1);
        json hit = lout.parse();
        REQUIRE(hit["graph_id"] == gid);
        REQUIRE(hit["overrides"].empty());
        REQUIRE(hit["binding_evidence"]["kind"] == "material_template");
        REQUIRE(hit["answer"].get<std::string>().find("export function createScene(THREE)") == 0);
    }
    /* Typed constraints paraphrase lookup (reordered attrs + relations + color overrides) */
    {
        CStr lout;
        json pspec = {{"prompt", paraphrase_prompt}, {"width", 1024}, {"height", 768}};
        REQUIRE(anpm_scene_memory_lookup(td.path.c_str(), pspec.dump().c_str(), &lout.p) == 1);
        json hit = lout.parse();
        REQUIRE(hit["graph_id"] == gid);
        REQUIRE(hit["binding_evidence"]["kind"] == "typed_constraints");
        REQUIRE(hit["overrides"].size() == 2);
        /* material 3 (cylinder) -> blue 0x0000ff, material 6 (sphere) -> green 0x008000 */
        REQUIRE(hit["overrides"][0]["material_id"] == 3);
        REQUIRE(hit["overrides"][0]["rgb"] == 0x0000ff);
        REQUIRE(hit["overrides"][1]["material_id"] == 6);
        REQUIRE(hit["overrides"][1]["rgb"] == 0x008000);
        REQUIRE(hit["answer"].get<std::string>().find("\"color\":255") != std::string::npos);
        REQUIRE(hit["answer"].get<std::string>().find("\"color\":32768") != std::string::npos);
    }
    /* Changed constraint must abstain */
    {
        CStr lout;
        std::string changed = paraphrase_prompt;
        auto pos = changed.find("hard shadow");
        changed.replace(pos, 11, "soft shadow");
        json pspec = {{"prompt", changed}, {"width", 1024}, {"height", 768}};
        REQUIRE(anpm_scene_memory_lookup(td.path.c_str(), pspec.dump().c_str(), &lout.p) == 0);
        REQUIRE(lout.parse()["found"] == false);
    }
    /* Scene memory projection by graph_id */
    {
        CStr pout;
        REQUIRE(anpm_scene_memory_lookup(td.path.c_str(), json{{"graph_id", gid}}.dump().c_str(),
                                         &pout.p) == 1);
        json pr = pout.parse();
        REQUIRE(pr["id"] == gid);
        REQUIRE(pr["scene_id"] == 0);
        REQUIRE(pr["camera_id"] == 1);
        REQUIRE(pr["nodes"].size() == 10);
        REQUIRE(pr["nodes"][0]["family"] == "construct");
        REQUIRE(pr["nodes"][9]["family"] == "return");
        REQUIRE(pr["ports"][0]["bound"] == true);
    }
    /* Scene bridge handle hit + require_local deferred + submitted_prompt mismatch (-1) */
    {
        CStr hout;
        json bspec = {{"prompt", paraphrase_prompt},
                      {"width", 1024},
                      {"height", 768},
                      {"require_local", true}};
        REQUIRE(anpm_scene_bridge_handle(td.path.c_str(), bspec.dump().c_str(), &hout.p) == 1);
        json h = hout.parse();
        REQUIRE(h["accepted"] == true);
        REQUIRE(h["route"] == "moc");
        REQUIRE(h["execution_route"] == "ANPM only");
        REQUIRE(h["scene"]["graph_id"] == gid);

        CStr mout;
        json mspec = {{"prompt", "Unknown topology"},
                      {"width", 1024},
                      {"height", 768},
                      {"require_local", true}};
        REQUIRE(anpm_scene_bridge_handle(td.path.c_str(), mspec.dump().c_str(), &mout.p) == 0);
        REQUIRE(mout.parse()["route"] == "deferred");

        CStr eout;
        json espec = {{"prompt", "Unknown topology"},
                      {"width", 1024},
                      {"height", 768},
                      {"require_local", true},
                      {"submitted_prompt", "what day is today?"}};
        REQUIRE(anpm_scene_bridge_handle(td.path.c_str(), espec.dump().c_str(), &eout.p) == -1);
    }
}

void test_live_pathways_readonly() {
    fs::path live = "/home/david/.local/state/anpm/pathways";
    if (!fs::is_directory(live)) {
        std::cout << "Skipping live checkpoint checks (directory not present).\n";
        return;
    }
    std::cout << "Running test_live_pathways_readonly against " << live << "...\n";

    /* 1. Grounded handle: calendar hit on live checkpoint */
    {
        CStr out;
        int rc = anpm_grounded_handle(
            live.c_str(),
            "Return tomorrow's weekday in Seoul and create an SVG ticket displaying it.",
            "2026-12-07T12:00:00+00:00", nullptr, &out.p);
        REQUIRE(rc == 1);
        json r = out.parse();
        REQUIRE(r["accepted"] == true);
        REQUIRE(r["execution_route"] == "ANPM + clock");
        REQUIRE(r["answer"].get<std::string>().find("Tuesday") != std::string::npos);
    }

    /* 2. Grounded handle: oven composition hit on live oven + temperature + dendrite link */
    {
        CStr out;
        int rc = anpm_grounded_handle(
            live.c_str(), "What is the oven setting in Fahrenheit?",
            "2026-12-07T12:00:00+00:00",
            json{{"ocr", make_oven_obs({"215 °C"})}}.dump().c_str(), &out.p);
        REQUIRE(rc == 1);
        json r = out.parse();
        REQUIRE(r["accepted"] == true);
        REQUIRE(r["execution_route"] == "ANPM + OCR");
        REQUIRE(r["context_trace"]["result"] == "419");
    }

    /* 3. Grounded handle: oven missing image -> live admitted clarification pathway */
    {
        CStr out;
        int rc = anpm_grounded_handle(live.c_str(), "What is the oven setting in Fahrenheit?",
                                      "2026-12-07T12:00:00+00:00", nullptr, &out.p);
        REQUIRE(rc == 1);
        json r = out.parse();
        REQUIRE(r["accepted"] == true);
        REQUIRE(r["route_kind"] == "anpm_clarification");
        REQUIRE(r["execution_route"] == "ANPM clarification");
        REQUIRE(r["answer"].get<std::string>().find("Fahrenheit") != std::string::npos);
    }

    /* 4. Grounded handle: oven unreadable setting -> live admitted clarification + OCR */
    {
        CStr out;
        int rc = anpm_grounded_handle(
            live.c_str(), "How hot is the oven in Celsius?", "2026-12-07T12:00:00+00:00",
            json{{"ocr", make_oven_obs({"?"})}}.dump().c_str(), &out.p);
        REQUIRE(rc == 1);
        json r = out.parse();
        REQUIRE(r["accepted"] == true);
        REQUIRE(r["route_kind"] == "anpm_clarification");
        REQUIRE(r["execution_route"] == "ANPM clarification + OCR");
        REQUIRE(r["answer"].get<std::string>().find("Celsius") != std::string::npos);
    }

    /* 5. Grounded handle: live museum & radio checkpoints */
    {
        json mus_ocr = json::array({
            {{"text", "Maritime Hall"}, {"left", 0}, {"right", 300}, {"top", 10}, {"bottom", 30}},
            {{"text", "Interaction notes"}, {"left", 0}, {"right", 300}, {"top", 50}, {"bottom", 70}},
            {{"text", "Hull tab -> Main Deck - Pine planks"},
             {"left", 0}, {"right", 500}, {"top", 90}, {"bottom", 110}},
            {{"text", "Sail tab -> Rigging Loft - Canvas mainsail"},
             {"left", 0}, {"right", 500}, {"top", 120}, {"bottom", 140}},
        });
        CStr out;
        int rc = anpm_grounded_handle(
            live.c_str(),
            "Convert the attached museum sketch into an interactive web page and describe how the controls work.",
            "2026-12-07T12:00:00+00:00", json{{"ocr", mus_ocr}}.dump().c_str(), &out.p);
        REQUIRE(rc == 1);
        REQUIRE(out.parse()["answer"].get<std::string>().find("Maritime Hall") != std::string::npos);
    }
    {
        json rad_ocr = json::array({
            {{"text", "Tuner A"}, {"left", 20}, {"right", 180}, {"top", 10}, {"bottom", 30}},
            {{"text", "94.5 MHz"}, {"left", 40}, {"right", 160}, {"top", 40}, {"bottom", 60}},
            {{"text", "Tuner B"}, {"left", 220}, {"right", 380}, {"top", 10}, {"bottom", 30}},
            {{"text", "89.1 MHz"}, {"left", 240}, {"right", 360}, {"top", 40}, {"bottom", 60}},
            {{"text", "Difference = Tuner A - Tuner B"},
             {"left", 20}, {"right", 380}, {"top", 90}, {"bottom", 110}},
        });
        CStr out;
        int rc = anpm_grounded_handle(
            live.c_str(),
            "From a picture of a radio panel, read its two scales, subtract the displayed values and write a script that logs the difference.",
            "2026-12-07T12:00:00+00:00", json{{"ocr", rad_ocr}}.dump().c_str(), &out.p);
        REQUIRE(rc == 1);
        REQUIRE(out.parse()["answer"].get<std::string>().find("5.4 MHz") != std::string::npos);
    }

    /* 6. Live dendrites resolve + read-only dry_run discover (runs real Tesseract on 4 live PNGs!) */
    {
        CStr rc_f, rc_c, disc;
        REQUIRE(anpm_grounded_dendrites_resolve(live.c_str(), "{\"target_unit\":\"F\"}", &rc_f.p) == 1);
        REQUIRE(rc_f.parse()["resolved"] == true);
        REQUIRE(anpm_grounded_dendrites_resolve(live.c_str(), "{\"target_unit\":\"C\"}", &rc_c.p) == 1);
        REQUIRE(rc_c.parse()["resolved"] == true);

        REQUIRE(anpm_grounded_dendrites_discover(
                    json{{"store_path", live.string()}, {"dry_run", true}}.dump().c_str(),
                    &disc.p) == 1);
        json dj = disc.parse();
        REQUIRE(dj["registered"].empty());
        REQUIRE(dj["existing"].size() == 2);
        std::cout << "  Live dendrites verified: " << dj["existing"].size()
                  << " existing links (C->F and F->C)\n";
    }

    /* 7. Live scene checkpoints: decode & project ALL admitted scenes in ~/.local/state/anpm/pathways */
    {
        CStr all_out;
        REQUIRE(anpm_scene_memory_lookup(live.c_str(), "{\"list_all\":true}", &all_out.p) == 1);
        json all = all_out.parse();
        REQUIRE(all["scenes"].is_array());
        REQUIRE(all["scenes"].size() >= 15);
        for (const auto &sc : all["scenes"]) {
            REQUIRE(sc["format"] == "ASG1");
            REQUIRE(sc["nodes"].size() > 0);
            REQUIRE(sc["id"].get<std::string>().size() == 64);
            REQUIRE(!sc.contains("error"));
        }
        std::cout << "  Live scene checkpoints decoded & projected: " << all["scenes"].size() << "\n";

        /* Bridge lookup for the live studio still-life scene */
        CStr studio_out;
        json sspec = {
            {"prompt",
             "Make a studio still life: a large upright tangerine-orange ring stands on a pale gray floor. "
             "Put a smaller cobalt-blue sphere in front and to its right. "
             "View both objects at a slight angle so the hole is visible. "
             "Use a soft shadow and a cool background."},
            {"width", 1024},
            {"height", 768},
            {"require_local", true},
        };
        int src = anpm_scene_bridge_handle(live.c_str(), sspec.dump().c_str(), &studio_out.p);
        REQUIRE(src == 1);
        json sj = studio_out.parse();
        REQUIRE(sj["accepted"] == true);
        REQUIRE(sj["route"] == "moc");
        REQUIRE(sj["execution_route"] == "ANPM only");
        REQUIRE(sj["answer"].get<std::string>().find("export function createScene(THREE)") == 0);
        std::cout << "  Live studio scene bridge hit: " << sj["scene"]["graph_id"].get<std::string>().substr(0, 12)
                  << " (" << sj["scene"]["nodes"].size() << " nodes)\n";
    }
}

} // namespace

int main() {
    test_bind_and_contract();
    test_compile_validate_and_all_38_ops();
    test_vision_and_museum_perception();
    test_oven_composition_and_dendrite_discovery();
    test_scene_edit_intent_and_roundtrip();
    test_live_pathways_readonly();

    std::cout << "Completed " << g_checks << " checks with " << g_failures << " failures.\n";
    return g_failures == 0 ? 0 : 1;
}
