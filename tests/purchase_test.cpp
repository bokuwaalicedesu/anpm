#include "anpm/purchase.h"
#include "anpm/store.h"
#include "anpm/links.h"
#include "purchase_internal.hpp"

#include <nlohmann/json.hpp>
#include <zlib.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <set>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using json = nlohmann::json;
using namespace anpm::purchase_detail;

namespace {

int g_passed = 0;
int g_failed = 0;

#define REQUIRE(...)                                                                               \
    do {                                                                                           \
        if (!(__VA_ARGS__)) {                                                                      \
            std::cerr << "FAIL [" << __FILE__ << ":" << __LINE__ << "] " #__VA_ARGS__;             \
            if (anpm_purchase_last_error() && *anpm_purchase_last_error())                         \
                std::cerr << " | last_error=" << anpm_purchase_last_error();                       \
            std::cerr << "\n";                                                                     \
            ++g_failed;                                                                            \
            return;                                                                                \
        } else {                                                                                   \
            ++g_passed;                                                                            \
        }                                                                                          \
    } while (0)

struct TempDir {
    fs::path path;
    TempDir() {
        std::string tmpl = "/tmp/anpm_purchase_test_XXXXXX";
        std::vector<char> buf(tmpl.begin(), tmpl.end());
        buf.push_back('\0');
        char *d = ::mkdtemp(buf.data());
        if (!d) std::abort();
        path = d;
    }
    ~TempDir() {
        std::error_code ec;
        fs::remove_all(path, ec);
    }
};

std::string take_str(char *p) {
    if (!p) return {};
    std::string s(p);
    anpm_purchase_free(p);
    return s;
}

json fixture_model() {
    // program = ("divide", ("subtract", ("v3",), ("multiply", ("v0",), ("v2",))), ("v1",))
    json prog = json::array(
        {"divide", json::array({"subtract", json::array({"v3"}),
                                json::array({"multiply", json::array({"v0"}), json::array({"v2"})})}),
         json::array({"v1"})});
    Bytes code = receipt_encode_tree(prog);
    return json{
        {"graph_key", {{"version", "test"}}},
        {"code", to_hex(code.data(), code.size())},
        {"operand_order", json::array({"known_quantity", "unknown_quantity", "known_unit_price", "total"})},
        {"relations", json::array({json::array({3, json::array({2, 0}), {{"1", "of"}}})})},
        {"sentences",
         json::array({
             json::array({"s1", false, json::array({"bill", "$", "@T"})}),
             json::array({"s2", false, json::array({"entries", "@Q0", "@I0", "and", "@Q1", "@I1"})}),
             json::array({"s3", false, json::array({"unit", "@C", "$", "@P"})}),
             json::array({"s4", true, json::array({"read", "@D"})}),
         })},
    };
}

json unit_reader_model() {
    json prog = json::array(
        {"divide", json::array({"subtract", json::array({"v3"}),
                                json::array({"multiply", json::array({"v0"}), json::array({"v2"})})}),
         json::array({"v1"})});
    Bytes code = receipt_encode_tree(prog);
    return json{
        {"code", to_hex(code.data(), code.size())},
        {"graph_key", {{"name", "unit-test"}}},
        {"relations", json::array()},
        {"operand_order", json::array({"known_quantity", "unknown_quantity", "known_unit_price", "total"})},
        {"denominations", {{"cent", 100}, {"dollar", 1}}},
        {"container_links", json::array({json::array({"of"})})},
        {"item_inflections", {{"loaves", "loaf"}}},
        {"sentences",
         json::array({
             json::array({"A", false, json::array({"@Sbuyer", "paid", "$", "@T", "for", "@Q0", "@I0", "and", "@Q1", "@I1"})}),
             json::array({"B", false, json::array({"@C", "is", "$", "@P", "a", "@E"})}),
             json::array({"C", false, json::array({"a", "@C", "is", "$", "@P"})}),
             json::array({"D", false, json::array({"each", "@C", "costs", "$", "@P"})}),
             json::array({"E", true, json::array({"price", "of", "one", "@D"})}),
             json::array({"F", true, json::array({"if", "a", "@C", "is", "$", "@P", ",", "request", "a", "@D"})}),
         })},
        {"fact_chart", true},
        {"qualified_subclauses", true},
    };
}

/* Mock teacher dispatcher for deterministic callback tests */
struct MockTeacher {
    std::function<json(const json &)> fn;
    int calls = 0;
};

int mock_teacher_cb(void *ctx, const char *req_json, char **resp_json_out, char **err_out) {
    (void)err_out;
    auto *m = static_cast<MockTeacher *>(ctx);
    json req = json::parse(req_json);
    if (req.value("kind", "") == "config") {
        json cfg = {{"adapter", "mock"}, {"model", "test-model"}};
        *resp_json_out = ::strdup(cfg.dump().c_str());
        return 1;
    }
    ++m->calls;
    json resp = m->fn(req);
    *resp_json_out = ::strdup(resp.dump().c_str());
    return 1;
}

/* ============================================================================
 * 1. Receipt Algebra & Ports Tests (test_receipt_equation.py parity)
 * ============================================================================ */

void test_receipt_algebra_and_ports() {
    const std::string source =
        "I need 4 history books and 4 music books. A music book costs $x and a history book "
        "costs $3.50. The total is 40. What is the value of x?";
    const std::string work = R"(\(4(3.50)+4x=40\))";

    char *out = nullptr;
    REQUIRE(anpm_receipt_algebra_alternatives(work.c_str(), source.c_str(), "x", &out) == 1);
    json alts = json::parse(take_str(out));
    REQUIRE(alts["alternatives"].size() == 2);

    // Evaluate both alternatives at [4, 4, "3.50", 40] -> both 13/2 (650 cents)
    for (const auto &alt : alts["alternatives"]) {
        std::string hex = alt["postfix_hex"].get<std::string>();
        REQUIRE(anpm_receipt_eval_postfix(hex.c_str(), R"([4, 4, "3.50", 40])", &out) == 1);
        json ev = json::parse(take_str(out));
        REQUIRE(ev["value"] == "13/2");
        REQUIRE(ev["cents"] == 650);
    }

    // At [2, 5, "3.00", 41] -> {7, 13}
    std::set<std::string> vals;
    std::string chosen_hex;
    for (const auto &alt : alts["alternatives"]) {
        std::string hex = alt["postfix_hex"].get<std::string>();
        REQUIRE(anpm_receipt_eval_postfix(hex.c_str(), R"([2, 5, "3.00", 41])", &out) == 1);
        json ev = json::parse(take_str(out));
        vals.insert(ev["value"].get<std::string>());
        if (ev["value"] == "7") chosen_hex = hex;
    }
    REQUIRE((vals == std::set<std::string>{"7", "13"}));
    REQUIRE(!chosen_hex.empty());

    // Reject nonlinear & unreferenced constant
    REQUIRE(anpm_receipt_algebra_alternatives(R"(\(4x*x + 4(3.50)=40\))", source.c_str(), "x", &out) == 1);
    REQUIRE(json::parse(take_str(out))["alternatives"].empty());
    REQUIRE(anpm_receipt_algebra_alternatives(R"(\(4(3.50)+4x+1=40\))", source.c_str(), "x", &out) == 1);
    REQUIRE(json::parse(take_str(out))["alternatives"].empty());

    // Compile frame & interpret
    json evidence = {
        {"agreed", true},
        {"slots", {{"known", 0}, {"missing", 1}}},
        {"first", {{"known_quantity", "4 history books"}, {"missing_quantity", "4 music books"}}},
    };
    REQUIRE(anpm_receipt_ports_compile(source.c_str(), evidence.dump().c_str(),
                                       chosen_hex.c_str(), "x", &out) == 1);
    json frame = json::parse(take_str(out));

    REQUIRE(anpm_receipt_algebra_rebind(source.c_str(), R"([2, 5, 3, 41])", &out) == 1);
    std::string prompt = take_str(out);
    std::string swapped = replace_all(prompt, "2 history books and 5 music books",
                                      "5 music books and 2 history books");
    REQUIRE(anpm_receipt_ports_interpret(frame.dump().c_str(), swapped.c_str(), &out) == 1);
    REQUIRE(json::parse(take_str(out))["cents"] == 700);

    // Negative controls
    REQUIRE(anpm_receipt_ports_interpret(
                frame.dump().c_str(),
                replace_all(swapped, "5 music books", "5 history books").c_str(), &out) == 0);
    REQUIRE(anpm_receipt_ports_interpret(
                frame.dump().c_str(),
                replace_all(swapped, "The total is", "The discounted total is").c_str(), &out) == 0);
    REQUIRE(anpm_receipt_algebra_rebind(source.c_str(), R"([2, 3, 3, 11])", &out) == 1);
    std::string frac_p = take_str(out);
    REQUIRE(anpm_receipt_ports_interpret(frame.dump().c_str(), frac_p.c_str(), &out) == 0);
    REQUIRE(anpm_receipt_algebra_rebind(source.c_str(), R"([2, 0, 3, 11])", &out) == 1);
    std::string zero_p = take_str(out);
    REQUIRE(anpm_receipt_ports_interpret(frame.dump().c_str(), zero_p.c_str(), &out) == 0);
    REQUIRE(anpm_receipt_algebra_rebind(source.c_str(), R"(["2.5", 5, 2, 20])", &out) == 1);
    std::string nonint_p = take_str(out);
    REQUIRE(anpm_receipt_ports_interpret(frame.dump().c_str(), nonint_p.c_str(), &out) == 0);

    // Goal rewrite test
    frame["original_question"] = "What is the value of x?";
    frame["head"] = "book";
    frame["goals"] = json::array({"What does one lantern cost?"});
    std::string goal_ok = replace_all(source, "What is the value of x?", "What does one music book cost?");
    std::string goal_known = replace_all(source, "What is the value of x?", "What does one history book cost?");
    std::string goal_all = replace_all(source, "What is the value of x?", "What do all the music books cost?");
    REQUIRE(anpm_receipt_ports_interpret(frame.dump().c_str(), goal_ok.c_str(), &out) == 1);
    REQUIRE(json::parse(take_str(out))["cents"] == 650);
    REQUIRE(anpm_receipt_ports_interpret(frame.dump().c_str(), goal_known.c_str(), &out) == 0);
    REQUIRE(anpm_receipt_ports_interpret(frame.dump().c_str(), goal_all.c_str(), &out) == 0);

    // Byte array postfix evaluation + division by zero error check
    REQUIRE(anpm_receipt_eval_postfix("[3, 0, 2, 34, 33, 1, 35]", R"([2, 5, "3.00", 41])", &out) == 1);
    REQUIRE(json::parse(take_str(out))["cents"] == 700);
    REQUIRE(anpm_receipt_eval_postfix("[3, 0, 2, 34, 33, 1, 35]", R"([2, 0, "3.00", 41])", &out) == -1);
}

/* ============================================================================
 * 2. Purchase Roles & Release/Publish Tests (test_purchase_roles.py parity)
 * ============================================================================ */

void test_purchase_roles() {
    json m = fixture_model();
    char *out = nullptr;

    // Roles and currency offsets
    std::string p = "Read bell? Entries 2 maps and five bells. Bill $42.00. Unit map $3.50.";
    REQUIRE(anpm_purchase_roles_read_model(m.dump().c_str(), p.c_str(), &out) == 1);
    json res = json::parse(take_str(out));
    REQUIRE(res["cents"] == 700);
    REQUIRE(res["binding"]["ports"]["known_quantity"]["value"] == 2);
    REQUIRE(res["binding"]["ports"]["unknown_quantity"]["value"] == 5);
    REQUIRE(res["binding"]["ports"]["total"]["value"] == "42.00");
    for (auto it = res["binding"]["ports"].begin(); it != res["binding"]["ports"].end(); ++it) {
        int a = it.value()["start"].get<int>(), b = it.value()["end"].get<int>();
        REQUIRE(cp_slice(p, a, b) == it.value()["text"].get<std::string>());
    }

    // Owner switch changes result
    std::string q = "Bill $42.00. Entries 2 maps and 5 bells. Unit bell $3.50. Read map?";
    REQUIRE(anpm_purchase_roles_read_model(m.dump().c_str(), q.c_str(), &out) == 1);
    REQUIRE(json::parse(take_str(out))["cents"] == 1225);
    REQUIRE(anpm_purchase_roles_read_model(m.dump().c_str(),
                                           replace_all(q, "Read map", "Read bell").c_str(), &out) == 0);

    // Opaque qualifiers do not disappear
    std::string base = "Bill $42.00. Entries 2 maps and 5 bells. Unit map $3.50. Read bell?";
    for (const std::string &bad : {
             base + " Shipping is extra.",
             replace_all(base, "2 maps", "2 maps and brushes"),
             replace_all(base, "Unit map", "Combined maps"),
             replace_all(base, "5 bells", "0 bells"),
             replace_all(base, "$42.00", "$4.00"),
         }) {
        REQUIRE(anpm_purchase_roles_read_model(m.dump().c_str(), bad.c_str(), &out) == 0);
    }

    // Nominal permutation needs evidence
    auto rel = pr_item_relation("packs of rice", "rice pack");
    REQUIRE(rel.has_value());
    REQUIRE(pr_same_name("tubes of paint", "paint tube", json::array({*rel})));
    REQUIRE(!pr_same_name("tubes of paint", "solvent tube", json::array({*rel})));
    REQUIRE(!pr_same_name("tubes of paint", "paint tube", json::array()));

    // Equal counts still require distinct owners
    std::string eq = "Bill $42.00. Entries four maps and four bells. Unit map $3.50. Read bell?";
    REQUIRE(anpm_purchase_roles_read_model(m.dump().c_str(), eq.c_str(), &out) == 1);
    REQUIRE(json::parse(take_str(out))["cents"] == 700);
    REQUIRE(anpm_purchase_roles_read_model(
                m.dump().c_str(), replace_all(eq, "four bells", "four maps").c_str(), &out) == 0);

    // Signed multiword actor keeps every word
    {
        json ma = m;
        ma["actors_exact"] = json::array({"Their ensemble"});
        PurchaseReader rdr(ma);
        REQUIRE(rdr.accept_actor(pr_tokens("their Ensemble"), "their Ensemble"));
        for (const char *other : {"their choir", "his ensemble", "not their ensemble"}) {
            REQUIRE(!rdr.accept_actor(pr_tokens(other), other));
        }
    }

    // Repeated actors & restrictions
    {
        json sa = m;
        sa["sentences"] = json::array({
            json::array({"s1", false, json::array({"@Sbuyer", "paid", "$", "@T"})}),
            json::array({"s2", false, json::array({"@Sbuyer", "bought", "@Q0", "@I0", "and", "@Q1", "@I1"})}),
            m["sentences"][2],
            m["sentences"][3],
        });
        sa["actors_exact"] = json::array({"I", "Jules"});
        std::string aq = "Keira paid $42.00. Keira bought two maps and five bells. Unit map $3.50. Read bell?";
        REQUIRE(anpm_purchase_roles_read_model(sa.dump().c_str(), aq.c_str(), &out) == 1);
        REQUIRE(json::parse(take_str(out))["cents"] == 700);
        REQUIRE(anpm_purchase_roles_read_model(
                    sa.dump().c_str(), replace_all(aq, "Keira bought", "Jules bought").c_str(), &out) == 0);
        REQUIRE(anpm_purchase_roles_read_model(
                    sa.dump().c_str(), replace_all(aq, "Keira bought", "Keira never bought").c_str(), &out) == 0);
        REQUIRE(anpm_purchase_roles_read_model(
                    sa.dump().c_str(), replace_all(aq, "Keira", "Neither").c_str(), &out) == 0);
    }

    // Reduced head requires two witnesses and cannot change units
    {
        json ev = {{"kind", "known"},
                   {"relation", "unique_head"},
                   {"source", "jars of honey"},
                   {"target", "jar"},
                   {"evidence", json::array({"verified-reference", "ambiguous-even-when-arithmetic-matches"})}};
        auto proof = pr_signed_head(json{{"referents", json::array({ev})}}, "known", "jars of honey", "jar");
        REQUIRE(proof.has_value());
        json ev1 = ev;
        ev1["evidence"] = json::array({"only-nomination"});
        REQUIRE(!pr_signed_head(json{{"referents", json::array({ev1})}}, "known", "jars of honey", "jar").has_value());
        json ev2 = ev;
        ev2["target"] = "honey";
        REQUIRE(!pr_signed_head(json{{"referents", json::array({ev2})}}, "known", "jars of honey", "honey").has_value());
        REQUIRE(pr_same_name("jars of jam", "jar", json::array({*proof})));
        REQUIRE(pr_same_name("jars of paint", "jar", json::array({*proof})));
    }

    // Corrupt / unclosed payload decoding must reject
    {
        json bad_m = m;
        bad_m["dependency"] = std::string(64, '0');
        bad_m["sentences"] = json::array({json::array({"source", false, json::array({"@Q0", "orphaned"})})});
        std::string raw = bad_m.dump();
        Bytes comp = zlib_compress_9(reinterpret_cast<const uint8_t *>(raw.data()), raw.size());
        std::string payload = b85_encode(comp.data(), comp.size());
        REQUIRE(anpm_purchase_roles_read_model(payload.c_str(), base.c_str(), &out) == -1);
    }

    // Publish + controls supplement + lookup roundtrip
    {
        TempDir td;
        json dep = {{"domain", "basic_economics"},
                    {"operation", "solve_two_item_receipt"},
                    {"policy", "unit-test"}};
        json frame = {{"known", 0}, {"asked", 1}, {"program", m["code"]}};
        std::string fraw = frame.dump();
        Bytes fcomp = zlib_compress_9(reinterpret_cast<const uint8_t *>(fraw.data()), fraw.size());
        std::string fpay = b85_encode(fcomp.data(), fcomp.size());
        {
            StoreGuard sg(td.path);
            store_admit(sg.handle, dep, json::array({kReceiptEquationVersion, fpay}),
                        json{{"teacher_request_id", "test"}});
        }
        auto make_example = [&](const std::string &qq) {
            auto loc = [&](const std::string &word, json val = nullptr) {
                size_t pos = qq.find(word);
                json sp = {{"start", static_cast<int>(pos)},
                           {"end", static_cast<int>(pos + word.size())},
                           {"text", word}};
                if (!val.is_null()) sp["value"] = val;
                return sp;
            };
            size_t map_pos = qq.find("map $");
            size_t bell_pos = qq.find("bell?");
            return json{
                {"qualified", true},
                {"prompt", qq},
                {"source_id", sha256_hex(qq)},
                {"teacher_id", "test-teacher"},
                {"evidence", json::array({"test"})},
                {"goal", "unknown_unit_price"},
                {"scope", "two_line_no_adjustments"},
                {"cents", 700},
                {"graph_key", dep},
                {"ports",
                 {{"total", loc("$42.00", "42.00")},
                  {"known_quantity", loc("two", 2)},
                  {"known_unit_price", loc("$3.50", "3.50")},
                  {"unknown_quantity", loc("five", 5)}}},
                {"items",
                 {{"known",
                   {{"quantity", loc("maps")},
                    {"unit_price", {{"start", static_cast<int>(map_pos)}, {"end", static_cast<int>(map_pos + 3)}, {"text", "map"}}}}},
                  {"unknown",
                   {{"quantity", loc("bells")},
                    {"goal", {{"start", static_cast<int>(bell_pos)}, {"end", static_cast<int>(bell_pos + 4)}, {"text", "bell"}}}}}}},
            };
        };
        std::string bq = "Bill $42.00. Entries two maps and five bells. Unit map $3.50. Read bell?";
        json good = make_example(bq);
        json bad = make_example(bq + " Another document is attached.");

        json pub1_req = {{"rows", json::array({good})}, {"controls", json::array()}, {"teacher_identity", {{"adapter", "mock"}}}};
        REQUIRE(anpm_purchase_roles_publish(td.path.c_str(), pub1_req.dump().c_str(), &out) == 1);
        json first = json::parse(take_str(out));
        REQUIRE(first["decision"] == "admitted");

        json pub2_req = {{"rows", json::array({bad})}, {"controls", json::array({bad["prompt"]})}, {"teacher_identity", {{"adapter", "mock"}}}};
        REQUIRE(anpm_purchase_roles_publish(td.path.c_str(), pub2_req.dump().c_str(), &out) == 1);
        json second = json::parse(take_str(out));
        REQUIRE(second["decision"] == "verified");
        REQUIRE(second["generation"] == first["generation"]);
        REQUIRE(second["withheld"].contains(bad["source_id"].get<std::string>()));
        fs::path supp = td.path / "purchase-role-evidence" / "qualification-0.controls.json";
        REQUIRE(fs::is_regular_file(supp));
        REQUIRE(read_json_file(supp) == json::array({bad["prompt"]}));

        REQUIRE(anpm_purchase_roles_lookup(td.path.c_str(), bq.c_str(), &out) == 1);
        REQUIRE(json::parse(take_str(out))["cents"] == 700);
        REQUIRE(anpm_purchase_roles_lookup(td.path.c_str(), bad["prompt"].get<std::string>().c_str(), &out) == 0);
    }
}

/* ============================================================================
 * 3. Purchase Units & Fact Chart Tests (test_purchase_units.py parity)
 * ============================================================================ */

void test_purchase_units_and_fact_chart() {
    json m = unit_reader_model();
    char *out = nullptr;

    // Spoken amounts preserve original distinct spans
    {
        json req = {
            {"action", "measures"},
            {"prompt", "Mary paid forty-two dollars for twenty-one bowls and twenty-one cups."},
            {"denominations", {{"cent", 100}, {"dollar", 1}}},
        };
        REQUIRE(anpm_purchase_units_eval(req.dump().c_str(), &out) == 1);
        json ms = json::parse(take_str(out));
        REQUIRE(ms.size() == 3);
        REQUIRE(ms[0][0] == "money");
        REQUIRE(ms[0][1]["value"] == "42.00");
        REQUIRE(ms[1][1]["value"] == 21);
        REQUIRE(ms[2][1]["value"] == 21);
        REQUIRE(ms[1][1]["start"] != ms[2][1]["start"]);

        req["denominations"] = json::object();
        REQUIRE(anpm_purchase_units_eval(req.dump().c_str(), &out) == 1);
        json ms2 = json::parse(take_str(out));
        for (const auto &entry : ms2) REQUIRE(entry[0] != "money");
    }

    // Currency scaling
    {
        std::string prompt = "Casey paid four dollars for five apples and two buns. Each apple costs sixty cents. Price of one bun?";
        REQUIRE(anpm_purchase_roles_read_model(m.dump().c_str(), prompt.c_str(), &out) == 1);
        json res = json::parse(take_str(out));
        REQUIRE(res["cents"] == 50);
        REQUIRE(res["binding"]["ports"]["known_unit_price"]["value"] == "0.60");
        REQUIRE(res["binding"]["ports"]["known_unit_price"]["text"] == "sixty cents");
        for (const char *bad : {"sixty", "sixty pennies", "0.10 cent", "sixty cents off", "$60 cents"}) {
            REQUIRE(anpm_purchase_roles_read_model(
                        m.dump().c_str(), replace_all(prompt, "sixty cents", bad).c_str(), &out) == 0);
        }
    }

    // Two-piece price requires both content and measure
    {
        std::string prompt = "Ava paid $17 for three jars of jam and two spoons. Jam is $5 a jar. Price of one spoon?";
        REQUIRE(anpm_purchase_roles_read_model(m.dump().c_str(), prompt.c_str(), &out) == 1);
        json res = json::parse(take_str(out));
        REQUIRE(res["cents"] == 100);
        REQUIRE(res["binding"]["price_unit"]["text"] == "jar");
        REQUIRE(res["binding"]["items"]["known"]["unit_price"]["text"] == "Jam");
        for (const char *rep : {"Jam is $5 a cup", "Sauce is $5 a jar", "Each jam costs $5"}) {
            REQUIRE(anpm_purchase_roles_read_model(
                        m.dump().c_str(), replace_all(prompt, "Jam is $5 a jar", rep).c_str(), &out) == 0);
        }
        json no_links = m;
        no_links["container_links"] = json::array();
        REQUIRE(anpm_purchase_roles_read_model(no_links.dump().c_str(), prompt.c_str(), &out) == 0);
    }

    // Condition requires complete individually priced predicate
    {
        std::string prompt = "Sasha paid $15 for three pans and two pots. If each pan costs $3, price of one pot?";
        REQUIRE(anpm_purchase_roles_read_model(m.dump().c_str(), prompt.c_str(), &out) == 1);
        REQUIRE(json::parse(take_str(out))["cents"] == 300);
        json no_sub = m;
        no_sub["qualified_subclauses"] = false;
        REQUIRE(anpm_purchase_roles_read_model(no_sub.dump().c_str(), prompt.c_str(), &out) == 0);
        REQUIRE(anpm_purchase_roles_read_model(
                    m.dump().c_str(), replace_all(prompt, "If", "Unless").c_str(), &out) == 0);
        REQUIRE(anpm_purchase_roles_read_model(
                    m.dump().c_str(), replace_all(prompt, "each pan", "both pans").c_str(), &out) == 0);
        REQUIRE(anpm_purchase_roles_read_model(
                    m.dump().c_str(), replace_all(prompt, "one pot", "both pots").c_str(), &out) == 0);
        REQUIRE(anpm_purchase_roles_read_model(
                    m.dump().c_str(), (prompt + " Exclude one pan.").c_str(), &out) == 0);

        // Fact chart C API directly
        json fc_req = {{"model", m}, {"prompt", prompt}};
        REQUIRE(anpm_purchase_fact_chart(fc_req.dump().c_str(), &out) == 1);
        json fc_out = json::parse(take_str(out));
        REQUIRE(fc_out["all_matched"] == true);
        REQUIRE(anpm_purchase_fact_chart(prompt.c_str(), &out) == 1);
        json fc_plain = json::parse(take_str(out));
        REQUIRE(fc_plain["chunks"].size() == 2);
    }

    // Irregular inflection limited to signed item
    {
        std::string prompt = "Luca paid $28 for two loaves and two jars. A loaf is $5. Price of one jar?";
        REQUIRE(anpm_purchase_roles_read_model(m.dump().c_str(), prompt.c_str(), &out) == 1);
        REQUIRE(json::parse(take_str(out))["cents"] == 900);
        json no_inf = m;
        no_inf["item_inflections"] = json::object();
        REQUIRE(anpm_purchase_roles_read_model(no_inf.dump().c_str(), prompt.c_str(), &out) == 0);
        REQUIRE(!units_matches("leaves", "leaf", std::nullopt, m));
    }
}

/* ============================================================================
 * 4. Purchase Semantics Tests (test_purchase_semantics.py parity)
 * ============================================================================ */

void test_purchase_semantics() {
    json m = fixture_model();
    m["sentences"].push_back(json::array({"inventory", false, json::array({"@Q0", "@I0C", "at", "$", "@P", "each"})}));
    m["sentences"].push_back(json::array({"seller", false, json::array({"@C", "cost", "$", "@P", "each"})}));
    m["sentences"].push_back(json::array({"buyer", true, json::array({"what", "did", "one", "@D", "cost"})}));
    m["semantics"] = {
        {"version", kRelationTeacherVersion},
        {"evidence", std::string(64, 'e')},
        {"context_evidence", std::string(64, 'f')},
        {"lexicon",
         json::array({
             json::array({"cost", "PRICE"}),
             json::array({"one", "UNIT"}),
             json::array({"each", "UNIT"}),
             json::array({"purchase", "ACQUIRE"}),
             json::array({"total", "TOTAL"}),
             json::array({"what", "GOAL"}),
         })},
    };
    char *out = nullptr;
    std::string text = "3 bells at $4 each and 5 cups cost $27. What did one cup cost?";
    REQUIRE(anpm_purchase_roles_read_model(m.dump().c_str(), text.c_str(), &out) == 1);
    json res = json::parse(take_str(out));
    REQUIRE(res["cents"] == 300);
    REQUIRE(res["binding"]["semantic_relations"] == true);
    auto owner = res["binding"]["items"]["known"]["unit_price"];
    REQUIRE(cp_slice(text, owner["start"].get<int>(), owner["end"].get<int>()) == "bells");

    REQUIRE(anpm_purchase_roles_read_model(
                m.dump().c_str(), replace_all(text, "each", "per purchase").c_str(), &out) == 0);
    REQUIRE(anpm_purchase_roles_read_model(
                m.dump().c_str(), replace_all(text, "and", "or").c_str(), &out) == 0);

    std::string head = "Three bells and 5 cups cost $27.";
    std::string goal = "What did one cup cost?";
    REQUIRE(anpm_purchase_roles_read_model(m.dump().c_str(),
                                           (head + " Bells cost $4 each. " + goal).c_str(), &out) == 1);
    REQUIRE(json::parse(take_str(out))["cents"] == 300);
    REQUIRE(anpm_purchase_roles_read_model(
                m.dump().c_str(), (head + " Bells cost $4 in one purchase. " + goal).c_str(), &out) == 0);
    REQUIRE(anpm_purchase_roles_read_model(
                m.dump().c_str(), (head + " Bells cost $4 each? " + goal).c_str(), &out) == 0);
    REQUIRE(anpm_purchase_roles_read_model(
                m.dump().c_str(), (head + " Bells cost $4 each. What did all cups cost?").c_str(), &out) == 0);

    // Direct anpm_purchase_semantics_parse API (both model-backed and plain)
    json sem_req = {{"model", m}, {"prompt", text}};
    REQUIRE(anpm_purchase_semantics_parse(sem_req.dump().c_str(), &out) == 1);
    REQUIRE(json::parse(take_str(out)).size() == 1);
    REQUIRE(anpm_purchase_semantics_parse(text.c_str(), &out) == 1);
    REQUIRE(json::parse(take_str(out))["chunks"].size() == 2);
}

/* ============================================================================
 * 5. Purchase Types Tests (test_purchase_types.py parity)
 * ============================================================================ */

void test_purchase_types() {
    char *out = nullptr;
    json words = {{"buyer", 1}, {"visitor", 2}, {"guest", 3}, {"person", 4}, {"bill", 5}};
    json nodes = {
        {"1", json::array({kWordNetPerson, "buyer", json::array({4})})},
        {"2", json::array({kWordNetPerson, "visitor", json::array({4})})},
        {"3", json::array({kWordNetPerson, "guest", json::array({4})})},
        {"4", json::array({3, "person", json::array()})},
        {"5", json::array({6, "bill", json::array({4})})},
    };
    REQUIRE(anpm_purchase_types_learn(
                json{{"action", "learn"}, {"words", words}, {"nodes", nodes}, {"anchors", json::array({"person", "buyer"})}}.dump().c_str(),
                &out) == 1);
    REQUIRE(json::parse(take_str(out)).empty());

    REQUIRE(anpm_purchase_types_learn(
                json{{"action", "learn"}, {"words", words}, {"nodes", nodes}, {"anchors", json::array({"buyer", "visitor"})}}.dump().c_str(),
                &out) == 1);
    REQUIRE(json::parse(take_str(out)).empty());

    REQUIRE(anpm_purchase_types_learn(
                json{{"action", "learn"}, {"words", words}, {"nodes", nodes}, {"anchors", json::array({"person", "buyer", "visitor"})}}.dump().c_str(),
                &out) == 1);
    json tbl = json::parse(take_str(out));
    REQUIRE(tbl.size() == 1);
    REQUIRE(tbl[0]["members"]["guest"] == json::array({3, 4}));
    REQUIRE(!tbl[0]["members"].contains("bill"));

    // BuyerTypes.recognize
    json signed_m = {
        {"buyer_types",
         {{"version", kActorTypesVersion},
          {"evidence", std::string(64, '4')},
          {"classes", json::array({{{"name", "person"}, {"root", 4}, {"nouns", " buyer guest "}}})}}},
        {"sentences", json::array({json::array({"evidence", false, json::array({"@Sbuyer", "spent", "$", "@T"})})})},
    };
    auto check_rec = [&](const std::string &subj, const std::string &verb) -> json {
        json req = {{"action", "recognize"},
                    {"model", signed_m},
                    {"text", subj},
                    {"following", json::array({verb, "$", "10"})}};
        anpm_purchase_types_learn(req.dump().c_str(), &out);
        return json::parse(take_str(out));
    };
    REQUIRE(check_rec("Our guests", "spent")["category"] == "person");
    for (const auto &[s, v] : std::vector<std::pair<std::string, std::string>>{
             {"All guests", "spent"},
             {"My guest", "received"},
             {"My absent guest", "spent"},
             {"My bill", "spent"},
             {"Our guest and buyer", "spent"}}) {
        REQUIRE(check_rec(s, v).is_null());
    }
}

/* ============================================================================
 * 6. Purchase Relationships, Role Teacher & Clarification Tests
 *    (test_purchase_relationships.py + test_purchase_role_teacher.py parity)
 * ============================================================================ */

void test_relationships_and_role_teacher() {
    char *out = nullptr;

    // Currency & changed_amount
    {
        std::string q = "I paid 21 dollars in total. The sticker price was 45 cents per unit.";
        auto sp45 = rt_quoted(q, "45");
        REQUIRE(sp45.has_value());
        json minor = rel_currency(*sp45, q);
        REQUIRE(minor["text"] == "45 cents");
        REQUIRE(minor["value"] == "0.45");
        REQUIRE(rel_changed_amount(minor, "1.10") == "110 cents");

        auto sp21 = rt_quoted(q, "21");
        REQUIRE(sp21.has_value());
        json major = rel_currency(*sp21, q);
        REQUIRE(major["text"] == "21 dollars");
        REQUIRE(major["value"] == "21");
        REQUIRE(rel_changed_amount(major, "5.20") == "5.20 dollars");

        REQUIRE(anpm_purchase_relationships_eval(
                    json{{"action", "changed_amount"}, {"span", minor}, {"value", "0.005"}}.dump().c_str(),
                    nullptr, nullptr, &out) == -1);
        std::string q2 = "The shop quoted 8 per item and a receipt total of $45.";
        REQUIRE(anpm_purchase_relationships_eval(
                    json{{"action", "currency"}, {"span", *rt_quoted(q2, "8")}, {"source", q2}}.dump().c_str(),
                    nullptr, nullptr, &out) == -1);
        std::string q3 = "A rate of $0.005 was charged.";
        REQUIRE(anpm_purchase_relationships_eval(
                    json{{"action", "currency"}, {"span", *rt_quoted(q3, "$0.005")}, {"source", q3}}.dump().c_str(),
                    nullptr, nullptr, &out) == -1);
    }

    // Package link
    {
        auto match_pkg = [&](const std::string &text) {
            return rel_package_link(text, *rt_quoted(text, "jars of sand"),
                                    *rt_sentence(text, *rt_quoted(text, "$5")));
        };
        auto ans = match_pkg("We bought three jars of sand. Sand was $5 a jar.");
        REQUIRE(ans.has_value());
        REQUIRE(ans->first["text"] == "Sand");
        REQUIRE(ans->second["container"]["text"] == "jar");
        REQUIRE(!match_pkg("We bought three jars of sand. Sand was $5 a sack.").has_value());
        REQUIRE(!match_pkg("We bought three jars of sand. Seed was $5 a jar.").has_value());
    }

    // Scoped quantities & check_inflection with mock teacher
    {
        TempDir td;
        json obs = {
            {"prompt", "I paid $30 for four lids and four bowls. Lids were $2 each. What did one bowl cost?"},
            {"ports", {{"known_quantity", "four"}, {"unknown_quantity", "four"}}},
            {"receipts", json::array({"initial"})},
            {"quotes", json::object()},
            {"items",
             {{"known_count_item", "lids"},
              {"known_price_item", "Lids"},
              {"target_count_item", "bowls"},
              {"target_goal_item", "bowl"}}},
        };
        MockTeacher mt;
        mt.fn = [](const json &req) {
            std::string name = req.value("name", "");
            std::string dec = (name.find("unknown") == std::string::npos) ? "four lids" : "four bowls";
            return json{{"id", "id-" + name}, {"structured", {{"declaration", dec}}}};
        };
        json req = {{"action", "scoped_quantities"}, {"folder", (td.path / "sq1").string()}, {"obs", obs}};
        REQUIRE(anpm_purchase_relationships_eval(req.dump().c_str(), mock_teacher_cb, &mt, &out) == 1);
        json res = json::parse(take_str(out));
        REQUIRE(res["quotes"]["known_quantity"] == "four lids");
        REQUIRE(res["quotes"]["unknown_quantity"] == "four bowls");

        // Same owner rejected -> returns original obs
        mt.fn = [](const json &req) {
            return json{{"id", "dup-" + req.value("name", "")}, {"structured", {{"declaration", "four lids"}}}};
        };
        req["folder"] = (td.path / "sq2").string();
        REQUIRE(anpm_purchase_relationships_eval(req.dump().c_str(), mock_teacher_cb, &mt, &out) == 1);
        REQUIRE(json::parse(take_str(out)) == obs);

        // Inflection check requires both directions
        mt.fn = [](const json &req) {
            std::string name = req.value("name", "");
            std::string w = (name.find("singular") != std::string::npos) ? "leaf" : "NONE";
            return json{{"id", "inf-" + name}, {"structured", {{"word", w}}}};
        };
        json ireq = {{"action", "check_inflection"},
                     {"folder", (td.path / "inf").string()},
                     {"ref", {{"kind", "known"}, {"source", "leaves"}, {"target", "leaf"}, {"relation", "inflection"}}}};
        REQUIRE(anpm_purchase_relationships_eval(ireq.dump().c_str(), mock_teacher_cb, &mt, &out) == 1);
        json probes = json::parse(take_str(out));
        REQUIRE(probes.size() == 2);
        REQUIRE(probes[0]["expected"] == probes[0]["actual"]);
        REQUIRE(probes[1]["expected"] != probes[1]["actual"]);
    }

    // foreground_agrees & applicable
    REQUIRE(!rt_foreground_agrees("The item costs **$8.00**.", 700));
    REQUIRE(rt_foreground_agrees("The item costs **$8.00**.", 800));
    REQUIRE(!rt_foreground_agrees("", 800));
    REQUIRE(!rt_foreground_agrees("$27.00 divided by 3 = **$9.00**.", 800));
    REQUIRE(rt_foreground_agrees("$12.00 divided by 2 = $6.", 600));

    json app_item = {
        {"prompt", "I paid $30 for three bags and two boxes. One box cost $6. What did one bag cost?"},
        {"teacher_id", "native"},
        {"teacher_answer", "Six dollars."},
        {"teacher_finish", "eos"},
    };
    REQUIRE(rt_applicable(app_item));
    {
        json bad = app_item;
        bad["image_present"] = true;
        REQUIRE(!rt_applicable(bad));
        bad = app_item;
        bad["teacher_finish"] = "limit";
        REQUIRE(!rt_applicable(bad));
        bad = app_item;
        bad["prompt"] = replace_all(app_item["prompt"].get<std::string>(), "$30", "nothing");
        REQUIRE(!rt_applicable(bad));
    }

    // Nominated with joined price + question clause
    {
        TempDir td;
        std::string question = "how much was each map?";
        std::string prompt = "I bought two guides and three maps for $21. If each guide was $6, " + question;
        struct Case { std::string res, item; bool expected; };
        int idx = 0;
        for (const auto &c : std::vector<Case>{
                 {"PRICE_FOR_ONE", "map", true},
                 {"PRICE_FOR_ONE", "each map", true},
                 {"PRICE_FOR_ONE", "each guide", false},
                 {"PRICE_FOR_ONE", "all maps", false},
                 {"PRICE_FOR_GROUP", "map", false}}) {
            MockTeacher mt;
            mt.fn = [&](const json &req) {
                std::string name = req.value("name", "");
                if (name == "nominate-purchase-request")
                    return json{{"id", "w"}, {"structured", {{"task", "INDIVIDUAL_PURCHASE_PRICE"}, {"goal", "Find the cost of each map"}}}};
                if (name == "nominate-last-goal")
                    return json{{"id", "l"}, {"structured", {{"output", "OTHER_REQUEST"}, {"item", "map"}}}};
                return json{{"id", "p"}, {"structured", {{"output", c.res}, {"item", c.item}}}};
            };
            json nreq = {{"action", "nominated"},
                         {"folder", (td.path / ("nom" + std::to_string(idx++))).string()},
                         {"prompt", prompt}};
            REQUIRE(anpm_receipt_role_teach(nullptr, nreq.dump().c_str(), mock_teacher_cb, &mt, &out) == 1);
            REQUIRE(json::parse(take_str(out))["nominated"].get<bool>() == c.expected);
        }
    }

    // Noun, matching_heads, literal_referent
    {
        std::string prompt = "I took two boxes of tea. One mug cost $7.";
        auto reg = rt_sentence(prompt, *rt_quoted(prompt, "two"));
        REQUIRE(rt_noun(prompt, "tea box", *reg).value()["text"] == "boxes of tea");
        REQUIRE(!rt_noun(prompt, "coffee box", *reg).has_value());
        REQUIRE(!rt_noun(prompt, "mug", *reg).has_value());

        json items = {
            {"known", {{"quantity", {{"text", "seed packets"}}}, {"unit_price", {{"text", "packets"}}}}},
            {"unknown", {{"quantity", {{"text", "wood boxes"}}}, {"goal", {{"text", "wood boxes"}}}}},
        };
        auto refs = rt_matching_heads(items);
        REQUIRE(refs.size() == 1);
        REQUIRE(refs[0]["relation"] == "unique_head");
        REQUIRE(refs[0]["source"] == "seed packets");

        std::string ql = "The packets were sold separately.";
        REQUIRE(rt_literal_referent(ql, "seed packets", json{{"start", 0}, {"text", ql}}).value()["text"] == "packets");
        std::string ql2 = "Packets and packets both appear in this statement.";
        REQUIRE(!rt_literal_referent(ql2, "seed packets", json{{"start", 0}, {"text", ql2}}).has_value());
    }

    // repair_item_ownership
    {
        TempDir td;
        std::string q = "I paid $40 for four cups and two bowls. Each bowl cost $8. What did each cup cost?";
        json obs = {
            {"prompt", q}, {"source_id", "example"}, {"teacher_id", "test"}, {"cents", 600},
            {"receipts", json::array({"ordinary"})},
            {"ports", {{"total", "$40"}, {"known_quantity", "two"}, {"known_unit_price", "$8"}, {"unknown_quantity", "four"}}},
            {"quotes", {{"total", "$40"}, {"known_quantity", "four cups and two bowls"}, {"unknown_quantity", "four cups"}, {"known_unit_price", "$8"}, {"goal", "What did each cup cost?"}}},
            {"items", {{"known_count_item", "cups"}, {"known_price_item", "bowls"}, {"target_count_item", "cups"}, {"target_goal_item", "cups"}}},
        };
        MockTeacher mt;
        mt.fn = [](const json &req) {
            std::string u = req["messages"][1]["content"].get<std::string>();
            std::string correct = (u.find("[two]") != std::string::npos) ? "bowls" : "cups";
            return json{{"id", req.value("name", "rep")}, {"structured", {{"owner", correct}}}};
        };
        json rreq = {{"action", "repair_item_ownership"}, {"folder", (td.path / "rep").string()}, {"obs", obs}};
        REQUIRE(anpm_receipt_role_teach(nullptr, rreq.dump().c_str(), mock_teacher_cb, &mt, &out) == 1);
        json out_j = json::parse(take_str(out));
        REQUIRE(out_j["items"]["known_count_item"] == "bowls");
    }

    // Clarification frame, selected_reply, generic_followup, negative teaching_examples
    {
        std::string q = "This delivery cost $59. Three mugs were $7 each. The other two were flasks. What did one flask cost?";
        REQUIRE(anpm_receipt_role_clarification_frame(q.c_str(), &out) == 0);
        q = replace_all(q, "one flask", "each flask");
        std::string alt = replace_all(replace_all(q, "$59", "$73.50"), "Three", "Five");
        REQUIRE(anpm_receipt_role_clarification_frame(q.c_str(), &out) == 1);
        json fq = json::parse(take_str(out));
        REQUIRE(anpm_receipt_role_clarification_frame(alt.c_str(), &out) == 1);
        json falt = json::parse(take_str(out));
        REQUIRE(fq["contract"] == falt["contract"]);
        REQUIRE(falt["spans"][0]["amount"] == "147/2");

        json pending = {{"kind", "scope"}, {"source", "x"}, {"options", json::array({"it only covers transport"})}};
        REQUIRE(anpm_receipt_role_clarification_selected_reply(
                    pending.dump().c_str(), "it only covers transport", &out) == 1);
        REQUIRE(json::parse(take_str(out))["choice"] == "exclude");
        REQUIRE(anpm_receipt_role_clarification_selected_reply(
                    pending.dump().c_str(), "no, actually I am not sure", &out) == 0);
        REQUIRE(anpm_receipt_role_clarification_selected_reply(
                    json{{"kind", "goods_total"}}.dump().c_str(), "$61.25", &out) == 1);
        REQUIRE(json::parse(take_str(out))["amount"] == "61.25");
        REQUIRE(anpm_receipt_role_clarification_selected_reply(
                    json{{"kind", "goods_total"}}.dump().c_str(), "it was $61 or $65", &out) == 0);

        REQUIRE(anpm_receipt_role_clarification_generic_followup(
                    "What was the merchandise total or the cost for three bags and six mugs?", &out) == 1);
        REQUIRE(take_str(out) == "What was the merchandise total?");

        // Hypothetical fee never qualifies
        TempDir td;
        MockTeacher mt;
        json creq = {
            {"action", "teaching_examples"},
            {"folder", (td.path / "hyp").string()},
            {"obs", {{"prompt", "I paid $59. Three mugs were $7 each. The other two were flasks. What was each flask worth?"},
                     {"ports", {{"total", "$59"}}},
                     {"cents", nullptr}}},
            {"review", {{"finish", "eos"}, {"judgment", {{"account_b", "NOT_ESTABLISHED"}, {"scope_quote", "I paid $59."}}}}},
        };
        REQUIRE(anpm_receipt_role_clarification_acquire(nullptr, creq.dump().c_str(),
                                                        mock_teacher_cb, &mt, &out) == -1);
        REQUIRE(mt.calls == 0);
    }
}

/* ============================================================================
 * 7. Wording, Operator Lessons, Curriculum & Relation Teacher Tests
 * ============================================================================ */

void test_wording_operators_curriculum_relations() {
    char *out = nullptr;

    // Wording signature, build_patterns, match, negative controls
    json aliases = json::array({"spool", "spools"});
    std::string ex0 = "I need 8 spools. Each loose item is $1.70. What do I owe?";
    std::string ex1 = "Count 6 spools. Charge $2.19 for each item. Please calculate my total.";
    REQUIRE(anpm_purchase_wording_signature(ex0.c_str(), aliases.dump().c_str(), &out) == 1);
    json s0 = json::parse(take_str(out));
    REQUIRE(anpm_purchase_wording_signature(ex1.c_str(), aliases.dump().c_str(), &out) == 1);
    json s1 = json::parse(take_str(out));

    json rows_j = json::array({s0["segments"], s1["segments"]});
    REQUIRE(anpm_purchase_wording_build_patterns(rows_j.dump().c_str(), &out) == 1);
    json lib = json::parse(take_str(out));

    std::string reord = "Please calculate my total. Each loose item is $3.09. Count 5 spools!";
    REQUIRE(anpm_purchase_wording_signature(reord.c_str(), aliases.dump().c_str(), &out) == 1);
    json sr = json::parse(take_str(out));
    REQUIRE(sr["request"]["count"] == 5);
    REQUIRE(sr["request"]["alias"] == "spools");
    REQUIRE(sr["request"]["cents"] == 309);
    REQUIRE(anpm_purchase_wording_match(sr["segments"].dump().c_str(), lib.dump().c_str(), &out) == 1);
    REQUIRE(json::parse(take_str(out))["method"] == "composed learned clauses");

    for (const char *bad : {
             "I need 8 spools. Each spool is $1.70. What do I owe?",
             "I need 8 spools. Each loose item is $1.70 after discount. What do I owe?",
             "I need 8 spools. Each loose item is $1.70. What do I owe for shipping?",
             "I do not need 8 spools. Each loose item is $1.70. What do I owe?",
             "I need 8 spools. Each loose item is \xE2\x82\xAC" "1.70. What do I owe?",
             "I need 8 spools. Each loose item is -$1.70. What do I owe?",
             "I need 65 spools. Each loose item is $1.70. What do I owe?",
             "I need 8 spools and 3 more. Each loose item is $1.70. What do I owe?",
             "I need 8 rafters. Each loose item is $1.70. What do I owe?",
         }) {
        int rc = anpm_purchase_wording_signature(bad, aliases.dump().c_str(), &out);
        if (rc == 1) {
            json sb = json::parse(take_str(out));
            REQUIRE(anpm_purchase_wording_match(sb["segments"].dump().c_str(), lib.dump().c_str(), &out) == 0);
        }
    }

    // Operator lessons author & check
    {
        TempDir td;
        MockTeacher mt;
        mt.fn = [](const json &) {
            json body = json::object();
            for (char c : {'a', 'b', 'c'}) {
                std::string p(1, c);
                body[p + "_text"] = "How much for one cup?";
                body[p + "_anchor"] = "for one cup";
                body[p + "_contrary"] = "What is the bill for all the cups?";
            }
            return json{{"id", "signed"}, {"structured", body}};
        };
        json areq = {{"action", "author"}, {"folder", (td.path / "op1").string()}, {"role", "goal"}, {"voice", 0}};
        REQUIRE(anpm_purchase_operator_lesson_run(nullptr, areq.dump().c_str(), mock_teacher_cb, &mt, &out) == 1);
        json arows = json::parse(take_str(out));
        REQUIRE(!arows.empty());
        REQUIRE(arows[0]["anchors"] == json::array({"for one"}));
        REQUIRE(arows[0]["slots"] == json{{"target", "cup"}});

        // Positive + changed + opposite must all pass
        mt.fn = [](const json &req) {
            std::string name = req.value("name", "");
            std::string ans = (name == "positive") ? "1200" : ((name == "changed") ? "1400" : "2400");
            return json{{"id", "id-" + name}, {"structured", {{"answer_cents", ans}}}};
        };
        json creq = {
            {"action", "check"},
            {"folder", (td.path / "op2").string()},
            {"row", {{"text", "What did one cup cost?"}, {"role", "goal"}, {"contrary", "What did all the cups cost?"}, {"author", "t"}}},
        };
        REQUIRE(anpm_purchase_operator_lesson_run(nullptr, creq.dump().c_str(), mock_teacher_cb, &mt, &out) == 1);
        json cres = json::parse(take_str(out));
        REQUIRE(cres["qualified"] == true);
        REQUIRE(cres["evidence"] == json::array({"t", "id-positive", "id-changed", "id-opposite"}));
    }

    // Curriculum ground, change, example, unqualified training_rows
    {
        std::string src = "I bought 2 cups and 4 plates for $44. Plates cost $5 each. What did one cup cost?";
        json greq = {{"action", "ground"},
                     {"author", "teacher-id"},
                     {"known", "plate"},
                     {"unknown", "cup"},
                     {"text", src},
                     {"index", 9},
                     {"teacher_identity", {{"model", "test"}}}};
        REQUIRE(anpm_purchase_curriculum_run(nullptr, greq.dump().c_str(), nullptr, nullptr, &out) == 1);
        json row = json::parse(take_str(out));
        REQUIRE(row["qualified"] == false);
        REQUIRE(row["items"]["unknown"]["quantity"]["text"] == "cups");
        REQUIRE(row["items"]["known"]["unit_price"]["text"] == "Plates");

        json chreq = {{"action", "change"},
                      {"row", row},
                      {"world", {{"known_quantity", 6}, {"unknown_quantity", 3}, {"known_unit_price", 4}, {"total", 81}}}};
        REQUIRE(anpm_purchase_curriculum_run(nullptr, chreq.dump().c_str(), nullptr, nullptr, &out) == 1);
        REQUIRE(json::parse(take_str(out)) ==
                "I bought 3 cups and 6 plates for $81. Plates cost $4 each. What did one cup cost?");

        json exreq = {{"action", "example"}, {"row", row}, {"known", "bowl"}, {"unknown", "vase"}};
        REQUIRE(anpm_purchase_curriculum_run(nullptr, exreq.dump().c_str(), nullptr, nullptr, &out) == 1);
        REQUIRE(json::parse(take_str(out)).get<std::string>().find("2 vases and 4 bowls") !=
                std::string::npos);

        // Incomplete / multiple goals rejected
        for (const char *bad : {
                 "I bought 2 cups and 4 plates for $44. A set was $5. What did one cup cost?",
                 "I bought 2 cups and 4 plates for $44. Plates cost $5 each. What did one cup cost? What did they weigh?",
                 "I paid $44 for 2 cups and 4 plates. Plates cost $5 each. What is the difference?",
             }) {
            greq["text"] = bad;
            REQUIRE(anpm_purchase_curriculum_run(nullptr, greq.dump().c_str(), nullptr, nullptr, &out) == 0);
        }

        // Unqualified seed cannot trigger auxiliary jobs
        TempDir td;
        MockTeacher mt;
        json treq = {{"action", "training_rows"}, {"seed_rows", json::array({{{"qualified", false}}})}};
        REQUIRE(anpm_purchase_curriculum_run(td.path.c_str(), treq.dump().c_str(),
                                             mock_teacher_cb, &mt, &out) == 1);
        REQUIRE(json::parse(take_str(out)).empty());
        REQUIRE(mt.calls == 0);
    }

    // Receipt observations money (with non-eos retry)
    {
        TempDir td;
        MockTeacher mt;
        mt.fn = [](const json &req) {
            std::string name = req.value("name", "");
            if (name.find("targeted") == std::string::npos) {
                return json{{"id", "try1"}, {"finish_reason", "length"}, {"answer", "partial..."}};
            }
            return json{{"id", "try2"},
                        {"finish_reason", "eos"},
                        {"answer", "Solving...\nFinal price = **$6.50** dollars."}};
        };
        REQUIRE(anpm_receipt_observations_money(td.path.c_str(), "case1", "How much?",
                                                mock_teacher_cb, &mt, &out) == 1);
        json res = json::parse(take_str(out));
        REQUIRE(res["id"] == "try2");
        REQUIRE(res["cents"] == 650);
    }

    // Wording teach end-to-end (with real store, induced count graph, and mock teacher)
    {
        TempDir td;
        std::string graph_id = std::string(64, 'a');
        std::string source_id = "src-spool-1";
        // Induced program: AFFINE, low=1, span=63 (high=64), factor=12 (zigzag=24), offset=0
        // opcode=0x12, low=1, span=63, factor=24
        Bytes prog = {0x12, 1, 63, 24};
        REQUIRE(induced_program_evaluate(prog, 2) == 24);
        REQUIRE(induced_program_evaluate(prog, 3) == 36);
        REQUIRE(induced_program_evaluate(prog, 4) == 48);

        // Admit graph_id directly in store by crafting a contract whose id we read back
        json contract = {{"domain", "induced_count"}, {"operation", "spool"}, {"policy", "source-grounded-integers-v2"},
                         {"input_port", "unit_count"}, {"output_port", "quantity"}, {"range", json::array({1, 64})}};
        graph_id = contract_id_cpp(contract);
        {
            StoreGuard sg(td.path);
            store_admit(sg.handle, contract, json::array({source_id, to_hex(prog.data(), prog.size())}),
                        json{{"teacher_request_id", "seed"}});
        }
        // Write example-induction-v1 catalog + job request/result + active claim index.bin
        fs::path ei = td.path / "example-induction-v1";
        ensure_dir(ei / "jobs" / "spool-lesson");
        save_json_atomic(ei / "jobs" / "spool-lesson" / "request.json",
                         json{{"lesson", "Each spool holds 12 loose items."}});
        save_json_atomic(ei / "jobs" / "spool-lesson" / "result.json",
                         json{{"source_id", source_id}, {"source_check", {{"per_unit_quote", "12 loose items"}}}});
        save_json_atomic(ei / "catalog.json",
                         json{{"records",
                               {{graph_id,
                                 {{"verification", "quoted-counts-v2"},
                                  {"source_id", source_id},
                                  {"code_sha256", sha256_hex_bytes(prog)},
                                  {"lesson_id", "spool-lesson"},
                                  {"output_port", "quantity"},
                                  {"aliases", json::array({"spool", "spools"})}}}}}});
        // Write valid ATC1 claim index.bin marking this claim BROAD (flags=1, count=0, known=0)
        std::string claim_id = sha256_hex(canonical_json(json::array({"verified-example-induction", graph_id})));
        fs::path cdir = td.path / "teaching-v1" / "claims" / claim_id;
        ensure_dir(cdir);
        Bytes idx_bytes = {'A', 'T', 'C', '1', 1, 0, 0, 0, 0, 0, 0, 0, 0};
        uLong crc = ::crc32(0L, Z_NULL, 0);
        crc = ::crc32(crc, idx_bytes.data(), static_cast<uInt>(idx_bytes.size()));
        idx_bytes.push_back(static_cast<uint8_t>(crc & 0xFF));
        idx_bytes.push_back(static_cast<uint8_t>((crc >> 8) & 0xFF));
        idx_bytes.push_back(static_cast<uint8_t>((crc >> 16) & 0xFF));
        idx_bytes.push_back(static_cast<uint8_t>((crc >> 24) & 0xFF));
        atomic_write_bytes(cdir / "index.bin", idx_bytes.data(), idx_bytes.size());

        MockTeacher mt;
        int call_seq = 0;
        mt.fn = [&](const json &req) -> json {
            ++call_seq;
            std::string name = req.value("name", "");
            if (name.starts_with("variants-")) {
                json obj = json::object();
                for (int j = 0; j < 10; ++j) {
                    obj["q" + std::to_string(j)] =
                        "Order " + std::to_string(j + 2) + " spools. One item costs $1.50. Total price?";
                }
                return json{{"id", "var-" + std::to_string(call_seq)}, {"structured", obj}};
            }
            // Audit exam
            json body = json::parse(req["messages"][1]["content"].get<std::string>());
            json ans = json::object();
            for (auto it = body["queries"].begin(); it != body["queries"].end(); ++it) {
                std::string q = it.value().get<std::string>();
                if (q.find("shipping container") != std::string::npos) {
                    ans[it.key()] = -1;
                } else {
                    auto sig = wording_signature(q, {"spool", "spools"});
                    int64_t cnt = sig->first["count"].get<int64_t>();
                    int64_t cents = sig->first["cents"].get<int64_t>();
                    ans[it.key()] = cents * cnt * 12;
                }
            }
            return json{{"id", "aud-" + std::to_string(call_seq)}, {"structured", ans}};
        };

        json wreq = {
            {"lesson_id", "wording-test-1"},
            {"graph_id", graph_id},
            {"prompts", json::array({ex0})},
        };
        REQUIRE(anpm_purchase_wording_teach_ex(td.path.c_str(), wreq.dump().c_str(),
                                               mock_teacher_cb, &mt, &out) == 1);
        json wres = json::parse(take_str(out));
        REQUIRE(wres["status"] == "qualified");
        REQUIRE(anpm_purchase_wording_learned_binding(
                    td.path.c_str(), "Total price? One item costs $2.50. Order 3 spools.", &out) ==
                1);
        json lb = json::parse(take_str(out));
        REQUIRE(lb["request"]["count"] == 3);
        REQUIRE(lb["request"]["alias"] == "spools");
        REQUIRE(lb["request"]["cents"] == 250);
        REQUIRE(lb["evidence"]["method"] == "composed learned clauses");

        // Changing source_id in catalog invalidates the learned wording binding (returns 0)
        json cat2 = read_json_file(ei / "catalog.json");
        cat2["records"][graph_id]["source_id"] = "retired";
        save_json_atomic(ei / "catalog.json", cat2);
        REQUIRE(anpm_purchase_wording_learned_binding(
                    td.path.c_str(), "Total price? One item costs $2.50. Order 3 spools.", &out) ==
                0);
    }

    // Relation teacher acquire with mock teacher
    {
        TempDir td;
        MockTeacher mt;
        int seq = 0;
        mt.fn = [&](const json &req) -> json {
            ++seq;
            std::string name = req.value("name", "");
            const json &schema = req["response_schema"];
            json out_s = json::object();
            if (name.starts_with("judge") || name.starts_with("slot-verifier")) {
                for (auto it = schema["properties"].begin(); it != schema["properties"].end(); ++it) {
                    out_s[it.key()] = "PRICE";
                }
            } else {
                for (auto it = schema["properties"].begin(); it != schema["properties"].end(); ++it) {
                    out_s[it.key()] = "cost";
                }
            }
            return json{{"id", "rt-" + std::to_string(seq)}, {"structured", out_s}};
        };
        REQUIRE(anpm_purchase_relation_teach(td.path.c_str(), nullptr, mock_teacher_cb, &mt, &out) == 1);
        json compiled = json::parse(take_str(out));
        REQUIRE(compiled["version"] == kRelationTeacherVersion);
        REQUIRE(is_hex64(compiled["evidence"].get<std::string>()));
        REQUIRE(is_hex64(compiled["context_evidence"].get<std::string>()));
        REQUIRE(is_hex64(compiled["slot_evidence"].get<std::string>()));
    }
}

/* ============================================================================
 * 8. LIVE READ-ONLY CHECKPOINT PARITY TESTS (~/.local/state/anpm/pathways)
 * ============================================================================ */

void test_live_checkpoints_readonly() {
    fs::path live = expand_and_resolve("~/.local/state/anpm/pathways");
    std::error_code ec;
    if (!fs::is_directory(live, ec)) {
        std::cout << "[SKIP] Live pathways directory not found.\n";
        return;
    }
    char *out = nullptr;

    // 1. Live purchase_roles generation 6: test ALL 73 qualified rows + ALL 31 negative controls!
    fs::path qfile = live / "purchase-role-evidence" / "qualification-6.json";
    if (fs::is_regular_file(qfile, ec)) {
        json qdata = read_json_file(qfile);
        int row_hits = 0;
        for (const auto &row : qdata.at("rows")) {
            std::string prompt = row.at("prompt").get<std::string>();
            int64_t expected_cents = row.at("cents").get<int64_t>();
            int rc = anpm_purchase_roles_lookup(live.c_str(), prompt.c_str(), &out);
            if (rc != 1) {
                std::cerr << "LIVE ROW MISS: " << prompt << "\n";
            }
            REQUIRE(rc == 1);
            json res = json::parse(take_str(out));
            if (res["cents"].get<int64_t>() != expected_cents) {
                std::cerr << "LIVE ROW CENTS MISMATCH: expected " << expected_cents << " got "
                          << res["cents"] << " for " << prompt << "\n";
            }
            REQUIRE(res["cents"].get<int64_t>() == expected_cents);
            REQUIRE(res["binding"]["generation"] == 6);
            ++row_hits;
        }
        int ctrl_rejected = 0;
        for (const auto &ctrl : qdata.at("controls")) {
            std::string prompt = ctrl.get<std::string>();
            int rc = anpm_purchase_roles_lookup(live.c_str(), prompt.c_str(), &out);
            if (rc != 0) {
                std::cerr << "LIVE CONTROL FALSE POSITIVE: " << prompt << "\n";
                if (out) anpm_purchase_free(out);
            }
            REQUIRE(rc == 0);
            ++ctrl_rejected;
        }
        std::cout << "[LIVE] purchase_roles gen 6: " << row_hits << "/" << qdata["rows"].size()
                  << " qualified rows matched, " << ctrl_rejected << "/" << qdata["controls"].size()
                  << " controls rejected.\n";
    }

    // 2. Live receipt_equation serve (original + goal rewrite)
    {
        std::string eq_p =
            "Ali's class wants to order 12 english textbooks and 8 geography textbooks. "
            "Knowing that a geography book costs $x and that an english book costs $4.25, "
            "The amount of this order is 113. What is the value of unknown variable x?";
        REQUIRE(anpm_receipt_equation_serve(live.c_str(), eq_p.c_str(), &out) == 1);
        json res = json::parse(take_str(out));
        REQUIRE(res["cents"] == 775);
        REQUIRE(res["answer"] == "$7.75");
        REQUIRE(res["accepted"] == true);

        std::string eq_goal =
            "Ali's class wants to order 12 english textbooks and 8 geography textbooks. "
            "Knowing that a geography book costs $x and that an english book costs $4.25, "
            "The amount of this order is 113. How much does one geography book cost?";
        REQUIRE(anpm_receipt_equation_serve(live.c_str(), eq_goal.c_str(), &out) == 1);
        REQUIRE(json::parse(take_str(out))["cents"] == 775);
        std::cout << "[LIVE] receipt_equation serve verified ($7.75 on original and goal rewrite).\n";
    }

    // 3. Live receipt_role_clarification serve (discover original prompt from evidence folder read-only)
    {
        std::string clar_prompt;
        fs::path evid = live / "purchase-role-evidence-v1";
        if (fs::is_directory(evid, ec)) {
            for (const auto &entry : fs::recursive_directory_iterator(evid, ec)) {
                if (entry.path().filename() == "clarification-admission.json") {
                    fs::path obs_p = entry.path().parent_path() / "observations.json";
                    if (fs::is_regular_file(obs_p, ec)) {
                        clar_prompt = read_json_file(obs_p).value("prompt", "");
                        break;
                    }
                }
            }
        }
        if (!clar_prompt.empty()) {
            // Turn 1: initial question
            REQUIRE(anpm_receipt_role_clarification_serve(live.c_str(), clar_prompt.c_str(), &out) == 1);
            json turn1 = json::parse(take_str(out));
            REQUIRE(turn1["route_kind"] == "anpm_clarification");
            REQUIRE(turn1["purchase_clarification_pending"]["kind"] == "scope");

            // Turn 2a: user says "yes" -> computes answer directly!
            REQUIRE(anpm_receipt_role_clarification_selected_reply(
                        turn1["purchase_clarification_pending"].dump().c_str(), "yes", &out) == 1);
            std::string sel_yes = take_str(out);
            REQUIRE(anpm_receipt_role_clarification_serve_ex(live.c_str(), "yes", sel_yes.c_str(), &out) == 1);
            json turn2_yes = json::parse(take_str(out));
            REQUIRE(turn2_yes["route_kind"] == "anpm_only");
            REQUIRE(turn2_yes["answer"].get<std::string>().starts_with("$"));

            // Turn 2b: user uses learned charge-only reply -> asks for goods_total
            REQUIRE(anpm_receipt_role_clarification_selected_reply(
                        turn1["purchase_clarification_pending"].dump().c_str(),
                        "it was only for the delivery service", &out) == 1);
            std::string sel_excl = take_str(out);
            REQUIRE(anpm_receipt_role_clarification_serve_ex(
                        live.c_str(), "it was only for the delivery service", sel_excl.c_str(), &out) == 1);
            json turn2_excl = json::parse(take_str(out));
            REQUIRE(turn2_excl["purchase_clarification_pending"]["kind"] == "goods_total");

            // Turn 3: user supplies merchandise total -> executes admitted graph!
            REQUIRE(anpm_receipt_role_clarification_selected_reply(
                        turn2_excl["purchase_clarification_pending"].dump().c_str(), "$64", &out) == 1);
            std::string sel_sup = take_str(out);
            REQUIRE(anpm_receipt_role_clarification_serve_ex(live.c_str(), "$64", sel_sup.c_str(), &out) == 1);
            json turn3 = json::parse(take_str(out));
            REQUIRE(turn3["route_kind"] == "anpm_only");
            REQUIRE(turn3["answer"].get<std::string>().starts_with("$"));
            std::cout << "[LIVE] receipt_role_clarification multi-turn verified (yes->"
                      << turn2_yes["answer"].get<std::string>() << ", supply $64->"
                      << turn3["answer"].get<std::string>() << ").\n";
        }
    }
}

} // namespace

int main() {
    test_receipt_algebra_and_ports();
    test_purchase_roles();
    test_purchase_units_and_fact_chart();
    test_purchase_semantics();
    test_purchase_types();
    test_relationships_and_role_teacher();
    test_wording_operators_curriculum_relations();
    test_live_checkpoints_readonly();

    std::cout << "purchase_test summary: " << g_passed << " assertions passed, " << g_failed
              << " failed.\n";
    return g_failed == 0 ? 0 : 1;
}
