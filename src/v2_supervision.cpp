#include "anpm/links.h"
#include "anpm/lsm.hpp"
#include "v2_lessons.hpp"
#include "v2_quantities.hpp"
#include <cctype>
#include <optional>
#include <regex>
namespace anpm::learning {
using namespace std;
namespace {
struct Annotation {
    string p;
    J t;
    map<size_t, string> labels;
    explicit Annotation(string text) : p(move(text)), t(lsm::tokens(p)) {}
    void mark(size_t i, string label) {
        need(i < t.size() && labels.emplace(i, label).second,
             "Invalid or overlapping role " + label);
    }
    size_t locate(string token, size_t first = 0, size_t end = 9999) const {
        for (size_t i = first; i < min(end, t.size()); ++i)
            if (!labels.count(i) && word(i) == lower(token))
                return i;
        throw Bad("Word is absent or has ambiguous ownership: " + token);
    }
    string word(size_t i) const { return lower(t.at(i).at("text")); }
    J row(const Session &s) const {
        J spans = J::array();
        for (auto [i, label] : labels)
            spans.push_back({{"begin", t[i]["begin"]}, {"end", t[i]["end"]}, {"label", label}});
        return {
            {"prompt", p},
            {"split", "train"},
            {"proof", digest(J::array({s.observation.at("id"), s.teacher, s.proofs, p, spans}))},
            {"spans", spans}};
    }
    J replay(const sem::StoreHandle &store) const {
        J model = {{"threshold", 0.47},
                   {"model_id", "counterfactual-verifier"},
                   {"status", "ok"},
                   {"spans", J::array()},
                   {"relations", J::array()}};
        map<string, vector<int>> roles;
        int clause = 0;
        for (size_t i = 0; i < t.size(); ++i) {
            if (word(i) == "?" || word(i) == "." || word(i) == "!")
                ++clause;
            if (!labels.count(i))
                continue;
            auto node = t[i];
            node["sentence"] = clause;
            node["label"] = labels.at(i);
            node["confidence"] = 1.0;
            roles[labels.at(i)].push_back(model["spans"].size());
            model["spans"].push_back(node);
        }
        auto edge = [&](int a, int b, string role) {
            model["relations"].push_back(
                {{"from", a}, {"to", b}, {"label", role}, {"confidence", 1.0}});
        };
        if (roles["ACTOR"].size() == 2) {
            vector<int> places;
            for (auto k : {"PLACE1", "PLACE2"})
                for (int i : roles[k])
                    places.push_back(i);
            sort(places.begin(), places.end());
            need(places.size() == 2, "Incomplete ordinal proof");
            for (int i : {0, 1})
                edge(roles["ACTOR"][i], places[i], "placed");
        } else {
            need(roles["QTY"].size() == 2 && roles["ITEM"].size() == 2 &&
                     roles["PRICE"].size() == 1 && roles["OWNER"].size() == 1,
                 "Incomplete price evidence");
            for (int i : {0, 1})
                edge(roles["QTY"][i], roles["ITEM"][i], "quantity_of");
            edge(roles["PRICE"][0], roles["OWNER"][0], "price_of");
        }
        auto trace = sem::semantic_request(store, p, {{"semantic_mode", "assist"}}, &model);
        need(trace.value("decision", "") == "execute",
             "Binding did not independently execute: " + trace.value("reason", "missing plan"));
        return trace;
    }
    Annotation replace(map<size_t, string, greater<size_t>> edits) const {
        string out = p;
        for (auto [i, s] : edits) {
            size_t b = t.at(i).at("begin"), e = t.at(i).at("end");
            out.replace(b, e - b, s);
        }
        Annotation alt(out);
        need(alt.t.size() == t.size(), "Changed token boundaries");
        alt.labels = labels;
        return alt;
    }
};
string fold_plural(string s) {
    if (s.size() > 2 && s.back() == 's')
        s.pop_back();
    return s;
}
bool same_value(string text, string answer) {
    if (!answer.empty() && answer.front() == '$') {
        answer.erase(0, 1);
        if (!text.empty() && text.front() == '$')
            text.erase(0, 1);
        auto norm = [](string s) {
            if (s.find('.') != string::npos) {
                while (s.ends_with('0'))
                    s.pop_back();
                if (s.ends_with('.'))
                    s.pop_back();
            }
            return s;
        };
        return norm(text) == norm(answer);
    }
    return lower(text) == lower(answer);
}
string pick(Session &s, const string &role, const string &query, Annotation &a, size_t first,
            size_t end, vector<size_t> omit = {}) {
    string choices;
    for (size_t i = first; i < min(a.t.size(), end); ++i) {
        string x = a.t[i]["text"];
        if (a.labels.count(i) || find(omit.begin(), omit.end(), i) != omit.end() || x.empty() ||
            !isalpha((unsigned char)x[0]))
            continue;
        choices += (choices.empty() ? "" : " | ") + J(x).dump();
    }
    need(!choices.empty(), "No support for " + role);
    auto response = s.ask(role,
                          "Copy exactly ONE word from this passage. " + query + "\n" +
                              J(a.p).dump() + "\nOptions: " + choices,
                          "root ::= " + choices, 28);
    return response;
}
string checked_number(Session &s, const string &p) {
    auto x = s.ask("independent_solution",
                   "Solve the quoted math question independently. Give the final numeric "
                   "answer on "
                   "the last line as RESULT=number with no units or punctuation, or "
                   "RESULT=? if "
                   "the answer is not determined. Calculate carefully before answering.\n" +
                       J(p).dump(),
                   "", 620);
    smatch m;
    need(regex_search(x, m,
                      regex(R"((?:RESULT\s*=\s*|^)\$?([0-9]{1,11}(?:\.[0-9]{1,2})?)\s*[.*]*\s*$)",
                            regex::icase)),
         "No unique terminal numeric result");
    string r = m[1].str();
    if (r.find('.') != string::npos) {
        while (r.ends_with('0'))
            r.pop_back();
        if (r.ends_with('.'))
            r.pop_back();
    }
    return r;
}
void receipt(Annotation &a, const vector<string> &v, Session &s, const sem::StoreHandle &store,
             J &result) {
    need(v.size() == 12, "Incorrect receipt arity");
    auto first = a.p.find('.');
    need(first != string::npos, "Insufficient independent price evidence");
    vector<size_t> money, stops;
    for (size_t i = 0; i < a.t.size(); ++i) {
        auto x = a.word(i);
        if (x.starts_with('$'))
            money.push_back(i);
        if (x == "." || x == "?")
            stops.push_back(i);
    }
    need(money.size() == 2 && stops.size() == 3 && money[0] < stops[0] && money[1] > stops[0] &&
             money[1] < stops[1],
         "Unsupported price scope");
    auto total = money[0], price = money[1];
    a.mark(total, "TOTAL");
    a.mark(price, "PRICE");
    vector<string> items;
    for (int j : {2, 4}) {
        auto index = a.locate(v[j], 0, stops[0]);
        a.mark(index, "QTY");
        auto item = a.locate(v[j + 1], index + 1, min(index + 4, stops[0]));
        a.mark(item, "ITEM");
        items.push_back(fold_plural(a.word(item)));
    }
    auto noun = [&](size_t begin, size_t end) {
        vector<size_t> indices;
        for (size_t i = begin; i < end; ++i)
            if (find(items.begin(), items.end(), fold_plural(a.word(i))) != items.end())
                indices.push_back(i);
        need(indices.size() == 1, "Unresolved item reference");
        return indices[0];
    };
    auto owner = noun(stops[0] + 1, stops[1]);
    a.mark(owner, "OWNER");
    auto target = noun(stops[1] + 1, stops[2]);
    a.mark(target, "TARGET");
    auto unit = a.locate(pick(s, "basis",
                              "Which word explicitly says the given price is for "
                              "ONE individual item?",
                              a, stops[0] + 1, stops[1]),
                         stops[0] + 1, stops[1]);
    a.mark(unit, "UNIT");
    auto goal = a.locate(pick(s, "goal",
                              "Which word indicates whether the requested price is for one "
                              "individual or an aggregate of items?",
                              a, stops[1] + 1, stops[2]),
                         stops[1] + 1, stops[2]);
    a.mark(goal, v[11] == "line" ? "GOAL_LINE" : "GOAL_UNIT");
    need(owner < target && unit < max(owner, price) + 4 && goal > min(owner, price),
         "Detached unit or goal");
    need(fold_plural(a.word(owner)) != fold_plural(a.word(target)), "Ambiguous owners");
    auto run = a.replay(store);
    auto base = run.at("answer").get<string>();
    result["expected"] = base;
    need(same_value(checked_number(s, a.p), base), "Pinned price verification failed");
    // Change both money literals while holding the lexical ownership fixed.
    auto twice = [&](size_t i) {
        auto x = a.word(i);
        need(x.starts_with('$'), "Bad money");
        long long value = llround(stod(x.substr(1)) * 200);
        return "$" + to_string(value / 100) +
               (value % 100 ? "." + to_string(100 + value % 100).substr(1) : "");
    };
    auto alt = a.replace({{total, twice(total)}, {price, twice(price)}});
    auto changed = alt.replay(store);
    need(changed["answer"] != run["answer"] &&
             same_value(checked_number(s, alt.p), changed.at("answer")),
         "Changed amounts did not verify");
    result["contract_id"] = run.at("selected").at("contract_id");
    result["rows"] = J::array({a.row(s), alt.row(s)});
}
void rank(Annotation &a, const vector<string> &v, Session &s, const sem::StoreHandle &store,
          J &result) {
    need(v.size() == 9 && v[1] != v[4] && v[3] != v[6], "Conflicting actors or placings");
    auto q = a.locate(v[7]);
    a.mark(q, "ASK" + v[8]);
    auto a1 = a.locate(v[1]);
    a.mark(a1, "ACTOR");
    auto a2 = a.locate(v[4]);
    a.mark(a2, "ACTOR");
    auto cue =
        pick(s, "actor_placement",
             "Which word states the competitive placing achieved by " + v[1] + "?", a, a1 + 1, a2);
    a.mark(a.locate(cue, a1 + 1, a2), "PLACE" + v[3]);
    a.mark(a.locate(v[5], a2 + 1), "PLACE" + v[6]);
    auto run = a.replay(store);
    auto answer = run.at("answer").get<string>();
    result["expected"] = answer;
    // Independent question about the distinction between the two facts and goal.
    string check = s.ask("basis_check",
                         "Does this passage and question compare DIFFERENT scopes (a heat "
                         "versus a final) or "
                         "DIFFERENT evidence (official rank versus crossing)? A "
                         "hypothetical or ambiguous "
                         "result also disqualifies. Give X for any of these. Give OK only "
                         "for unconditional "
                         "facts and an ordinary question about the same standings.\n" +
                             J(a.p).dump(),
                         R"(root ::= "X" | "OK")", 8);
    need(check == "OK", "Unresolved scope or basis");
    auto check_actor = [&](const string &p) {
        auto x = s.ask("placing_verification",
                       "Work out the correct relative ordering in the quoted question "
                       "independently. State the answer at the end on its own line as "
                       "PERSON=name, "
                       "or PERSON=? if unknown. Do not include a period after the name.\n" +
                           J(p).dump(),
                       "", 512);
        smatch m;
        need(regex_search(x, m,
                          regex(R"((?:PERSON\s*=\s*|^)([A-Za-z]{1,36})[.*]*\s*$)", regex::icase)),
             "No unique terminal actor");
        return m[1].str();
    };
    need(check_actor(a.p) == answer &&
             s.observation.at("teacher_answer").get<string>().find(answer) != string::npos,
         "Winner or placing mismatch");
    auto alt = a.replace({{a1, v[4]}, {a2, v[1]}});
    auto swapped = alt.replay(store).at("answer").get<string>();
    need(answer != swapped && check_actor(alt.p) == swapped,
         "Placement did not follow the swapped actor");
    result["contract_id"] = run.at("selected").at("contract_id");
    result["rows"] = J::array({a.row(s), alt.row(s)});
}
void quantity(Annotation &a, const vector<string> &v, Session &s, J &result) {
    Measures m(a.t);
    need(m.pair() && m.times.size() == 1 && (v.size() == 3 || v.size() == 4) &&
             (Measures::distance(lower(v[2])) == m.unit || lower(v[2]) == m.unit),
         "Require two commensurate rates, duration and output unit");
    size_t cue = a.locate(v[1]);
    // Use the shortest local relation phrase that actually distinguishes the
    // arithmetic.
    for (size_t i = cue; i + 1 < m.words.size(); ++i)
        if (a.word(i) == lower(v[1]))
            cue = i;
    need(cue + 1 < m.words.size() && a.word(cue + 1).size() > 1, "Missing relation context");
    auto cue_word = a.word(cue), head = a.word(cue + 1);
    // A label taken solely from a question after the facts cannot establish
    // the relation between those facts. A shared cue must govern the inputs.
    need(cue < m.rates.back().i && cue + 1 < m.rates.back().i,
         "Proposed relation lies beyond both rate inputs");
    J parallel = nullptr;
    size_t second = 0;
    if (cue < m.rates[0].i) {
        second = m.rates[1].i - (m.rates[0].i - cue);
        parallel = parallel_context(m, cue, second);
    }
    if (!parallel.is_null()) {
        need(a.word(second) != cue_word, "Repeated qualifier requires another contrast");
        head = a.word(second);
    } else {
        need(v.size() != 4 || lower(v[3]) == cue_word, "Independent relation nominations disagree");
        // A shared modifier can govern different nouns in the same prompt.
        // Count the complete nominated relation, as the serving guard does.
        size_t occurrences = 0;
        for (size_t i = 0; i + 1 < m.words.size(); ++i)
            if (m.words[i] == cue_word && m.words[i + 1] == head)
                ++occurrences;
        need(occurrences == 1, "Repeated relation has ambiguous ownership");
    }
    J trials = J::array();
    vector<string> candidates = {"000120", "000123"};
    auto sample = [&](string p, int64_t x, int64_t y, int64_t d) {
        auto r = checked_number(s, p);
        need(!r.empty() && r.find_first_not_of("0123456789") == string::npos,
             "Counterexample lacked a unique result");
        erase_if(candidates, [&](auto &code) { return fold(code, x, y) * d != stoll(r); });
        need(!candidates.empty(), "Disagreement with both dimensionally valid programs");
        trials.push_back({{"values", {x, y, d}}, {"output", stoll(r)}, {"source", digest(p)}});
    };
    sample(a.p, m.rates[0].value, m.rates[1].value, m.times[0].value);
    sample(m.changed(a.p, a.t, 8, 3, 4), 8, 3, 4);
    sample(m.changed(a.p, a.t, 3, 9, 2), 3, 9, 2);
    need(candidates.size() == 1, "Examples do not distinguish the candidates");
    string code = candidates.front();
    J interventions = J::array();
    if (!parallel.is_null()) {
        auto x = m.rates[0].value, y = m.rates[1].value, d = m.times[0].value;
        need(code == "000120" && x != y, "Need a discriminating paired relation");
        auto change = [&](string l, string r, int64_t expected) {
            auto p = a.p;
            auto replace = [&](size_t i, const string &w) {
                size_t b = a.t[i]["begin"], e = a.t[i]["end"];
                p.replace(b, e - b, w);
            };
            replace(second, r);
            replace(cue, l);
            auto answer = checked_number(s, p);
            need(answer == to_string(expected), "Qualifier substitutions contradict the program");
            interventions.push_back({{"source", digest(p)}, {"output", expected}});
            if (l == r)
                result["must_abstain"].push_back(p);
            return p;
        };
        change(cue_word, cue_word, fold("000123", x, y) * d);
        change(head, head, fold("000123", x, y) * d);
        result["swapped"] = change(head, cue_word, fold(code, x, y) * d);
        parallel["interventions"] = interventions;
    }
    string tag = tag_for(code, cue_word, head, m.unit, parallel);
    // Require the grounded value in the original visible response too.
    auto number = to_string(trials[0]["output"].get<int64_t>());
    need(regex_search(s.observation.at("teacher_answer").get<string>(),
                      regex("(^|[^0-9.])" + number + "([^0-9]|$)")),
         "Source and challenges disagree");
    result["expected"] = number + " " + m.unit;
    size_t start = 0;
    for (size_t i = 0; i < a.t.size(); ++i)
        if (i + 1 < a.t.size() && a.word(i) == ".")
            start = i + 1;
    auto goal = lower(pick(s, "requested_measure",
                           "Which exact word in the final question specifies the requested result "
                           "of this calculation, the gap between the two positions? Prefer a "
                           "relational word rather than a unit, number or interrogative.",
                           a, start, a.t.size()));
    need(goal.size() > 2 && a.locate(goal, start) != cue, "Missing question relationship");
    auto add = [&](Annotation &sample, Measures &shape, size_t pivot) {
        size_t question = 0;
        for (size_t i = 0; i < sample.t.size(); ++i)
            if (sample.word(i) == ".")
                question = i + 1;
        if (find(shape.words.begin() + question, shape.words.end(), goal) == shape.words.end())
            return;
        sample.mark(sample.locate(goal, question), "RESULT_LENGTH");
        sample.mark(pivot, tag);
        sample.mark(shape.rates.at(0).i, "ARG0");
        sample.mark(shape.rates.at(1).i, "ARG1");
        if (!shape.times.empty())
            sample.mark(shape.times.at(0).i, "ARG2");
        auto row = sample.row(s);
        row["relations"] = J::array();
        result["rows"].push_back(row);
    };
    add(a, m, cue);
    if (!parallel.is_null()) {
        Annotation swapped(result.at("swapped"));
        Measures reverse(swapped.t);
        add(swapped, reverse, cue);
    }
    // Contrastive trial with an absent dimension. No answer is learned for an
    // empty slot.
    auto from = m.times[0].i, to = m.times[0].end;
    auto gap = a.p;
    size_t b = a.t[from]["begin"], e = a.t[to]["end"];
    if (from > 0 && (to + 1 < m.words.size()) &&
        (m.words[to + 1] == "," || m.words[to + 1] == "?") &&
        (from == 1 || m.words[from - 2] == "." || m.words[to + 1] == "?")) {
        --from;
        b = a.t[from]["begin"];
        if (to + 1 < m.words.size() && m.words[to + 1] == ",")
            e = a.t[++to]["end"];
    }
    gap.erase(b, e - b);
    Annotation blank(gap);
    Measures incomplete(blank.t);
    if (parallel.is_null() && incomplete.pair() && incomplete.times.empty())
        add(blank, incomplete, cue > to ? cue - (to - from + 1) : cue);
    std::set<string> seen = {a.p};
    for (auto &p : parallel.is_null() ? split(s.variations(a.p)) : vector<string>{}) {
        if (!seen.insert(p).second || s.spent >= 11)
            continue;
        Annotation alt(p);
        Measures shape(alt.t);
        if (!shape.pair() || shape.times.size() != 1 || shape.unit != m.unit)
            continue;
        for (size_t j = 0; j + 1 < shape.words.size(); ++j)
            if (shape.words[j] == cue_word && shape.words[j + 1] == head) {
                auto expected =
                    fold(code, shape.rates[0].value, shape.rates[1].value) * shape.times[0].value;
                if (checked_number(s, p) == to_string(expected))
                    add(alt, shape, j);
                break;
            }
    }
    J proof = {{"source", "verified-induction-v2"},
               {"trials", trials},
               {"trial_digest", key_id(trials)},
               {"goal", goal},
               {"grounding", v.size() == 4 ? "concordant" : "explicit"},
               {"cue", cue_word},
               {"head", head},
               {"unit", m.unit},
               {"receipts", s.proofs}};
    if (!parallel.is_null()) {
        proof["grounding"] = "paired-interventions";
        proof["paired"] = parallel;
    }
    result["candidate"] = {{"tag", tag}, {"code", code}, {"proof", proof}};
    result["contract_id"] = key_id(root_key(tag));
    result["gap"] = "procedure and link";
}
} // namespace
J acquire(Session &s, const sem::StoreHandle &store) {
    Annotation a(s.observation.at("prompt"));
    need(!a.t.empty(), "Empty question");
    auto v = split(s.annotate(a.p, s.observation.at("teacher_answer")));
    Measures shape(a.t);
    if (shape.pair() && shape.times.size() == 1 &&
        (v.size() != 3 || v.front() != "RATE" ||
         Measures::distance(lower(v.back())) != shape.unit)) {
        // A duration times a rate yields a length. Ask the teacher whether that
        // exact output is intended before accepting an implied unit from the
        // inputs.
        string check = s.ask("dimension_check",
                             "Is this asking for separation between two objects which start "
                             "together, at the "
                             "same time and location, moving at the given speeds for the same "
                             "duration? "
                             "Return YES only for a uniquely determined distance, otherwise NO.\n" +
                                 J(a.p).dump(),
                             R"(root ::= "YES" | "NO")", 8);
        need(check == "YES", "Unverified start, scope or requested dimension");
        auto cue = pick(s, "relative_motion",
                        "Which word determines whether their rates should be "
                        "combined or subtracted?",
                        a, 0, a.t.size());
        // The dimensional check recovers a missing output unit only. It
        // cannot replace the teacher's earlier relation nomination.
        need(v.size() == 3 && v[0] == "RATE", "Independent relation nominations disagree");
        v = {"RATE", v[1], shape.unit, cue};
    }
    need(!v.empty() && v[0] != "NONE", "No supported, grounded executable relation");
    J result = {{"gap", "language"}, {"subject", v[0]}, {"rows", J::array()}};
    if (v[0] == "RECEIPT")
        receipt(a, v, s, store, result);
    else if (v[0] == "RANK")
        rank(a, v, s, store, result);
    else if (v[0] == "RATE")
        quantity(a, v, s, result);
    else
        throw Bad("Missing verifier");
    need(!result.at("rows").empty(), "No supervised spans");
    return result;
}
} // namespace anpm::learning
