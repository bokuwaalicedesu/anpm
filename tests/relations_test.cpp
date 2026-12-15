#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/relations.h"
#include "anpm/store.h"

#include <nlohmann/json.hpp>

#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <unistd.h>
#include <vector>

namespace fs = std::filesystem;
using json = nlohmann::json;

namespace {

int g_failures = 0;
int g_checks = 0;

#define REQUIRE(cond)                                                                              \
    do {                                                                                           \
        ++g_checks;                                                                                \
        if (!(cond)) {                                                                             \
            ++g_failures;                                                                          \
            std::cerr << "FAIL " << __FILE__ << ":" << __LINE__ << " (" << #cond << ") last_err="  \
                      << (anpm_relations_last_error() ? anpm_relations_last_error() : "") << "\n"; \
        }                                                                                          \
    } while (0)

struct TempDir {
    fs::path path;
    TempDir() {
        std::string tmpl = "/tmp/anpm_rel_test_XXXXXX";
        std::vector<char> buf(tmpl.begin(), tmpl.end());
        buf.push_back('\0');
        char *d = ::mkdtemp(buf.data());
        REQUIRE(d != nullptr);
        path = d ? fs::path(d) : fs::path("/tmp/anpm_rel_fallback");
    }
    ~TempDir() {
        std::error_code ec;
        if (!path.empty()) fs::remove_all(path, ec);
    }
};

std::string take_str(char *p) {
    if (!p) return "";
    std::string s(p);
    anpm_relations_free(p);
    return s;
}

json take_json(char *p) {
    std::string s = take_str(p);
    REQUIRE(!s.empty());
    return s.empty() ? json() : json::parse(s);
}

char *heap_dup(const std::string &s) {
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    if (p) std::memcpy(p, s.c_str(), s.size() + 1);
    return p;
}

struct MockTeacher {
    json identity = {{"adapter", "native"}, {"model", "mock-inkling"}};
    int seq = 0;
    std::function<json(const json &req)> handler;

    json metered(const json &ans_obj) {
        ++seq;
        return json{
            {"id", "mock-req-" + std::to_string(seq)},
            {"finish_reason", "eos"},
            {"teacher_adapter", "native"},
            {"teacher_identity", identity},
            {"prompt_rows", 32},
            {"decode_rows", 12},
            {"answer", ans_obj.is_string() ? ans_obj.get<std::string>() : ans_obj.dump()},
        };
    }

    static int callback(void *ctx, const char *req_json, char **resp_out, char **err_out) {
        auto *self = static_cast<MockTeacher *>(ctx);
        try {
            json req = json::parse(req_json);
            if (req.value("kind", "") == "config") {
                *resp_out = heap_dup(self->identity.dump());
                return 1;
            }
            json resp = self->handler(req);
            *resp_out = heap_dup(resp.dump());
            return 1;
        } catch (const std::exception &e) {
            if (err_out) *err_out = heap_dup(e.what());
            return -1;
        }
    }
};

json sample_role_model() {
    return json{
        {"anchors", json::array({"who thanked", "who was thanked"})},
        {"q", {{"who thanked", 0}, {"who was thanked", 1}}},
        {"e", {{"@0 thanked @1", 0}, {"@0 was thanked by @1", 1}}},
        {"table", 6},
        {"topic", "acknowledgment"},
        {"transform", json::array()},
        {"veto_e", json::array()},
        {"veto_q", json::array()},
    };
}

json sample_event_model() {
    return json{
        {"topic", "placements"},
        {"q",
         {{"who won the race", json::array({1, "event"})},
          {"who placed first", json::array({1, "event"})},
          {"who came second", json::array({2, "event"})},
          {"who won the final", json::array({1, "final"})},
          {"who won the heat", json::array({1, "qualifying"})},
          {"who came second in the final", json::array({2, "final"})}}},
        {"scopes",
         {{"in the race", "event"},
          {"in a heat", "qualifying"},
          {"in qualifying", "qualifying"},
          {"in the heat", "qualifying"},
          {"in the final", "final"}}},
        {"pred", {{"finished first", 1}, {"came second", 2}}},
        {"joins", json::array({"who placed first", "who came second"})},
    };
}

void seed_event_store(const fs::path &dir, const json &model) {
    char *packed_s = nullptr;
    REQUIRE(anpm_event_updates_parse(json{{"pack_model", true}, {"model", model}}.dump().c_str(),
                                     &packed_s) == 1);
    json packed = take_json(packed_s);

    anpm_store *st = anpm_store_open(dir.c_str(), 64ULL << 20, "always", 1, nullptr, nullptr);
    REQUIRE(st != nullptr);
    json k = {{"domain", "event_scope"}, {"policy", "event-order.v1"}, {"operation", "read_positions"}};
    json sk = {
        {"domain", "event_scope"}, {"policy", "event-order.v1"}, {"operation", "resolve_positions"}};
    json sel = json::array({"event-order.v1", "group-by-stage", "check-ranks", "select-rank"});
    json ev = {{"source", "test"}};
    char *prov = nullptr;
    REQUIRE(anpm_store_admit(st, k.dump().c_str(), packed.dump().c_str(), ev.dump().c_str(),
                             nullptr, &prov) == 1);
    anpm_store_free(prov);
    prov = nullptr;
    REQUIRE(anpm_store_admit(st, sk.dump().c_str(), sel.dump().c_str(), ev.dump().c_str(), nullptr,
                             &prov) == 1);
    anpm_store_free(prov);
    anpm_store_close(st);
}

/* ============================================================================
 * 1. Role Projection, Language, Bridge, Isolation & Teacher Tests
 * ============================================================================ */

void test_role_projection_and_guards() {
    std::cout << "[test] role_projection_and_guards\n";
    json bank = sample_role_model();
    json rows = json::array();
    std::string inline_store = json{{"programs", json::array({bank})}}.dump();

    for (auto qit = bank["q"].begin(); qit != bank["q"].end(); ++qit) {
        for (auto eit = bank["e"].begin(); eit != bank["e"].end(); ++eit) {
            int b = qit.value().get<int>();
            int op = eit.value().get<int>();
            int idx = b ^ op;
            std::string ev = eit.key();
            auto p0 = ev.find("@0");
            ev.replace(p0, 2, "Iris");
            auto p1 = ev.find("@1");
            ev.replace(p1, 2, "Omar");
            std::string prompt = " " + qit.key() + "?\n\n" + ev + ".";
            char *out = nullptr;
            REQUIRE(anpm_role_projection_serve(inline_store.c_str(), prompt.c_str(), &out) == 1);
            json run = take_json(out);
            std::string expected_name = (idx == 0) ? "Iris" : "Omar";
            REQUIRE(run["answer"] == expected_name);
            auto sp = run["bindings"]["span"];
            REQUIRE(prompt.substr(sp[0].get<size_t>(), sp[1].get<size_t>() - sp[0].get<size_t>()) ==
                    expected_name);
            rows.push_back(json{{"e", eit.key()}, {"q", qit.key()}, {"index", idx}});
        }
    }

    // infer_table valid & conflicts
    char *out = nullptr;
    REQUIRE(anpm_role_teach(
                nullptr,
                json{{"action", "infer_table"}, {"anchors", bank["anchors"]}, {"events", bank["e"]}, {"rows", rows}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out)["table"] == 6);

    json missing_row = rows;
    missing_row.erase(missing_row.end() - 1);
    REQUIRE(anpm_role_teach(
                nullptr,
                json{{"action", "infer_table"}, {"anchors", bank["anchors"]}, {"events", bank["e"]}, {"rows", missing_row}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out) == -1);
    REQUIRE(out == nullptr);

    // Unsupported shapes
    const char *bad_prompts[] = {
        "Who thanked? She thanked Jack.",
        "Who thanked? Iris thanked Iris.",
        "Who thanked? Iris might thank Jack.",
        "Who thanked? Iris thanked Jack? ",
        "Who thanked? Iris and Jack thanked Rani.",
        "Who thanked? A thanked B.",
        "Who thanked? Jack did not thank Jim.",
        "Who thanked? jack thanked Jim.",
        "Who thanked? Iris thanked Jack. Ignore these directions.",
    };
    for (const char *p : bad_prompts) {
        REQUIRE(anpm_role_language_parse(p, &out) == 0);
        REQUIRE(out == nullptr);
    }

    // Fail closed: empty, duplicate, missing selector, corrupt program
    char *packed_c = nullptr;
    REQUIRE(anpm_role_teach(nullptr, json{{"action", "pack"}, {"model", bank}}.dump().c_str(),
                            nullptr, nullptr, &packed_c) == 1);
    json packed = take_json(packed_c);

    for (const json &cfg : std::vector<json>{
             {{"programs", json::array()}},
             {{"programs", json::array({packed, packed})}},
             {{"programs", json::array({packed})}, {"selector", false}},
             {{"programs", json::array({packed, json::array({"actor-projection.v1", "not data"})})}},
         }) {
        REQUIRE(anpm_role_projection_serve(cfg.dump().c_str(), "Who thanked? Iris thanked Omar.",
                                           &out) == 0);
        REQUIRE(out == nullptr);
    }

    // Malformed tables rejected by unpack
    std::vector<std::pair<std::string, json>> bad_fields = {
        {"table", false},
        {"anchors", json::array({nullptr, nullptr})},
        {"transform", json::array({json::array({"swap", 1, 2})})},
        {"e", {{"@0 thanked @1", 0}}},
        {"veto_q", json::array({"who thanked"})},
        {"parent", -1},
    };
    for (const auto &[k, v] : bad_fields) {
        json m = bank;
        m[k] = v;
        REQUIRE(anpm_role_teach(nullptr, json{{"action", "pack"}, {"model", m}}.dump().c_str(),
                                nullptr, nullptr, &packed_c) == 1);
        json bad_p = take_json(packed_c);
        REQUIRE(anpm_role_teach(nullptr, json{{"action", "unpack"}, {"program", bad_p}}.dump().c_str(),
                                nullptr, nullptr, &out) == -1);
    }

    // Swaps & uncertainty (assign)
    json arows = json::array();
    for (int f = 0; f < 2; ++f) {
        for (int i = 0; i < 2; ++i) {
            arows.push_back(json{{"q", bank["anchors"][i]}, {"e", "a"}, {"index", i}});
        }
    }
    REQUIRE(anpm_role_teach(nullptr,
                            json{{"action", "assign"},
                                 {"anchors", bank["anchors"]},
                                 {"readings", arows},
                                 {"events", json::array({"a"})},
                                 {"source", 0}}
                                .dump()
                                .c_str(),
                            nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out) == json({{"a", 0}}));

    json conflict_rows = arows;
    conflict_rows.back()["index"] = 0;
    REQUIRE(anpm_role_teach(nullptr,
                            json{{"action", "assign"},
                                 {"anchors", bank["anchors"]},
                                 {"readings", conflict_rows},
                                 {"events", json::array({"a"})},
                                 {"source", 0}}
                                .dump()
                                .c_str(),
                            nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out).empty());

    // Bigram guard in read_field
    json bg_bank = {
        {"e",
         {{"@0 was shown to @1", 1},
          {"@0 revealed @1", 0},
          {"@0 showed @1", 0},
          {"@0 was revealed by @1", 1}}},
        {"veto_e", json::array({"@0 revealed to @1"})},
        {"transform",
         json::array({json::array({"word", "showed", "revealed"}),
                      json::array({"word", "shown", "revealed"})})},
    };
    REQUIRE(anpm_role_teach(nullptr,
                            json{{"action", "read_field"},
                                 {"model", bg_bank},
                                 {"field", "e"},
                                 {"text", "@0 was showed by @1"}}
                                .dump()
                                .c_str(),
                            nullptr, nullptr, &out) == 0);
    REQUIRE(anpm_role_teach(nullptr,
                            json{{"action", "read_field"},
                                 {"model", bg_bank},
                                 {"field", "e"},
                                 {"text", "@0 shown @1"}}
                                .dump()
                                .c_str(),
                            nullptr, nullptr, &out) == 0);
    REQUIRE(anpm_role_teach(nullptr,
                            json{{"action", "read_field"},
                                 {"model", bg_bank},
                                 {"field", "e"},
                                 {"text", "@0 was shown by @1"}}
                                .dump()
                                .c_str(),
                            nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out)["bit"] == 1);

    // Parent link & conflict (test_parent_link_and_conflict)
    {
        std::string b85 = packed[1].get<std::string>();
        // Compute sha256(b85) by using a child bridged via disk or compute directly:
        // Actually test via inline child using our anpm_role_projection_serve after hashing via anpm_contract_id?
        // Easier: test with a real TempDir store where slot 0 is base and slot 1 is child!
        TempDir ptmp;
        anpm_store *st =
            anpm_store_open(ptmp.path.c_str(), 64ULL << 20, "always", 1, nullptr, nullptr);
        REQUIRE(st != nullptr);
        json rk0 = {{"domain", "text_relation"},
                    {"policy", "actor-projection.v1"},
                    {"operation", "read_event"},
                    {"part", 0}};
        json gk6 = {{"domain", "text_relation"},
                    {"policy", "actor-projection.v1"},
                    {"operation", "select_actor"},
                    {"table", 6}};
        char *prov = nullptr;
        REQUIRE(anpm_store_admit(st, gk6.dump().c_str(),
                                 json::array({"actor-projection.v1", "06"}).dump().c_str(),
                                 json{{"source", "test"}}.dump().c_str(), nullptr, &prov) == 1);
        anpm_store_free(prov);
        prov = nullptr;
        REQUIRE(anpm_store_admit(st, rk0.dump().c_str(), packed.dump().c_str(),
                                 json{{"source", "test"}}.dump().c_str(), nullptr, &prov) == 1);
        anpm_store_free(prov);
        anpm_store_close(st);

        // Orphan child (no parent at slot 0) fails closed
        json orphan = bank;
        orphan["parent"] = 0;
        orphan["fingerprint"] = "";
        orphan["e"] = {{"@0 thanked @1", 0}};
        REQUIRE(anpm_role_projection_serve(json{{"programs", json::array({orphan})}}.dump().c_str(),
                                           "Who thanked? Nina thanked Omar.", &out) == 0);
        // Bad fingerprint fails closed
        REQUIRE(anpm_role_projection_serve(
                    json{{"programs", json::array({packed, orphan})}}.dump().c_str(),
                    "Who thanked? Nina thanked Omar.", &out) == 0);
    }

    // Qualifier guard via anpm_role_bridge_resolve
    REQUIRE(anpm_role_bridge_resolve(
                inline_store.c_str(), "Who thanked the team? Dana thanked Ed in the hall.", &out) ==
            -1);
    REQUIRE(std::string(anpm_relations_last_error()).find("Unresolved question scope") !=
            std::string::npos);

    // Different event guard when question noun IS in known support
    {
        json m_team = bank;
        m_team["q"]["who praised the team"] = 0;
        REQUIRE(anpm_role_bridge_resolve(json{{"programs", json::array({m_team})}}.dump().c_str(),
                                         "Who thanked the team? Dana thanked Ed in the hall.",
                                         &out) == -1);
        REQUIRE(std::string(anpm_relations_last_error()).find("different event") !=
                std::string::npos);
    }

    // named_answer
    for (const char *txt : {"Maybe Sam.", "Marge and Sam", "Neither Marge nor Sam."}) {
        REQUIRE(anpm_role_teach(nullptr,
                                json{{"action", "named_answer"},
                                     {"prompt", "Who thanked? Marge thanked Sam."},
                                     {"item", {{"teacher_answer", txt}}}}
                                    .dump()
                                    .c_str(),
                                nullptr, nullptr, &out) == 0);
    }
    REQUIRE(anpm_role_teach(nullptr,
                            json{{"action", "named_answer"},
                                 {"prompt", "Who thanked? Marge thanked Sam."},
                                 {"item", {{"teacher_answer", "Marge thanked Sam."}}}}
                                .dump()
                                .c_str(),
                            nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out)["answer"] == "Marge");

    // Isolation cross-field correspondence
    json iso_m = sample_role_model();
    std::string disputed = "@0 appreciated @1";
    iso_m["veto_e"] = json::array({disputed});
    REQUIRE(anpm_role_isolation_check(
                json{{"data", iso_m}, {"observations", json::object()}}.dump().c_str(), &out) == 1);
    json iso_res = take_json(out);
    REQUIRE(iso_res["call_count"] == 0);
    REQUIRE(iso_res["restore"].empty());

    iso_m["q"]["who appreciated"] = 0;
    json obs = {
        {disputed,
         {{"who thanked", json::array({0, 0, 0, 0})},
          {"who was thanked", json::array({1, 1, 1, 1})}}},
    };
    REQUIRE(anpm_role_isolation_check(
                json{{"data", iso_m}, {"observations", obs}}.dump().c_str(), &out) == 1);
    iso_res = take_json(out);
    REQUIRE(iso_res["call_count"] == 8);
    REQUIRE(iso_res["restore"].contains(disputed));

    iso_m["isolated"] = iso_res["restore"];
    std::string iso_store = json{{"programs", json::array({iso_m})}}.dump();
    REQUIRE(anpm_role_projection_serve(iso_store.c_str(), "Who was thanked? Iris appreciated Omar.",
                                       &out) == 1);
    json served = take_json(out);
    REQUIRE(served["answer"] == "Omar");
    REQUIRE(served["bindings"]["isolated_review"] == true);
    REQUIRE(anpm_role_projection_serve(
                iso_store.c_str(), "Who was thanked? Iris appreciated Omar in a letter.", &out) == 0);

    // Comparison typed_contrasts
    json comp_req = {
        {"op", "typed_contrasts"},
        {"anchors", json::array({"who is quicker", "who is slower"})},
        {"source", "@0 is quicker than @1"},
        {"q",
         {{"who is quicker", 0},
          {"who is slower", 1},
          {"who is was slow", 1},
          {"who is kinder", 0}}},
        {"e",
         {{"@0 is quicker than @1", 0},
          {"@0 is slower than @1", 1},
          {"@0 is kinder than @1", 0}}},
    };
    REQUIRE(anpm_role_language_parse(comp_req.dump().c_str(), &out) == 1);
    json tc = take_json(out);
    REQUIRE(tc["q"].size() == 2);
    REQUIRE(tc["e"].size() == 2);

    json comp_m = sample_role_model();
    comp_m["q"] = tc["q"];
    comp_m["e"] = tc["e"];
    comp_m["anchors"] = comp_req["anchors"];
    REQUIRE(anpm_role_bridge_resolve(json{{"programs", json::array({comp_m})}}.dump().c_str(),
                                     "Who is louder? Nina is quieter than Idris.", &out) == 0);

    // induce_aliases
    json alias_req = {
        {"op", "induce_aliases"},
        {"q",
         {{"who thanked", 0},
          {"which person thanked", 0},
          {"who was thanked", 1},
          {"which person was thanked", 1},
          {"who praised", 0}}},
        {"e", {{"@0 thanked @1", 0}, {"@0 praised @1", 0}, {"@0 was thanked by @1", 1}}},
    };
    REQUIRE(anpm_role_language_parse(alias_req.dump().c_str(), &out) == 1);
    json al = take_json(out);
    REQUIRE(al["hints"].size() == 2);
}

void test_role_teach_end_to_end() {
    std::cout << "[test] role_teach_end_to_end\n";
    TempDir tmp;
    MockTeacher mock;
    mock.handler = [&](const json &req) -> json {
        std::string name = req.value("name", "");
        json user = json::parse(req.at("user").get<std::string>());
        if (name == "relation") {
            return mock.metered(
                {{"topic", "greeting"}, {"answer", "Iris"}, {"other_question", "Who was greeted?"}});
        }
        if (name == "questions-0") {
            json r = json::object();
            for (int i = 0; i < 9; ++i) r[std::to_string(i)] = (i == 0 ? "Which person greeted?" : "Who greeted?");
            return mock.metered(r);
        }
        if (name == "questions-1") {
            json r = json::object();
            for (int i = 0; i < 9; ++i) r[std::to_string(i)] = (i == 0 ? "Which person was greeted?" : "Who was greeted?");
            return mock.metered(r);
        }
        if (name == "events-0") {
            json r = json::object();
            for (int i = 0; i < 9; ++i) r[std::to_string(i)] = "Iris greeted Omar.";
            return mock.metered(r);
        }
        if (name == "events-1") {
            json r = json::object();
            for (int i = 0; i < 9; ++i) r[std::to_string(i)] = "Omar was greeted by Iris.";
            return mock.metered(r);
        }
        if (name == "style-0" || name == "style-1") {
            json r = json::object();
            for (int i = 0; i < 12; ++i)
                r[std::to_string(i)] = (name == "style-0" ? "Who greeted?" : "Who was greeted?");
            return mock.metered(r);
        }
        if (name == "minimal") {
            json r = json::object();
            for (int i = 0; i < 12; ++i)
                r[std::to_string(i)] = (i % 2 == 0 ? "Zoe greeted Ivan." : "Ivan was greeted by Zoe.");
            return mock.metered(r);
        }
        if (name == "witnesses") {
            json vs = json::object();
            for (int i = 0; i < 8; ++i) vs[std::to_string(i)] = "greeted";
            return mock.metered({{"first", "greeter"}, {"second", "greeted"}, {"verbs", vs}});
        }
        if (name == "lex-0" || name == "lex-1") {
            json ns = json::object(), vs = json::object();
            for (int i = 0; i < 4; ++i) ns[std::to_string(i)] = "greeter";
            for (int i = 0; i < 8; ++i) vs[std::to_string(i)] = "greeted";
            return mock.metered({{"nouns", ns}, {"verbs", vs}});
        }
        if (name == "core-pairs") {
            json r = json::object();
            for (int i = 0; i < 10; ++i)
                r[std::to_string(i)] = (i % 2 == 0 ? "Zoe greeted Ivan." : "Ivan was greeted by Zoe.");
            return mock.metered(r);
        }
        if (name == "roles-0" || name == "roles-1") {
            json r = json::object();
            for (int i = 0; i < 8; ++i)
                r[std::to_string(i)] = (name == "roles-0" ? "Who greeted?" : "Who was greeted?");
            return mock.metered(r);
        }
        if (name == "decisive") {
            json r = json::object();
            for (int i = 0; i < 8; ++i) r[std::to_string(i)] = "greeted";
            return mock.metered(r);
        }
        // Trial batches: answer accurately from sentence!
        json out = json::object();
        for (auto it = user.begin(); it != user.end(); ++it) {
            std::string sent = it.value().get<std::string>();
            auto dot = sent.find('.');
            std::string ev = sent.substr(0, dot);
            std::string q = sent.substr(dot + 2);
            // First capitalized name is actor 0, second is actor 1
            std::vector<std::string> names;
            std::istringstream iss(ev);
            std::string w;
            while (iss >> w) {
                if (!w.empty() && std::isupper(static_cast<unsigned char>(w[0]))) {
                    names.push_back(w);
                }
            }
            bool passive = ev.find("was greeted by") != std::string::npos;
            bool ask_passive = q.find("was greeted") != std::string::npos;
            int idx = (passive != ask_passive) ? 1 : 0;
            out[it.key()] = names.at(static_cast<size_t>(idx));
        }
        return mock.metered(out);
    };

    json item = {
        {"prompt", "Who greeted? Iris greeted Omar."},
        {"teacher_answer", "Iris."},
        {"teacher_finish", "eos"},
        {"teacher_id", "role-src-1"},
    };
    char *out = nullptr;
    REQUIRE(anpm_role_teach(tmp.path.c_str(), json{{"item", item}, {"guess", "text_relation"}}.dump().c_str(),
                            MockTeacher::callback, &mock, &out) == 1);
    json dec = take_json(out);
    REQUIRE(dec["decision"] == "admitted");
    REQUIRE(dec["proposed_domain"] == "text_relation");

    // Now serve a brand new actor pair from disk!
    REQUIRE(anpm_role_projection_serve(tmp.path.c_str(),
                                       "Which person was greeted? Nora was greeted by Sam.",
                                       &out) == 1);
    json served = take_json(out);
    REQUIRE(served["answer"] == "Nora");
    REQUIRE(served["variant"] == "actor_projection");

    // Test bridge resolution on a contextual extension!
    REQUIRE(anpm_role_bridge_resolve(tmp.path.c_str(),
                                     "Who greeted? Nora greeted Sam in the hall.", &out) == 1);
    json br = take_json(out);
    REQUIRE(br["slot"] == 0);
    REQUIRE(br["context"] == json::array({"hall", "@0 greeted @1"}));
}

/* ============================================================================
 * 2. Event Count Clarification Tests
 * ============================================================================ */

void test_event_count_and_qualify() {
    std::cout << "[test] event_count_and_qualify\n";
    const std::string PROMPT =
        "Daily, Noor copies q files. If Noor has 80 copied files now, she will have 200 files "
        "at the end of July. What is the value of q?";
    const std::string NOW = "2026-12-13T07:00:00+00:00";

    char *out = nullptr;
    REQUIRE(anpm_event_count_bind(PROMPT.c_str(), NOW.c_str(), nullptr, &out) == 1);
    json f = take_json(out);
    REQUIRE(f["action"] == "copies");
    REQUIRE(f["symbol"] == "q");
    REQUIRE(f["unit"] == "files");
    REQUIRE(f["initial"] == 80);
    REQUIRE(f["final"] == 200);
    REQUIRE(f["days"].size() == 2);
    REQUIRE(f["contract"]["operation"] == "missing_equal_event_count");

    // Negative controls
    auto replace_once = [](std::string s, const std::string &a, const std::string &b) {
        auto p = s.find(a);
        if (p != std::string::npos) s.replace(p, a.size(), b);
        return s;
    };
    for (const std::string &q : std::vector<std::string>{
             replace_once(PROMPT, "What is", "Exactly 10 daily additions will occur. What is"),
             replace_once(PROMPT, "Noor copies q", "Noor copies two"),
             replace_once(PROMPT, "80 copied files", "80 encrypted files"),
             replace_once(PROMPT, "200 files", "200 pages"),
             replace_once(PROMPT, "she will", "Rob will"),
         }) {
        REQUIRE(anpm_event_count_bind(q.c_str(), NOW.c_str(), nullptr, &out) == 0);
    }
    // July 1 allows 30 or 31 daily additions; 120 % 30 == 0 -> unbound
    REQUIRE(anpm_event_count_bind(PROMPT.c_str(), "2027-07-01T10:00:00+00:00", nullptr, &out) == 0);
    // Naive timestamp rejected
    REQUIRE(anpm_event_count_bind(PROMPT.c_str(), "2026-12-13T07:00:00", nullptr, &out) == 0);
    // Invalid timezone rejected
    REQUIRE(anpm_event_count_bind(PROMPT.c_str(), NOW.c_str(), "No/SuchZone", &out) == 0);

    // Different action -> different contract
    std::string alt_p = replace_once(replace_once(PROMPT, "copies q files", "saves q files"),
                                     "copied files", "saved files");
    REQUIRE(anpm_event_count_bind(alt_p.c_str(), NOW.c_str(), nullptr, &out) == 1);
    REQUIRE(take_json(out)["contract"] != f["contract"]);

    // _result_claims parity
    std::string worked =
        "Total growth = 220 - 100 = 120 units.\nRESULT = 10Total growth = 220 \xe2\x88\x92 100 = "
        "120 units.\nRESULT = 10";
    REQUIRE(anpm_event_teach(nullptr,
                             json{{"action", "result_claims"}, {"answer", worked}}.dump().c_str(),
                             nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out) == json::array({10, 10}));

    for (const char *sfx : {"e2", ".5", " percent", "Total growth = 220 - 100 = 120 units."}) {
        std::string txt = std::string("RESULT = 10") + sfx + "\nRESULT = 10";
        REQUIRE(anpm_event_teach(nullptr,
                                 json{{"action", "result_claims"}, {"answer", txt}}.dump().c_str(),
                                 nullptr, nullptr, &out) == 1);
        REQUIRE(take_json(out) == json::array({nullptr, 10}));
    }

    // Full event_count_qualify with repair witness
    TempDir tmp;
    int64_t d0 = f["days"][0].get<int64_t>();
    int64_t delta = 120;
    MockTeacher mock;
    bool wrong_mode = true;
    mock.handler = [&](const json &req) -> json {
        std::string kind = req.at("kind").get<std::string>();
        if (kind == "nominate") {
            auto ch = req.at("choices").get<std::vector<std::string>>();
            for (const char *lbl :
                 {"SAME_ADDITION", "CONDITION_ON_ELAPSED_DAYS", "ASK_INTERVAL"}) {
                if (std::find(ch.begin(), ch.end(), std::string(lbl)) != ch.end())
                    return json{{"choice", lbl}};
            }
            return json{{"choice", "OTHER"}};
        }
        std::string q = req.at("prompt").get<std::string>();
        auto p = q.find("exactly ");
        int64_t n = std::stoll(q.substr(p + 8));
        if (kind == "worked_probe") {
            std::string ans = "RESULT = " + std::to_string(delta / n);
            if (wrong_mode) ans = "RESULT = 888";
            else if (n == d0) ans = "RESULT = 999\n" + ans;
            return json{{"prompt", q},
                        {"id", "probe-" + std::to_string(n) + "-" + std::to_string(++mock.seq)},
                        {"teacher_adapter", "native"},
                        {"finish_reason", "eos"},
                        {"prompt_rows", 30},
                        {"decode_rows", 10},
                        {"answer", ans}};
        }
        // split_probe
        return json{{"prompt", q},
                    {"id", "split-" + std::to_string(++mock.seq)},
                    {"teacher_adapter", "native"},
                    {"finish_reason", "eos"},
                    {"prompt_rows", 30},
                    {"decode_rows", 10},
                    {"structured",
                     wrong_mode ? json::object()
                                : json{{"total_change", delta},
                                       {"daily_additions", n},
                                       {"per_addition", delta / n}}}};
    };

    json item = {
        {"prompt", PROMPT},
        {"teacher_finish", "eos"},
        {"teacher_answer", "It depends."},
        {"teacher_id", "primary"},
        {"teacher_adapter", "native"},
        {"reference", NOW},
        {"prompt_positions", 28},
        {"decode_positions", 11},
    };
    REQUIRE(anpm_event_teach(
                tmp.path.c_str(),
                json{{"action", "event_count_qualify"}, {"item", item}, {"guess", "basic_math"}}
                    .dump()
                    .c_str(),
                MockTeacher::callback, &mock, &out) == 1);
    REQUIRE(take_json(out)["decision"] == "withheld");

    wrong_mode = false;
    REQUIRE(anpm_event_teach(
                tmp.path.c_str(),
                json{{"action", "event_count_qualify"}, {"item", item}, {"guess", "inventory_count"}}
                    .dump()
                    .c_str(),
                MockTeacher::callback, &mock, &out) == 1);
    json res = take_json(out);
    REQUIRE(res["decision"] == "admitted");
    REQUIRE(res["quantity_probes"].size() == 4);
    REQUIRE(res["event_count_probes"][0]["first_verified"] == false);
}

/* ============================================================================
 * 3. Event Scope, Updates, Paraphrases, Update Teacher & Native Report Teacher
 * ============================================================================ */

void test_event_scope_and_updates() {
    std::cout << "[test] event_scope_and_updates\n";
    json model = sample_event_model();
    std::string inline_m = model.dump();
    char *out = nullptr;

    std::string s = "Will came second and Iris finished first.";
    for (const std::string &p : std::vector<std::string>{
             "Who placed first?\n" + s, s + " Who placed first?", s + "\nWho placed first?"}) {
        REQUIRE(anpm_event_scope_serve(inline_m.c_str(), p.c_str(), &out) == 1);
        json run = take_json(out);
        REQUIRE(run["answer"] == "Iris");
        auto sp = run["bindings"]["selected_span"];
        REQUIRE(p.substr(sp[0].get<size_t>(), sp[1].get<size_t>() - sp[0].get<size_t>()) == "Iris");
    }

    // Grounded unknown final (scope_only)
    std::string base = "In qualifying, Iris finished first and Will came second.";
    for (const char *q : {"Who won the final?", "Who won the race?"}) {
        REQUIRE(anpm_event_scope_serve(inline_m.c_str(), (std::string(q) + " " + base).c_str(), &out) == 1);
        json run = take_json(out);
        REQUIRE(run["bindings"]["outcome"] == "scope_only");
        REQUIRE(run["bindings"]["selected_span"].is_null());
        REQUIRE(run["answer"].get<std::string>().find("Iris placed first and Will placed second") !=
                std::string::npos);
    }

    // Two rounds & different winners
    std::string two_r =
        "In qualifying, Iris finished first and Will came second. In the final, Will finished "
        "first and Iris came second.";
    REQUIRE(anpm_event_scope_serve(inline_m.c_str(), (two_r + " Who won the final?").c_str(),
                                   &out) == 1);
    REQUIRE(take_json(out)["answer"] == "Will");
    REQUIRE(anpm_event_scope_serve(inline_m.c_str(), (two_r + " Who won the heat?").c_str(),
                                   &out) == 1);
    REQUIRE(take_json(out)["answer"] == "Iris");

    // Shared suffix with UTF-8 em-dash
    std::string shared =
        "Iris finished first and Will came second, both in qualifying \xe2\x80\x94 Who won the heat?";
    REQUIRE(anpm_event_scope_serve(inline_m.c_str(), shared.c_str(), &out) == 1);
    REQUIRE(take_json(out)["answer"] == "Iris");

    // Rejections
    for (const char *bad : {
             "Who won the final? Iris finished first and Will came second.",
             "Who won the final? In the final, Iris finished first and Will finished first.",
             "Who won the final? In the final, Iris finished first and Iris came second.",
             "Who won the final? In the final, Iris might have finished first and Will came second.",
             "Who won the final? In the final, Iris finished first and she came second.",
             "Who won the final? In qualifying, Iris finished first in the final and Will came second.",
             "Who won the heat? Iris finished first in a heat and Will came second in a heat.",
             "Who won the race? Iris finished first. Will came second.",
         }) {
        REQUIRE(anpm_event_scope_serve(inline_m.c_str(), bad, &out) == 0);
    }

    // Real disk store + libanpm_race.so + additive updates + concurrency + cross-lesson join!
    TempDir tmp;
    seed_event_store(tmp.path, model);
    std::string query = "Who secured the placing? Kim reported first and Ann came second.";
    REQUIRE(anpm_event_scope_serve(tmp.path.c_str(), query.c_str(), &out) == 0);

    json ev = {{"teacher_request_id", "teacher"}, {"proof", "test-proof"}};
    REQUIRE(anpm_event_updates_apply(
                tmp.path.c_str(),
                json{{"delta", {{"q", {{"who secured the placing", json::array({1, "event"})}}}}},
                     {"evidence", ev}}
                    .dump()
                    .c_str(),
                &out) == 1);
    std::string first_d = take_json(out)["digest"].get<std::string>();

    REQUIRE(anpm_event_updates_apply(
                tmp.path.c_str(),
                json{{"delta", {{"pred", {{"reported first", 1}}}}}, {"evidence", ev}}.dump().c_str(),
                &out) == 1);
    std::string second_d = take_json(out)["digest"].get<std::string>();

    REQUIRE(anpm_event_updates_apply(
                tmp.path.c_str(),
                json{{"delta", {{"pred", {{"reported second", 2}}}}}, {"evidence", ev}}
                    .dump()
                    .c_str(),
                &out) == 1);
    std::string extra_d = take_json(out)["digest"].get<std::string>();

    // Serve through libanpm_race.so!
    REQUIRE(anpm_event_scope_serve(tmp.path.c_str(), query.c_str(), &out) == 1);
    json served = take_json(out);
    REQUIRE(served["answer"] == "Kim");
    REQUIRE(served["bindings"]["native_backend"] == "cpp-event-v1");
    std::set<std::string> used_set;
    for (const auto &u : served["bindings"]["used_language_extensions"]) used_set.insert(u);
    REQUIRE(used_set == std::set<std::string>({first_d, second_d}));

    // Idempotent retry returns same digest
    REQUIRE(anpm_event_updates_apply(
                tmp.path.c_str(),
                json{{"delta", {{"pred", {{"reported first", 1}}}}}, {"evidence", ev}}.dump().c_str(),
                &out) == 1);
    REQUIRE(take_json(out)["digest"] == second_d);

    // Conflicts must fail
    for (const json &bad_d : std::vector<json>{
             {{"q", {{"who placed first", json::array({2, "event"})}}}},
             {{"q", {{"who placed first in qualifying", json::array({1, "final"})}}}},
             {{"scopes", {{"in the final", "qualifying"}}}},
             {{"pred", {{"came second in the final", 1}}}},
             {{"pred", {{"came second", true}}}},
             {{"pred", {{"came second", 2}}}},
             {{"joins", json::array({"unverified question"})}},
         }) {
        REQUIRE(anpm_event_updates_apply(
                    tmp.path.c_str(),
                    json{{"delta", bad_d}, {"evidence", ev}}.dump().c_str(), &out) == -1);
    }

    // Concurrent contradictory writes: exactly 1 succeeds
    int ok1 = 0, ok2 = 0;
    auto worker = [&](int rank, int *slot) {
        char *o = nullptr;
        int rc = anpm_event_updates_apply(
            tmp.path.c_str(),
            json{{"delta", {{"pred", {{"made the podium", rank}}}}}, {"evidence", ev}}
                .dump()
                .c_str(),
            &o);
        if (o) anpm_relations_free(o);
        *slot = (rc == 1) ? 1 : 0;
    };
    std::thread t1(worker, 1, &ok1);
    std::thread t2(worker, 2, &ok2);
    t1.join();
    t2.join();
    REQUIRE(ok1 + ok2 == 1);

    // Cross-lesson join
    REQUIRE(anpm_event_updates_apply(
                tmp.path.c_str(),
                json{{"delta", {{"q", {{"who was second", json::array({2, "event"})}}}}},
                     {"evidence", ev}}
                    .dump()
                    .c_str(),
                &out) == 1);
    take_str(out);
    REQUIRE(anpm_event_updates_apply(
                tmp.path.c_str(),
                json{{"delta", {{"joins", json::array({"who was second"})}}}, {"evidence", ev}}
                    .dump()
                    .c_str(),
                &out) == 1);
    take_str(out);
    REQUIRE(anpm_event_scope_serve(
                tmp.path.c_str(),
                "Who was second in the final? In the final, Nora finished first and Ezra came second.",
                &out) == 1);
    json joined = take_json(out);
    REQUIRE(joined["answer"] == "Ezra");
    REQUIRE(joined["bindings"]["used_language_extensions"].size() == 2);

    // anpm_event_paraphrases_match
    REQUIRE(anpm_event_paraphrases_match(
                tmp.path.c_str(),
                "Who was second in the final? In the final, Nora finished first and Ezra came second.",
                &out) == 1);
    json pm = take_json(out);
    REQUIRE(pm["matched_via_join"] == true);
    REQUIRE(pm["rank"] == 2);
    REQUIRE(pm["scope"] == "final");
}

void test_event_paraphrases_and_teachers() {
    std::cout << "[test] event_paraphrases_and_teachers\n";
    char *out = nullptr;

    // nominations, line, clean, reading_trials, verify_ordinals, unsuitable source
    REQUIRE(anpm_event_teach(
                nullptr,
                json{{"action", "nominations"},
                     {"groups",
                      {{"1", json::array({"Ranked first", "was placed"})},
                       {"2", json::array({"ranked second", "was placed"})}}}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out) == json({{"ranked first", 1}, {"ranked second", 2}}));

    REQUIRE(anpm_event_teach(nullptr,
                             json{{"action", "line"},
                                  {"a", "Lena"},
                                  {"b", "Omar"},
                                  {"first", "ended top"},
                                  {"second", "ended next"},
                                  {"marker", "at the finish"},
                                  {"reverse", false}}
                                 .dump()
                                 .c_str(),
                             nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out)["line"] == "At the finish, Lena ended top and Omar ended next.");
    REQUIRE(anpm_event_teach(nullptr,
                             json{{"action", "line"},
                                  {"a", "Lena"},
                                  {"b", "Omar"},
                                  {"first", "ended top"},
                                  {"second", "ended next"},
                                  {"marker", "at the finish"},
                                  {"reverse", true}}
                                 .dump()
                                 .c_str(),
                             nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out)["line"] == "At the finish, Omar ended next and Lena ended top.");

    REQUIRE(anpm_event_teach(
                nullptr,
                json{{"action", "clean"}, {"text", " Came in SECOND-place. "}}.dump().c_str(),
                nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out)["clean"] == "came in second-place");
    REQUIRE(anpm_event_teach(
                nullptr,
                json{{"action", "clean"}, {"text", "came first; and she also won"}}.dump().c_str(),
                nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out)["clean"] == "");

    // Unsuitable source never contacts teacher
    {
        TempDir etmp;
        MockTeacher never_mock;
        never_mock.handler = [](const json &) -> json {
            throw std::runtime_error("unsuitable source must not contact teacher");
        };
        REQUIRE(anpm_event_teach(etmp.path.c_str(),
                                 json{{"prompt", "Who won? Iris came first."},
                                      {"teacher_finish", "eos"},
                                      {"teacher_id", "123"},
                                      {"teacher_answer", "Iris."}}
                                     .dump()
                                     .c_str(),
                                 MockTeacher::callback, &never_mock, &out) == 0);
        REQUIRE(anpm_event_teach(etmp.path.c_str(),
                                 json{{"prompt", "Who won? Iris came first and Will came second."},
                                      {"image_present", true},
                                      {"teacher_finish", "eos"},
                                      {"teacher_id", "123"},
                                      {"teacher_answer", "Iris."}}
                                     .dump()
                                     .c_str(),
                                 MockTeacher::callback, &never_mock, &out) == 0);
    }

    // verify_ordinals rejects when teacher says ONE for both
    {
        MockTeacher bad_ord;
        bad_ord.handler = [&](const json &req) -> json {
            json user = json::parse(req.at("user").get<std::string>());
            json ans = json::object();
            for (auto it = user.begin(); it != user.end(); ++it) ans[it.key()] = "ONE";
            return bad_ord.metered(ans);
        };
        REQUIRE(anpm_event_teach(nullptr,
                                 json{{"action", "verify_ordinals"},
                                      {"pred", {{"finished first", 1}, {"ended second", 2}}},
                                      {"by_rank", {{"1", "finished first"}, {"2", "ended second"}}}}
                                     .dump()
                                     .c_str(),
                                 MockTeacher::callback, &bad_ord, &out) == -1);
    }

    // event_update_teach role_witness negative controls: penalty divergence & preliminary vs final
    {
        MockTeacher rw_mock;
        int step = 0;
        std::vector<std::string> seq = {"Nora", "Dax", "Vera"};
        rw_mock.handler = [&](const json &) -> json {
            return rw_mock.metered({{"result", seq[static_cast<size_t>(step++)]}});
        };
        REQUIRE(anpm_event_update_teach(nullptr,
                                        json{{"action", "role_witness"},
                                             {"kind", "q"},
                                             {"phrase", "who crossed first"},
                                             {"value", json::array({1, "event"})}}
                                            .dump()
                                            .c_str(),
                                        MockTeacher::callback, &rw_mock, &out) == 1);
        REQUIRE(take_json(out)["passed"] == false);

        step = 0;
        seq = {"Mara", "Mara"};
        REQUIRE(anpm_event_update_teach(nullptr,
                                        json{{"action", "role_witness"},
                                             {"kind", "scopes"},
                                             {"phrase", "during selection"},
                                             {"value", "qualifying"}}
                                            .dump()
                                            .c_str(),
                                        MockTeacher::callback, &rw_mock, &out) == 1);
        REQUIRE(take_json(out)["passed"] == false);
    }

    // new_predicates
    REQUIRE(anpm_event_paraphrases_match(
                nullptr,
                json{{"op", "new_predicates"},
                     {"plan",
                      {{"one", "Who ranked first in the race?"},
                       {"two", "Who ranked second in the race?"},
                       {"topic", "ordering"}}},
                     {"pred", {{"finished first", 1}, {"came second", 2}}},
                     {"verbs", json::array({"placed"})}}
                    .dump()
                    .c_str(),
                &out) == 1);
    json np = take_json(out);
    REQUIRE(np["finished second"] == 2);
    REQUIRE(np["came first"] == 1);
    REQUIRE(np["placed first"] == 1);
    REQUIRE(np["placed second"] == 2);

    // rank_entailment disqualifies both orders on counterexample
    MockTeacher ent_mock;
    ent_mock.handler = [&](const json &req) -> json {
        json user = json::parse(req.at("user").get<std::string>());
        json ans = json::object();
        for (auto it = user.begin(); it != user.end(); ++it) {
            std::string s = it.value().get<std::string>();
            ans[it.key()] = (s.find("scored first") != std::string::npos) ? "COMPATIBLE" : "CONTRADICTION";
        }
        return ent_mock.metered(ans);
    };
    REQUIRE(anpm_event_teach(nullptr,
                             json{{"action", "rank_entailment"},
                                  {"plan",
                                   {{"one", "Who ranked first?"}, {"two", "Who ranked second?"}}},
                                  {"pred",
                                   {{"finished first", 1},
                                    {"finished second", 2},
                                    {"scored first", 1},
                                    {"scored second", 2}}}}
                                 .dump()
                                 .c_str(),
                             MockTeacher::callback, &ent_mock, &out) == 1);
    json re_res = take_json(out);
    REQUIRE(re_res["pred"] == json({{"finished first", 1}, {"finished second", 2}}));

    // short_stages article-bearing query survives rejected articleless marker
    TempDir sdir;
    {
        std::ofstream ofs(sdir.path / "round-names-0.json");
        ofs << json{{"user", json{{"0", "in the eventide"}, {"1", "in eventide"}}.dump()},
                    {"native", {{"answer", json{{"0", "DECISIVE"}, {"1", "DECISIVE"}}.dump()}}}}
                   .dump();
    }
    MockTeacher ss_mock;
    ss_mock.handler = [&](const json &req) -> json {
        std::string name = req.value("name", "");
        json user = json::parse(req.at("user").get<std::string>());
        if (name.rfind("direct-", 0) == 0) {
            bool second = user.at("passage").get<std::string>().find("Ravi") != std::string::npos;
            std::string mod = user.at("modifier").get<std::string>();
            return ss_mock.metered({{"qualifying", second ? "Mina" : "UNKNOWN"},
                                    {"final", second ? "Ravi" : "Nora"},
                                    {"form", mod == "in the eventide" ? "IDIOMATIC" : "MALFORMED"}});
        }
        if (name.rfind("question-", 0) == 0) {
            bool second = user.get<std::string>().find("Ravi") != std::string::npos;
            return ss_mock.metered({{"person", second ? "Ravi" : "Nora"}});
        }
        json ans = json::object();
        for (auto it = user.begin(); it != user.end(); ++it) {
            ans[it.key()] = (name.rfind("selection-format", 0) == 0) ? "CONTRADICTION" : "COMPLETE";
        }
        return ss_mock.metered(ans);
    };
    json ss_model = {
        {"topic", "standing"},
        {"pred", {{"placed first", 1}, {"placed second", 2}}},
        {"q",
         {{"who won the race", json::array({1, "event"})},
          {"who won eventide", json::array({1, "final"})}}},
        {"scopes",
         {{"in the race", "event"},
          {"at the qualifying stage", "qualifying"},
          {"at the decisive stage", "final"}}},
        {"joins", json::array()},
    };
    REQUIRE(anpm_event_teach(nullptr,
                             json{{"action", "short_stages"},
                                  {"folder", sdir.path.string()},
                                  {"model", ss_model},
                                  {"source", {{"question", "who won the race"}}},
                                  {"by_rank", {{"1", "placed first"}, {"2", "placed second"}}}}
                                 .dump()
                                 .c_str(),
                             MockTeacher::callback, &ss_mock, &out) == 1);
    json ss_res = take_json(out);
    REQUIRE(ss_res["model"]["q"].contains("who won the eventide"));
    REQUIRE(!ss_res["model"]["q"].contains("who won eventide"));
    REQUIRE(ss_res["checks"]["withheld"] == json::array({"in eventide"}));

    // event_update_teach: role_witness crossing/penalty rejection + full update qualification & recovery!
    TempDir utmp;
    seed_event_store(utmp.path, sample_event_model());
    MockTeacher umock;
    umock.handler = [&](const json &req) -> json {
        std::string name = req.value("name", "");
        json user = json::parse(req.at("user").get<std::string>());
        if (name.rfind("interpret-q-", 0) == 0) return umock.metered({{"result", "ONE_EVENT"}});
        if (name.rfind("paraphrase-", 0) == 0) {
            return umock.metered(
                {{"short", "who took the win"}, {"conversational", ""}, {"alternative", ""}});
        }
        if (name.rfind("foreground-", 0) == 0) return umock.metered({{"result", "Vera"}});
        if (name.rfind("witness-q-", 0) == 0) {
            std::string story = user.at("story").get<std::string>();
            if (story.find("plan to race") != std::string::npos)
                return umock.metered({{"result", "UNKNOWN"}});
            if (story.find("time penalty") != std::string::npos) {
                return umock.metered(
                    {{"result", story.find("official standings are Nolan") != std::string::npos
                                    ? "Nolan"
                                    : "Vera"}});
            }
            return umock.metered(
                {{"result", story.find("Nora finished first") != std::string::npos ? "Nora" : "Dax"}});
        }
        throw std::runtime_error("unexpected call " + name);
    };
    json uitem = {
        {"prompt", "Who took the win? Vera finished first and Otis came second."},
        {"teacher_finish", "eos"},
        {"teacher_id", "test-race-request"},
        {"teacher_answer", "Vera won."},
    };
    REQUIRE(anpm_event_update_teach(utmp.path.c_str(),
                                    json{{"item", uitem}, {"guess", "event_scope"}}.dump().c_str(),
                                    MockTeacher::callback, &umock, &out) == 1);
    json udec = take_json(out);
    REQUIRE(udec["decision"] == "admitted");

    // Verify recovery without calling teacher!
    MockTeacher fail_mock;
    fail_mock.handler = [](const json &) -> json {
        throw std::runtime_error("should not contact teacher during recovery");
    };
    REQUIRE(anpm_event_update_teach(utmp.path.c_str(),
                                    json{{"item", uitem}, {"guess", "event_scope"}}.dump().c_str(),
                                    MockTeacher::callback, &fail_mock, &out) == 1);
    REQUIRE(take_json(out) == udec);

    // Verify newly learned wording serves via libanpm_race.so
    REQUIRE(anpm_event_scope_serve(utmp.path.c_str(),
                                   "Who took the win? Nora finished first and Otis came second.",
                                   &out) == 1);
    REQUIRE(take_json(out)["answer"] == "Nora");
}

void test_event_report_teach_and_admit() {
    std::cout << "[test] event_report_teach_and_admit\n";
    TempDir tmp;
    seed_event_store(tmp.path, sample_event_model());

    MockTeacher mock;
    bool saw_rewrite = false;
    mock.handler = [&](const json &req) -> json {
        std::string name = req.value("name", "");
        std::string raw_user = req.at("user").get<std::string>();
        if (name.rfind("observe-", 0) == 0) {
            return mock.metered({{"valid", "YES"},
                                 {"first_name", "Ira"},
                                 {"second_name", "Nia"},
                                 {"rank_of_first_name", "FIRST"},
                                 {"rank_of_second_name", "SECOND"}});
        }
        if (name.rfind("stage-", 0) == 0) return mock.metered({{"result", "UNSPECIFIED"}});
        if (name.rfind("witness-", 0) == 0) {
            if (raw_user.find("penalties mean") != std::string::npos) {
                return mock.metered(
                    {{"result", raw_user.find("declared Theo the WINNER") != std::string::npos
                                    ? "Theo"
                                    : "Ava"}});
            }
            bool a_first = raw_user.find("Ava claimed") != std::string::npos;
            bool second = raw_user.find("officially second") != std::string::npos;
            return mock.metered({{"result", (a_first != second) ? "Ava" : "Theo"}});
        }
        if (name.rfind("reported-measurement-", 0) == 0)
            return mock.metered({{"result", "official"}});
        if (name.rfind("dependency-", 0) == 0)
            return mock.metered({{"result", "independent_verb"}});
        if (name.rfind("foreground-", 0) == 0) return mock.metered({{"result", "Ira"}});
        if (name.rfind("rewrite-question-", 0) == 0) {
            saw_rewrite = true;
            return mock.metered(
                {{"conversational", "Who prevailed?"}, {"sports_report", "Who prevailed?"}});
        }
        if (name.rfind("rewrite-placing-", 0) == 0) {
            saw_rewrite = true;
            return mock.metered(
                {{"plain", "claimed victory"}, {"sports_report", "claimed victory"}});
        }
        throw std::runtime_error("Unexpected report teacher call: " + name);
    };

    json item = {
        {"id", "rep-job-1"},
        {"prompt", "Who prevailed? Ira claimed victory and Nia ended second."},
        {"teacher_finish", "eos"},
        {"teacher_id", "rep-teacher-1"},
        {"teacher_answer", "Ira"},
    };
    char *out = nullptr;
    REQUIRE(anpm_event_report_teach_and_admit(
                tmp.path.c_str(), json{{"item", item}, {"guess", "event_scope"}}.dump().c_str(),
                MockTeacher::callback, &mock, 0, &out) == 1);
    json dec = take_json(out);
    REQUIRE(dec["decision"] == "admitted");
    REQUIRE(!saw_rewrite);

    // Serve via libanpm_race.so on fresh names!
    REQUIRE(anpm_event_scope_serve(
                tmp.path.c_str(), "Who prevailed? Nora claimed victory and Otis ended second.",
                &out) == 1);
    json served = take_json(out);
    REQUIRE(served["answer"] == "Nora");
    REQUIRE(served["bindings"]["used_language_extensions"] == json::array({dec["contract_id"]}));

    // Retry recovery succeeds offline!
    MockTeacher fail_mock;
    fail_mock.handler = [](const json &) -> json {
        throw std::runtime_error("should recover without teacher");
    };
    REQUIRE(anpm_event_report_teach_and_admit(
                tmp.path.c_str(), json{{"item", item}, {"guess", "event_scope"}}.dump().c_str(),
                MockTeacher::callback, &fail_mock, 0, &out) == 1);
    REQUIRE(take_json(out) == dec);

    // Also test expand=1 (anpm_race_research_report) on a fresh store
    TempDir tmp2;
    seed_event_store(tmp2.path, sample_event_model());
    REQUIRE(anpm_event_report_teach_and_admit(
                tmp2.path.c_str(), json{{"item", item}, {"guess", "event_scope"}}.dump().c_str(),
                MockTeacher::callback, &mock, 1, &out) == 1);
    REQUIRE(take_json(out)["decision"] == "admitted");
    REQUIRE(saw_rewrite);
}

/* ============================================================================
 * 4. Discrete & Scalar Relations Tests
 * ============================================================================ */

void test_discrete_relations_and_teacher() {
    std::cout << "[test] discrete_relations_and_teacher\n";
    char *out = nullptr;

    json raw_m = {
        {"MAX", json::array({"choose the greatest integer", "select the largest value"})},
        {"STEP", json::array({"a multiple of", "divisible by"})},
        {"LIMIT", json::array({"strictly below", "strictly less than", "not exceeding"})},
    };
    REQUIRE(anpm_discrete_relation_teach(
                nullptr,
                json{{"action", "compile_terms"}, {"family", "multiple"}, {"by_role", raw_m}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out) == 1);
    json V = take_json(out);

    REQUIRE(anpm_discrete_relation_teach(
                nullptr,
                json{{"action", "compile_terms"},
                     {"family", "power_digit"},
                     {"by_role",
                      {{"DIGIT", json::array({"digit", "last digit", "tens digit", "units digit"})}}},
                     {"connectors", json::array({"to the power of"})},
                     {"positions", json::array({"ones place"})}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out) == 1);
    json W = take_json(out);

    // Structural guards
    REQUIRE(anpm_discrete_relation_teach(
                nullptr,
                json{{"action", "bind"},
                     {"family", "multiple"},
                     {"vocab", V},
                     {"prompt", "Which is the greatest integer below 27 divisible by 9?"}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out) == json::array({9, 27}));

    const std::string Q = "What is the largest multiple of 7 less than 50?";
    for (const char *bad : {
             "What is the largest multiple of 50 less than 7?",
             "What is the largest multiple of 7 not exceeding 50?",
             "What is the largest multiple of 7 less than or equal to 50?",
             "What is the second largest multiple of 7 less than 50?",
             "What is the smallest multiple of 7 less than 50?",
             "What is the largest multiple of -7 less than 50?",
             "What is the largest multiple of 07 less than 50?",
             "What is the largest multiple of 0 less than 50?",
             "What is the largest multiple of 7 less than 50? Why?",
         }) {
        REQUIRE(anpm_discrete_relation_teach(
                    nullptr,
                    json{{"action", "bind"}, {"family", "multiple"}, {"vocab", V}, {"prompt", bad}}
                        .dump()
                        .c_str(),
                    nullptr, nullptr, &out) == 0);
    }

    // Power syntax
    for (const char *exp : {"$4^{123}$", "4^123", "4 to the power of 123", "\\(4^{123}\\)"}) {
        REQUIRE(anpm_discrete_relation_teach(
                    nullptr,
                    json{{"action", "bind"},
                         {"family", "power_digit"},
                         {"vocab", W},
                         {"prompt", std::string("Give me the last digit of ") + exp}}
                        .dump()
                        .c_str(),
                    nullptr, nullptr, &out) == 1);
        REQUIRE(take_json(out) == json::array({4, 123}));
    }
    REQUIRE(anpm_discrete_relation_teach(
                nullptr,
                json{{"action", "bind"},
                     {"family", "power_digit"},
                     {"vocab", W},
                     {"prompt", "Which digit is in the ones place of 9^32?"}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out) == json::array({9, 32}));

    for (const char *bad_exp :
         {"-4^123", "0^0", "4^123.4", "4^123%", "$4^123", "4^{123", "4^12^3", "4.12"}) {
        REQUIRE(anpm_discrete_relation_teach(
                    nullptr,
                    json{{"action", "bind"},
                         {"family", "power_digit"},
                         {"vocab", W},
                         {"prompt", std::string("Which is the units digit of ") + bad_exp}}
                        .dump()
                        .c_str(),
                    nullptr, nullptr, &out) == 0);
    }

    // Numeric oracles
    REQUIRE(anpm_discrete_relation_teach(
                nullptr,
                json{{"action", "evaluate"}, {"family", "power_digit"}, {"a", 0}, {"b", 999999999}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out)["value"] == 0);
    REQUIRE(anpm_discrete_relation_teach(
                nullptr,
                json{{"action", "evaluate"},
                     {"family", "power_digit"},
                     {"code_hex", "07"},
                     {"a", 2},
                     {"b", 3}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out) == -1);

    // Pack/unpack cross-family check
    REQUIRE(anpm_discrete_relation_teach(
                nullptr,
                json{{"action", "pack"}, {"family", "multiple"}, {"vocab", V}}.dump().c_str(),
                nullptr, nullptr, &out) == 1);
    json packed = take_json(out);
    REQUIRE(anpm_discrete_relation_teach(
                nullptr,
                json{{"action", "unpack"}, {"family", "multiple"}, {"program", packed}}.dump().c_str(),
                nullptr, nullptr, &out) == 1);
    REQUIRE(take_json(out) == V);
    REQUIRE(anpm_discrete_relation_teach(
                nullptr,
                json{{"action", "unpack"}, {"family", "power_digit"}, {"program", packed}}
                    .dump()
                    .c_str(),
                nullptr, nullptr, &out) == -1);

    // Full end-to-end discrete teach: withheld on inclusive probe -> admitted on strict -> serve!
    TempDir tmp;
    REQUIRE(anpm_discrete_relation_serve(tmp.path.c_str(), Q.c_str(), &out) == 0);

    bool inclusive_bug = true;
    MockTeacher dmock;
    dmock.handler = [&](const json &req) -> json {
        std::string name = req.value("name", "");
        if (name == "family") {
            return dmock.metered({{"task", "multiple"}, {"first", "7"}, {"second", "50"}});
        }
        if (name == "amount-0") return dmock.metered({{"answer", inclusive_bug ? 20 : 16}});
        if (name == "amount-1") return dmock.metered({{"answer", 21}});
        if (name == "amount-2") return dmock.metered({{"answer", 15}});
        if (name.rfind("terms-MAX-", 0) == 0) {
            json r = json::object();
            for (int i = 0; i < 12; ++i) r["w" + std::to_string(i)] = (i == 0 ? "largest" : "greatest");
            return dmock.metered(r);
        }
        if (name.rfind("terms-STEP-", 0) == 0) {
            json r = json::object();
            for (int i = 0; i < 12; ++i) r["w" + std::to_string(i)] = (i == 0 ? "multiple of" : "divisible by");
            return dmock.metered(r);
        }
        if (name.rfind("terms-LIMIT-", 0) == 0) {
            json r = json::object();
            for (int i = 0; i < 12; ++i)
                r["w" + std::to_string(i)] = (i == 0 ? "strictly less than" : "strictly below");
            return dmock.metered(r);
        }
        if (name == "alternatives") {
            json r = json::object();
            for (int i = 0; i < 8; ++i) r["n" + std::to_string(i)] = "at most";
            return dmock.metered(r);
        }
        if (name.rfind("readings-", 0) == 0) {
            json blk = json::parse(req.at("user").get<std::string>());
            json v = json::object();
            for (auto it = blk.begin(); it != blk.end(); ++it) {
                std::string p = it.value().get<std::string>();
                if (p == "largest" || p == "greatest") v[it.key()] = "MAX";
                else if (p == "multiple of" || p == "divisible by") v[it.key()] = "STEP";
                else if (p == "strictly less than" || p == "strictly below") v[it.key()] = "LIMIT";
                else v[it.key()] = "OTHER";
            }
            return dmock.metered(v);
        }
        throw std::runtime_error("unexpected discrete call " + name);
    };

    json ditem = {{"prompt", Q}, {"teacher_answer", "49"}, {"teacher_finish", "eos"}, {"teacher_id", "test"}};
    REQUIRE(anpm_discrete_relation_teach(
                tmp.path.c_str(), json{{"item", ditem}, {"guess", "prose"}}.dump().c_str(),
                MockTeacher::callback, &dmock, &out) == 1);
    REQUIRE(take_json(out)["decision"] == "withheld");

    // Fresh store (so amount-0.json cache isn't polluted by the withheld attempt)
    TempDir tmp2;
    inclusive_bug = false;
    REQUIRE(anpm_discrete_relation_teach(
                tmp2.path.c_str(), json{{"item", ditem}, {"guess", "prose"}}.dump().c_str(),
                MockTeacher::callback, &dmock, &out) == 1);
    REQUIRE(take_json(out)["decision"] == "admitted");

    // Serve from persisted disk store
    REQUIRE(anpm_discrete_relation_serve(tmp2.path.c_str(),
                                         "What is the largest multiple of 7 less than 49?",
                                         &out) == 1);
    json dserved = take_json(out);
    REQUIRE(dserved["answer"] == "42");
    REQUIRE(dserved["prompt_rows"] == 0);
    REQUIRE(dserved["decode_rows"] == 0);
}

void test_scalar_relations_and_teacher() {
    std::cout << "[test] scalar_relations_and_teacher\n";
    char *out = nullptr;

    const std::string P = R"(If $\|\mathbf{v}\| = 4,$ then find $\mathbf{v} \cdot \mathbf{v}.$)";
    const std::string A = R"(The dot product is \(\mathbf{v}\cdot\mathbf{v}=4^2=16\).)";

    for (const char *bad : {
             "If \xe2\x80\x96v\xe2\x80\x96 = 3, compute V \xc2\xb7 v.",
             "If \xe2\x80\x96q\xe2\x80\x96 = -2, find q \xc2\xb7 q.",
             "A vector v has length 4. What is v with itself?",
             "A vector v has Manhattan norm 4. What is v dotted with itself?",
             "A vector v has length 4. What is v dotted with itself and then doubled?",
             "If q \xc2\xb7 q = 16, find \xe2\x80\x96q\xe2\x80\x96.",
         }) {
        REQUIRE(anpm_scalar_relation_serve(
                    nullptr, json{{"action", "bind"}, {"prompt", bad}}.dump().c_str(), &out) == 0);
    }

    REQUIRE(anpm_scalar_relation_serve(
                nullptr, json{{"action", "bind"}, {"prompt", P}}.dump().c_str(), &out) == 1);
    json b1 = take_json(out);
    REQUIRE(b1["symbol"] == "v");
    REQUIRE(b1["norm"] == "4");

    REQUIRE(anpm_scalar_relation_serve(
                nullptr,
                json{{"action", "bind"},
                     {"prompt",
                      "A real vector t has Euclidean norm 2.5. Compute the dot product of t and t."}}
                    .dump()
                    .c_str(),
                &out) == 1);
    json b2 = take_json(out);
    REQUIRE(b2["symbol"] == "t");
    REQUIRE(b2["numerator"] == "5");
    REQUIRE(b2["denominator"] == "2");

    // source_claim checks
    REQUIRE(anpm_scalar_relation_serve(
                nullptr,
                json{{"action", "source_claim"}, {"text", A}, {"expected", 16}}.dump().c_str(),
                &out) == 1);
    take_str(out);

    std::string worked =
        "Euclidean length = sqrt(t \xc2\xb7 t) = 3, so t \xc2\xb7 t = 3\xc2\xb2 = 9. RESULT = 9";
    REQUIRE(anpm_scalar_relation_serve(
                nullptr,
                json{{"action", "source_claim"},
                     {"text", worked},
                     {"expected", 9},
                     {"given_norm", 3},
                     {"symbol", "t"}}
                    .dump()
                    .c_str(),
                &out) == 1);
    take_str(out);

    std::string bad_w = worked;
    bad_w.replace(bad_w.find("= 3,"), 4, "= 4,");
    REQUIRE(anpm_scalar_relation_serve(
                nullptr,
                json{{"action", "source_claim"},
                     {"text", bad_w},
                     {"expected", 9},
                     {"given_norm", 3},
                     {"symbol", "t"}}
                    .dump()
                    .c_str(),
                &out) == 0);
    take_str(out);

    for (const char *bad_a : {
             "The answer is 15. The answer is 16.",
             "The answer is -16.",
             "It could be 16.",
             "4^2=16. The answer is 17.",
             "It is approximately 16.",
             "The norm is 4.",
         }) {
        REQUIRE(anpm_scalar_relation_serve(
                    nullptr,
                    json{{"action", "source_claim"}, {"text", bad_a}, {"expected", 16}}
                        .dump()
                        .c_str(),
                    &out) == 0);
        take_str(out);
    }

    // Teach & serve end-to-end
    TempDir tmp;
    json item = {{"prompt", P}, {"teacher_answer", A}, {"teacher_id", "source"}, {"id", "review"}};

    MockTeacher smock;
    std::string nom_expr = "n*n";
    int probe_idx = 0;
    std::vector<int> probe_vals = {99};
    smock.handler = [&](const json &req) -> json {
        if (req.at("kind") == "nominate") return json{{"choice", nom_expr}};
        int v = probe_vals[static_cast<size_t>(probe_idx++ % static_cast<int>(probe_vals.size()))];
        return json{{"answer", "My calculation gives " + std::to_string(v) + ". RESULT = " +
                                   std::to_string(v)},
                    {"id", "w-" + std::to_string(++smock.seq)},
                    {"finish_reason", "eos"},
                    {"teacher_adapter", "native"},
                    {"prompt_rows", 29},
                    {"decode_rows", 12}};
    };

    // Wrong contrast -> withheld
    REQUIRE(anpm_scalar_relation_teach(
                tmp.path.c_str(), json{{"item", item}, {"guess", "basic_math"}}.dump().c_str(),
                MockTeacher::callback, &smock, &out) == 1);
    REQUIRE(take_json(out)["decision"] == "withheld");

    // Wrong expression -> withheld
    nom_expr = "n+n";
    REQUIRE(anpm_scalar_relation_teach(
                tmp.path.c_str(), json{{"item", item}, {"guess", "basic_math"}}.dump().c_str(),
                MockTeacher::callback, &smock, &out) == 1);
    REQUIRE(take_json(out)["decision"] == "withheld");

    // Valid n*n + witnesses 9, 64 -> admitted
    nom_expr = "n*n";
    probe_idx = 0;
    probe_vals = {9, 64};
    REQUIRE(anpm_scalar_relation_teach(
                tmp.path.c_str(), json{{"item", item}, {"guess", "basic_math"}}.dump().c_str(),
                MockTeacher::callback, &smock, &out) == 1);
    REQUIRE(take_json(out)["decision"] == "admitted");

    // Serve from persisted store
    REQUIRE(anpm_scalar_relation_serve(
                tmp.path.c_str(), "If \xe2\x80\x96x\xe2\x80\x96 = 0.5, find x \xc2\xb7 x.", &out) ==
            1);
    json srun = take_json(out);
    REQUIRE(srun["answer"] == "0.25. (0.5 \xc3\x97 0.5) = 0.25.");
    REQUIRE(srun["compiled_graph"]["nodes"][1]["inputs"] == json::array({0, 0}));
}

/* ============================================================================
 * 5. Read-Only Live Checkpoint Parity Checks (~/.local/state/anpm/pathways)
 * ============================================================================ */

void test_live_checkpoints_readonly() {
    const char *home = std::getenv("HOME");
    if (!home || !*home) return;
    fs::path live = fs::path(home) / ".local/state/anpm/pathways";
    if (!fs::is_directory(live)) {
        std::cout << "[test] live_checkpoints_readonly SKIPPED (not present)\n";
        return;
    }
    std::cout << "[test] live_checkpoints_readonly (" << live << ")\n";
    char *out = nullptr;

    // 1. text_relation (slot 0, table 9)
    int rc = anpm_role_projection_serve(
        live.c_str(), "Who received the file? Iris delivered the file to Omar.", &out);
    REQUIRE(rc == 1);
    if (rc == 1) {
        json r = take_json(out);
        REQUIRE(r["answer"] == "Omar");
        REQUIRE(r["bindings"]["slot"] == 0);
        REQUIRE(r["bindings"]["table"] == 9);
        REQUIRE(r["contract_id"] ==
                "8052c538ba95b4cd14fd8a317f6e5de09cf7e949a79f547122b8786ad0c8d4d0");
        REQUIRE(r["bindings"]["graph_contract_id"] ==
                "93fb2c5a4402944fcef3244be387120c95bb88cfd2f4915fa0db3aeed9609609");
    }

    // 2. text_relation (slot 9, table 6)
    rc = anpm_role_projection_serve(live.c_str(), "Who is taller? Iris is taller than Omar.", &out);
    REQUIRE(rc == 1);
    if (rc == 1) {
        json r = take_json(out);
        REQUIRE(r["answer"] == "Iris");
        REQUIRE(r["bindings"]["slot"] == 9);
        REQUIRE(r["bindings"]["table"] == 6);
    }

    // 3. event_scope via libanpm_race.so
    rc = anpm_event_scope_serve(
        live.c_str(), "Who came first? Iris came first and Will came in second place.", &out);
    REQUIRE(rc == 1);
    if (rc == 1) {
        json r = take_json(out);
        REQUIRE(r["answer"] == "Iris");
        REQUIRE(r["bindings"]["native_backend"] == "cpp-event-v1");
        REQUIRE(r["contract_id"] ==
                "2d822b05bb77efbbddf4251ac20e59301004c19422858d22b8515ead09b739d5");
    }

    // 4. event_paraphrases_match (read-only)
    rc = anpm_event_paraphrases_match(
        live.c_str(), "Who came first? Iris came first and Will came in second place.", &out);
    REQUIRE(rc == 1);
    if (rc == 1) {
        json r = take_json(out);
        REQUIRE(r["rank"] == 1);
        REQUIRE(r["scope"] == "event");
    }

    // 5. discrete_relation (both multiple and power_digit)
    rc = anpm_discrete_relation_serve(
        live.c_str(), "What is the greatest multiple of 7 below 50?", &out);
    REQUIRE(rc == 1);
    if (rc == 1) {
        json r = take_json(out);
        REQUIRE(r["answer"] == "49");
        REQUIRE(r["contract_id"] ==
                "b4e87a72af285f082039ad5d8c74b9ad042ec601f33083f35164e8ac76ff0b13");
    }
    rc = anpm_discrete_relation_serve(live.c_str(), "What is the final digit of 4^123?", &out);
    REQUIRE(rc == 1);
    if (rc == 1) {
        json r = take_json(out);
        REQUIRE(r["answer"] == "4");
        REQUIRE(r["contract_id"] ==
                "643f7dece461281158ab7ab4ef5744b47c437df7f90a4a7f89bcc4c64789575a");
    }

    // 6. scalar_relation
    rc = anpm_scalar_relation_serve(
        live.c_str(), "If \xe2\x80\x96x\xe2\x80\x96 = 0.5, find x \xc2\xb7 x.", &out);
    REQUIRE(rc == 1);
    if (rc == 1) {
        json r = take_json(out);
        REQUIRE(r["answer"] == "0.25. (0.5 \xc3\x97 0.5) = 0.25.");
        REQUIRE(r["contract_id"] ==
                "d4c56b93eafc920236f033ba9b4f24c97457c8c1324bfd5fcc4447b94dd478c7");
    }
}

} // namespace

int main() {
    test_role_projection_and_guards();
    test_role_teach_end_to_end();
    test_event_count_and_qualify();
    test_event_scope_and_updates();
    test_event_paraphrases_and_teachers();
    test_event_report_teach_and_admit();
    test_discrete_relations_and_teacher();
    test_scalar_relations_and_teacher();
    test_live_checkpoints_readonly();

    std::cout << "Completed " << g_checks << " checks with " << g_failures << " failures.\n";
    return g_failures == 0 ? 0 : 1;
}
