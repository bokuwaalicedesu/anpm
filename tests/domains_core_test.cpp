#include "anpm/domains_core.h"
#include "anpm/graph_codec.h"
#include "anpm/store.h"

#include <nlohmann/json.hpp>

#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <set>
#include <string>
#include <unistd.h>
#include <vector>

using json = nlohmann::json;
namespace fs = std::filesystem;

namespace {

int g_checks = 0;
int g_failures = 0;

#define REQUIRE(cond)                                                                              \
    do {                                                                                           \
        ++g_checks;                                                                                \
        if (!(cond)) {                                                                             \
            ++g_failures;                                                                          \
            std::cerr << "[FAIL] " << __FILE__ << ":" << __LINE__ << " REQUIRE(" #cond ") "        \
                      << "last_error=\"" << anpm_domains_core_last_error() << "\"\n";              \
            return;                                                                                \
        }                                                                                          \
    } while (0)

struct OutStr {
    char *p = nullptr;
    ~OutStr() { anpm_domains_core_free(p); }
    char **ptr() {
        anpm_domains_core_free(p);
        p = nullptr;
        return &p;
    }
    std::string str() const { return p ? std::string(p) : std::string(); }
    json parse() const { return json::parse(str()); }
};

struct TempDir {
    fs::path path;
    explicit TempDir(const std::string &prefix) {
        std::string tmpl = "/tmp/" + prefix + "_XXXXXX";
        char *made = ::mkdtemp(tmpl.data());
        if (!made) throw std::runtime_error("mkdtemp failed");
        path = made;
    }
    ~TempDir() {
        std::error_code ec;
        fs::remove_all(path, ec);
    }
};

std::string read_text(const fs::path &p) {
    std::ifstream in(p);
    return std::string((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
}

fs::path repo_root() { return fs::path(__FILE__).parent_path().parent_path(); }

void admit_record(const fs::path &store_dir, const json &contract, const json &program,
                  const json &evidence, const json *graph = nullptr) {
    anpm_store *st = anpm_store_open(store_dir.c_str(), 64ULL << 20, "always", 16, nullptr, nullptr);
    if (!st) throw std::runtime_error("anpm_store_open failed");
    char *prov = nullptr;
    std::string cs = contract.dump();
    std::string ps = program.dump();
    std::string es = evidence.dump();
    std::string gs = graph ? graph->dump() : std::string();
    int rc = anpm_store_admit(st, cs.c_str(), ps.c_str(), es.c_str(),
                              graph ? gs.c_str() : nullptr, &prov);
    anpm_store_free(prov);
    anpm_store_close(st);
    if (rc < 0) throw std::runtime_error(anpm_store_last_error());
}

/* ============================================================================
 * 1. Task Router Tests
 * ============================================================================ */
void test_task_router() {
    OutStr out;
    REQUIRE(anpm_task_describe(
                "Explain why a spinning wheel slows down, then calculate the total of 12 and 18.",
                out.ptr()) == 1);
    json j = out.parse();
    std::set<std::string> facets = j.at("facets").get<std::set<std::string>>();
    REQUIRE(facets == std::set<std::string>({"compute", "explain"}));
    REQUIRE(j.at("abstained") == false);
    REQUIRE(j.at("model_sha256") ==
            "c7c62cd3d590d6399a96992684200eaef91418743bffaadc53805a13bcd65692");
    REQUIRE(j.at("scores").size() == 6);
    REQUIRE(!j.contains("accepted") && !j.contains("program") && !j.contains("answer"));

    for (const char *empty_or_unk : {"", "zzzyx xxxqqq"}) {
        REQUIRE(anpm_task_describe(empty_or_unk, out.ptr()) == 1);
        json o = out.parse();
        REQUIRE(o.at("abstained") == true);
        REQUIRE(o.at("facets").empty());
    }

    // Scoped quotes
    REQUIRE(anpm_task_describe(
                "Copy the words 'subtract a deposit, and explain your method'. Then write a script for disk usage.",
                out.ptr()) == 1);
    j = out.parse();
    REQUIRE(j.at("facets") == json::array({"create_artifact"}));
    REQUIRE(j.at("spans").size() == 2);
    REQUIRE(j.at("spans")[0].at("text") == "Copy the words");
    REQUIRE(j.at("spans")[1].at("text") == "write a script for disk usage");

    // Decimal preservation & span offsets
    std::string txt = "Convert 3.25 feet to metres and explain your method.";
    REQUIRE(anpm_task_describe(txt.c_str(), out.ptr()) == 1);
    j = out.parse();
    REQUIRE(j.at("spans").size() == 2);
    REQUIRE(j.at("spans")[0].at("text") == "Convert 3.25 feet to metres");
    REQUIRE(j.at("spans")[1].at("text") == "explain your method");
    REQUIRE(j.at("spans")[0].at("facets") == json::array({"compute"}));
    REQUIRE(j.at("spans")[1].at("facets") == json::array({"explain"}));
    for (const auto &sp : j.at("spans")) {
        size_t s = sp.at("start").get<size_t>();
        size_t e = sp.at("end").get<size_t>();
        REQUIRE(txt.substr(s, e - s) == sp.at("text").get<std::string>());
    }

    // Truncation check
    std::string padded(4096, ' ');
    padded += "Calculate the total.";
    REQUIRE(anpm_task_describe(padded.c_str(), out.ptr()) == 1);
    j = out.parse();
    REQUIRE(j.at("truncated") == true);
    REQUIRE(j.at("abstained") == true);
    REQUIRE(anpm_task_describe("Why are leaves green?", out.ptr()) == 1);
    REQUIRE(out.parse().at("truncated") == false);
}

/* ============================================================================
 * 2. Calendar, Core, Live Router, Admission, Compound Tests
 * ============================================================================ */
void test_calendar_domain() {
    const char *kInstant = "2026-12-31T15:30:00+00:00";
    OutStr out, trace;

    REQUIRE(anpm_live_router_fingerprint(out.ptr()) == 1);
    std::string fp = out.str();
    REQUIRE(fp == "34116f38637a150cc751d31f46992aa0ccc0113ee36aea9522b283a74a868da1");

    // CalendarMoC core counterfactuals
    for (const auto &[zone, expected] :
         std::vector<std::pair<std::string, std::string>>{
             {"Tokyo", "Saturday, 2027-01-02"}, {"Los Angeles", "Friday, 2027-01-01"}}) {
        std::string p = "In " + zone + ", give tomorrow's weekday and ISO date.";
        REQUIRE(anpm_calendar_core_run(p.c_str(), kInstant, "Asia/Tokyo", "compose", out.ptr()) == 1);
        json r = out.parse();
        REQUIRE(r.at("answer") == expected);
        REQUIRE(r.at("new_junctions") == json::array({json::array({"shift_days", "weekday_iso"})}));
        REQUIRE(r.at("stages")[0].at("details").at("clock_in_router_input") == false);

        REQUIRE(anpm_calendar_core_run(p.c_str(), kInstant, "Asia/Tokyo", "direct", out.ptr()) == 1);
        REQUIRE(out.parse().at("answer") == expected);
        REQUIRE(anpm_calendar_core_run(p.c_str(), kInstant, "Asia/Tokyo", "whole", out.ptr()) == 0);
    }

    // Whole plan accepted for observed training shape
    REQUIRE(anpm_calendar_core_run("Show the weekday and ISO date for 2022-06-25.", kInstant,
                                   "Asia/Tokyo", "whole", out.ptr()) == 1);
    json w = out.parse();
    REQUIRE(w.at("answer") == "Saturday, 2022-06-25");
    REQUIRE(w.at("program") == json::array({"explicit_date", "weekday_iso"}));
    REQUIRE(w.at("new_junctions").empty());

    // Bad inputs abstain
    for (const char *bad : {
             "Translate tomorrow's weekday and ISO date into French.",
             "Give the ISO date for tomorrow in Los Angeles and Tokyo.",
             "Give the ISO date for tomorrow in the unknown timezone.",
             "Give the ISO date for 2023-02-29.",
             "What was the date of my meeting yesterday?",
             "Provide today's ISO date or tomorrow's ISO date.",
             "Provide today's ISO date in Tokyo next month.",
         }) {
        REQUIRE(anpm_calendar_core_run(bad, kInstant, "Asia/Tokyo", "compose", out.ptr()) == 0);
        REQUIRE(out.parse().at("accepted") == false);
    }

    // Naive datetime rejected
    REQUIRE(anpm_calendar_core_run("give the iso date for today", "2026-01-01T00:00:00",
                                   "Asia/Tokyo", "compose", out.ptr()) == -1);
    // Zero-day
    REQUIRE(anpm_calendar_core_run("Give the ISO date for today in UTC.", kInstant, "Asia/Tokyo",
                                   "compose", out.ptr()) == 1);
    json z = out.parse();
    REQUIRE(z.at("answer") == "2026-12-31");
    REQUIRE(z.at("program") == json::array({"local_date", "iso"}));

    // Live router tests (including 513/2048/4096 length and relative days)
    REQUIRE(anpm_live_router_bind("what day is today", kInstant, "Asia/Tokyo", out.ptr()) == 1);
    json lr = out.parse();
    REQUIRE(lr.at("answer") == "Friday, 2027-01-01");
    REQUIRE(lr.at("bindings").at("format") == "weekday_iso");
    REQUIRE(lr.at("stages")[0].at("details").at("source") == "what day is today");
    REQUIRE(lr.at("stages")[0].at("details").at("format_source").get<std::string>().find("desktop default") !=
            std::string::npos);

    REQUIRE(anpm_live_router_bind("What day of the week is it today in Los Angeles?", kInstant,
                                  "Asia/Tokyo", out.ptr()) == 1);
    REQUIRE(out.parse().at("answer") == "Thursday, 2026-12-31");

    for (size_t sz : {513u, 2048u, 4096u}) {
        std::string prefix = "What day is";
        std::string tail = "tomorrow?";
        std::string padded = prefix + std::string(sz - prefix.size() - tail.size(), ' ') + tail;
        REQUIRE(anpm_live_router_bind(padded.c_str(), kInstant, "Asia/Tokyo", out.ptr()) == 1);
        REQUIRE(out.parse().at("answer") == "Saturday, 2027-01-02");
    }
    std::string over = "What day is" + std::string(4096, ' ') + "today?";
    REQUIRE(anpm_live_router_bind(over.c_str(), kInstant, "Asia/Tokyo", out.ptr()) == 0);

    for (const char *bad : {
             "What day is tomorrow in Boston?",
             "What day is tomorrow in zone?",
             "What day is tomorrow in Tokyo and Los Angeles?",
             "What day is today or tomorrow?",
             "What day was it tomorrow?",
             "What day will it be yesterday?",
             "Is tomorrow a holiday?",
             "What day is tomorrow? Also send an email.",
             "Translate 'what day is tomorrow' into French.",
         }) {
        REQUIRE(anpm_live_router_default_request(bad, out.ptr()) == 0);
        REQUIRE(anpm_live_router_bind(bad, kInstant, "Asia/Tokyo", out.ptr()) == 0);
    }

    // Contract, compose, execute, validate
    json b = {{"reference", "tomorrow"},
              {"zone", "Asia/Tokyo"},
              {"offset_days", 1},
              {"format", "weekday_iso"},
              {"literal_date", nullptr}};
    REQUIRE(anpm_calendar_contract(fp.c_str(), b.dump().c_str(), out.ptr()) == 1);
    json c = out.parse();
    REQUIRE(c.at("policy") == "calendar-teacher-v1");
    REQUIRE(c.at("arguments") == json::array({"utc_instant", "iana_zone"}));

    REQUIRE(anpm_calendar_compose(b.dump().c_str(), nullptr, out.ptr()) == 1);
    json prog = out.parse();
    REQUIRE(prog == json::array({"local_date", "shift_days", "weekday_iso"}));

    REQUIRE(anpm_calendar_execute(prog.dump().c_str(), b.dump().c_str(), kInstant, out.ptr(),
                                  trace.ptr()) == 1);
    REQUIRE(out.str() == "Saturday, 2027-01-02");
    REQUIRE(trace.parse().size() == 3);

    json good_teacher = {{"id", "t1"}, {"route", "inkling"}, {"prompt_rows", 20},
                         {"answer", "Saturday, 2027-01-02"}};
    REQUIRE(anpm_calendar_validate(prog.dump().c_str(), b.dump().c_str(), kInstant,
                                   good_teacher.dump().c_str(), out.ptr()) == 1);
    json ev = out.parse();
    REQUIRE(ev.at("oracle") == "GNU date, C locale");
    REQUIRE(ev.at("changed_inputs").size() == 2);

    json bad_teacher = good_teacher;
    bad_teacher["answer"] = "Friday, 2027-01-01";
    REQUIRE(anpm_calendar_validate(prog.dump().c_str(), b.dump().c_str(), kInstant,
                                   bad_teacher.dump().c_str(), out.ptr()) == 0);

    // Calendar compound
    for (const char *bad : {
             "Give me tomorrow\xe2\x80\x99s weekday and ISO date in Tokyo.",
             "What day is today and what day is tomorrow in Los Angeles?",
             "What day is today and what is two plus two?",
             "What day is today? What day will it be tomorrow if we cross the date line?",
             "What day is today or what day is tomorrow?",
             "Translate \"what day is today? what day is tomorrow?\"",
             "What day is today? What day is tomorrow in Cairo?",
             "Give me today\xe2\x80\x99s ISO date in <zone> and give me tomorrow\xe2\x80\x99s ISO date in <zone>",
             "What day is today and tomorrow?",
         }) {
        REQUIRE(anpm_calendar_compound_parse(bad, out.ptr()) == 0);
    }
    std::string p1 = "Give me today\xe2\x80\x99s weekday and ISO date in Tokyo.";
    std::string p2 = "Give me tomorrow\xe2\x80\x99s ISO date in Los Angeles.";
    REQUIRE(anpm_calendar_compound_parse((p1 + " and " + p2).c_str(), out.ptr()) == 1);
    json spec = out.parse();
    REQUIRE(spec.at("questions") == json::array({p1, p2}));
    REQUIRE(anpm_calendar_compound_format(
                spec.dump().c_str(),
                json::array({"Friday, 2027-01-01", "2027-01-01"}).dump().c_str(),
                out.ptr()) == 1);
    REQUIRE(out.str() == "1. Friday, 2027-01-01\n2. 2027-01-01");
}

/* ============================================================================
 * 3. Temperature Domain Tests
 * ============================================================================ */
void test_temperature_domain() {
    OutStr out;
    json compounds = json::parse(read_text(repo_root() / "benchmarks/moc-task-compounds-v1.json"));
    std::string dial;
    for (const auto &c : compounds.at("fresh")) {
        if (c.at("id") == "fresh-06") {
            dial = c.at("prompt").get<std::string>();
        } else {
            REQUIRE(anpm_temp_bind(c.at("prompt").get<std::string>().c_str(), out.ptr()) == 0);
        }
    }
    REQUIRE(!dial.empty());
    REQUIRE(anpm_temp_bind(dial.c_str(), out.ptr()) == 1);
    json b = out.parse();
    REQUIRE(b.at("number") == "175");
    REQUIRE(b.at("source_unit") == "C");
    REQUIRE(b.at("target_unit") == "F");
    REQUIRE(b.at("presentation") == "worked");

    REQUIRE(anpm_temp_contract(b.dump().c_str(), out.ptr()) == 1);
    json tc = out.parse();
    REQUIRE(tc.at("bank") == "210e79faa5a61e78e148f8dd287372a7ac5d57acd9e1785aa541267543be273f");
    REQUIRE(tc.at("arguments") == json::array({"source temperature"}));

    REQUIRE(anpm_temp_compose(b.dump().c_str(), out.ptr()) == 1);
    json prog = out.parse();
    std::string good =
        "175 \xc2\xb0" "C = **347 \xc2\xb0" "F**.\nConversion: Fahrenheit = Celsius \xc3\x97 9/5 + 32.\n175 \xc3\x97 9/5 = 315; then 315 + 32 = 347.";
    json teacher = {{"id", "teacher-check"}, {"route", "inkling"}, {"prompt_rows", 61},
                    {"finish_reason", "eos"}, {"answer", good}};
    REQUIRE(anpm_temp_validate(prog.dump().c_str(), b.dump().c_str(), teacher.dump().c_str(),
                               out.ptr()) == 1);
    REQUIRE(out.parse().at("changed_inputs").size() == 4);

    // Negative proofs
    std::vector<std::string> bad_answers = {
        "347\xc2\xb0" "F",
        "F = C*9/5+32.",
        good + "\nActually it is 348\xc2\xb0" "F.",
        "175 \xc2\xb0" "C = **347 \xc2\xb0" "F**.\nConversion: Fahrenheit = Celsius \xc3\x97 9/5 + 32.\n175 \xc3\x97 9/5 = 315; then 315 + 32 = 348.",
        "175 \xc2\xb0" "C = **347 \xc2\xb0" "F**.\nConversion: Fahrenheit = Celsius \xc3\x97 9/5 - 32.\n175 \xc3\x97 9/5 = 315; then 315 + 32 = 347.",
        "175 \xc2\xb0" "C = **1/0 \xc2\xb0" "F**.\nConversion: Fahrenheit = Celsius \xc3\x97 9/5 + 32.\n175 \xc3\x97 9/5 = 315; then 315 + 32 = 347.",
        "175 \xc2\xb0" "C = **347 \xc2\xb0" "C**.\nConversion: Fahrenheit = Celsius \xc3\x97 9/5 + 32.\n175 \xc3\x97 9/5 = 315; then 315 + 32 = 347.",
    };
    for (const auto &ans : bad_answers) {
        json bt = teacher;
        bt["answer"] = ans;
        REQUIRE(anpm_temp_validate(prog.dump().c_str(), b.dump().c_str(), bt.dump().c_str(),
                                   out.ptr()) == 0);
    }

    // Execution of negative & non-terminating exact fractions
    REQUIRE(anpm_temp_bind("Convert -12.5 \xc2\xb0" "C to \xc2\xb0" "F and show your work.",
                           out.ptr()) == 1);
    json bneg = out.parse();
    REQUIRE(anpm_temp_compose(bneg.dump().c_str(), out.ptr()) == 1);
    std::string bneg_prog = out.str();
    REQUIRE(anpm_temp_execute(bneg_prog.c_str(), bneg.dump().c_str(), out.ptr()) == 1);
    REQUIRE(out.parse().at("answer") ==
            "-12.5 \xc2\xb0" "C = 9.5 \xc2\xb0" "F. (-12.5 \xc3\x97 9/5) + 32 = 9.5.");

    REQUIRE(anpm_temp_bind("What is 1 Fahrenheit in Celsius?", out.ptr()) == 1);
    json bf = out.parse();
    REQUIRE(anpm_temp_compose(bf.dump().c_str(), out.ptr()) == 1);
    std::string bf_prog = out.str();
    REQUIRE(anpm_temp_execute(bf_prog.c_str(), bf.dump().c_str(), out.ptr()) == 1);
    json ef = out.parse();
    REQUIRE(ef.at("answer") == "1 \xc2\xb0" "F = -155/9 \xc2\xb0" "C.");
    REQUIRE(ef.at("numerator") == "-155" && ef.at("denominator") == "9");
    REQUIRE(anpm_temp_execute("[\"render_temperature\"]", bf.dump().c_str(), out.ptr()) == -1);
}

/* ============================================================================
 * 4. Percentage & Teacher Graph Tests
 * ============================================================================ */
void test_percentage_and_teacher_graph() {
    OutStr out;
    REQUIRE(anpm_pct_has_rate_mention("10% off") == 1);
    REQUIRE(anpm_pct_has_rate_mention("12 per cent") == 1);
    REQUIRE(anpm_pct_has_rate_mention("what percentage?") == 1);
    REQUIRE(anpm_pct_has_rate_mention("200 litres of water") == 0);

    // Verify ALL 12 locked development benchmark cases
    json locked = json::parse(read_text(repo_root() / "benchmarks/moc-percentage-locked-v1.json"));
    std::map<std::string, std::string> op_map = {
        {"lost", "amount_lost"}, {"remaining", "remaining"}, {"increased", "increased_final"}
    };
    for (const auto &row : locked.at("cases")) {
        std::string prompt = row.at("prompt").get<std::string>();
        std::string op_raw = row.value("operation", "");
        int rc = anpm_pct_bind(prompt.c_str(), out.ptr());
        if (op_map.count(op_raw)) {
            REQUIRE(rc == 1);
            json got = out.parse();
            REQUIRE(got.at("base") == row.at("base"));
            REQUIRE(got.at("rate") == row.at("rate"));
            REQUIRE(got.at("unit") == row.at("unit"));
            REQUIRE(got.at("operation") == op_map[op_raw]);
        } else {
            REQUIRE(rc == 0);
        }
    }

    // Extra bindings & negatives
    for (const auto &[prompt, expected_op, expected_val] :
         std::vector<std::tuple<const char *, const char *, const char *>>{
             {"How many grams remain if a warehouse started with 130 grams and lost 12 percent?",
              "remaining", "114.4"},
             {"After a drop of 16 per cent from 50 kg, please find the amount removed in kilograms.",
              "amount_lost", "8"},
             {"A barrel contained 60 litres of oil. After gaining 4%, report the resulting volume.",
              "increased_final", "62.4"},
             {"A tank held 125 litres and then lost 38 percent. Give the remaining volume and justify your arithmetic.",
              "remaining", "77.5"},
             {"After a 12.5% reduction from 37.5 kg, what remains?", "remaining", "32.8125"},
             {"How many litres were lost after a 2% loss from 25 liters?", "amount_lost", "0.5"},
             {"A library had 150 books. 20% were lost. What remains?", "remaining", "120"},
         }) {
        REQUIRE(anpm_pct_bind(prompt, out.ptr()) == 1);
        json b = out.parse();
        REQUIRE(b.at("operation") == expected_op);
        REQUIRE(anpm_pct_compose(b.dump().c_str(), out.ptr()) == 1);
        std::string pprog = out.str();
        REQUIRE(anpm_pct_execute(pprog.c_str(), b.dump().c_str(), out.ptr()) == 1);
        REQUIRE(out.parse().at("value") == expected_val);
    }

    for (const char *bad : {
             "A tank holds 80 litres after a 20% loss. What remains?",
             "A tank originally held 80 litres and never lost 20%. What remains?",
             "A barrel contains 30 litres and lost 40%. How many millilitres remain?",
             "A vat had 45 kg and lost 10%. What remains and how much was lost?",
             "A house had 10 units and lost 10%. What remains?",
             "A batch had 3 people and lost 50%. How much remained?",
             "A library had 2 books and lost 12.5%. What remains?",
             "A tank held 60 litres and lost 110%. What remains?",
             "What is 10% of?",
             "Compute 7.5% of 10 people",
         }) {
        REQUIRE(anpm_pct_bind(bad, out.ptr()) == 0);
    }

    // Percentage validate + contract
    REQUIRE(anpm_pct_bind("A tank held 200 litres and lost 10 percent. How much remained?",
                          out.ptr()) == 1);
    json br = out.parse();
    REQUIRE(anpm_pct_contract(br.dump().c_str(), out.ptr()) == 1);
    REQUIRE(out.parse().at("bank") ==
            "149c39d5ac16d8af7349cbe2a3a8730c7369b055bcffffc69c9d089133979cef");
    REQUIRE(anpm_pct_compose(br.dump().c_str(), out.ptr()) == 1);
    std::string rprog = out.str();
    json ok_t = {{"id", "ordinary-proof"}, {"route", "inkling"}, {"finish_reason", "eos"},
                 {"prompt_rows", 50}, {"answer", "180 litres\n200 * (1 - 0.10) = 180 litres"}};
    REQUIRE(anpm_pct_validate(rprog.c_str(), br.dump().c_str(), ok_t.dump().c_str(), out.ptr()) == 1);
    REQUIRE(out.parse().at("changed_inputs").size() == 4);

    for (const char *bad_ans : {
             "180 litres",
             "20 litres\n200 * 0.1 = 20",
             "180 litres\n200 * 0.9 = 180 kg",
             "180 litres\n200 + 20 = 180",
             "180 litres\n90 + 90 = 180",
             "180 litres\n1 / 0 = 180",
             "180 litres\n200 * 0.9 = 180\nOr 20 litres.",
         }) {
        json bt = ok_t;
        bt["answer"] = bad_ans;
        REQUIRE(anpm_pct_validate(rprog.c_str(), br.dump().c_str(), bt.dump().c_str(), out.ptr()) == 0);
    }

    // Percent-of + Teacher graph compile & execute (including BigRat fallback 10^-10!)
    REQUIRE(anpm_pct_bind_part("what is 10%  of 200", out.ptr()) == 1);
    json part_b = out.parse();
    REQUIRE(part_b.at("unit") == "" && part_b.at("requested_result") == "percentage_amount");
    json part_t = {{"id", "unit-test"}, {"route", "inkling"}, {"finish_reason", "eos"},
                   {"prompt_rows", 1}, {"answer", "20\n10/100 * 200 = 20"}};
    REQUIRE(anpm_teacher_graph_compile(part_t.dump().c_str(), part_b.dump().c_str(), out.ptr()) == 1);
    json comp = out.parse();
    json graph = comp.at("graph");
    REQUIRE(comp.at("evidence").at("teacher_equation") == "10/100 * 200 = 20");

    // Test 0.0001% of 0.0001 -> 1 / 10^10 (triggers BigRat precision beyond small integers!)
    REQUIRE(anpm_pct_bind("0.0001% of 0.0001", out.ptr()) == 1);
    json tiny = out.parse();
    REQUIRE(anpm_teacher_graph_execute(graph.dump().c_str(), tiny.dump().c_str(), out.ptr()) == 1);
    json tiny_res = out.parse();
    REQUIRE(tiny_res.at("numerator") == "1" && tiny_res.at("denominator") == "10000000000");

    // Spurious formulas rejected
    json gain_b = {{"base", "200"}, {"rate", "10"}, {"unit", "litres"}, {"operation", "increased_final"}};
    for (const char *bad_expr : {"220", "200+20", "200 + 10 + 10", "max(200,220)", "200 + 10**2/5"}) {
        json bt = {{"id", "t"}, {"route", "inkling"}, {"finish_reason", "eos"}, {"prompt_rows", 4},
                   {"answer", std::string("220 litres\n") + bad_expr + " = 220 litres"}};
        REQUIRE(anpm_teacher_graph_compile(bt.dump().c_str(), gain_b.dump().c_str(), out.ptr()) == 0);
    }

    // CSE shared base node
    json cse_t = {{"id", "t"}, {"route", "inkling"}, {"finish_reason", "eos"}, {"prompt_rows", 4},
                  {"answer", "220 litres\n200 + 200 * 0.1 = 220 litres"}};
    REQUIRE(anpm_teacher_graph_compile(cse_t.dump().c_str(), gain_b.dump().c_str(), out.ptr()) == 1);
    json cse_g = out.parse().at("graph");
    int base_idx = -1;
    for (size_t i = 0; i < cse_g.at("nodes").size(); ++i) {
        if (cse_g.at("nodes")[i].at("op") == "base") base_idx = static_cast<int>(i);
    }
    REQUIRE(base_idx >= 0);
    int base_uses = 0;
    for (const auto &n : cse_g.at("nodes")) {
        for (const auto &inp : n.at("inputs"))
            if (inp.get<int>() == base_idx) ++base_uses;
    }
    REQUIRE(base_uses == 2);
}

/* ============================================================================
 * 5. Public Binding Tests
 * ============================================================================ */
void test_public_binding() {
    OutStr out;
    const char *src = "A tablet costs $160 before a 25% discount. How much would I pay?";
    json rec = {{"base_span", "160"}, {"rate_span", "25"}, {"unit_span", "$"},
                {"request_span", "How much would I pay"}, {"operation", "remaining"},
                {"result", "120"}, {"equation", "160 - 160 * 25 / 100 = 120"}};
    auto native = [](const std::string &prompt, const std::string &ans, const std::string &req) {
        return json{{"id", req}, {"prompt", prompt}, {"answer", ans},
                    {"route", "inkling"}, {"finish_reason", "eos"}, {"prompt_rows", 32}};
    };

    // Normalize check
    REQUIRE(anpm_public_binding_normalize(src, out.ptr()) == 1);
    json norm = out.parse();
    REQUIRE(norm.at("features") ==
            json({{"direction", "decrease"}, {"family", "money"}, {"head", "payment"}}));

    // Proposal & challenges & qualify
    REQUIRE(anpm_public_binding_proposal(src, "120", native(src, rec.dump(), "example").dump().c_str(),
                                         out.ptr()) == 1);
    json cand = out.parse();
    REQUIRE(cand.at("bindings") ==
            json({{"base", "160"}, {"rate", "25"}, {"unit", "dollars"}, {"operation", "remaining"}}));
    REQUIRE(anpm_public_binding_proposal(src, "121", native(src, rec.dump(), "example").dump().c_str(),
                                         out.ptr()) == 0);

    REQUIRE(anpm_public_binding_challenges(src, cand.dump().c_str(), out.ptr()) == 1);
    json tasks = out.parse();
    REQUIRE(tasks[0].at("prompt") ==
            "A tablet costs $320 before a 15% discount. How much would I pay?");
    REQUIRE(tasks[1].at("bindings").at("operation") == "amount_lost");

    json answers = json::array({
        native(tasks[0].at("prompt"), "272 dollars\n320 * (1 - 15 / 100) = 272", "values"),
        native(tasks[1].at("prompt"), "40 dollars\n160 * 25 / 100 = 40", "contrast"),
    });
    REQUIRE(anpm_public_binding_qualify(src, cand.dump().c_str(), tasks.dump().c_str(),
                                        answers.dump().c_str(), out.ptr()) == 1);
    json qual = out.parse();
    REQUIRE(qual.at("checks").size() == 2);

    // Router learn + match + guarded scope
    REQUIRE(anpm_public_binding_router_learn(nullptr, qual.dump().c_str(), out.ptr()) == 1);
    std::string model_json = out.str();
    const char *fresh = "A printer priced at 96 euros carries a 10% coupon. What price would I pay?";
    REQUIRE(anpm_public_binding_match(model_json.c_str(), fresh, out.ptr()) == 1);
    REQUIRE(out.parse() ==
            json({{"operation", "remaining"}, {"base", "96"}, {"rate", "10"}, {"unit", "euros"}}));

    for (const char *other : {
             "A sale price was $80 after a 10% discount. What would I pay normally?",
             "A $200 kettle has a 10% coupon. How much less will I pay?",
             "A $200 kettle has a 10% coupon. What did I pay in euros?",
             "A $200 kettle has a 10% coupon. What did I pay and save?",
             "A $200 kettle has a 10% coupon. What were my savings?",
             "A $200 kettle has a 10% coupon. What will I pay for two kettles?",
             "A kettle has a 10% coupon. What will I pay?",
             "A $200 kettle has a 10% coupon and $4 shipping. What will I pay?",
         }) {
        REQUIRE(anpm_public_binding_match(model_json.c_str(), other, out.ptr()) == 0);
    }

    // unit_marked_base check_equation
    json ub = {{"base", "100"}, {"rate", "20"}, {"unit", "dollars"}, {"operation", "amount_lost"}};
    REQUIRE(anpm_public_binding_check_equation(
                native(src, "20 dollars\n100 dollars * 0.20 = 20 dollars", "u1").dump().c_str(),
                ub.dump().c_str(), out.ptr()) == 1);
    REQUIRE(out.parse().at("evidence").at("equation_parser") == "unit_marked_base");
    for (const char *bad_e : {"100 euros * 0.20", "100 * 20 dollars / 100", "100 * 20 / 100 dollars"}) {
        REQUIRE(anpm_public_binding_check_equation(
                    native(src, std::string("20 dollars\n") + bad_e + " = 20", "u2").dump().c_str(),
                    ub.dump().c_str(), out.ptr()) == 0);
    }

    // Lexical rule + binary dump/load + corruption check + admitted_binding
    const char *orig = "Ada had $160 and she stashed away 25%. How much did she retain?";
    json rec2 = rec;
    rec2["request_span"] = "How much did she retain";
    REQUIRE(anpm_public_binding_proposal(orig, "120", native(orig, rec2.dump(), "ex2").dump().c_str(),
                                         out.ptr()) == 1);
    json cand2 = out.parse();
    REQUIRE(anpm_public_binding_challenges(orig, cand2.dump().c_str(), out.ptr()) == 1);
    json tasks2 = out.parse();
    json ans2 = json::array({
        native(tasks2[0].at("prompt"), "272 dollars\n320 * (1 - 15 / 100) = 272", "v2"),
        native(tasks2[1].at("prompt"), "40 dollars\n160 * 25 / 100 = 40", "c2"),
    });
    REQUIRE(anpm_public_binding_qualify(orig, cand2.dump().c_str(), tasks2.dump().c_str(),
                                        ans2.dump().c_str(), out.ptr()) == 1);
    json qual2 = out.parse();
    REQUIRE(qual2.at("features").is_null());
    REQUIRE(qual2.at("lexical").at("head") == "retain");

    REQUIRE(anpm_public_binding_router_learn(nullptr, qual2.dump().c_str(), out.ptr()) == 1);
    std::string lex_model = out.str();

    TempDir td("anpm_pb_test");
    fs::path bin_p = td.path / "public-binding" / "active.bin";
    REQUIRE(anpm_public_binding_router_dump(lex_model.c_str(), bin_p.c_str()) == 1);
    // Idempotent merge
    auto sz1 = fs::file_size(bin_p);
    REQUIRE(sz1 < 180);
    REQUIRE(anpm_public_binding_router_dump(lex_model.c_str(), bin_p.c_str()) == 1);
    REQUIRE(fs::file_size(bin_p) == sz1);

    REQUIRE(anpm_public_binding_router_load(bin_p.c_str(), out.ptr()) == 1);
    const char *leslie = "Leslie owned $360 and stashed away 15%. How much did he retain?";
    REQUIRE(anpm_public_binding_match(bin_p.c_str(), leslie, out.ptr()) == 1);
    REQUIRE(out.parse().at("base") == "360");

    // Not admitted in store yet -> 0
    REQUIRE(anpm_public_binding_admitted(td.path.c_str(), leslie, out.ptr()) == 0);
    // Admit remaining graph into td.path -> now admitted_binding returns 1!
    REQUIRE(anpm_pct_contract(cand2.at("bindings").dump().c_str(), out.ptr()) == 1);
    json rem_c = out.parse();
    rem_c["policy"] = "percentage-equation-v1";
    rem_c["graph_schema"] = "anpm.expression-dag.v1";
    json rem_prog = json::array();
    for (const auto &n : cand2.at("graph").at("nodes")) rem_prog.push_back(n.at("op"));
    admit_record(td.path, rem_c, rem_prog, cand2.at("evidence"), &cand2.at("graph"));
    REQUIRE(anpm_public_binding_admitted(td.path.c_str(), leslie, out.ptr()) == 1);
    REQUIRE(out.parse().at("base") == "360");

    // Truncated file rejected
    fs::path corrupt = td.path / "corrupt.bin";
    {
        std::ifstream in(bin_p, std::ios::binary);
        std::string bytes((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        bytes.pop_back();
        std::ofstream o(corrupt, std::ios::binary);
        o.write(bytes.data(), static_cast<std::streamsize>(bytes.size()));
    }
    REQUIRE(anpm_public_binding_router_load(corrupt.c_str(), out.ptr()) == -1);
}

/* ============================================================================
 * 6. Missing Slot, Clarification & Numeric Desktop Tests
 * ============================================================================ */
void test_missing_slot_clarification_and_numeric() {
    OutStr out;
    TempDir td("anpm_num_test");

    // Missing slot
    const char *src = "Describe the railway history of [city_name].";
    REQUIRE(anpm_missing_slot_parts(src, out.ptr()) == 1);
    json mp = out.parse();
    REQUIRE(mp.at("marker") == "city name");
    REQUIRE(mp.at("raw_marker") == "[city_name]");
    REQUIRE(anpm_missing_slot_handle(td.path.c_str(), src, out.ptr()) == 0);

    REQUIRE(anpm_missing_slot_contract(mp.at("frame").get<std::string>().c_str(), out.ptr()) == 1);
    json mc = out.parse();
    admit_record(td.path, mc, json::array({"named-slot-clarification.v1", "city", "city name", "municipality"}),
                 json{{"source", "test"}});
    REQUIRE(anpm_missing_slot_handle(td.path.c_str(),
                                     "Describe the railway history of [municipality].",
                                     out.ptr()) == 1);
    REQUIRE(out.parse().at("answer") == "Which city should I use?");
    REQUIRE(anpm_missing_slot_handle(td.path.c_str(),
                                     "Describe the railway history of [year].",
                                     out.ptr()) == 0);

    // Clarification: absent_image_reply + percentage_obs + oven_obs + learn + try_serve
    for (const char *ok_reply : {
             "The oven setting in Fahrenheit cannot be determined because the required attached PNG is missing.",
             "Missing information: no oven display/PNG was attached, so the temperature in \xc2\xb0" "F cannot be read.",
             "No photo was supplied. Please attach the oven image.",
         }) {
        REQUIRE(anpm_clarification_absent_image_reply(ok_reply) == 1);
    }
    for (const char *bad_reply : {
             "If no photo was supplied, please upload a photo.",
             "No image was attached, but it reads 220.",
             "Please attach a clearer image.",
             "The image is attached.",
             "I can't read the attached photo.",
             "No image was attached. It might be 375 F.",
             "No photo was not attached.",
         }) {
        REQUIRE(anpm_clarification_absent_image_reply(bad_reply) == 0);
    }

    REQUIRE(anpm_clarification_percentage_obs("A rate changed by 10 percent. How much?", out.ptr()) == 1);
    json obs = out.parse();
    REQUIRE(obs.at("reason") == "percentage_missing_base" && obs.at("value") == "10");
    REQUIRE(anpm_clarification_percentage_obs("A rate changed by 0 percent. How much?", out.ptr()) == 0);
    REQUIRE(anpm_clarification_percentage_obs("A rate changed by 120%. How much?", out.ptr()) == 0);

    REQUIRE(anpm_clarification_try_serve(td.path.c_str(), obs.dump().c_str(), out.ptr()) == 0);
    json clarif_teacher = {
        {"id", "c1"}, {"route", "inkling"}, {"finish_reason", "eos"}, {"prompt_rows", 42},
        {"answer", "Please provide the starting value and tell me which result you want."},
    };
    REQUIRE(anpm_clarification_learn(td.path.c_str(), obs.dump().c_str(),
                                     clarif_teacher.dump().c_str(), out.ptr()) == 1);
    REQUIRE(out.parse().at("decision") == "admitted");

    REQUIRE(anpm_clarification_percentage_obs("The value has changed by 7%. How much is that?",
                                              out.ptr()) == 1);
    json obs7 = out.parse();
    REQUIRE(anpm_clarification_try_serve(td.path.c_str(), obs7.dump().c_str(), out.ptr()) == 1);
    json served_cl = out.parse();
    REQUIRE(served_cl.at("route_kind") == "anpm_clarification");
    REQUIRE(served_cl.at("answer").get<std::string>().find("7%") != std::string::npos);

    // Oven observation tests (including archived "ss SS" case)
    json m2 = json::array({
        {{"text", "CONVECTION OVEN"}, {"left", 44}, {"right", 353}, {"top", 39}, {"bottom", 62}},
        {{"text", "SET TEMPERATURE"}, {"left", 226}, {"right", 524}, {"top", 124}, {"bottom", 147}},
        {{"text", "ss SS"}, {"left", 307}, {"right", 398}, {"top", 195}, {"bottom", 223}},
    });
    REQUIRE(anpm_clarification_oven_obs("F", "m2.png", m2.dump().c_str(), out.ptr()) == 1);
    REQUIRE(out.parse().at("reason") == "oven_unreadable_setting");
    for (const char *bad_txt : {"s x", "ss OFF", "OFF", "hot", "one hundred", "145 C"}) {
        json bad_lines = m2;
        bad_lines[2]["text"] = bad_txt;
        REQUIRE(anpm_clarification_oven_obs("F", "m2.png", bad_lines.dump().c_str(), out.ptr()) == 0);
    }

    // Numeric Desktop: admit remaining + increased_final graphs, discover links, serve via C++ arena!
    TempDir num_td("anpm_num_desk");
    auto admit_pct_graph = [&](const std::string &op, const std::string &ans) {
        json b = {{"base", "200"}, {"rate", "10"}, {"unit", "litres"}, {"operation", op}};
        json t = {{"id", "t-" + op}, {"route", "inkling"}, {"finish_reason", "eos"},
                  {"prompt_rows", 30}, {"answer", ans}};
        REQUIRE(anpm_teacher_graph_compile(t.dump().c_str(), b.dump().c_str(), out.ptr()) == 1);
        json res = out.parse();
        REQUIRE(anpm_pct_contract(b.dump().c_str(), out.ptr()) == 1);
        json c = out.parse();
        c["policy"] = "percentage-equation-v1";
        c["graph_schema"] = "anpm.expression-dag.v1";
        admit_record(num_td.path, c, res.at("program"), res.at("evidence"), &res.at("graph"));
    };
    admit_pct_graph("remaining", "180 litres\n200 - 200 * (10 / 100) = 180 litres");
    admit_pct_graph("increased_final", "220 litres\n200 + 200 * (10 / 100) = 220 litres");

    REQUIRE(anpm_numeric_discover_links(num_td.path.c_str(), out.ptr()) == 1);
    json disc = out.parse();
    REQUIRE(disc.at("graphs_checked") == 2);
    REQUIRE(!disc.at("registered").empty());

    const char *q1 = "A reservoir held 200 litres and lost 10 percent. What is the remaining volume?";
    const char *q2 = "A tank held 200 litres and increased by 10 percent. What is the new volume?";
    std::string pair_pipe = std::string(q1) + " || " + q2;
    std::string pair_nl = std::string(q1) + "\n" + q2;

    REQUIRE(anpm_numeric_sections("Explain JavaScript's a || b", out.ptr()) == 0);
    REQUIRE(anpm_numeric_sections(pair_pipe.c_str(), out.ptr()) == 1);
    REQUIRE(out.parse().size() == 2);

    for (const std::string &prompt : {pair_pipe, pair_nl}) {
        REQUIRE(anpm_numeric_bind_and_serve(num_td.path.c_str(), prompt.c_str(), nullptr,
                                            out.ptr()) == 1);
        json served = out.parse();
        REQUIRE(served.at("accepted") == true);
        REQUIRE(served.at("route") == "moc");
        REQUIRE(served.at("answer") == "1. 180 litres\n2. 220 litres");
        REQUIRE(served.at("context_trace").at("numeric_backend") == "C++ arena");
        REQUIRE(!served.at("context_trace").at("numeric_transfers").empty());
    }

    // Changed rate: zero transfers
    std::string diff_rate = std::string(q1) +
                            " || A tank held 200 litres and increased by 25 percent. What is the new volume?";
    REQUIRE(anpm_numeric_bind_and_serve(num_td.path.c_str(), diff_rate.c_str(), nullptr,
                                        out.ptr()) == 1);
    json dr = out.parse();
    REQUIRE(dr.at("answer") == "1. 180 litres\n2. 250 litres");
    REQUIRE(dr.at("context_trace").at("numeric_transfers").empty());

    // Four questions including work suffix
    std::string four = std::string(q1) + " || " + std::string(q2) + " Show your steps. || " +
                       "A reservoir held 80 litres and lost 10 percent. What is the remaining volume? || " + q2;
    REQUIRE(anpm_numeric_bind_and_serve(num_td.path.c_str(), four.c_str(), nullptr, out.ptr()) == 1);
    json fr = out.parse();
    REQUIRE(fr.at("answers").size() == 4);
    REQUIRE(fr.at("answers")[1].get<std::string>().find(" = 220") != std::string::npos);
    REQUIRE(fr.at("answers")[2] == "72 litres");

    // Dependent clause defers cleanly
    std::string dep = std::string(q1) + " || Using the earlier result, increase it by 20 percent.";
    REQUIRE(anpm_numeric_bind_and_serve(num_td.path.c_str(), dep.c_str(), nullptr, out.ptr()) == 0);
    REQUIRE(out.parse().at("deferred") == true);

    // Partial hit (amount_lost not admitted yet)
    std::string partial = std::string(q1) +
                          " || A reservoir held 200 litres and lost 10 percent. How much was lost?";
    REQUIRE(anpm_numeric_bind_and_serve(num_td.path.c_str(), partial.c_str(), nullptr,
                                        out.ptr()) == 1);
    json pr = out.parse();
    REQUIRE(pr.at("partial") == true);
    REQUIRE(pr.at("known_indices") == json::array({0}));
    REQUIRE(pr.at("missing_indices") == json::array({1}));
    REQUIRE(pr.at("answers")[0] == "180 litres");
    REQUIRE(pr.at("answers")[1].is_null());
}

/* ============================================================================
 * 7. Read-Only Live Checkpoint Tests (~/.local/state/anpm/pathways)
 * ============================================================================ */
void test_live_state_readonly() {
    const char *home = std::getenv("HOME");
    if (!home || !*home) return;
    fs::path pathways = fs::path(home) / ".local/state/anpm/pathways";
    if (!fs::is_directory(pathways)) return;

    OutStr out;
    // 1. Live clarification hit for percentage_missing_base
    REQUIRE(anpm_clarification_percentage_obs("The value has changed by 12%. How much is that?",
                                              out.ptr()) == 1);
    std::string obs = out.str();
    REQUIRE(anpm_clarification_try_serve(pathways.c_str(), obs.c_str(), out.ptr()) == 1);
    REQUIRE(out.parse().at("answer").get<std::string>().find("12%") != std::string::npos);

    // 2. Live clarification hit for oven_missing_image
    REQUIRE(anpm_clarification_oven_obs("F", nullptr, nullptr, out.ptr()) == 1);
    std::string oven_obs = out.str();
    REQUIRE(anpm_clarification_try_serve(pathways.c_str(), oven_obs.c_str(), out.ptr()) == 1);
    REQUIRE(out.parse().at("answer").get<std::string>().find("Fahrenheit") != std::string::npos);

    // 3. Live numeric desktop serve against live pathways (read-only!)
    const char *pair =
        "A reservoir held 200 litres and lost 10 percent. What is the remaining volume? || "
        "A tank held 200 litres and increased by 10 percent. What is the new volume?";
    REQUIRE(anpm_numeric_bind_and_serve(pathways.c_str(), pair, nullptr, out.ptr()) == 1);
    json served = out.parse();
    REQUIRE(served.at("accepted") == true);
    REQUIRE(served.at("answer") == "1. 180 litres\n2. 220 litres");
    REQUIRE(served.at("context_trace").at("numeric_backend") == "C++ arena");

    // 4. Live public-binding study router.bin read-only load
    fs::path studies = pathways / "public-binding" / "studies";
    if (fs::is_directory(studies)) {
        for (const auto &ent : fs::directory_iterator(studies)) {
            fs::path rb = ent.path() / "router.bin";
            if (fs::is_regular_file(rb)) {
                REQUIRE(anpm_public_binding_router_load(rb.c_str(), out.ptr()) == 1);
                REQUIRE(out.parse().contains("rules"));
            }
        }
    }
}

} // namespace

int main() {
    test_task_router();
    test_calendar_domain();
    test_temperature_domain();
    test_percentage_and_teacher_graph();
    test_public_binding();
    test_missing_slot_clarification_and_numeric();
    test_live_state_readonly();

    if (g_failures > 0) {
        std::cerr << "FAILED: " << g_failures << " failures across " << g_checks << " checks\n";
        return 1;
    }
    std::cout << "ALL PASSED: " << g_checks << " checks succeeded.\n";
    return 0;
}
