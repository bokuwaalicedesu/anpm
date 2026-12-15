#include "anpm/links.h"
#include "anpm/lsm.hpp"
#include "v2_quantities.hpp"
namespace anpm::learning {
using sem::verify;
bool execute_learned(const sem::StoreHandle &store, const J &model, const string &prompt,
                     const J &prev, J &trace, const J &opts) {
    std::set<string> proposed;
    for (auto &n : model.at("spans")) {
        string role = n.at("label");
        if (role.starts_with("FN_"))
            proposed.insert(role);
    }
    bool reply = prev.value("kind", "") == "quantity_slot";
    if (!reply && proposed.empty())
        return false;
    auto t = lsm::tokens(prompt);
    Measures m(t);
    auto &g = trace["graph"];
    bool naked = t.size() == 1 && Measures::positive(t.at(0)["text"]);
    if (reply && !m.pair() && (naked || (!m.invalid && m.times.size() == 1 && t.size() <= 3))) {
        trace["requires_context"] = true;
        g = prev.at("graph");
        g["previous_turn"] = prev.at("revision");
        g["reply"] = t;
        g["duration"] = naked ? Measures::positive(t.at(0)["text"]) : m.times.at(0).value;
        proposed = {g.at("relation").get<string>()};
    } else {
        reply = false;
        if (!m.pair() || proposed.empty())
            return false;
    }
    trace["owned"] = true;
    verify(proposed.size() == 1, "language_gap", "Multiple candidate relationships.");
    string tag = *proposed.begin();
    auto key = root_key(tag);
    auto rec = store.lookup(key);
    verify(rec.has_value(), "missing_capability", "Learned relation has no admitted arithmetic.");
    auto evidence = rec->at("provenance");
    auto code = rec->at("program").at(0).get<string>();
    auto cue = evidence.at("cue").get<string>(), head = evidence.at("head").get<string>(),
         unit = evidence.at("unit").get<string>();
    auto parallel = evidence.value("paired", J(nullptr));
    verify(evidence.at("source") == "verified-induction-v2" && evidence.at("trials").size() >= 3 &&
               key_id(evidence.at("trials")) == evidence.at("trial_digest").get<string>() &&
               tag == tag_for(code, cue, head, unit, parallel) &&
               rec->at("program") == J::array({code}),
           "invalid_dependency", "Arithmetic contract and evidence differ.");
    verify(!opts.value("semantic_disable_links", false) &&
               anpm_link_resolve(store.path.c_str(), key.dump().c_str(), "scale",
                                 scale_key().dump().c_str(), "rate_duration", "quantity") == 1,
           "invalid_dependency", "Required scaling dendrite is unavailable.");
    auto scale = store.lookup_execution(scale_key());
    verify(scale && scale->at("program") == scale_code(), "invalid_dependency",
           "Scaling operand implementation changed.");
    trace["selected"] = {
        {"contract_id", key_id(key)}, {"program", rec->at("program")}, {"contract", key}};
    if (!reply) {
        bool bound = false;
        for (const auto &n : model.at("spans")) {
            verify(n.at("label") != "VETO" && n.at("label") != "CANCEL", "contradiction",
                   "Protected utterance.");
            if (n.at("label") != J(tag))
                continue;
            for (size_t i = 0; i + 1 < t.size(); ++i) {
                if (t[i].at("begin") != n.at("begin"))
                    continue;
                if (!parallel.is_null()) {
                    verify(i < m.rates[0].i && m.times.size() == 1, "language_gap",
                           "Both qualifiers and a duration are required.");
                    auto j = m.rates[1].i - (m.rates[0].i - i);
                    auto context = parallel_context(m, i, j);
                    auto training = parallel;
                    training.erase("interventions");
                    verify(!context.is_null() && context == training &&
                               ((m.words[i] == cue && m.words[j] == head) ||
                                (m.words[i] == head && m.words[j] == cue)),
                           "language_gap", "The two qualified rate roles do not match.");
                    g["second_relation_span"] = {t[j]["begin"], t[j]["end"]};
                } else if (m.words[i] != cue || m.words[i + 1] != head)
                    continue;
                verify(i + 1 < m.rates.back().i, "language_gap",
                       "Relation does not govern the inputs.");
                verify(!bound, "contradiction", "Duplicate semantic evidence.");
                bound = true;
                g["relation_span"] = {n.at("begin"), t[i + (parallel.is_null() ? 1 : 0)].at("end")};
            }
        }
        verify(bound && unit == m.unit, "language_gap",
               "Unconfirmed relation or incompatible units.");
        // Reject incompatible measurement requests, incidental numbers, and absent
        // question evidence.
        bool requested = false;
        size_t counted = 0;
        size_t question = 0;
        for (size_t i = 0; i < t.size(); ++i)
            if (m.words[i] == ".")
                question = i + 1;
        for (auto &n : model.at("spans")) {
            if (n.at("label") == "RESULT_LENGTH" && n.at("question").get<bool>() &&
                question < t.size() &&
                n.at("begin").get<size_t>() >= t[question]["begin"].get<size_t>()) {
                verify(!requested, "contradiction", "Several measures requested.");
                requested = true;
                g["output_evidence"] = {n.at("begin"), n.at("end")};
            }
        }
        for (size_t i = 0; i < m.words.size(); ++i) {
            if (m.words[i] == "?")
                ++counted;
            if (auto d = Measures::distance(m.words[i]); !d.empty()) {
                verify(d == unit, "contradiction", "Mixed requested and input units.");
                if (!evidence.contains("goal") && i != m.rates[0].i + 1 && i != m.rates[1].i + 1)
                    requested = true;
            }
        }
        // A previously proved output cue is also usable outside the encoder's
        // lexical window.
        if (!requested && evidence.contains("goal")) {
            for (size_t i = question; i < t.size(); ++i)
                if (m.words[i] == evidence.at("goal").get<string>()) {
                    verify(!requested, "contradiction", "Repeated requested measure");
                    requested = true;
                    g["output_evidence"] = {t[i]["begin"], t[i]["end"]};
                    g["verified_goal"] = true;
                }
        }
        verify(counted == 1 && requested, "language_gap",
               "Expected one learned request for a length in compatible units.");
        g["domain"] = "derived_quantity";
        g["relation"] = tag;
        g["unit"] = unit;
        g["operands"] = {m.rates[0].value, m.rates[1].value};
        g["operand_evidence"] = J::array();
        for (auto &r : m.rates)
            g["operand_evidence"].push_back({t[r.i]["begin"], t[r.end]["end"]});
        if (m.times.empty()) {
            trace["decision"] = "clarify";
            trace["answer"] = "How many hours elapsed?";
            trace["reason"] = "The admitted operation needs a duration.";
            g["unresolved"] = {"duration"};
            return true;
        }
        g["duration"] = m.times.at(0).value;
        g["operand_evidence"].push_back({t[m.times[0].i]["begin"], t[m.times[0].end]["end"]});
    }
    verify(opts.value("semantic_work_limit", 64) >= 2, "resource_limit",
           "Two operations required.");
    int64_t a = g.at("operands").at(0), b = g.at("operands").at(1), duration = g.at("duration");
    verify(a > 0 && a <= 10000 && b > 0 && b <= 10000 && duration > 0 && duration <= 10000,
           "contradiction", "Quantity outside range.");
    auto rate = fold(code, a, b);
    auto answer = rate * duration;
    trace["plan"] = {
        {"steps",
         J::array({{{"operands", {a, b}}, {"opcode", code}, {"result", rate}},
                   {{"operands", {rate, duration}}, {"opcode", "000122"}, {"result", answer}}})},
        {"dendrite", {{"role", "scale"}, {"target", key_id(scale_key())}}}};
    trace["decision"] = "execute";
    trace["answer"] = std::to_string(answer) + " " + unit;
    g.erase("unresolved");
    return true;
}
} // namespace anpm::learning
