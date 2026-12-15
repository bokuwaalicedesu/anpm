#include "semantic.hpp"
#ifdef ANPM_ENABLE_LSM
#include "anpm/lsm.hpp"
#include "v2_quantities.hpp"
#endif
#include <algorithm>
#include <openssl/hmac.h>
#include <openssl/rand.h>
#include <charconv>
#include <cstdlib>
#include <unordered_map>

namespace anpm::purchase_detail {
const std::unordered_map<std::string, int64_t> &grounding_words_0_99();
}
namespace anpm::semantic {
namespace {
int64_t integer(string s) {
    int64_t v = 0;
    auto [end, ec] = std::from_chars(s.data(), s.data() + s.size(), v);
    verify(ec == std::errc{} && end == s.data() + s.size() && v >= 0 && v <= 1000000000, "contradiction",
           "Unrepresentable nonnegative literal.");
    return v;
}
int64_t count(string s) {
    for (auto &c : s)
        c = std::tolower(static_cast<unsigned char>(c));
    auto &words = purchase_detail::grounding_words_0_99();
    return words.count(s) ? words.at(s) : integer(s);
}
int64_t minor(string s) {
    verify(s.starts_with("$"), "language_gap", "No USD evidence.");
    s.erase(0, 1);
    auto dot = s.find('.');
    if (dot == string::npos) return integer(s) * 100;
    string rest = s.substr(dot + 1);
    verify(!rest.empty() && rest.size() <= 2, "contradiction", "Fractional cents are unsupported.");
    return 100 * integer(s.substr(0, dot)) + integer(rest) * (rest.size() == 1 ? 10 : 1);
}
using Id = uint16_t;
struct Evidence {
    Json &g;
    std::map<string, std::vector<Id>> roles;
    std::map<std::pair<Id, string>, Id> edges;
    Evidence(Json &graph, const Json &model, const string &prompt, int64_t turn) : g(graph) {
        auto &nodes = g["mentions"] = model.at("spans");
        auto &links = g["relations"] = model.at("relations");
        verify(nodes.size() <= 128 && links.size() <= 512, "resource_limit", "Evidence budget.");
        for (Id i = 0; i < nodes.size(); i++) {
            auto &n = nodes[i];
            size_t a = n.at("begin"), b = n.at("end");
            verify(a < b && b <= prompt.size() &&
                       prompt.substr(a, b - a) == n.at("text").get<string>() &&
                       n.at("confidence").get<double>() >= model.value("threshold", 0.47),
                   "language_gap", "Misaligned or uncertain evidence.");
            n["id"] = i;
            n["turn"] = turn;
            n["origin"] = model.at("model_id");
            roles[n.at("label").get<string>()].push_back(i);
        }
        for (auto &edge : links) {
            size_t a = edge.at("from"), b = edge.at("to");
            verify(a < nodes.size() && b < nodes.size() && a != b &&
                       edge.at("confidence").get<double>() >= 0.47,
                   "language_gap", "Invalid evidence relationship.");
            edge["turn"] = turn;
            edge["origin"] = model.at("model_id");
            edge["spans"] = Json::array();
            for (auto id : {a, b})
                edge["spans"].push_back({nodes[id]["begin"], nodes[id]["end"]});
            verify(edges.emplace(std::make_pair(Id(a), edge.at("label").get<string>()), Id(b)).second,
                   "contradiction", "Conflicting role assignments.");
        }
    }
    const Json &node(Id i) const { return g.at("mentions").at(i); }
    bool has(const string &name) { return !roles[name].empty(); }
    Id one(const string &name) {
        verify(has(name), "language_gap", "Unbound role " + name);
        verify(roles[name].size() == 1, "contradiction", "Multiple assignments for " + name);
        return roles[name][0];
    }
    Id target(Id i, const string &name) const {
        auto it = edges.find({i, name});
        verify(it != edges.end(), "language_gap", "Missing learned edge " + name);
        return it->second;
    }
    Json field(Id id) const {
        const auto &n = node(id);
        string text = n.at("text");
        Json f = {{"text", text},       {"value", text}, {"start", n.at("begin")},
                  {"end", n.at("end")}, {"mention", id}, {"turn", n.at("turn")}};
        if (n["label"] == "QTY") {
            int64_t v = count(text);
            verify(v > 0, "contradiction", "Quantity must be positive.");
            f["value"] = v;
            f["dimension"] = "count";
        } else if (n["label"] == "TOTAL" || n["label"] == "PRICE") {
            f["minor"] = minor(text);
            f["currency"] = "USD";
            f["precision"] = 2;
        }
        return f;
    }
    Json reading(Id id) const {
        auto &n = node(id);
        string scope, basis;
        for (auto &m : g.at("mentions")) {
            if (m["sentence"] != n["sentence"]) continue;
            string label = m["label"];
            auto set = [](string &slot, string v) {
                verify(slot.empty() || slot == v, "contradiction", "Ambiguous event scope or basis.");
                slot = v;
            };
            if (label == "FINAL") set(scope, "final");
            if (label == "QUALIFYING") set(scope, "qualifying");
            if (label == "TIME") set(basis, "time");
            if (label == "CROSSING") set(basis, "crossing");
            if (label == "OFFICIAL") set(basis, "official");
        }
        return {{"rank", n["label"] == "ASK1" || n["label"] == "PLACE1" ? 1 : 2},
                {"scope", scope.empty() ? "event" : scope},
                {"basis", basis.empty() ? "official" : basis},
                {"turn", n.at("turn")},
                {"mention", id},
                {"confidence", n.at("confidence")}};
    }
};
string checksum(const Json &v) {
    char id[65]{};
    if (anpm_contract_id(v.dump().c_str(), id) != 1) throw std::runtime_error("Unavailable digest.");
    return id;
}
// Requests can come through a public C ABI. Conversation fragments have
// process-local authority only. Persisted teaching records use their own proofs.
string seal(const Json &context) {
    static const auto key = [] {
        std::array<unsigned char, 32> secret{};
        if (RAND_bytes(secret.data(), secret.size()) != 1)
            throw std::runtime_error("No session entropy");
        return secret;
    }();
    auto data = context.dump();
    std::array<unsigned char, EVP_MAX_MD_SIZE> mac{};
    unsigned len = 0;
    if (!HMAC(EVP_sha256(), key.data(), key.size(), reinterpret_cast<const unsigned char *>(data.data()),
              data.size(), mac.data(), &len))
        throw std::runtime_error("Conversation seal failed");
    return checksum(Json(std::vector<unsigned char>(mac.begin(), mac.begin() + len)));
}
string authority(const StoreHandle &store, const string &kind) {
    Json id = {{"store", store.path}};
    if (kind == "price_basis")
        id["reader"] = purchase_capability(store.ptr, Json::object());
    else {
        for (auto op : {"read_positions", "resolve_positions"}) {
            auto r = store.lookup_execution(
                {{"domain", "event_scope"}, {"operation", op}, {"policy", "event-order.v1"}});
            if (r) id[op] = checksum(*r);
        }
        const auto links = std::filesystem::path(store.path) / "context-links";
        if (std::filesystem::exists(links))
            id["links_revision"] = std::filesystem::last_write_time(links).time_since_epoch().count();
    }
    return checksum(id);
}
Json previous(const StoreHandle &store, const Json &state, const Json &model) {
    Json prev = state.value("semantic_context", Json(nullptr));
    if (!prev.is_object() || prev.value("session", "") != state.value("id", "") ||
        state.value("turn", int64_t{0}) < 1 ||
        prev.value("revision", int64_t{-2}) != state.value("turn", int64_t{0}) - 1 ||
        (prev.value("model", "") != "verified-reader" &&
         prev.value("model", "") != model.at("model_id").get<string>()))
        return Json::object();
    string expected = prev.value("checksum", "");
    prev.erase("checksum");
    auto mac = seal(prev);
    verify(expected.size() == mac.size() &&
               CRYPTO_memcmp(mac.data(), expected.data(), mac.size()) == 0 &&
               prev.at("authority") == Json(authority(store, prev.at("kind"))),
           "invalid_dependency", "Stale conversation state.");
    return prev;
}
void retain(const StoreHandle &store, Json &trace, const Json &state, const string &kind) {
    if (!state.contains("id")) return;
    Json context = {{"session", state.at("id")},
                    {"revision", state.at("turn")},
                    {"kind", kind},
                    {"model", trace.at("model_id")},
                    {"graph", trace.at("graph")}};
    context["authority"] = authority(store, kind);
    context["checksum"] = seal(context);
    trace["context"] = context;
}
void purchase(const StoreHandle &store, Evidence &e, Json &trace, const Json &prev, const Json &state) {
    Json &g = e.g;
    g["domain"] = "purchase";
    bool patch = prev.value("kind", "") == "price_basis" && !e.has("TOTAL") && !e.has("TARGET");
    if (patch) {
        auto &old = prev.at("graph");
        g["fields"] = old.at("fields");
        g["goals"] = old.at("goals");
        g["owner"] = old.at("owner");
        g["previous_turn"] = prev.at("revision");
        g["previous_mentions"] = old.at("mentions");
        g["previous_relations"] = old.at("relations");
        auto &f = g["fields"];
        auto &known = f.at(string("Q") + g.at("owner").get<string>());
        for (auto &role : {"OWNER", "ITEM"})
            if (e.has(role)) {
                auto name = e.field(e.one(role)).at("text").get<string>();
                auto base = f.at(string("I") + g.at("owner").get<string>()).at("text").get<string>();
                verify(base == name || base == name + "s", "contradiction",
                       "The correction refers to another item.");
            }
        if (e.has("QTY")) {
            auto q = e.field(e.one("QTY"));
            if (e.has("ITEM"))
                known = q;
            else
                verify(q.at("value") == known.at("value"), "contradiction",
                       "The quantity does not match.");
        }
        if (e.has("PRICE"))
            verify(e.has("OWNER") || e.has("ITEM") || e.has("LINE"), "language_gap",
                   "No item attached to the replacement price.");
        if (e.has("PRICE")) f["P"] = e.field(e.one("PRICE"));
        g["invalidated"] = {"known_line", "target_line", "target_unit"};
    } else {
        verify(e.roles["QTY"].size() == 2 && e.roles["ITEM"].size() == 2 && e.has("TARGET"),
               "language_gap", "Incomplete receipt quantities or target.");
        Id price = e.one("PRICE"), owner = e.one("OWNER"), total = e.one("TOTAL");
        verify(e.target(price, "price_of") == owner, "contradiction", "Price ownership conflict.");
        auto &fields = g["fields"];
        std::set<Id> assigned;
        for (unsigned i = 0; i < 2; i++) {
            Id q = e.roles["QTY"][i], item = e.target(q, "quantity_of");
            auto index = std::to_string(i);
            verify(e.node(item)["label"] == "ITEM" && assigned.insert(item).second, "contradiction",
                   "Inconsistent quantity ownership.");
            verify(e.node(q).at("sentence") == e.node(item).at("sentence") && q < item, "contradiction",
                   "Quantity and item are not in a single supported phrase.");
            for (Id middle = q + 1; middle < item; middle++)
                verify(e.node(middle)["label"] != "ITEM" && e.node(middle)["label"] != "QTY",
                       "contradiction", "A quantity crosses another item boundary.");
            fields["Q" + index] = e.field(q);
            fields["I" + index] = e.field(item);
        }
        fields["P"] = e.field(price);
        fields["T"] = e.field(total);
        fields["C"] = e.field(owner);
        fields["D"] = e.field(e.roles["TARGET"][0]);
        // Complete only missing co-reference edges. The verified reader joins
        // all possible item assignments without executing a receipt. It must
        // agree with every model-provided link, even if two answers coincide.
        if (!e.edges.count({owner, "refers_to"}) ||
            !e.edges.count({e.roles["TARGET"][0], "asks_about"})) {
            verify(!trace.value("reader_disabled", false), "language_gap", "Missing learned reference.");
            auto cap = purchase_capability(store.ptr, fields);
            verify(cap.at("status") == "ok", cap.at("status").get<string>(),
                   "No unique grounded item assignment.");
            for (bool known : {true, false}) {
                auto rel = known ? "refers_to" : "asks_about";
                auto from = known ? owner : e.roles["TARGET"][0];
                auto to = cap.at("binding")
                              .at("items")
                              .at(known ? "known" : "unknown")
                              .at("quantity")
                              .at("mention")
                              .get<Id>();
                if (e.edges.count({from, rel})) {
                    verify(e.target(from, rel) == to, "contradiction",
                           "Conflicting reference evidence.");
                    continue;
                }
                auto &a = e.node(from), &b = e.node(to);
                e.edges.emplace(std::make_pair(from, rel), to);
                g["relations"].push_back(
                    {{"from", from},
                     {"to", to},
                     {"label", rel},
                     {"turn", a["turn"]},
                     {"origin", cap.at("reader")},
                     {"confidence", 1.0},
                     {"spans", {{a.at("begin"), a.at("end")}, {b.at("begin"), b.at("end")}}}});
            }
        }
        Id known = e.target(owner, "refers_to"), unknown = e.target(e.roles["TARGET"][0], "asks_about");
        verify(known != unknown && assigned.count(known) && assigned.count(unknown), "contradiction",
               "One role cannot be both known and unknown.");
        for (auto target : e.roles["TARGET"])
            verify(e.target(target, "asks_about") == unknown, "contradiction",
                   "Different target entities.");
        g["owner"] = fields["I0"].at("mention") == known ? "0" : "1";
        std::set<string> goals;
        for (auto &n : g.at("mentions")) {
            string goal;
            if (n["label"] == "GOAL_UNIT") goal = "target_unit";
            if (n["label"] == "GOAL_LINE") goal = "target_line";
            if (!goal.empty() && goals.insert(goal).second) g["goals"].push_back(goal);
        }
        verify(!goals.empty(), "language_gap", "The requested output basis is not established.");
    }
    verify(!e.has("UNIT") || !e.has("LINE"), "contradiction", "Incompatible price bases.");
    if (!e.has("UNIT") && !e.has("LINE")) {
        verify(!patch, "language_gap", "Could not resolve the prior price question.");
        auto &f = g.at("fields");
        g["alternatives"] = {"unit", "line"};
        g["unresolved"] = {"price_of.basis"};
        trace["decision"] = "clarify";
        trace["reason"] = "Both unit and line interpretations remain possible.";
        trace["answer"] =
            "Was " + f.at("P").at("text").get<string>() + " the price per item or for all " +
            f.at("I" + g.at("owner").get<string>()).at("text").get<string>() + " together?";
        retain(store, trace, state, "price_basis");
    } else {
        g["basis"] = e.has("UNIT") ? "unit" : "line";
        g["basis_evidence"] = e.field(e.one(e.has("UNIT") ? "UNIT" : "LINE"));
    }
}

void positions(Evidence &e, const Json &prev) {
    auto &g = e.g;
    g["domain"] = "event_scope";
    g["goals"] = Json::array();
    for (auto &n : g.at("mentions"))
        if (n["label"] == "ASK1" || n["label"] == "ASK2") g["goals"].push_back(e.reading(n.at("id")));
    verify(!g["goals"].empty(), "language_gap", "Requested placing not identified.");
    if (!e.has("ACTOR") && !e.has("PLACE1") && !e.has("PLACE2") && prev.value("kind", "") == "event") {
        auto &old = prev.at("graph");
        g["facts"] = old.at("facts");
        g["previous_turn"] = prev.at("revision");
        g["previous_mentions"] = old.at("mentions");
        g["previous_relations"] = old.at("relations");
        return;
    }
    verify(e.roles["ACTOR"].size() == 2 && e.roles["PLACE1"].size() + e.roles["PLACE2"].size() == 2,
           "language_gap", "Both placements need an identified actor.");
    std::set<Id> evidence;
    for (Id actor : e.roles["ACTOR"]) {
        Id place = e.target(actor, "placed");
        const auto &a = e.node(actor), &p = e.node(place);
        verify((p["label"] == "PLACE1" || p["label"] == "PLACE2") && a["sentence"] == p["sentence"] &&
                   evidence.insert(place).second,
               "contradiction", "Inconsistent event references.");
        auto f = e.reading(place);
        f["actor"] = a.at("text");
        f["predicate"] = p.at("text");
        f["span"] = {a.at("begin"), a.at("end")};
        f["evidence_span"] = {std::min(a.at("begin"), p.at("begin")),
                              std::max(a.at("end"), p.at("end"))};
        f["sentence"] = p.at("sentence");
        g["facts"].push_back(f);
    }
}
} // namespace

Json semantic_request(const StoreHandle &store, const string &prompt, const Json &opts,
                      const Json *verified_labels) {
    const auto begin = std::chrono::steady_clock::now();
    const auto state = opts.value("turn_state", Json::object());
    int64_t turn = state.value("turn", int64_t{1});
    Json trace = {{"schema", "anpm.semantic.v1"},
                  {"mode", opts.value("semantic_mode", "off")},
                  {"turn", turn},
                  {"forwards", 0},
                  {"reader_disabled", opts.value("semantic_skip_fast", false)},
                  {"loads", 0},
                  {"decision", "unmatched"},
                  {"owned", false},
                  {"graph", {{"span_units", "UTF-8 bytes"}, {"turn", turn}}}};
    auto budget = [&] {
        verify(opts.value("semantic_work_limit", 64) > 0 &&
                   std::chrono::steady_clock::now() - begin <
                       std::chrono::milliseconds(
                           std::clamp(opts.value("semantic_timeout_ms", 250), 0, 5000)),
               "resource_limit", "Semantic operation budget expired.");
    };
    try {
        budget();
        if (!verified_labels && !opts.value("semantic_skip_fast", false) &&
            prompt.find('$') == string::npos) {
            char *raw = nullptr;
            auto rc = anpm_event_scope_serve(store.path.c_str(), prompt.c_str(), &raw);
            const auto *err = anpm_relations_last_error();
            if (rc < 0 || (rc == 0 && err && *err))
                throw Failure{"invalid_dependency", err ? err : "Reader failed."};
            if (raw) {
                std::unique_ptr<char, decltype(&anpm_relations_free)> owned(raw, anpm_relations_free);
                if (rc == 1) {
                    auto patch = Json::parse(raw);
                    auto &b = patch.at("bindings");
                    auto &g = trace["graph"];
                    g["domain"] = "event_scope";
                    g["facts"] = b.at("facts");
                    g["mentions"] = Json::array();
                    g["relations"] = Json::array();
                    std::vector<size_t> offsets;
                    for (size_t i = 0; i < prompt.size(); ++i)
                        if ((static_cast<unsigned char>(prompt[i]) & 0xc0) != 0x80) offsets.push_back(i);
                    offsets.push_back(prompt.size());
                    auto convert = [&](Json &span) {
                        auto a = span.at(0).get<size_t>(), b = span.at(1).get<size_t>();
                        verify(a < b && b < offsets.size(), "invalid_dependency",
                               "Invalid reader evidence.");
                        span = {offsets[a], offsets[b]};
                    };
                    for (auto &f : g["facts"]) {
                        convert(f["span"]);
                        convert(f["evidence_span"]);
                        for (auto &marker : f["markers"])
                            convert(marker["span"]);
                        f["turn"] = turn;
                        f["origin"] = b.at("reader_contract_id");
                        f["confidence"] = 1;
                        g["mentions"].push_back(f);
                    }
                    g["goals"] = Json::array({{{"rank", b.at("requested_rank")},
                                               {"basis", b.at("requested_basis")},
                                               {"scope", b.at("requested_scope")},
                                               {"turn", turn}}});
                    trace["model_id"] = "verified-reader";
                    trace["owned"] = true;
                    trace["fast_path"] = true;
                    trace["decision"] = "execute";
                    trace["answer"] = patch.at("answer");
                    trace["selected"] = {{"contract_id", b.at("graph_contract_id")},
                                         {"program", patch.at("program")}};
                    trace["outcomes"] = {b.at("outcome")};
                    b["span_units"] = "Unicode scalar indices";
                    trace["plan"]["steps"] = Json::array({b});
                    retain(store, trace, state, "event");
                    budget();
                    trace["elapsed_us"] = std::chrono::duration<double, std::micro>(
                                              std::chrono::steady_clock::now() - begin)
                                              .count();
                    return trace;
                }
            }
        }
        Json model;
        if (verified_labels)
            model = *verified_labels;
        else {
#ifdef ANPM_ENABLE_LSM
            const char *home = std::getenv("HOME"), *env = std::getenv("ANPM_SEMANTIC_MODEL");
            string path = opts.value("semantic_model", env ? string(env)
                                                           : string(home ? home : "") +
                                                                 "/.cache/anpm/semantic-v1/active.lsm");
            if (!opts.contains("semantic_model") && !env) {
                auto local = lsm::active_path(store.path.string());
                if (!local.empty()) path = local;
            }
            model = lsm::predict(path, prompt);
#else
            throw Failure{"backend_failure", "Semantic encoder disabled at build time."};
#endif
        }
        for (auto &k : {"model_id", "tokens", "forwards", "loads", "uncertain"})
            if (model.contains(k)) trace[k] = model.at(k);
        verify(model.at("status") == "ok", "resource_limit",
               "Input cannot be safely encoded within budget.");
        budget();
        auto prev = previous(store, state, model);
        Evidence e(trace["graph"], model, prompt, turn);
        bool correction = prev.value("kind", "") == "price_basis" &&
                          (e.has("UNIT") || e.has("LINE") || e.has("PRICE")) && !e.has("ACTOR");
        bool buy = correction || (e.has("TOTAL") && e.has("PRICE") && e.has("QTY"));
        bool event =
            (e.has("ASK1") || e.has("ASK2")) &&
            (e.has("ACTOR") || e.has("PLACE1") || e.has("PLACE2") || prev.value("kind", "") == "event");
        if (!prev.empty() && (correction || (event && !e.has("ACTOR"))))
            trace["requires_context"] = true;
        if (!prev.empty() && e.has("CANCEL")) {
            trace["owned"] = true;
            trace["answer"] = "Cancelled.";
            trace["decision"] = "cancel";
        }
#ifdef ANPM_ENABLE_LSM
        else if (learning::execute_learned(store,model,prompt,prev,trace,opts)) {
            if(trace["decision"]=="clarify") retain(store,trace,state,"quantity_slot");
        }
#endif
        else if (buy || event) {
            trace["owned"] = true;
            verify(!model.contains("uncertain") || model.at("uncertain").empty(), "language_gap",
                   "Uncertain language could change the requested relationship.");
            verify(!e.has("VETO") && !e.has("CANCEL"), "contradiction",
                   "Protected or conditional evidence.");
            verify(!buy || !event, "language_gap", "More than one event type needs binding.");
            if (buy) {
                purchase(store, e, trace, prev, state);
                if (trace.at("decision") != "clarify") execute_purchase(store, trace, opts);
            } else {
                positions(e, prev);
                execute_positions(store, trace, opts);
                if (!e.g.contains("previous_turn")) retain(store, trace, state, "event");
            }
        }
        budget();
    } catch (const Failure &f) {
        trace.erase("answer");
        trace.erase("context");
        if (f.decision == "invalid_dependency") trace["owned"] = true;
        trace["decision"] = f.decision;
        trace["reason"] = f.reason;
        trace["missing"] = {f.reason};
        if (f.decision == "resource_limit") trace["owned"] = true;
    } catch (const std::exception &ex) {
        trace.erase("answer");
        trace.erase("context");
        trace["decision"] = "backend_failure";
        trace["reason"] = ex.what();
    }
    trace["elapsed_us"] =
        std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - begin).count();
    return trace;
}
} // namespace anpm::semantic
