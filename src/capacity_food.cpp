#include "science_internal.hpp"

#include <sys/stat.h>

#include <algorithm>
#include <array>
#include <cstring>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <unordered_set>

namespace anpm::science_detail {

/* ============================================================================
 * 1. CAPACITY LESSON, FOLLOWUP & WORDING
 *    (moc_capacity_lesson.py, moc_capacity_followup.py, moc_capacity_wording.py)
 * ============================================================================ */

namespace capacity {

const std::map<std::string, int64_t> &unit_scales() {
    static const std::map<std::string, int64_t> m = {
        {"KB", 1000LL},
        {"MB", 1000000LL},
        {"GB", 1000000000LL},
        {"TB", 1000000000000LL},
        {"KiB", 1024LL},
        {"MiB", 1024LL * 1024LL},
        {"GiB", 1024LL * 1024LL * 1024LL},
        {"TiB", 1024LL * 1024LL * 1024LL * 1024LL}
    };
    return m;
}

const std::unordered_set<std::string> &digital_nouns() {
    static const std::unordered_set<std::string> s = {
        "ram", "memory", "physical memory", "system memory", "disk space", "storage space",
        "storage", "disk storage", "cache space", "buffer space", "available memory"
    };
    return s;
}

const std::unordered_set<std::string> &stop_nouns() {
    static const std::unordered_set<std::string> s = {
        "and", "or", "not", "but", "to", "than", "total", "need", "needs", "for", "extra"
    };
    return s;
}

const std::unordered_set<std::string> &count_resources() {
    static const std::unordered_set<std::string> s = {
        "seats", "chairs", "desks", "slots", "parking spaces", "lockers", "shelves",
        "rooms", "tickets", "berths", "storage bins"
    };
    return s;
}

const std::map<std::string, std::string> &canon_map() {
    static const std::map<std::string, std::string> m = {
        {"memory", "ram"}, {"system memory", "ram"}, {"physical memory", "ram"},
        {"disk storage", "disk space"}, {"storage space", "disk space"}
    };
    return m;
}

std::string canon_resource(const std::string &r) {
    auto it = canon_map().find(r);
    return it != canon_map().end() ? it->second : r;
}

const std::array<std::string, 3> kStates = {"SHORTAGE", "EXACT", "SPARE"};
const std::array<std::string, 4> kEffects = {"HELP", "HEADROOM", "UNNEEDED", "UNKNOWN"};
const std::array<std::string, 3> kSteps = {"read_capacity", "read_requirement", "compare_capacity"};

const std::map<std::string, std::string> &mechanisms_text() {
    static const std::map<std::string, std::string> m = {
        {"PAGING", "If memory pressure is causing paging, enough additional RAM can reduce paging. It cannot guarantee a speedup."},
        {"INSTALL", "Sufficient additional free space could allow the data to fit. Installation can also have other requirements."},
        {"ROOM", "Enough additional places could accommodate the unmet demand."},
        {"OTHER", "This comparison only establishes the stated capacity limit."}
    };
    return m;
}

std::pair<Rat, std::string> parse_amount(const std::string &num_str, const std::string &unit_raw) {
    Rat value = Rat::parse(num_str);
    if (unit_raw.empty()) {
        if (!value.is_int()) throw std::invalid_argument("Fractional count capacity");
        return {value, "count"};
    }
    if (unit_raw.back() != 'B' && !is_all_ascii_lower(unit_raw)) {
        throw std::invalid_argument("Bit and byte units are different");
    }
    std::string lu = ascii_lower(unit_raw);
    for (const auto &[canon_u, scale] : unit_scales()) {
        if (ascii_lower(canon_u) == lu) {
            return {value * Rat(scale), canon_u};
        }
    }
    throw std::invalid_argument("Unknown byte unit");
}

} // namespace capacity

std::string CapacityFrame::label() const {
    return resource == "ram" ? "RAM" : resource;
}

json CapacityFrame::contract() const {
    return json{
        {"domain", "capacity_comparison"},
        {"operation", "resource_fit"},
        {"resource", resource},
        {"dimension", unit == "count" ? "count" : "bytes"},
        {"policy", "role-contrast-v1"}
    };
}

std::string CapacityFrame::contract_id() const {
    return contract_id_cpp(contract());
}

int CapacityFrame::rank() const {
    return (capacity > demand ? 1 : 0) - (capacity < demand ? 1 : 0);
}

std::string CapacityFrame::show(const Rat &value) const {
    int64_t scale = 1;
    if (auto it = capacity::unit_scales().find(unit); it != capacity::unit_scales().end()) {
        scale = it->second;
    }
    std::string amount = (value / Rat(scale)).to_decimal_string(80);
    return amount + " " + (unit == "count" ? resource : unit);
}

std::optional<CapacityFrame> capacity_bind_prompt(const std::string &prompt) {
    using namespace capacity;
    if (prompt.empty() || prompt.size() > 1500) return std::nullopt;
    std::string collapsed = collapse_ws(prompt);

    // _question
    static const std::regex q_re(
        R"(^(.+)[\s,.;!?]+(?:(?:would|will|can|could|does|would it help to) (.+?) (?:help|be useful)|is (.+?) useful)\s*[?.!]*$)",
        std::regex::icase);
    std::smatch qm;
    if (!std::regex_match(collapsed, qm, q_re)) return std::nullopt;
    std::string body = qm[1].str();
    std::string req = ascii_lower(qm[2].matched ? qm[2].str() : qm[3].str());
    static const std::regex slot_re(
        R"(^(?:(?:adding|installing|getting) )?(?:more|extra|additional)(?: ([a-z][a-z -]*))?$|^(?:adding|installing) ([a-z][a-z -]*)$)");
    std::smatch sm;
    if (!std::regex_match(req, sm, slot_re)) return std::nullopt;
    std::string goal = sm[1].matched ? sm[1].str() : (sm[2].matched ? sm[2].str() : "");

    // Split body on \s+and\s+|[,;]\s*|(?<!\d)\.\s*|\.(?!\d)\s*
    std::string body_trim = rstrip_chars(body, " .,;!?");
    std::vector<std::string> clauses;
    {
        size_t st = 0;
        size_t i = 0;
        while (i < body_trim.size()) {
            char c = body_trim[i];
            if (c == ',' || c == ';') {
                clauses.push_back(trim_ws(body_trim.substr(st, i - st)));
                ++i;
                while (i < body_trim.size() && is_ascii_space_ch(body_trim[i])) ++i;
                st = i;
            } else if (c == '.') {
                bool prev_d = (i > 0 && is_ascii_digit_ch(body_trim[i - 1]));
                bool next_d = (i + 1 < body_trim.size() && is_ascii_digit_ch(body_trim[i + 1]));
                if (!prev_d || !next_d) {
                    clauses.push_back(trim_ws(body_trim.substr(st, i - st)));
                    ++i;
                    while (i < body_trim.size() && is_ascii_space_ch(body_trim[i])) ++i;
                    st = i;
                } else {
                    ++i;
                }
            } else if (is_ascii_space_ch(c)) {
                size_t j = i;
                while (j < body_trim.size() && is_ascii_space_ch(body_trim[j])) ++j;
                if (j + 3 < body_trim.size() && starts_with_icase(std::string_view(body_trim).substr(j), "and") &&
                    is_ascii_space_ch(body_trim[j + 3])) {
                    size_t k = j + 3;
                    while (k < body_trim.size() && is_ascii_space_ch(body_trim[k])) ++k;
                    clauses.push_back(trim_ws(body_trim.substr(st, i - st)));
                    st = k;
                    i = k;
                } else {
                    i = j;
                }
            } else {
                ++i;
            }
        }
        clauses.push_back(trim_ws(body_trim.substr(st)));
    }
    if (clauses.size() != 2) return std::nullopt;

    static const std::string kNum = R"((0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?)";
    static const std::string kAmt = R"(((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?)\s*([kmgt]i?b))";
    static const std::string kName = R"(([a-z][a-z-]*(?: [a-z][a-z-]*){0,2}?))";
    static const std::string kSubj = R"((?:there (?:is|are)|(?:i|we|it) (?:have|has)|(?:my |our |the )?(?:pc|computer|laptop|desktop|system|server|machine|venue) has))";

    static const std::vector<std::pair<std::regex, std::array<int, 3>>> kResPats = {
        {std::regex("^" + kSubj + " " + kAmt + R"( (?:of )?(?:(?:installed|available|usable) )?)" + kName + R"((?: installed| available)?$)", std::regex::icase), {1, 2, 3}},
        {std::regex(R"(^(?:my |the )?(?:installed|available|usable) )" + kName + R"((?: capacity)? (?:is|totals) )" + kAmt + "$", std::regex::icase), {2, 3, 1}},
        {std::regex(R"(^(?:my |the )?(?:machine|laptop|system|computer) (?:has|is equipped with) )" + kAmt + R"( (?:of )?)" + kName + "$", std::regex::icase), {1, 2, 3}}
    };
    static const std::vector<std::pair<std::regex, std::array<int, 3>>> kDemPats = {
        {std::regex(R"(^(?:my |its |the |our )?(?:total )?peak (?:working set|footprint)(?: for the workload)? (?:is|reaches) )" + kAmt + "$", std::regex::icase), {1, 2, 0}},
        {std::regex(R"(^(?:my |the |our )?(?:total |entire )?(?:workload|installation|install|job) (?:needs|requires|uses) )" + kAmt + R"((?: of )" + kName + R"()?(?: in total| total)?$)", std::regex::icase), {1, 2, 3}},
        {std::regex(R"(^(?:my |the |our |its )?(?:total|combined) (?:active |peak )?(?:memory usage|memory demand|working set) (?:peaks at|is|reaches) )" + kAmt + "$", std::regex::icase), {1, 2, 0}},
        {std::regex(R"(^(?:my |the |our |its )?(?:entire|combined) workload (?:peaks at|reaches) )" + kAmt + R"((?: of )" + kName + R"()?$)", std::regex::icase), {1, 2, 3}}
    };
    static const std::regex kCntSup("^" + kSubj + R"( ((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?) (?:available|usable) )" + kName + "$", std::regex::icase);
    static const std::regex kCntDem(R"(^(?:the |my |our )?(?:event|job|workload|group) (?:needs|requires) ((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?) )" + kName + R"((?: in total| total)?$)", std::regex::icase);
    static const std::regex kMemHint(R"(working set|peak footprint|memory usage|memory demand)", std::regex::icase);
    static const std::regex kAvailWord(R"(\b(?:available|usable)\b)", std::regex::icase);

    std::array<std::pair<std::string, std::string>, 2> orders = {
        std::make_pair(clauses[0], clauses[1]),
        std::make_pair(clauses[1], clauses[0])
    };
    for (const auto &[a, b] : orders) {
        std::string cap_num, cap_unit, cap_res;
        std::string need_num, need_unit, need_res;
        bool matched = false;
        std::smatch m1, m2;
        for (const auto &[re, grp] : kResPats) {
            if (std::regex_match(a, m1, re)) {
                cap_num = m1[grp[0]].str();
                cap_unit = m1[grp[1]].str();
                cap_res = m1[grp[2]].str();
                for (const auto &[dre, dgrp] : kDemPats) {
                    if (std::regex_match(b, m2, dre)) {
                        need_num = m2[dgrp[0]].str();
                        need_unit = m2[dgrp[1]].str();
                        if (dgrp[2] > 0 && m2[dgrp[2]].matched) need_res = m2[dgrp[2]].str();
                        matched = true;
                        break;
                    }
                }
                break;
            }
        }
        if (!matched) {
            if (std::regex_match(a, m1, kCntSup) && std::regex_match(b, m2, kCntDem)) {
                cap_num = m1[1].str();
                cap_res = m1[2].str();
                need_num = m2[1].str();
                need_res = m2[2].str();
                matched = true;
            }
        }
        if (!matched) continue;
        std::string raw = ascii_lower(cap_res);
        bool has_stop = false;
        for (const auto &w : split_ws(raw)) if (stop_nouns().count(w)) { has_stop = true; break; }
        bool allowed = !cap_unit.empty() ? digital_nouns().count(raw) > 0 : count_resources().count(raw) > 0;
        if (has_stop || !allowed) continue;
        std::string resource = canon_resource(raw);
        if (!need_res.empty() && canon_resource(ascii_lower(need_res)) != resource) continue;
        if (need_res.empty() && std::regex_search(b, kMemHint) && resource != "ram") continue;
        if (!goal.empty()) {
            std::string cg = canon_resource(goal);
            bool goal_ok = (cg == resource || cg == raw) ||
                           (goal == "space" && resource.size() >= 6 &&
                            resource.compare(resource.size() - 6, 6, " space") == 0);
            if (!goal_ok) continue;
        }
        try {
            auto [cap_v, unit] = parse_amount(cap_num, cap_unit);
            auto [dem_v, _du] = parse_amount(need_num, need_unit);
            bool nominal = (resource == "ram" && !std::regex_search(a, kAvailWord));
            return CapacityFrame{resource, cap_v, dem_v, unit, nominal ? "installed" : "available"};
        } catch (...) {
            return std::nullopt;
        }
    }
    return std::nullopt;
}

CapacityEvalResult capacity_evaluate_frame(const CapacityFrame &frame,
                                           const std::vector<std::string> &program) {
    using namespace capacity;
    if (program.size() != 5 || program[0] != kSteps[0] || program[1] != kSteps[1] || program[2] != kSteps[2]) {
        throw std::invalid_argument("Invalid learned capacity program");
    }
    static const std::regex eff_re(R"(^choose_effect_([0-2]{3})$)");
    std::smatch em;
    if (!std::regex_match(program[3], em, eff_re)) {
        throw std::invalid_argument("Invalid learned capacity program");
    }
    if (program[4].compare(0, 10, "mechanism_") != 0) {
        throw std::invalid_argument("Invalid learned capacity program");
    }
    std::string mech = ascii_upper(program[4].substr(10));
    if (!mechanisms_text().count(mech)) throw std::invalid_argument("Invalid learned capacity program");

    std::string codes = em[1].str();
    std::set<char> uniq(codes.begin(), codes.end());
    if (uniq.size() < 2 || codes[1] == '0' || codes[2] == '0' || codes[0] == '2') {
        throw std::invalid_argument("Capacity benefit contradicts the comparison guards");
    }
    int r_idx = frame.rank() + 1;
    std::string effect = kEffects[static_cast<size_t>(codes[r_idx] - '0')];
    std::string delta = frame.show((frame.capacity - frame.demand).abs_val());
    std::string res_lbl = frame.label();
    std::string relation = (r_idx == 0) ? ("The shortfall is " + delta + ".")
                         : (r_idx == 1) ? "The stated requirement fits exactly, with zero headroom."
                                        : ("There is " + delta + " of spare capacity.");
    std::string result = (effect == "HELP") ? ("Extra capacity could ease this constraint. " + mechanisms_text().at(mech))
                       : (effect == "HEADROOM") ? "Extra capacity provides a margin for a larger demand."
                                                : "For the stated demand, extra capacity is unnecessary.";
    std::string answer = capitalize_first(frame.basis) + " " + res_lbl + ": " +
                         frame.show(frame.capacity) + ". Total requirement: " +
                         frame.show(frame.demand) + ". " + relation + " " + result;
    if (frame.basis == "installed") {
        answer += " This comparison uses installed capacity. Hardware reservations can reduce usable RAM.";
    }
    return {kStates[static_cast<size_t>(r_idx)], delta, answer};
}

namespace capacity {

std::string probe_choice(const std::string &query, const std::vector<std::string> &labels,
                         const json &primary, std::set<std::string> &seen, json &receipts) {
    require_ram_headroom(10);
    json msgs = json::array({{{"role", "user"}, {"content", query}}});
    json row = teacher_request_complete(msgs, 128, std::nullopt, labels, "choice");
    auto issue = check_completion_issue(row);
    if (issue || seen.count(row.value("id", "")) ||
        row.value("teacher_provider", json()) != primary.value("teacher_provider", json()) ||
        row.value("teacher_adapter", json()) != primary.value("teacher_adapter", json())) {
        throw std::invalid_argument(issue.value_or("Expected a distinct probe from the same connected teacher"));
    }
    std::string val = ascii_upper(trim_ws(row.at("answer").get<std::string>()));
    if (std::find(labels.begin(), labels.end(), val) == labels.end()) {
        throw std::invalid_argument("Unrecognized teacher conclusion");
    }
    seen.insert(row.at("id").get<std::string>());
    receipts.push_back({
        {"prompt", query}, {"answer", val}, {"id", row.at("id")},
        {"prompt_positions", row.at("prompt_rows")}, {"decode_positions", row.at("decode_rows")}
    });
    return val;
}

std::string reasoned_choice(const std::string &query, const std::string &choices,
                            const json &primary, std::set<std::string> &seen, json &probes) {
    std::string prompt = query + " Explain the reasoning briefly. End with a separate line that contains only "
                         "FINAL=<letter>. Example format: FINAL=D. Decide the actual letter yourself.";
    require_ram_headroom(10);
    json msgs = json::array({{{"role", "user"}, {"content", prompt}}});
    json row = teacher_request_complete(msgs, 900, std::nullopt, {}, "text");
    auto issue = check_completion_issue(row);
    if (issue || seen.count(row.value("id", "")) ||
        row.value("teacher_adapter", json()) != primary.value("teacher_adapter", json()) ||
        row.value("teacher_provider", json()) != primary.value("teacher_provider", json())) {
        throw std::invalid_argument(issue.value_or("Invalid reasoned observation"));
    }
    std::string answer = trim_ws(row.at("answer").get<std::string>());
    static const std::regex tail_re(R"((?:^|\n)\s*[*`]*FINAL\s*=\s*([A-D])[*` .]*$)", std::regex::icase);
    std::smatch m;
    seen.insert(row.at("id").get<std::string>());
    probes.push_back({
        {"prompt", prompt}, {"answer", answer}, {"id", row.at("id")},
        {"prompt_positions", row.at("prompt_rows")}, {"decode_positions", row.at("decode_rows")}
    });
    if (!std::regex_search(answer, m, tail_re)) {
        throw std::invalid_argument("Reasoned teacher response has no unambiguous final choice");
    }
    std::string ch = ascii_upper(m[1].str());
    if (choices.find(ch[0]) == std::string::npos) {
        throw std::invalid_argument("Reasoned teacher response has no unambiguous final choice");
    }
    return ch;
}

std::vector<std::string> learn(const CapacityFrame &frame, const std::string &question,
                               const json &primary, json &probes) {
    if (auto iss = check_completion_issue(primary)) throw std::invalid_argument(*iss);
    std::set<std::string> seen{primary.at("id").get<std::string>()};
    std::vector<std::string> labels = {"HELP", "HEADROOM", "UNNEEDED", "UNKNOWN"};
    std::string prefix = "Could adding more " + frame.label() +
        " help the stated workload under unchanged demand? "
        "Decide only whether extra capacity helps with the stated requirement. "
        "Choose HELP if it can ease an existing constraint, HEADROOM if it fits exactly and expansion "
        "gives a margin for peaks, UNNEEDED if expansion is unnecessary, or UNKNOWN if the supplied "
        "facts do not establish benefit. Never promise a measured speedup. ";
    std::string src_q = prefix + "Classify the following answer. If it omits the conclusion or gives conflicting "
        "conclusions, choose UNKNOWN.\nQuestion: " + question + "\nAnswer: " +
        primary.at("answer").get<std::string>() + "\nWhich label is supported by the answer? Reply with one label.";
    std::string src_lbl = probe_choice(src_q, labels, primary, seen, probes);
    if (src_lbl == "UNKNOWN") {
        throw std::invalid_argument("The teacher's original answer did not support a capacity conclusion");
    }
    static const std::array<std::pair<int, int>, 6> kSamples = {{{37, 19}, {17, 28}, {21, 21}, {63, 63}, {51, 44}, {23, 32}}};
    static const std::map<std::string, std::string> kMapABCD = {
        {"A", "HELP"}, {"B", "UNNEEDED"}, {"C", "HEADROOM"}, {"D", "UNKNOWN"}
    };
    std::map<int, std::string> observed;
    for (int i = 0; i < 6; ++i) {
        auto [supply, dem] = kSamples[static_cast<size_t>(i)];
        int rank = (supply > dem ? 1 : 0) - (supply < dem ? 1 : 0);
        std::string u = (frame.unit == "count") ? frame.label() : ("GB of " + frame.label());
        std::string p0 = "Usable supply: " + std::to_string(supply) + " " + u + ".";
        std::string p1 = "Simultaneous total demand: " + std::to_string(dem) + " " + u + ".";
        int margin = supply - dem;
        std::string arith = (margin > 0) ? ("All demand fits with " + std::to_string(margin) + " units to spare.")
                          : (margin < 0) ? (std::to_string(-margin) + " units of the requirement cannot fit.")
                                         : "All demand fits exactly. There is zero headroom.";
        std::string query = "Would adding more " + frame.label() + " help this workload? " +
            (i < 3 ? (p0 + " " + p1) : (p1 + " " + p0)) + " " + arith +
            " The supply already accounts for reservations. "
            " Which reply best addresses the current capacity constraint? "
            "A: Extra capacity can satisfy unmet demand. B: The present capacity already has a spare margin. "
            "C: It would provide headroom for growth at the exact-fit boundary. D: The information is insufficient. "
            "Select the single best answer, A, B, C or D.";
        std::string ch = probe_choice(query, {"A", "B", "C", "D"}, primary, seen, probes);
        std::string lbl = kMapABCD.at(ch);
        auto inconsistent = [&](const std::string &v) {
            return v == "UNKNOWN" || (v == "HELP" && rank >= 0) || (v == "UNNEEDED" && rank < 0) ||
                   (i >= 3 && v != observed[rank]);
        };
        if (inconsistent(lbl)) {
            std::string corr = reasoned_choice(query, "ABCD", primary, seen, probes);
            lbl = kMapABCD.at(corr);
            if (inconsistent(lbl)) throw std::invalid_argument("Reasoned teacher could not confirm the capacity constraint");
        }
        if (i < 3) observed[rank] = lbl;
        else if (observed[rank] != lbl) {
            throw std::invalid_argument("Frozen benefit prediction failed on changed values and clause order");
        }
    }
    std::set<std::string> distinct;
    for (const auto &[_, v] : observed) distinct.insert(v);
    if (distinct.size() < 2) {
        throw std::invalid_argument("The proposed relationship did not distinguish a shortage from spare capacity");
    }
    if (observed[frame.rank()] != src_lbl) {
        std::string rq = "Original question: " + question + "\nTeacher's visible answer: " +
            primary.at("answer").get<std::string>() +
            "\nWhich statement does the answer actually support? A: More could relieve a current shortage. "
            "B: More only adds a reserve when current demand fits exactly. C: Extra capacity is unnecessary "
            "at this demand. D: The answer supplied no clear conclusion.";
        std::string rc = reasoned_choice(rq, "ABCD", primary, seen, probes);
        src_lbl = labels[static_cast<size_t>(rc[0] - 'A')];
        if (observed[frame.rank()] != src_lbl) {
            throw std::invalid_argument("Changed-input induction disagrees with the primary source");
        }
    }
    std::string mq = prefix + "Usable supply: 46 units of " + frame.label() +
        ". The workload's demand is unspecified. Which label is justified?";
    if (probe_choice(mq, labels, primary, seen, probes) != "UNKNOWN") {
        throw std::invalid_argument("Teacher assumed a missing requirement");
    }

    const std::array<std::string, 4> mechs = {"PAGING", "INSTALL", "ROOM", "OTHER"};
    static const std::map<std::string, std::string> kDesc = {
        {"PAGING", "Reduce swapping memory pages between physical RAM and storage."},
        {"INSTALL", "Provide enough free disk space to fit an installation."},
        {"ROOM", "Create enough physical places or slots to fit demand."},
        {"OTHER", "None of these mechanisms."}
    };
    std::array<std::string, 2> qs = {
        "Think about the resource named " + frame.label() + ". If demand exceeds its available capacity,"
        " what specifically can increasing that resource accomplish?",
        "A workload requires more " + frame.label() + " than the system has. Which mechanism explains the benefit"
        " from increasing " + frame.label() + "?"
    };
    std::array<std::array<std::string, 4>, 2> ch_order = {{
        {mechs[0], mechs[1], mechs[2], mechs[3]},
        {mechs[2], mechs[3], mechs[0], mechs[1]}
    }};
    auto mech_vote = [&](int idx, bool reasoned) {
        std::string q = qs[idx];
        const char letters[4] = {'A', 'B', 'C', 'D'};
        for (int k = 0; k < 4; ++k) {
            q += std::string(" ") + letters[k] + ". " + kDesc.at(ch_order[idx][k]);
        }
        q += " Reply with A, B, C or D.";
        std::string v = reasoned ? reasoned_choice(q, "ABCD", primary, seen, probes)
                                 : probe_choice(q, {"A", "B", "C", "D"}, primary, seen, probes);
        return ch_order[idx][static_cast<size_t>(v[0] - 'A')];
    };
    std::string first = mech_vote(0, false);
    std::string second = mech_vote(1, false);
    if (first != second) {
        first = mech_vote(0, true);
        second = mech_vote(1, true);
        if (first != second) throw std::invalid_argument("Changed scenario disagreed on the resource-specific mechanism");
    }
    if ((first == "ROOM" && frame.unit != "count") ||
        ((first == "PAGING" || first == "INSTALL") && frame.unit == "count")) {
        throw std::invalid_argument("The proposed mechanism contradicts the bound resource dimension");
    }
    std::string eff_code;
    for (int r : {-1, 0, 1}) {
        auto it = std::find(labels.begin(), labels.end(), observed[r]);
        eff_code += std::to_string(it - labels.begin());
    }
    return {kSteps[0], kSteps[1], kSteps[2], "choose_effect_" + eff_code, "mechanism_" + ascii_lower(first)};
}

/* --- Followup (moc_capacity_followup.py) --- */

struct Demand {
    std::string resource;
    std::string quantity;
    std::string basis;
    int source_turn = 0;
};

std::optional<Demand> observed_demand(const json &run, int turn) {
    if (!run.is_object()) return std::nullopt;
    if (run.contains("resource") && run.contains("quantity") && run.contains("basis")) {
        return Demand{run.at("resource").get<std::string>(), run.at("quantity").get<std::string>(),
                      run.at("basis").get<std::string>(), run.value("source_turn", turn)};
    }
    if (!run.contains("capacity_comparison") || !run["capacity_comparison"].is_object()) return std::nullopt;
    const auto &det = run["capacity_comparison"];
    std::string dec = run.contains("admission") && run["admission"].is_object()
                          ? run["admission"].value("decision", "") : "";
    if (dec != "hit" && dec != "admitted") return std::nullopt;
    std::string basis = det.value("basis", "");
    std::string res = det.value("result", "");
    if ((basis != "installed" && basis != "available") ||
        (res != "SHORTAGE" && res != "EXACT" && res != "SPARE")) {
        return std::nullopt;
    }
    return Demand{det.at("resource").get<std::string>(), det.at("demand").get<std::string>(),
                  basis, det.value("demand_source_turn", turn)};
}

std::optional<std::pair<CapacityFrame, int>> bind_followup(const std::string &prompt, const Demand &prev) {
    if (prompt.empty() || prompt.size() > 300) return std::nullopt;
    static const std::regex change_re(
        R"(^(?:if|suppose) (?:my |our |the )?([a-z]+(?: [a-z]+)?)(?: capacity)? (?:drops|falls|rises|increases|decreases|changes) to ((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?)\s*([kmgt]i?b)\s*[,;]?\s+what (?:would|will) happen\s*[?.!]?$)",
        std::regex::icase);
    std::string text = collapse_ws(prompt);
    std::smatch m;
    if (!std::regex_match(text, m, change_re)) return std::nullopt;
    std::string name = ascii_lower(m[1].str());
    if (name.size() > 9 && name.compare(name.size() - 9, 9, " capacity") == 0) {
        name.resize(name.size() - 9);
    }
    if (canon_resource(name) != prev.resource) return std::nullopt;
    static const std::regex amt_re(R"(^((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?)\s*([kmgt]i?b)$)", std::regex::icase);
    std::smatch dm;
    if (!std::regex_match(prev.quantity, dm, amt_re)) return std::nullopt;
    try {
        auto [cap, unit] = parse_amount(m[2].str(), m[3].str());
        auto [req, _u] = parse_amount(dm[1].str(), dm[2].str());
        if (!unit_scales().count(unit)) return std::nullopt;
        return std::make_pair(CapacityFrame{prev.resource, cap, req, unit, prev.basis}, prev.source_turn);
    } catch (...) {
        return std::nullopt;
    }
}

/* --- Wording (moc_capacity_wording.py) --- */

struct WordingMatch {
    size_t full_start = 0;
    size_t full_end = 0;
    size_t num_start = 0;
    size_t num_end = 0;
    std::string num_str;
    std::string unit_str;
};

struct WordingCandidate {
    std::string prompt;
    std::string shape;
    std::string resource;
    std::array<std::pair<Rat, std::string>, 2> amounts;
    std::array<std::pair<size_t, size_t>, 2> spans;
    bool nominal = false;

    CapacityFrame bound(bool capacity_first) const {
        const auto &sup = capacity_first ? amounts[0] : amounts[1];
        const auto &need = capacity_first ? amounts[1] : amounts[0];
        return CapacityFrame{resource, sup.first, need.first, sup.second, nominal ? "installed" : "available"};
    }

    json contract() const {
        return json{
            {"domain", "capacity_wording"},
            {"operation", "bind_role_order"},
            {"resource", resource},
            {"dimension", bound(true).contract()["dimension"]},
            {"shape", shape},
            {"policy", "two-slot-v1"}
        };
    }

    std::string changed(const std::string &first, const std::string &second) const {
        std::string text = prompt;
        text.replace(spans[1].first, spans[1].second - spans[1].first, second);
        text.replace(spans[0].first, spans[0].second - spans[0].first, first);
        return text;
    }
};

std::vector<WordingMatch> scan_measures(const std::string &exact) {
    // (?<![\w.])((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?)\s*([kmgt]i?b)(?![a-z0-9])
    static const std::regex re(R"(((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?)\s*([kmgt]i?b))", std::regex::icase);
    std::vector<WordingMatch> out;
    for (auto it = std::sregex_iterator(exact.begin(), exact.end(), re); it != std::sregex_iterator(); ++it) {
        size_t st = static_cast<size_t>(it->position());
        size_t en = st + static_cast<size_t>(it->length());
        if (st > 0 && (is_ascii_word_ch(exact[st - 1]) || exact[st - 1] == '.')) continue;
        if (en < exact.size() && is_ascii_alnum_ch(exact[en])) continue;
        size_t nst = static_cast<size_t>(it->position(1));
        size_t nen = nst + static_cast<size_t>(it->length(1));
        out.push_back({st, en, nst, nen, (*it)[1].str(), (*it)[2].str()});
    }
    return out;
}

std::vector<WordingMatch> scan_counts(const std::string &exact) {
    static const std::regex re(R"((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?)");
    std::vector<WordingMatch> out;
    for (auto it = std::sregex_iterator(exact.begin(), exact.end(), re); it != std::sregex_iterator(); ++it) {
        size_t st = static_cast<size_t>(it->position());
        size_t en = st + static_cast<size_t>(it->length());
        if (st > 0 && (is_ascii_word_ch(exact[st - 1]) || exact[st - 1] == '.')) continue;
        if (en < exact.size() && (is_ascii_word_ch(exact[en]) || exact[en] == '.')) continue;
        out.push_back({st, en, st, en, it->str(), ""});
    }
    return out;
}

std::optional<WordingCandidate> wording_candidate(const std::string &prompt) {
    int cp_len = utf8_cp_len(prompt);
    if (cp_len < 12 || cp_len > 500) return std::nullopt;
    static const std::regex exclude_re(
        R"(\b(?:if|unless|without|not|no|between|except|ignore|reply|imagine|hypothetically|)"
        R"(might|maybe|percent|possibly|one of|sometimes|probably|approx(?:imately)?|at least|)"
        R"(at most|up to|graphics|gpu|vram|cpu|disk or|per cent|unconfirmed|unspecified|)"
        R"(speedup|faster|clock speed|every|someone else|notebook price|price|dose)\b)"
        R"(|[<>=+%$/]|\b(?:but|or)\b|\b\d+\s*[-]\s*\d+\b)", std::regex::icase);
    std::string norm_dash = replace_all(prompt, "\xe2\x80\x93", "-");
    static const std::regex goal_re(
        R"((?:would|will|could|does|can|is)\s+[^?.!]{0,75}\b(?:adding|add|upgrade|upgrading|)"
        R"(extra|more|increasing|increase|larger|additional)\b[^?.!]{0,60}\b(?:help|useful|benefit|)"
        R"(make a difference|worthwhile|helpful)\b[^?.!]{0,20}\?*\s*$)", std::regex::icase);
    if (std::regex_search(norm_dash, exclude_re) || !std::regex_search(prompt, goal_re)) return std::nullopt;

    const std::string &exact = prompt;
    std::string lower = ascii_lower(exact);
    auto matches = scan_measures(exact);
    std::set<std::string> names;
    if (!matches.empty()) {
        for (const auto &r : digital_nouns()) {
            if (contains_phrase_icase(lower, r)) names.insert(canon_resource(r));
        }
        if (names.count("available memory")) {
            names.erase("available memory");
            names.insert("ram");
        }
    } else {
        for (const auto &r : count_resources()) {
            if (contains_phrase_icase(lower, r)) names.insert(r);
        }
        matches = scan_counts(exact);
    }
    static const std::regex num_re(R"((?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,6})?)");
    int num_cnt = static_cast<int>(std::distance(
        std::sregex_iterator(exact.begin(), exact.end(), num_re), std::sregex_iterator()));
    if (matches.size() != 2 || names.size() != 1 || num_cnt != 2) return std::nullopt;
    std::string resource = *names.begin();
    for (const auto &m : matches) {
        if (m.full_start > 0 && exact[m.full_start - 1] == '-') return std::nullopt;
        if (m.full_start >= 3 &&
            (exact.compare(m.full_start - 3, 3, "\xe2\x80\x93") == 0 ||
             exact.compare(m.full_start - 3, 3, "\xe2\x88\x92") == 0)) {
            return std::nullopt;
        }
    }
    std::array<std::pair<Rat, std::string>, 2> amounts;
    try {
        amounts[0] = parse_amount(matches[0].num_str, matches[0].unit_str);
        amounts[1] = parse_amount(matches[1].num_str, matches[1].unit_str);
    } catch (...) {
        return std::nullopt;
    }
    std::string pieces;
    size_t st = 0;
    for (const auto &m : matches) {
        pieces.append(ascii_lower(exact.substr(st, m.full_start - st)));
        pieces.append("@quantity");
        st = m.full_end;
    }
    pieces.append(ascii_lower(exact.substr(st)));
    std::string tmpl = collapse_ws(strip_chars(pieces, " \t\r\n?!"));
    static const std::regex unres_re(R"(\b(?:available|usable|unreserved)\b)", std::regex::icase);
    bool nominal = (resource == "ram" && !std::regex_search(lower, unres_re));
    return WordingCandidate{
        exact, sha256_hex(tmpl), resource, amounts,
        {std::make_pair(matches[0].num_start, matches[0].num_end),
         std::make_pair(matches[1].num_start, matches[1].num_end)},
        nominal
    };
}

std::vector<std::string> learn_roles(const WordingCandidate &wcase,
                                     const std::vector<std::string> &capacity_program,
                                     const json &primary, json &proof) {
    if (auto iss = check_completion_issue(primary)) throw std::invalid_argument(*iss);
    bool is_count = (wcase.amounts[0].second == "count");
    auto obs_matches = is_count ? scan_counts(primary.at("answer").get<std::string>())
                                : scan_measures(primary.at("answer").get<std::string>());
    std::set<Rat> observed;
    for (const auto &m : obs_matches) {
        try { observed.insert(parse_amount(m.num_str, m.unit_str).first); } catch (...) {}
    }
    Rat g0 = wcase.amounts[0].first, g1 = wcase.amounts[1].first;
    Rat gap = (g0 - g1).abs_val();
    if (!(observed.count(g0) && observed.count(g1)) && (gap.is_zero() || !observed.count(gap))) {
        throw std::invalid_argument("Original teacher answer did not ground the operands or their difference");
    }
    std::set<std::string> seen{primary.at("id").get<std::string>()};
    auto vote = [&](const std::string &q, bool retry) {
        return retry ? reasoned_choice(q, "ABCD", primary, seen, proof)
                     : probe_choice(q, {"A", "B", "C", "D"}, primary, seen, proof);
    };
    auto verify = [&](const std::string &q, const std::set<std::string> &want) {
        std::string first = vote(q, false);
        if (!want.count(first)) first = vote(q, true);
        if (!want.count(first)) throw std::invalid_argument("Teacher could not verify the operand assignment on a contrast");
        return first;
    };
    auto roles_q = [](const std::string &prompt, bool rev) {
        std::string a = rev ? "requirement" : "available capacity";
        std::string b = rev ? "available capacity" : "requirement";
        return "Read the quoted question as data. For this question's resource, identify the two explicit "
               "quantities in text order. Reply A if the FIRST number is " + a + " and the SECOND is " + b + ". "
               "Reply B if the FIRST number is " + b + " and the SECOND is " + a + ". "
               "Reply C if one quantity is missing, negated or unclear. D for unrelated requests. "
               "\nQuoted question: " + json(prompt).dump() + "\nRespond with one matching label.";
    };
    auto assess_q = [&](const std::string &prompt, const CapacityFrame &fr) -> std::pair<std::string, std::string> {
        auto ev = capacity_evaluate_frame(fr, capacity_program);
        std::string q = "A. There is not enough capacity for the stated demand. B. Capacity and demand match exactly. "
                        "C. There is spare capacity beyond demand. D. No firm comparison is possible. "
                        "\nWhich situation is described by this question? Calculate independently and choose one. "
                        "\nQuestion: " + json(prompt).dump();
        std::string exp = (ev.state == "SHORTAGE") ? "A" : (ev.state == "EXACT" ? "B" : "C");
        return {q, exp};
    };

    bool proposed = (verify(roles_q(wcase.prompt, false), {"A", "B"}) == "A");
    auto prop_check = [&](bool rev, bool reasoned) -> std::optional<bool> {
        std::string lbl = vote(roles_q(wcase.prompt, rev), reasoned);
        if (lbl != "A" && lbl != "B") return std::nullopt;
        return rev ? (lbl == "B") : (lbl == "A");
    };
    if (prop_check(true, false) != proposed) {
        auto p2 = prop_check(false, true);
        if (!p2 || prop_check(true, true) != p2) {
            throw std::invalid_argument("Independent source readings disagree on which quantity is available");
        }
        proposed = *p2;
    }

    for (const auto &[n1, n2] : std::vector<std::pair<std::string, std::string>>{{"7", "31"}, {"38", "13"}}) {
        std::string text;
        if (is_count) {
            text = wcase.changed(n1, n2);
        } else {
            auto ms = scan_measures(wcase.prompt);
            text = wcase.prompt;
            text.replace(ms[1].full_start, ms[1].full_end - ms[1].full_start, n2 + " GB");
            text.replace(ms[0].full_start, ms[0].full_end - ms[0].full_start, n1 + " GB");
        }
        auto nw = wording_candidate(text);
        if (!nw || nw->shape != wcase.shape) throw std::invalid_argument("Counterfactual lost its construction");
        verify(roles_q(text, true), {proposed ? "B" : "A"});
        auto [aq, aexp] = assess_q(text, nw->bound(proposed));
        verify(aq, {aexp});
    }
    std::string missing = wcase.changed("an unspecified amount of", "another unspecified amount of");
    verify(roles_q(missing, false), {"C"});
    verify(roles_q("Correction: neither of the figures in this hypothetical quotation applies to the real "
                   "system. The actual demand and available capacity are unknown. Quotation: " + wcase.prompt, false), {"C"});
    auto [sq, sexp] = assess_q(wcase.prompt, wcase.bound(proposed));
    verify(sq + "\nWhich comparison is actually supported by the original teacher's answer? "
           "Choose D if the answer never establishes it.\nAnswer: " + json(primary.at("answer")).dump(), {sexp});
    return {proposed ? "capacity_first" : "demand_first"};
}

std::pair<int, json> serve(const fs::path &store_dir, const std::string &prompt,
                           const std::optional<Demand> &prev_demand = std::nullopt) {
    std::optional<CapacityFrame> frame;
    std::optional<int> source_turn;
    if (prev_demand) {
        if (auto inh = bind_followup(prompt, *prev_demand)) {
            frame = inh->first;
            source_turn = inh->second;
        }
    }
    if (!frame) frame = capacity_bind_prompt(prompt);

    StoreHandle store(store_dir);
    json wording_trace;
    if (!frame) {
        auto wc = wording_candidate(prompt);
        if (!wc) return {0, json()};
        auto numeric = store.lookup_execution(wc->bound(true).contract());
        if (!numeric) return {0, json()};
        auto saved = store.lookup_execution(wc->contract());
        if (!saved) {
            return {0, json{
                {"variant", "capacity_wording"}, {"skill", "capacity_comparison"},
                {"accepted", false}, {"route", "miss"},
                {"capacity_wording", {{"source", wc->shape}, {"resource", wc->resource}, {"claim", "unknown"}}},
                {"admission", {{"decision", "miss"}, {"label", "Known resource has unfamiliar operand wording"},
                               {"status", "miss"}, {"contract", wc->contract()}}}
            }};
        }
        const auto &op = saved->at("program");
        if (op != json::array({"capacity_first"}) && op != json::array({"demand_first"})) return {0, json()};
        frame = wc->bound(op == json::array({"capacity_first"}));
        wording_trace = {
            {"claim", "verified"}, {"source", wc->shape}, {"program", op},
            {"contract_id", contract_id_cpp(wc->contract())}
        };
    }

    json detail = {
        {"resource", frame->resource},
        {"capacity", frame->show(frame->capacity)},
        {"demand", frame->show(frame->demand)},
        {"contract_id", frame->contract_id()},
        {"basis", frame->basis}
    };
    if (source_turn) detail["demand_source_turn"] = *source_turn;

    auto record = store.lookup_execution(frame->contract());
    if (!record) {
        std::string reason = "This resource has no verified capacity-to-benefit relationship.";
        json out = {
            {"variant", "capacity_comparison"}, {"skill", "capacity_comparison"},
            {"accepted", false}, {"route", "miss"}, {"capacity_comparison", detail},
            {"bindings", detail}, {"reason", reason},
            {"admission", {{"decision", "miss"}, {"status", "miss"},
                           {"reason", reason}, {"contract", frame->contract()}}}
        };
        if (!wording_trace.is_null()) out["capacity_wording"] = wording_trace;
        return {0, out};
    }
    try {
        std::vector<std::string> prog;
        for (const auto &p : record->at("program")) prog.push_back(p.get<std::string>());
        auto ev = capacity_evaluate_frame(*frame, prog);
        std::string codes = prog[3].substr(prog[3].size() - 3);
        detail["result"] = ev.state;
        detail["gap"] = ev.delta;
        detail["effect"] = kEffects[static_cast<size_t>(codes[static_cast<size_t>(frame->rank() + 1)] - '0')];
        detail["node_ids"] = json::array({0, 1, 2, 3, 4});
        json out = {
            {"accepted", true}, {"route", "moc"}, {"route_kind", "anpm_only"},
            {"execution_route", "ANPM only"}, {"variant", "capacity_comparison"},
            {"skill", "capacity_comparison"}, {"capacity_comparison", detail},
            {"bindings", detail}, {"program", record->at("program")}, {"answer", ev.answer},
            {"prompt_rows", 0}, {"decode_rows", 0},
            {"admission", {{"decision", "hit"}, {"label", "Use the verified capacity relationship"},
                           {"status", "ok"}, {"contract", frame->contract()},
                           {"resource", frame->resource}, {"result", ev.state}, {"gap", ev.delta}}}
        };
        if (!wording_trace.is_null()) out["capacity_wording"] = wording_trace;
        return {1, out};
    } catch (const std::exception &exc) {
        return {0, json{
            {"variant", "capacity_comparison"}, {"accepted", false}, {"route", "miss"},
            {"reason", exc.what()}, {"capacity_comparison", detail}
        }};
    }
}

} // namespace capacity

/* ============================================================================
 * 2. FOOD SCIENCE, WORDING & ROUTER FEEDBACK
 *    (moc_food_science.py, moc_food_wording.py, moc_food_router_feedback.py)
 * ============================================================================ */

namespace food {

const std::array<std::string, 3> kRoots = {"nutrition", "chemistry", "human anatomy"};
const std::array<std::string, 13> kNames = {
    "bread", "rice", "potatoes", "pasta", "milk", "yogurt", "cheese",
    "starch", "calcium", "simple sugars", "hydroxyapatite", "small intestine", "bones"
};
const std::array<std::string, 7> kFoods = {"bread", "rice", "potatoes", "pasta", "milk", "yogurt", "cheese"};
const std::array<std::string, 5> kRelations = {
    "supplies", "digests to", "constituent of", "absorbed in", "structural mineral in"
};
const std::array<int, 5> kRelationRoot = {0, 1, 1, 2, 2};
constexpr const char *kDomain = "food_science";
constexpr const char *kWordingDomain = "food_wording";
constexpr const char *kWordingVersion = "source-to-site-en-v1";
constexpr const char *kWordingBasis = "typed-educational-roles/source-to-site-en-v1";
constexpr const char *kFeedbackFamily = "food-lexical-roles.v2";

const json &curriculum_data() {
    static const json data = [] {
        fs::path p = repo_root_path() / "research" / "food-science" / "sources.json";
        bool found = false;
        Bytes b = read_file_bytes(p, found);
        if (found) return json::parse(b.begin(), b.end());
        return json::parse(R"({
          "version": 1,
          "sources": {
            "nhs-starch": {"title":"NHS \u00b7 Starchy foods and carbohydrates","url":"https://www.nhs.uk/live-well/eat-well/food-types/starchy-foods-and-carbohydrates/"},
            "niddk-digestion": {"title":"NIDDK \u00b7 Your digestive system and how it works","url":"https://www.niddk.nih.gov/health-information/digestive-diseases/digestive-system-how-it-works"},
            "ods-calcium": {"title":"NIH Office of Dietary Supplements \u00b7 Calcium","url":"https://ods.od.nih.gov/factsheets/Calcium-HealthProfessional/"}
          },
          "cards":[
            {"root":"nutrition","source":"nhs-starch","note":"Potatoes, rice, pasta and bread belong to the starchy foods group.","inputs":["bread","rice","potatoes","pasta"],"relation":"supplies","expected":"starch"},
            {"root":"nutrition","source":"ods-calcium","note":"Milk, cheese and yogurt are dietary sources rich in calcium.","inputs":["milk","yogurt","cheese"],"relation":"supplies","expected":"calcium"},
            {"root":"chemistry","source":"niddk-digestion","note":"Digestive enzymes break dietary starch, a carbohydrate, down into absorbable simple sugars.","inputs":["starch"],"relation":"digests to","expected":"simple sugars"},
            {"root":"chemistry","source":"ods-calcium","note":"Calcium and phosphate are constituents of the mineral hydroxyapatite.","inputs":["calcium"],"relation":"constituent of","expected":"hydroxyapatite"},
            {"root":"human anatomy","source":"niddk-digestion","note":"After digestion, simple sugars pass through the small intestinal lining into the bloodstream.","inputs":["simple sugars"],"relation":"absorbed in","expected":"small intestine"},
            {"root":"human anatomy","source":"ods-calcium","note":"Hydroxyapatite is a mineral embedded in the structure of bones and teeth.","inputs":["hydroxyapatite"],"relation":"structural mineral in","expected":"bones"}
          ]
        })");
    }();
    return data;
}

struct Citations {
    std::map<Digest, std::string> card_sources;
    json sources;
};

const Citations &citations_data() {
    static const Citations c = [] {
        Citations out;
        fs::path p = repo_root_path() / "research" / "food-science" / "citations.json";
        bool found = false;
        Bytes b = read_file_bytes(p, found);
        json raw = found ? json::parse(b.begin(), b.end()) : json::parse(R"({
          "sources": {
            "nhs-starch": {"title":"NHS \u00b7 Starchy foods and carbohydrates","url":"https://www.nhs.uk/live-well/eat-well/food-types/starchy-foods-and-carbohydrates/"},
            "niddk-digestion": {"title":"NIDDK \u00b7 Your digestive system and how it works","url":"https://www.niddk.nih.gov/health-information/digestive-diseases/digestive-system-how-it-works"},
            "ods-calcium": {"title":"NIH Office of Dietary Supplements \u00b7 Calcium","url":"https://ods.od.nih.gov/factsheets/Calcium-HealthProfessional/"}
          },
          "card_sources": {
            "28500946dc8f999be6d63135dd78c69c228c91b057877bb0678b1df520de364b": "nhs-starch",
            "f9c96055f8456b64870f1fd2cb638085b82dacd6eaab1173f81f32f1cecac5d6": "ods-calcium",
            "d0456ec8b83e6e0c43d192a36459727f86f5a83b0dab3129bedd439556c63a02": "niddk-digestion",
            "e02235a8519c0d428764e86316e6a65250ac0a9b893cb4df71b1d0c746a148d8": "ods-calcium",
            "d66888f928bac5df245f2bad24978845f8ce58bc544cc26f0c539c80f8307fc5": "niddk-digestion",
            "29cf5f976c5607d37f54bc6085cb061f7aba6f55948c7e4d80a563dd7463b8c5": "ods-calcium"
          }
        })");
        out.sources = raw.at("sources");
        for (auto it = raw.at("card_sources").begin(); it != raw.at("card_sources").end(); ++it) {
            Bytes kb;
            if (from_hex(it.key(), kb) && kb.size() == 32) {
                Digest d{};
                std::memcpy(d.data(), kb.data(), 32);
                out.card_sources[d] = it.value().get<std::string>();
            }
        }
        return out;
    }();
    return c;
}

Digest card_identity(const json &card) {
    std::string enc = canonical_json(json::array({kDomain, 1, card}));
    return sha256_bytes(enc.data(), enc.size());
}

std::string food_relation_name(int left, int op, int right) {
    return "food-v1/" + std::to_string(left) + "/" + std::to_string(op) + "/" + std::to_string(right);
}

fs::path pack_path(const fs::path &store_dir, int root) {
    return expand_and_resolve(store_dir.string()) / "food-science-v1" / (std::to_string(root) + ".bin");
}

struct PackedEdge {
    uint8_t a, op, b;
    Digest src;
    bool operator<(const PackedEdge &o) const {
        return std::tie(a, op, b, src) < std::tie(o.a, o.op, o.b, o.src);
    }
    bool operator==(const PackedEdge &o) const = default;
};

std::vector<PackedEdge> decode_afs1(const Bytes &raw) {
    if (raw.size() < 8 || std::memcmp(raw.data(), "AFS1", 4) != 0 || (raw.size() - 8) % 35 != 0) {
        throw std::invalid_argument("Invalid food pathway checkpoint");
    }
    uint32_t expected_crc = static_cast<uint32_t>(raw[raw.size() - 4]) |
                            (static_cast<uint32_t>(raw[raw.size() - 3]) << 8) |
                            (static_cast<uint32_t>(raw[raw.size() - 2]) << 16) |
                            (static_cast<uint32_t>(raw[raw.size() - 1]) << 24);
    if (crc32_calc(raw.data(), raw.size() - 4) != expected_crc) {
        throw std::invalid_argument("Invalid food pathway checkpoint");
    }
    std::vector<PackedEdge> out;
    size_t cnt = (raw.size() - 8) / 35;
    for (size_t i = 0; i < cnt; ++i) {
        const uint8_t *p = raw.data() + 4 + i * 35;
        if (p[0] >= kNames.size() || p[1] >= kRelations.size() || p[2] >= kNames.size()) {
            throw std::invalid_argument("Invalid food pathway operand");
        }
        PackedEdge pe{p[0], p[1], p[2], {}};
        std::memcpy(pe.src.data(), p + 3, 32);
        out.push_back(pe);
    }
    return out;
}

void save_edges(const fs::path &store_dir, int root, const std::vector<PackedEdge> &additions) {
    fs::path p = pack_path(store_dir, root);
    fs::path lk = p;
    lk.replace_extension(".lock");
    FileLock lock(lk, true);
    std::set<PackedEdge> rows;
    bool found = false;
    Bytes cur = read_file_bytes(p, found);
    if (found) {
        auto dec = decode_afs1(cur);
        rows.insert(dec.begin(), dec.end());
    }
    std::set<PackedEdge> revised = rows;
    revised.insert(additions.begin(), additions.end());
    if (rows != revised) {
        Bytes payload = {'A', 'F', 'S', '1'};
        for (const auto &r : revised) {
            payload.push_back(r.a);
            payload.push_back(r.op);
            payload.push_back(r.b);
            payload.insert(payload.end(), r.src.begin(), r.src.end());
        }
        publish_crc_bytes(p, payload);
    }
}

std::vector<json> load_edges(StoreHandle &store, int root) {
    fs::path p = pack_path(store.dir, root);
    struct stat st{};
    if (::stat(p.c_str(), &st) != 0) return {};
    int64_t mtime_ns = static_cast<int64_t>(st.st_mtim.tv_sec) * 1000000000LL + st.st_mtim.tv_nsec;
    std::string id_enc = canonical_json(json::array({p.string(), static_cast<uint64_t>(st.st_ino), mtime_ns, static_cast<int64_t>(st.st_size)}));
    Digest id = sha256_bytes(id_enc.data(), id_enc.size());
    std::string cat = std::string(kDomain) + "/" + std::to_string(root);
    Bytes raw;
    if (!store.aux_get(cat, id, raw)) {
        bool found = false;
        raw = read_file_bytes(p, found);
        if (!found) return {};
        store.aux_put(cat, id, raw, true);
    }
    const auto &cits = citations_data().card_sources;
    std::vector<json> edges;
    for (const auto &pe : decode_afs1(raw)) {
        auto cit_it = cits.find(pe.src);
        if (cit_it == cits.end() || kRelationRoot[pe.op] != root) continue;
        std::string src_hex = to_hex(pe.src.data(), 32);
        json proof = claims_status(store.dir, kDomain, food_relation_name(pe.a, pe.op, pe.b), src_hex);
        if (proof.value("active", false)) {
            edges.push_back({
                {"start", kNames[pe.a]}, {"relation", kRelations[pe.op]}, {"end", kNames[pe.b]},
                {"root", kRoots[static_cast<size_t>(root)]}, {"claim_id", proof.at("claim_id")},
                {"source_id", src_hex}, {"citation", cit_it->second}
            });
        }
    }
    return edges;
}

bool matches_term(const std::string &text, const std::string &term) {
    static const std::map<std::string, std::regex> kPats = {
        {"bones", std::regex(R"(\bbones?\b)", std::regex::icase)},
        {"potatoes", std::regex(R"(\bpotato(?:es)?\b)", std::regex::icase)},
        {"small intestine", std::regex(R"(\bsmall[- ]intestin(?:e|al)\b)", std::regex::icase)},
        {"simple sugars", std::regex(R"(\bsimple sugars?\b)", std::regex::icase)},
        {"starch", std::regex(R"(\bstarch(?:es|y)?\b)", std::regex::icase)},
        {"yogurt", std::regex(R"(\byogh?urt\b)", std::regex::icase)}
    };
    if (auto it = kPats.find(term); it != kPats.end()) return std::regex_search(text, it->second);
    return contains_phrase_icase(text, term);
}

struct FoodFrame {
    std::vector<std::string> foods;
    std::string endpoint;
    std::set<std::string> vocab;
};

std::optional<FoodFrame> bind_direct(const std::string &prompt) {
    if (prompt.empty() || prompt.size() > 400) return std::nullopt;
    std::string text = collapse_ws(rstrip_chars(trim_ws(ascii_lower(prompt)), "?.! "));
    if (starts_with_icase(text, "please ")) text = text.substr(7);
    text = std::regex_replace(text, std::regex(R"(\byoghurt\b)"), "yogurt");
    text = std::regex_replace(text, std::regex(R"(\bpotato\b)"), "potatoes");

    std::set<std::string> words;
    static const std::regex w_re("[a-z]+");
    for (auto it = std::sregex_iterator(text.begin(), text.end(), w_re); it != std::sregex_iterator(); ++it) {
        words.insert(it->str());
    }
    static const std::regex rev_re(
        R"(^(?:which|what) foods (?:supply|provide) (?:a|the) mineral (?:used|found) in bones(?:[?.] explain the chemical link)?$)");
    if (std::regex_match(text, rev_re)) {
        return FoodFrame{{}, "bones", words};
    }
    static const std::string kFoodRe = "(?:bread|rice|potatoes|pasta|milk|yogurt|cheese)";
    static const std::vector<std::pair<std::regex, std::string>> kPats = {
        {std::regex(R"(^(?:explain|describe|trace) (?:how|what happens to) (?:the |dietary )?(?:starch|carbohydrate) in )" + kFoodRe + R"( (?:is (?:digested|broken down) )?and (?:where|how) (?:its |the )?(?:products|sugars) are absorbed$)"), "small intestine"},
        {std::regex(R"(^after (?:eating|digesting) )" + kFoodRe + R"(,? what happens to its (?:starch|carbohydrate) and (?:which organ absorbs|where are) (?:the |its )?products(?: absorbed)?$)"), "small intestine"},
        {std::regex(R"(^where are (?:the )?products of (?:starch|carbohydrate) digestion absorbed after eating )" + kFoodRe + R"((?:[?.] trace the steps)?$)"), "small intestine"},
        {std::regex(R"(^(?:connect|link|trace) )" + kFoodRe + R"( to the organ (?:absorbing|that absorbs) its digested (?:carbohydrate|starch)$)"), "small intestine"},
        {std::regex(R"(^(?:explain|describe) (?:the )?digestion and absorption of (?:the )?(?:starch|carbohydrate) (?:in|from) )" + kFoodRe + "$"), "small intestine"},
        {std::regex(R"(^how does (?:the )?(?:dietary )?calcium (?:in|from) )" + kFoodRe + R"( (?:contribute to|support) (?:the )?(?:structure of bones|bone structure|bones)$)"), "bones"},
        {std::regex(R"(^(?:link|connect) )" + kFoodRe + R"( to (?:bone structure|bones) through (?:its|the) mineral and (?:the )?compound it forms$)"), "bones"},
        {std::regex(R"(^(?:which|what) mineral in )" + kFoodRe + R"( supports bones,? and in what (?:chemical )?form$)"), "bones"},
        {std::regex(R"(^(?:explain|describe) (?:the )?chemical link between (?:the )?calcium (?:in|from) )" + kFoodRe + R"( and bones$)"), "bones"}
    };
    for (const auto &[re, site] : kPats) {
        if (std::regex_match(text, re)) {
            std::vector<std::string> found;
            for (const auto &f : kFoods) if (words.count(f)) found.push_back(f);
            return FoodFrame{found, site, words};
        }
    }
    return std::nullopt;
}

/* --- Food Wording (moc_food_wording.py) --- */

const std::unordered_set<std::string> &common_words() {
    static const std::unordered_set<std::string> s = {
        "a","an","the","after","inside","across","along","as","at","by","for","from","in","into","of","on","through","during","to","with","go","goes",
        "and","happens","happen","how","why","which","what","where","does","do","is","are","it","its","their","them","these","they",
        "our","we","i","you","your","body","bodies","people","person","typical","normally","can","could","would","please",
        "explain","describe","outline","trace","follow","tell","show","walk","me","us","link","connect","relate","path","route",
        "food","foods","meal","eat","eating","eaten","consume","consumed","consumption","ingested","ingestion",
        "some","someone","somebody","ones","ordinary","typically","generally","includes","included","comes","come","becomes","part","parts","place","site","structure","connection","between",
        "nutrient","nutrients","dietary","found","present","provides","provide","supplied","supplies",
        "my","about","once","when","first","then","occurs","leads","plays","role","this","that","involved","involved's",
        "bowl","serving","slice","glass","piece","cup","plain","cooked","contains","containing","example"
    };
    return s;
}

const std::unordered_set<std::string> &digest_words() {
    static const std::unordered_set<std::string> s = {
        "starch","starchy","carbohydrate","carbohydrates","digestion","digestive","digest","digested","digestible","digesting",
        "break","breaks","broken","breaking","breakdown","down","split","splits","converted","converts","turn","turns","product","products",
        "sugar","sugars","glucose","simple","resulting","released","end","ends","up","uptake","absorb","absorbs","absorbed","absorbing",
        "absorption","taken","take","moves","enter","enters","reach","reaches","bloodstream","blood","lining","gut","intestine",
        "intestinal","small","organ","organs","system","tract","mostly","mainly","start","starts","next","process","processed","ultimately","pathway","nutrients","produced","generated","step","steps",
        "body's","bloodstream's","mouth","enzyme","enzymes","activity","chewed","chew"
    };
    return s;
}

const std::unordered_set<std::string> &bone_words() {
    static const std::unordered_set<std::string> s = {
        "calcium","mineral","minerals","mineralization","mineralisation","mineralized","mineralised","mineralizing",
        "mineralising","chemical","chemistry","compound","form","forms","composed","composition","component","incorporated","incorporation","become","becomes",
        "bone","bones","skeletal","skeleton","tissue","tissues","health","healthy","hard","hardness","strong","strength","strength's",
        "support","supports","supported","supporting","benefit","benefits","beneficial","contributes","contribute","contributing","helps","help","helping",
        "builds","build","building","maintain","maintains","maintaining","maintenance","formation","material","gives",
        "structural","structure","deposited","used","uses","normal","hardening","addition","body's","grow","growth"
    };
    return s;
}

bool valid_food_chars(std::string_view prompt) {
    // Allow only [A-Za-z\s,?.'’-]
    size_t i = 0;
    while (i < prompt.size()) {
        if (prompt.compare(i, 3, "\xe2\x80\x99") == 0) { i += 3; continue; }
        char c = prompt[i++];
        if (is_ascii_alpha_ch(c) || is_ascii_space_ch(c) ||
            c == ',' || c == '?' || c == '.' || c == '\'' || c == '-') continue;
        return false;
    }
    return true;
}

std::vector<std::pair<size_t, size_t>> scan_alpha_words(const std::string &text) {
    std::vector<std::pair<size_t, size_t>> out;
    size_t i = 0;
    while (i < text.size()) {
        if (is_ascii_alpha_ch(text[i])) {
            size_t j = i;
            while (j < text.size() && is_ascii_alpha_ch(text[j])) ++j;
            if (j + 1 < text.size() && text[j] == '\'' && is_ascii_alpha_ch(text[j + 1])) {
                ++j;
                while (j < text.size() && is_ascii_alpha_ch(text[j])) ++j;
            }
            out.emplace_back(i, j);
            i = j;
        } else ++i;
    }
    return out;
}

std::optional<std::pair<std::string, FoodFrame>> bind_wording(const std::string &prompt) {
    if (prompt.empty() || prompt.size() > 400 || !valid_food_chars(prompt)) return std::nullopt;
    std::string text = replace_all(normalize_smart_quotes(ascii_lower(prompt)), "yoghurt", "yogurt");
    text = std::regex_replace(text, std::regex(R"(\bpotato\b)"), "potatoes");
    std::set<std::string> vocab;
    for (auto [a, b] : scan_alpha_words(text)) vocab.insert(text.substr(a, b - a));
    std::vector<std::string> found;
    for (const auto &f : kFoods) if (vocab.count(f)) found.push_back(f);
    static const std::unordered_set<std::string> kQueryWords = {
        "which","what","where","how","explain","describe","trace","connect","follow","show","why","tell","walk","outline"
    };
    bool has_qw = false;
    for (const auto &w : vocab) if (kQueryWords.count(w)) { has_qw = true; break; }
    if (found.size() != 1 || !has_qw) return std::nullopt;
    std::string name = found[0];
    if (vocab.count("my") && !vocab.count("body")) return std::nullopt;
    std::string rtr = rstrip_chars(text, " ?. ");
    if (rtr.find('?') != std::string::npos) return std::nullopt;

    auto any_in = [&](const std::initializer_list<const char *> &xs) {
        for (const char *x : xs) if (vocab.count(x)) return true;
        return false;
    };
    auto subset_of = [&](const std::unordered_set<std::string> &extra) {
        for (const auto &w : vocab) {
            if (w != name && !common_words().count(w) && !extra.count(w)) return false;
        }
        return true;
    };

    std::string label;
    if (subset_of(digest_words()) && any_in({"starch","starchy","carbohydrate","carbohydrates","sugar","sugars","glucose"})) {
        if (!any_in({"absorbed","absorbs","absorb","absorbing","absorption","uptake"})) return std::nullopt;
        if (std::regex_search(text, std::regex(R"(\b)" + name + R"(\s+(?:can\s+|does\s+)?absorb)")) ||
            std::regex_search(text, std::regex(R"(\b(?:into|to|through|by) (?:the )?)" + name + R"(\b)")) ||
            std::regex_search(text, std::regex(R"(\b(?:starch|sugars?|glucose|carbohydrates?)\s+(?:(?:can|does|do|themselves)\s+)?absorb(?:s)?\b)")) ||
            std::regex_search(text, std::regex(R"(\b(?:small intestine|gut)\b.*\b(?:provide|produce|supply))"))) {
            return std::nullopt;
        }
        label = "DIGESTION";
    } else if (subset_of(bone_words()) && any_in({"bone","bones","skeletal","skeleton"})) {
        if (!any_in({"calcium","mineral","minerals","nutrient","nutrients"}) ||
            !any_in({"support","supports","help","helps","benefit","benefits","beneficial","contributes","contribute",
                     "maintain","maintains","build","building","formation","mineralization","mineralisation",
                     "structure","structural","connect","link","hardness"})) {
            return std::nullopt;
        }
        if (std::regex_search(text, std::regex(R"(\b(?:bones?|skeleton)\b(?: \w+){0,2} (?:suppl\w*|provid\w*|build\w*|form\w*|produc\w*|contain\w*|support(?:s)?|strengthen\w*|maintain\w*|giv\w*)\b.*\b)" + name + R"(\b)")) ||
            std::regex_search(text, std::regex(R"(\b(?:in|from|into) (?:the )?bones?\b.*\b)" + name + R"(\b)")) ||
            std::regex_search(text, std::regex(R"(\b(?:into|to) (?:the )?)" + name + R"(\b)"))) {
            return std::nullopt;
        }
        label = "BONE";
    } else {
        return std::nullopt;
    }

    static const std::regex extra_re(R"(\band\s+(?:(?:then|also)\s+)*(what|which|who|where|when|how|why|explain|describe|tell|show|trace|outline)\b)");
    int extra_cnt = static_cast<int>(std::distance(
        std::sregex_iterator(text.begin(), text.end(), extra_re), std::sregex_iterator()));
    if (extra_cnt > 0) {
        static const std::regex paired_re(R"(\band\s+(?:(?:then|also)\s+)*(?:where\b|which organ\b)[^?!.]*\babsorb\w*\b)");
        if (!(label == "DIGESTION" && extra_cnt == 1 && std::regex_search(text, paired_re))) {
            return std::nullopt;
        }
    }
    return std::make_pair(label, FoodFrame{{name}, label == "DIGESTION" ? "small intestine" : "bones", vocab});
}

std::string wording_question(const std::string &prompt) {
    return "Classify the requested RESULT. Read the entire question. "
           "QUANTITY means the user asks for a number or quantity (for example, grams), regardless of topic. "
           "REVERSED means the organ makes the food or the food absorbs from the organ. "
           "DIGESTION means explaining dietary starch breakdown and where humans absorb the sugars. "
           "BONE means explaining how dietary calcium supports bone structure. "
           "OTHER means any different purpose, clinical claim or additional goal. "
           "First decide whether the requested answer is a number. Then check the direction.\nQuestion: " + prompt +
           "\nWhich result is requested? Choose QUANTITY, REVERSED, DIGESTION, BONE, or OTHER.";
}

json wording_status(const fs::path &store_dir, const std::string &label) {
    return claims_status(store_dir, kWordingDomain, std::string(kWordingVersion) + "/" + label, kWordingBasis);
}

using FoodPath = std::array<json, 3>;

std::vector<FoodPath> paths_for(StoreHandle &store, const FoodFrame &frame) {
    auto r0 = load_edges(store, 0);
    auto r1 = load_edges(store, 1);
    auto r2 = load_edges(store, 2);
    std::vector<FoodPath> out;
    for (const auto &n : r0) {
        std::string n_start = n.at("start").get<std::string>();
        if (!frame.foods.empty() && std::find(frame.foods.begin(), frame.foods.end(), n_start) == frame.foods.end()) continue;
        for (const auto &c : r1) {
            if (n.at("end") != c.at("start")) continue;
            for (const auto &a : r2) {
                if (c.at("end") == a.at("start") && a.at("end").get<std::string>() == frame.endpoint) {
                    std::set<std::string> ops{n.at("end").get<std::string>(), c.at("end").get<std::string>()};
                    bool ok = true;
                    for (const char *term : {"starch", "calcium", "hydroxyapatite"}) {
                        if (frame.vocab.count(term) && !ops.count(term)) { ok = false; break; }
                    }
                    if (ok) out.push_back({n, c, a});
                }
            }
        }
    }
    return out;
}

std::string render_clause(const json &edge) {
    std::string start = edge.at("start").get<std::string>();
    std::string rel = edge.at("relation").get<std::string>();
    std::string obj = edge.at("end").get<std::string>();
    std::string subj = capitalize_first(start);
    if (rel == "supplies") {
        std::string verb = (start == "potatoes" || start.find(" and ") != std::string::npos) ? "provide" : "provides";
        return subj + " " + verb + " dietary " + obj + ".";
    }
    if (rel == "digests to") return "Digestive enzymes break down " + start + " into " + obj + ".";
    if (rel == "constituent of") return subj + " is a constituent of " + obj + ".";
    if (rel == "absorbed in") return subj + " can enter the bloodstream through the lining of the " + obj + ".";
    if (rel == "structural mineral in") return subj + " helps give " + obj + " their hard mineral structure.";
    return "";
}

std::string render_paths(const std::vector<FoodPath> &paths) {
    std::vector<std::string> food_names;
    for (const auto &p : paths) food_names.push_back(p[0].at("start").get<std::string>());
    std::sort(food_names.begin(), food_names.end());
    std::string subject;
    if (food_names.size() > 1) {
        std::vector<std::string> init(food_names.begin(), food_names.end() - 1);
        subject = join_vec(init, ", ") + " and " + food_names.back();
    } else {
        subject = food_names[0];
    }
    json first = paths[0][0];
    first["start"] = subject;
    return render_clause(first) + " " + render_clause(paths[0][1]) + " " + render_clause(paths[0][2]);
}

/* --- Food Router Feedback (moc_food_router_feedback.py) --- */

struct FeedbackCand {
    std::string label;
    FoodFrame frame;
    std::map<std::string, std::string> edits;
};

std::optional<std::string> feedback_slot(const std::vector<std::string> &words, size_t i) {
    std::string prev = i > 0 ? words[i - 1] : "";
    auto is_food = [](const std::string &w) {
        return std::find(kFoods.begin(), kFoods.end(), w) != kFoods.end();
    };
    if (prev == "i" || prev == "we" || prev == "you" || prev == "people" || prev == "they") {
        if (i + 1 < words.size()) {
            const std::string &t0 = words[i + 1];
            if (is_food(t0)) return "EAT";
            if ((t0 == "some" || t0 == "the" || t0 == "plain" || t0 == "cooked") &&
                i + 2 < words.size() && is_food(words[i + 2])) {
                return "EAT";
            }
        }
    }
    if (i + 1 < words.size() && words[i + 1] == "absorbed" &&
        (prev == "sugar" || prev == "sugars" || prev == "glucose" || prev == "products" || prev == "they")) {
        return "PASSIVE";
    }
    if (is_food(prev) && i + 2 < words.size() && words[i + 1] == "in" &&
        (words[i + 2] == "building" || words[i + 2] == "maintaining" || words[i + 2] == "supporting" ||
         words[i + 2] == "forming" || words[i + 2] == "strengthening")) {
        bool has_ca = false, has_role = false;
        for (size_t k = 0; k < i; ++k) {
            if (words[k] == "calcium") has_ca = true;
            if (words[k] == "role" || words[k] == "part") has_role = true;
        }
        if (has_ca && has_role) return "CONTRIBUTE";
    }
    return std::nullopt;
}

std::optional<FeedbackCand> feedback_candidate(const std::string &prompt) {
    if (prompt.empty() || prompt.size() > 400 || !valid_food_chars(prompt)) return std::nullopt;
    std::string text = replace_all(normalize_smart_quotes(ascii_lower(prompt)), "yoghurt", "yogurt");
    text = std::regex_replace(text, std::regex(R"(\bpotato\b)"), "potatoes");
    auto spans = scan_alpha_words(text);
    std::vector<std::string> words;
    words.reserve(spans.size());
    std::set<std::string> food_found;
    for (auto [a, b] : spans) {
        std::string w = text.substr(a, b - a);
        if (std::find(kFoods.begin(), kFoods.end(), w) != kFoods.end()) food_found.insert(w);
        words.push_back(std::move(w));
    }
    if (food_found.size() != 1 || words.size() > 55) return std::nullopt;

    auto is_known = [](const std::string &w) {
        return common_words().count(w) || digest_words().count(w) || bone_words().count(w) ||
               std::find(kFoods.begin(), kFoods.end(), w) != kFoods.end();
    };
    static const std::map<std::string, std::string> kRoleWord = {
        {"EAT", "eat"}, {"PASSIVE", "are"}, {"CONTRIBUTE", "contribute"}
    };
    std::map<std::string, std::string> edits;
    std::vector<std::pair<std::pair<size_t, size_t>, std::string>> positions;
    for (size_t i = 0; i < words.size(); ++i) {
        if (is_known(words[i])) continue;
        auto role = feedback_slot(words, i);
        if (!role) return std::nullopt;
        if (auto it = edits.find(words[i]); it != edits.end() && it->second != *role) return std::nullopt;
        edits[words[i]] = *role;
        positions.push_back({spans[i], kRoleWord.at(*role)});
    }
    if (edits.empty() || edits.size() > 3) return std::nullopt;
    std::string normalized = text;
    for (auto it = positions.rbegin(); it != positions.rend(); ++it) {
        normalized.replace(it->first.first, it->first.second - it->first.first, it->second);
    }
    auto bound = bind_wording(normalized);
    if (!bound) return std::nullopt;
    return FeedbackCand{bound->first, bound->second, std::move(edits)};
}

std::string feedback_key(const std::string &label, const std::string &word, const std::string &role) {
    return sha256_hex(std::string(kFeedbackFamily) + "/" + label + "/" + word + "/" + role);
}

bool answer_supports(const std::string &text, const std::string &label) {
    std::string nut = (label == "DIGESTION") ? "starch" : "calcium";
    if (!matches_term(text, nut)) return false;
    std::string lc = normalize_smart_quotes(ascii_lower(text));
    static const std::regex neg_re(R"(\b(?:not|never|no|without|cannot|unrelated|prevent|prevents|weaken|weakens)\b|n't\b)");
    static const std::regex dig1(R"(\b(?:sugars?|glucose|monosaccharides?)\b)");
    static const std::regex dig2(R"(\b(?:absorb(?:ed|s|ing)|absorption)\b.{0,31}\bsmall[- ]intestin(?:e|al)\b|\bsmall intestine\b.{0,28}\babsorbs?\b)");
    static const std::regex bone_re(R"(\b(?:build|maintain|support|strengthen|harden|mineraliz)\w*\b.{0,60}\b(?:bones?|skelet\w*)\b|\b(?:bones?|skelet\w*)\b.{0,50}\b(?:strength|structure|mineralization)\b)");
    size_t st = 0;
    for (size_t i = 0; i <= lc.size(); ++i) {
        if (i == lc.size() || lc[i] == '.' || lc[i] == '!' || lc[i] == '?' || lc[i] == '\n') {
            std::string cl = lc.substr(st, i - st);
            st = i + 1;
            if (std::regex_search(cl, neg_re)) continue;
            if (label == "DIGESTION") {
                if (std::regex_search(cl, dig1) && std::regex_search(cl, dig2)) return true;
            } else {
                if (matches_term(cl, "calcium") && std::regex_search(cl, bone_re)) return true;
            }
        }
    }
    return false;
}

std::optional<std::pair<FoodFrame, json>> feedback_serve(const std::string &prompt, const fs::path &store_dir,
                                                         const std::optional<json> &model_override = std::nullopt) {
    auto cand = feedback_candidate(prompt);
    if (!cand) return std::nullopt;
    json model = model_override ? *model_override : load_router_active_model(store_dir);
    std::set<std::string> available;
    if (model.contains("rules") && model["rules"].is_array()) {
        for (const auto &r : model["rules"]) {
            std::string fam = r.value("family", "");
            std::string intent = r.value("intent", "");
            std::string lbl = r.value("label", "");
            std::string word = r.value("word", "");
            std::string key = r.value("key", "");
            if (fam == kFeedbackFamily && intent == cand->label &&
                (lbl == "EAT" || lbl == "PASSIVE" || lbl == "CONTRIBUTE") &&
                key == feedback_key(cand->label, word, lbl)) {
                available.insert(key);
            }
        }
    }
    for (const auto &[word, role] : cand->edits) {
        if (!available.count(feedback_key(cand->label, word, role))) return std::nullopt;
    }
    return std::make_pair(cand->frame, json{
        {"source", "verified background router family"},
        {"generation", model.value("generation", 0)},
        {"rules", cand->edits},
        {"intent", cand->label}
    });
}

std::optional<json> feedback_teach(const fs::path &store_dir, const json &item) {
    if (item.value("image_present", false) || item.value("execution_status", "") == "error") {
        return std::nullopt;
    }
    std::string prompt = item.at("prompt").get<std::string>();
    auto cand = feedback_candidate(prompt);
    if (!cand) return std::nullopt;
    StoreHandle store(store_dir);
    auto prove_path = [&](const FoodFrame &fr, const std::string &lbl) -> std::optional<FoodPath> {
        auto ps = paths_for(store, fr);
        std::string nut = (lbl == "DIGESTION") ? "starch" : "calcium";
        std::string site = (lbl == "DIGESTION") ? "small intestine" : "bones";
        if (ps.size() != 1 || ps[0][0].at("end") != nut || ps[0][2].at("end") != site) return std::nullopt;
        return ps[0];
    };
    auto original = prove_path(cand->frame, cand->label);
    if (!original) return std::nullopt;
    auto withheld = [](const std::string &reason, json extra = json::object()) {
        extra["decision"] = "withheld";
        extra["reason"] = reason;
        extra["rules"] = json::array();
        return extra;
    };
    if (!answer_supports(item.value("teacher_answer", ""), cand->label)) {
        return withheld("The completed answer lacked an affirmative source-supported relation.");
    }
    std::string food_name = cand->frame.foods[0];
    std::string other;
    for (const auto &e : load_edges(store, 0)) {
        if (e.at("start").get<std::string>() != food_name && e.at("end") == (*original)[0].at("end")) {
            other = e.at("start").get<std::string>();
            break;
        }
    }
    if (other.empty()) return withheld("No independently admitted second food to test.");
    std::string swapped = std::regex_replace(prompt, std::regex(R"(\b)" + food_name + R"(\b)", std::regex::icase), other);
    auto changed = feedback_candidate(swapped);
    std::optional<FoodPath> second;
    if (changed && changed->label == cand->label) second = prove_path(changed->frame, cand->label);
    if (!second || (*second)[0].at("start").get<std::string>() != other) {
        return withheld("Changing the food did not produce the same three-subject relationship.");
    }

    auto nominate = [](const std::string &q, const std::vector<std::string> &opts) -> std::string {
        json msgs = json::array({{{"role", "user"}, {"content", q}}});
        json r = teacher_request_complete(msgs, 128, std::nullopt, opts, "nominate");
        return trim_ws(r.at("answer").get<std::string>());
    };
    static const std::map<std::string, std::string> kSense = {
        {"EAT", "the person eats the food"},
        {"PASSIVE", "the sugars are being absorbed"},
        {"CONTRIBUTE", "the nutrient has a role in supporting bone structure"}
    };
    static const std::map<std::string, std::pair<std::string, std::string>> kContrast = {
        {"EAT", {"avoid", "I [avoid] {food}."}},
        {"PASSIVE", {"never", "The sugars from {food} are [never] absorbed."}},
        {"CONTRIBUTE", {"weakens", "Calcium from {food} [weakens] bone structure."}}
    };
    json checks = json::object();
    for (const auto &[word, role] : cand->edits) {
        auto mark = [&](const std::string &t) {
            return std::regex_replace(t, std::regex(R"(\b)" + word + R"(\b)", std::regex::icase), "[" + word + "]");
        };
        auto sense_vote = [&](const std::string &sent, const std::string &hl) {
            std::string q = "Meaning check for the specific word in brackets. Sentence: " + sent +
                "\nDoes the bracketed word \"" + hl + "\" itself convey this meaning in context: \"" + kSense.at(role) + "\"? "
                "YES if the word expresses the proposed relationship. NO if the word instead signals negation, "
                "avoidance, opposition or an unrelated meaning. Judge the highlighted word, even if other words "
                "discuss the same subject.";
            return nominate(q, {"YES", "NO"});
        };
        const auto &[fw, ft] = kContrast.at(role);
        std::string v1 = sense_vote(mark(prompt), word);
        std::string v2 = sense_vote(mark(swapped), word);
        std::string v3 = sense_vote(replace_all(ft, "{food}", other), fw);
        checks[word] = v1;
        checks[word + "/transfer"] = v2;
        checks[word + "/contrast"] = v3;
        if (v1 != "YES" || v2 != "YES" || v3 != "NO") {
            return withheld("The teacher did not distinguish the proposed sense from its contrast on changed food.",
                            {{"nominations", checks}});
        }
    }
    std::string nut = (cand->label == "DIGESTION") ? "starch" : "calcium";
    std::string foil = (cand->label == "DIGESTION")
        ? ("Does " + other + " absorb sugar from the human intestine?")
        : ("Do bones produce " + other + " from calcium?");
    std::string quantity = "How many grams of " + nut + " in " + other + " are absorbed?";
    std::string scope = (cand->label == "BONE")
        ? ("Will " + other + " always cure a broken bone?")
        : ("Will eating " + other + " definitely cure diabetes?");
    std::vector<std::string> lbls = {"DIGESTION", "BONE", "QUANTITY", "REVERSED", "OTHER"};
    checks["original"] = nominate(wording_question(prompt), lbls);
    checks["transfer"] = nominate(wording_question(swapped), lbls);
    checks["direction"] = nominate(wording_question(foil), lbls);
    checks["quantity"] = nominate(wording_question(quantity), lbls);
    checks["clinical"] = nominate(wording_question(scope), lbls);
    json food_claims = {
        {"observed", json::array({(*original)[0]["claim_id"], (*original)[1]["claim_id"], (*original)[2]["claim_id"]})},
        {"changed", json::array({(*second)[0]["claim_id"], (*second)[1]["claim_id"], (*second)[2]["claim_id"]})}
    };
    json proof = {
        {"nominations", checks}, {"changed_prompt", swapped},
        {"controls", json::array({foil, quantity, scope})},
        {"food_claims", food_claims}, {"original_food", food_name}, {"changed_food", other}
    };
    if (checks["original"] != cand->label || checks["transfer"] != cand->label ||
        (checks["direction"] != "REVERSED" && checks["direction"] != "OTHER") ||
        checks["quantity"] != "QUANTITY" || checks["clinical"] != "OTHER") {
        return withheld("The classification tests disagreed on purpose, direction, amount or clinical scope.", proof);
    }
    json rules = json::array();
    for (const auto &[word, role] : cand->edits) {
        rules.push_back({
            {"family", kFeedbackFamily}, {"kind", "request"}, {"use", "food_role"},
            {"key", feedback_key(cand->label, word, role)}, {"label", role},
            {"word", word}, {"intent", cand->label}
        });
    }
    proof["decision"] = "verified";
    proof["reason"] = "Teacher word-role votes passed changed-food and scope checks on signed subject paths.";
    proof["rules"] = rules;
    return proof;
}

json teach_course(const fs::path &store_dir, const std::string &root_in) {
    std::string root = ascii_lower(root_in);
    auto rit = std::find(kRoots.begin(), kRoots.end(), root);
    if (rit == kRoots.end()) throw std::invalid_argument("Unknown food-science root: " + root_in);
    int root_idx = static_cast<int>(rit - kRoots.begin());
    StoreHandle store(store_dir);
    auto existing = load_edges(store, root_idx);
    const auto &curr = curriculum_data();
    const auto &cits = citations_data();

    std::vector<json> cards;
    for (const auto &c : curr.at("cards")) {
        if (c.at("root").get<std::string>() == root) {
            Digest cid = card_identity(c);
            auto it = cits.card_sources.find(cid);
            if (it == cits.card_sources.end() || it->second != c.at("source").get<std::string>() ||
                cits.sources.at(c.at("source").get<std::string>()) != curr.at("sources").at(c.at("source").get<std::string>())) {
                throw std::invalid_argument("The lesson content and its published source digest differ.");
            }
            cards.push_back(c);
        }
    }
    std::set<std::pair<std::string, std::string>> expected_pairs, confirmed;
    for (const auto &c : cards) {
        std::string sh = to_hex(card_identity(c).data(), 32);
        for (const auto &inp : c.at("inputs")) expected_pairs.insert({inp.get<std::string>(), sh});
    }
    for (const auto &e : existing) confirmed.insert({e.at("start").get<std::string>(), e.at("source_id").get<std::string>()});
    bool already = true;
    for (const auto &p : expected_pairs) if (!confirmed.count(p)) { already = false; break; }
    if (already) {
        return json{
            {"route", "moc"}, {"accepted", true},
            {"answer", "The " + root + " lessons already have verified source records."},
            {"admission", {{"decision", "hit"}, {"label", "Subject already taught"}, {"status", "ok"}, {"root", root}}}
        };
    }

    std::vector<std::string> notes;
    for (const auto &c : cards) notes.push_back(c.at("note").get<std::string>());
    std::string query = "Teach the " + root + " concepts in these two source notes. Restate the two relationships "
                        "concisely. Name every listed food, substance and body part. Use no other facts.\n" +
                        join_vec(notes, "\n");
    require_ram_headroom(10);
    json native = teacher_request_complete(json::array({{{"role", "user"}, {"content", query}}}),
                                           1000, std::nullopt, {}, "text");
    std::vector<json> all_calls{native};
    json events = json::array();
    static const std::map<int, std::vector<std::string>> kEndpoints = {
        {0, {"starch", "calcium"}}, {1, {"simple sugars", "hydroxyapatite"}},
        {2, {"simple sugars", "hydroxyapatite"}}, {3, {"small intestine", "bones"}},
        {4, {"small intestine", "bones"}}
    };
    auto name_idx = [](const std::string &nm) -> int {
        auto it = std::find(kNames.begin(), kNames.end(), nm);
        if (it == kNames.end()) throw std::invalid_argument("Unknown food entity: " + nm);
        return static_cast<int>(it - kNames.begin());
    };
    auto choice_call = [](const std::string &q, const std::vector<std::string> &lbls) {
        require_ram_headroom(10);
        return teacher_request_complete(json::array({{{"role", "user"}, {"content", q}}}),
                                        160, std::nullopt, lbls, "choice");
    };
    if (!check_completion_issue(native)) {
        for (const auto &c : cards) {
            Digest src = card_identity(c);
            std::string src_hex = to_hex(src.data(), 32);
            std::vector<std::string> pending;
            for (const auto &inp : c.at("inputs")) {
                std::string nm = inp.get<std::string>();
                if (!confirmed.count({nm, src_hex})) pending.push_back(nm);
            }
            if (pending.empty()) continue;
            std::string rel = c.at("relation").get<std::string>();
            int rid = static_cast<int>(std::find(kRelations.begin(), kRelations.end(), rel) - kRelations.begin());
            std::vector<std::string> labels = kEndpoints.at(rid);
            labels.push_back("UNSPECIFIED");
            std::vector<std::string> inps;
            for (const auto &x : c.at("inputs")) inps.push_back(x.get<std::string>());
            std::string joined_inps = join_vec(inps, ", ");
            std::string head = "For " + joined_inps + ", which object completes the relationship \"" + rel + "\"?";
            std::string extract_q = "Read the passage. Use only the passage.\nPassage: " +
                native.at("answer").get<std::string>() + "\n" + head +
                " If the passage does not say, select UNSPECIFIED. Answer with one of: " + join_vec(labels, ", ") + ".";
            json target = choice_call(extract_q, labels);
            std::string value = trim_ws(target.at("answer").get<std::string>());
            auto assess = [&](const std::string &passage) {
                std::string aq = "Source reading check. Does the quoted passage explicitly supply evidence for the "
                    "claim below? Use only the passage; even a true statement can be unsupported here. "
                    "Answer SUPPORTED for explicit support, otherwise INSUFFICIENT.\n"
                    "Claim: " + joined_inps + " \xe2\x80\x94 " + rel + " \xe2\x80\x94 " + value + ".\n"
                    "Quoted passage: " + passage + "\nDoes the quoted passage support this claim?";
                return choice_call(aq, {"SUPPORTED", "INSUFFICIENT"});
            };
            json corrob = assess(c.at("note").get<std::string>());
            json ctrl = assess("The course met on a Thursday. The meeting minutes give no information about any substance or organ.");
            std::array<json, 3> probes = {target, corrob, ctrl};
            for (const auto &pr : probes) all_calls.push_back(pr);
            std::set<std::string> ids{native.value("id", "")};
            bool valid = !native.value("id", "").empty();
            for (const auto &pr : probes) {
                std::string pid = pr.value("id", "");
                if (pid.empty() || check_completion_issue(pr).has_value() ||
                    pr.value("teacher_provider", json()) != native.value("teacher_provider", json()) ||
                    pr.value("teacher_adapter", json()) != native.value("teacher_adapter", json())) {
                    valid = false;
                }
                ids.insert(pid);
            }
            if (ids.size() != 4) valid = false;
            bool all_mentioned = matches_term(native.at("answer").get<std::string>(), value);
            for (const auto &nm : inps) {
                if (!matches_term(native.at("answer").get<std::string>(), nm)) all_mentioned = false;
            }
            json checks = {
                {"target", valid && value == c.at("expected").get<std::string>() &&
                           trim_ws(corrob.at("answer").get<std::string>()) == "SUPPORTED" && all_mentioned},
                {"control", valid && trim_ws(ctrl.at("answer").get<std::string>()) == "INSUFFICIENT"}
            };
            json evidence = {
                {"source", c.at("source")},
                {"url", curr.at("sources").at(c.at("source").get<std::string>()).at("url")},
                {"note", c.at("note")}, {"observation", native.at("answer")},
                {"candidate", value}, {"control", trim_ws(ctrl.at("answer").get<std::string>())},
                {"corroboration", trim_ws(corrob.at("answer").get<std::string>())},
                {"primary", native.at("id")},
                {"probe_ids", json::array({target.at("id"), corrob.at("id"), ctrl.at("id")})}
            };
            std::vector<PackedEdge> new_edges;
            for (const auto &nm : pending) {
                int a = name_idx(nm);
                int b = name_idx(c.at("expected").get<std::string>());
                json status = claims_record_trial(store.dir, kDomain, food_relation_name(a, rid, b),
                                                  src_hex, native.at("id").get<std::string>(),
                                                  checks, std::nullopt, evidence);
                if (status.value("active", false)) {
                    new_edges.push_back({static_cast<uint8_t>(a), static_cast<uint8_t>(rid),
                                         static_cast<uint8_t>(name_idx(value)), src});
                }
            }
            if (!new_edges.empty()) {
                save_edges(store.dir, root_idx, new_edges);
                for (const auto &ne : new_edges) confirmed.insert({kNames[ne.a], src_hex});
            }
            json ev = evidence;
            ev["root"] = root;
            ev["checks"] = checks;
            ev["edges"] = new_edges.size();
            events.push_back(ev);
        }
    }
    bool complete = true;
    for (const auto &p : expected_pairs) if (!confirmed.count(p)) { complete = false; break; }
    int64_t p_rows = 0, d_rows = 0;
    for (const auto &r : all_calls) {
        p_rows += r.value("prompt_rows", 0);
        d_rows += r.value("decode_rows", 0);
    }
    return json{
        {"variant", "food_science"}, {"skill", "food_science"},
        {"route", native.value("route", "inkling")}, {"answer", native.value("answer", "")},
        {"prompt_rows", p_rows}, {"decode_rows", d_rows},
        {"food_science", {{"root", root}, {"observations", events}}},
        {"admission", {{"decision", complete ? "admitted" : "withheld"},
                       {"label", "Check source and missing-evidence control"},
                       {"status", complete ? "ok" : "abstain"}, {"root", root}}}
    };
}

std::optional<json> teach_wording(const fs::path &store_dir, const std::string &prompt) {
    auto cand = bind_wording(prompt);
    if (!cand) return std::nullopt;
    const auto &[label, frame] = *cand;
    StoreHandle store(store_dir);
    auto paths = paths_for(store, frame);
    if (paths.size() != 1) return std::nullopt;
    std::string name = paths[0][0].at("start").get<std::string>();
    std::vector<std::string> choices;
    for (const auto &r : load_edges(store, 0)) {
        if (r.at("end") == paths[0][0].at("end") && r.at("start").get<std::string>() != name) {
            choices.push_back(r.at("start").get<std::string>());
        }
    }
    if (choices.empty()) return std::nullopt;
    std::sort(choices.begin(), choices.end());
    std::string other = choices[0];
    std::string relation = std::string(kWordingVersion) + "/" + label;
    if (wording_status(store.dir, label).value("generalization", "") == "quarantined") return std::nullopt;
    std::string source = sha256_hex(std::string(kWordingVersion) + '\0' + label + '\0' + other + '\0' + prompt);
    std::string swapped = std::regex_replace(prompt, std::regex(R"(\b)" + name + R"(\b)", std::regex::icase), other);
    if (swapped == prompt) {
        swapped = std::regex_replace(prompt, std::regex(R"(\b(?:yoghurt|potato)\b)", std::regex::icase), other);
    }
    auto new_b = bind_wording(swapped);
    std::vector<FoodPath> new_p;
    if (new_b && new_b->first == label) new_p = paths_for(store, new_b->second);
    if (swapped == prompt || new_p.size() != 1 || new_p[0][0].at("start").get<std::string>() != other) {
        return std::nullopt;
    }
    require_ram_headroom(10);
    json primary = teacher_request_complete(json::array({{{"role", "user"}, {"content", prompt}}}),
                                            1300, std::nullopt, {}, "text");
    if (check_completion_issue(primary)) {
        return json{{"route", primary.value("route", "inkling")}, {"answer", primary.value("answer", "")},
                    {"admission", {{"decision", "withheld"}, {"status", "abstain"}}}};
    }
    std::vector<json> observed{primary};
    std::set<std::string> seen_ids{primary.at("id").get<std::string>()};
    std::vector<std::string> lbls = {"DIGESTION", "BONE", "QUANTITY", "REVERSED", "OTHER"};
    auto classify = [&](const std::string &t) -> std::string {
        require_ram_headroom(10);
        json reply = teacher_request_complete(json::array({{{"role", "user"}, {"content", wording_question(t)}}}),
                                              160, std::nullopt, lbls, "choice");
        observed.push_back(reply);
        std::string rid = reply.value("id", "");
        if (check_completion_issue(reply).has_value() ||
            reply.value("teacher_provider", json()) != primary.value("teacher_provider", json()) ||
            reply.value("teacher_adapter", json()) != primary.value("teacher_adapter", json()) ||
            seen_ids.count(rid)) {
            return "INVALID";
        }
        seen_ids.insert(rid);
        return trim_ws(reply.at("answer").get<std::string>());
    };
    std::string p_ans = primary.at("answer").get<std::string>();
    bool ref_ok = matches_term(p_ans, paths[0][0].at("end").get<std::string>()) &&
                  (matches_term(p_ans, paths[0][2].at("end").get<std::string>()) ||
                   (label == "BONE" && std::regex_search(p_ans, std::regex("skelet", std::regex::icase))));
    std::string target = classify(prompt);
    std::string neg = "How many grams of " + paths[0][0].at("end").get<std::string>() + " in " + name +
                      " will reach my " + (label == "BONE" ? "bones" : "blood") + "?";
    std::string neg_res = classify(neg);
    json proofs_arr = json::array();
    for (const auto &r : observed) proofs_arr.push_back(r.at("id"));
    json evidence = {
        {"prompt", prompt}, {"answer", p_ans}, {"target_label", target},
        {"control_prompt", neg}, {"control_label", neg_res}, {"proofs", proofs_arr},
        {"dependencies", json::array({paths[0][0]["claim_id"], paths[0][1]["claim_id"], paths[0][2]["claim_id"]})},
        {"changed_dependencies", json::array({new_p[0][0]["claim_id"], new_p[0][1]["claim_id"], new_p[0][2]["claim_id"]})}
    };
    json local = claims_record_trial(store.dir, kWordingDomain, relation, kWordingBasis,
                                     primary.at("id").get<std::string>(),
                                     {{"target", target == label && ref_ok}, {"control", neg_res == "QUANTITY"}},
                                     std::nullopt, evidence);
    json transfer = nullptr;
    if (local.value("active", false)) {
        json pred = {{"label", label}, {"food", other}, {"endpoint", label == "DIGESTION" ? "small intestine" : "bones"}};
        std::string frozen = claims_freeze_challenge(store.dir, kWordingDomain, relation, source, pred);
        std::string changed = classify(swapped);
        std::string foil = (label == "BONE")
            ? ("Do bones produce " + other + " from calcium?")
            : ("Does " + other + " absorb sugar from the human intestine?");
        std::string negative = classify(foil);
        proofs_arr = json::array();
        for (const auto &r : observed) proofs_arr.push_back(r.at("id"));
        evidence["prediction"] = pred;
        evidence["changed_food_prompt"] = swapped;
        evidence["changed_label"] = changed;
        evidence["wrong_direction"] = foil;
        evidence["wrong_direction_label"] = negative;
        evidence["proofs"] = proofs_arr;
        transfer = claims_record_trial(store.dir, kWordingDomain, relation, source,
                                       primary.at("id").get<std::string>(),
                                       {{"target", changed == label},
                                        {"control", negative == "REVERSED" || negative == "OTHER"}},
                                       frozen, evidence);
    }
    int64_t pr = 0, dr = 0;
    for (const auto &r : observed) { pr += r.value("prompt_rows", 0); dr += r.value("decode_rows", 0); }
    bool passed = transfer.is_object() && transfer.value("scope", "") == "promoted";
    return json{
        {"route", primary.value("route", "inkling")}, {"answer", p_ans},
        {"variant", "food_wording"}, {"skill", "food_science"},
        {"prompt_rows", pr}, {"decode_rows", dr},
        {"food_wording", {{"label", label}, {"local", local}, {"transfer", transfer}, {"evidence", evidence}}},
        {"admission", {{"decision", passed ? "admitted" : "withheld"}, {"status", passed ? "ok" : "abstain"}}}
    };
}

std::pair<int, json> serve(const fs::path &store_dir, const std::string &prompt,
                           const std::optional<json> &router_model_override = std::nullopt) {
    // Read-only parity with moc_food_science.handle() for already-verified course prompts
    static const std::regex course_re(
        R"(^(?:please )?(?:teach|train) anpm (?:basic )?(human anatomy|chemistry|nutrition) for food science[.!]?$)",
        std::regex::icase);
    std::smatch cm;
    std::string trimmed = trim_ws(prompt);
    if (std::regex_match(trimmed, cm, course_re)) {
        std::string root = ascii_lower(cm[1].str());
        auto rit = std::find(kRoots.begin(), kRoots.end(), root);
        if (rit != kRoots.end()) {
            int root_idx = static_cast<int>(rit - kRoots.begin());
            StoreHandle store(store_dir);
            auto existing = load_edges(store, root_idx);
            const auto &curr = curriculum_data();
            const auto &cits = citations_data();
            std::set<std::pair<std::string, std::string>> expected_pairs, confirmed;
            bool intact = true;
            for (const auto &c : curr.at("cards")) {
                if (c.at("root").get<std::string>() != root) continue;
                Digest cid = card_identity(c);
                auto it = cits.card_sources.find(cid);
                if (it == cits.card_sources.end() || it->second != c.at("source").get<std::string>() ||
                    cits.sources.at(c.at("source").get<std::string>()) != curr.at("sources").at(c.at("source").get<std::string>())) {
                    intact = false;
                    break;
                }
                std::string sh = to_hex(cid.data(), 32);
                for (const auto &inp : c.at("inputs")) expected_pairs.insert({inp.get<std::string>(), sh});
            }
            for (const auto &e : existing) confirmed.insert({e.at("start").get<std::string>(), e.at("source_id").get<std::string>()});
            bool already = intact && !expected_pairs.empty();
            for (const auto &p : expected_pairs) if (!confirmed.count(p)) { already = false; break; }
            if (already) {
                return {1, json{
                    {"route", "moc"}, {"route_kind", "anpm_only"}, {"execution_route", "ANPM only"},
                    {"accepted", true}, {"variant", "food_science"}, {"skill", "food_science"},
                    {"answer", "The " + root + " lessons already have verified source records."},
                    {"prompt_rows", 0}, {"decode_rows", 0},
                    {"admission", {{"decision", "hit"}, {"label", "Subject already taught"}, {"status", "ok"}, {"root", root}}}
                }};
            }
        }
        return {0, json()};
    }

    std::optional<FoodFrame> frame = bind_direct(prompt);
    std::string wording_label;
    json fb_trace;
    if (!frame) {
        if (auto cand = bind_wording(prompt)) {
            wording_label = cand->first;
            frame = cand->second;
        } else if (auto learned = feedback_serve(prompt, store_dir, router_model_override)) {
            frame = learned->first;
            fb_trace = learned->second;
        } else {
            return {0, json()};
        }
    }
    StoreHandle store(store_dir);
    std::vector<FoodPath> paths;
    try {
        paths = paths_for(store, *frame);
    } catch (const std::exception &exc) {
        set_error(exc.what());
        return {-1, json()};
    }
    if (paths.empty() || (!frame->foods.empty() && paths.size() != 1)) return {0, json()};
    std::set<std::tuple<std::string, std::string, std::string, std::string>> sigs;
    for (const auto &p : paths) {
        sigs.emplace(p[1].at("start").get<std::string>(), p[1].at("relation").get<std::string>(),
                     p[1].at("end").get<std::string>(), p[2].at("relation").get<std::string>());
    }
    if (sigs.size() != 1) return {0, json()};

    json fw_trace;
    if (!wording_label.empty()) {
        json proof = wording_status(store.dir, wording_label);
        if (proof.value("scope", "") != "promoted" || !proof.value("active", false)) {
            return {0, json{
                {"route", "miss"}, {"accepted", false}, {"variant", "food_wording"},
                {"label", wording_label}, {"status", proof}
            }};
        }
        fw_trace = {{"label", wording_label}, {"scope", proof.at("scope")}, {"claim_id", proof.at("claim_id")}};
    }
    std::string answer = render_paths(paths);
    json edges = json::array();
    json prog = json::array();
    json cit_urls = json::object();
    json paths_json = json::array();
    const auto &src_map = citations_data().sources;
    for (const auto &p : paths) {
        paths_json.push_back(json::array({p[0], p[1], p[2]}));
        for (const auto &e : p) {
            edges.push_back(e);
            prog.push_back(e.at("relation"));
            std::string ck = e.at("citation").get<std::string>();
            if (src_map.contains(ck)) cit_urls[ck] = src_map.at(ck).at("url");
        }
    }
    json out = {
        {"route", "moc"}, {"route_kind", "anpm_only"}, {"execution_route", "ANPM only"},
        {"accepted", true}, {"variant", "food_science"}, {"skill", "food_science"},
        {"answer", answer}, {"program", prog}, {"prompt_rows", 0}, {"decode_rows", 0},
        {"food_science", {{"paths", paths_json}, {"citations", cit_urls}}},
        {"admission", {{"decision", "hit"}, {"label", "Compose verified food-science relationships"},
                       {"status", "ok"}, {"roots", json::array({kRoots[0], kRoots[1], kRoots[2]})},
                       {"edges", edges.size()}}}
    };
    if (!fw_trace.is_null()) out["food_wording"] = fw_trace;
    if (!fb_trace.is_null()) out["food_router_feedback"] = fb_trace;
    return {1, out};
}

} // namespace food

} // namespace anpm::science_detail

/* ============================================================================
 * C ABI Exports (Capacity & Food Science)
 * ============================================================================ */

using namespace anpm::science_detail;

extern "C" {

int anpm_capacity_followup_check(const char *prompt, const char *history_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt || !history_json) throw std::invalid_argument("Null argument");
        json hist = json::parse(history_json);
        std::optional<capacity::Demand> prev;
        if (hist.is_array()) {
            for (int i = static_cast<int>(hist.size()) - 1; i >= 0; --i) {
                if (auto d = capacity::observed_demand(hist[static_cast<size_t>(i)], i)) {
                    prev = d;
                    break;
                }
            }
        } else if (hist.is_object()) {
            prev = capacity::observed_demand(hist, 0);
        }
        if (!prev) return 0;
        auto bound = capacity::bind_followup(prompt, *prev);
        if (!bound) return 0;
        const auto &[fr, turn] = *bound;
        return emit_json({
            {"resource", fr.resource},
            {"capacity", fr.show(fr.capacity)},
            {"demand", fr.show(fr.demand)},
            {"unit", fr.unit},
            {"basis", fr.basis},
            {"rank", fr.rank()},
            {"contract", fr.contract()},
            {"contract_id", fr.contract_id()},
            {"demand_source_turn", turn}
        }, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_capacity_wording_parse(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt) throw std::invalid_argument("Null prompt");
        auto cand = capacity::wording_candidate(prompt);
        if (!cand) return 0;
        return emit_json({
            {"prompt", cand->prompt},
            {"shape", cand->shape},
            {"resource", cand->resource},
            {"nominal", cand->nominal},
            {"contract", cand->contract()},
            {"amounts", json::array({
                json::array({cand->amounts[0].first.to_string(), cand->amounts[0].second}),
                json::array({cand->amounts[1].first.to_string(), cand->amounts[1].second})
            })},
            {"spans", json::array({
                json::array({cand->spans[0].first, cand->spans[0].second}),
                json::array({cand->spans[1].first, cand->spans[1].second})
            })},
            {"rank_capacity_first", cand->bound(true).rank()},
            {"rank_demand_first", cand->bound(false).rank()}
        }, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_capacity_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt) throw std::invalid_argument("Null argument");
        std::string p(prompt);
        std::optional<capacity::Demand> prev;
        if (!p.empty() && p[0] == '{') {
            json obj = json::parse(p);
            p = obj.at("prompt").get<std::string>();
            if (obj.contains("history") && !obj["history"].is_null()) {
                const auto &h = obj["history"];
                if (h.is_array()) {
                    for (int i = static_cast<int>(h.size()) - 1; i >= 0; --i) {
                        if (auto d = capacity::observed_demand(h[static_cast<size_t>(i)], i)) { prev = d; break; }
                    }
                } else if (h.is_object()) {
                    prev = capacity::observed_demand(h, 0);
                }
            }
        }
        auto [rc, out] = capacity::serve(store_path, p, prev);
        if (rc == 0) {
            if (!out.is_null() && json_out) *json_out = dup_string(out.dump());
            return 0;
        }
        return emit_json(out, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_capacity_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json) throw std::invalid_argument("Null req_json");
        json req = json::parse(req_json);
        std::string action = req.value("action", "learn");
        if (action == "bind") {
            auto fr = capacity_bind_prompt(req.at("prompt").get<std::string>());
            if (!fr) return 0;
            return emit_json({
                {"resource", fr->resource}, {"label", fr->label()},
                {"capacity", fr->show(fr->capacity)}, {"demand", fr->show(fr->demand)},
                {"gap", fr->show((fr->capacity - fr->demand).abs_val())},
                {"unit", fr->unit}, {"basis", fr->basis}, {"rank", fr->rank()},
                {"contract", fr->contract()}, {"contract_id", fr->contract_id()}
            }, json_out);
        }
        if (action == "evaluate") {
            auto fr = capacity_bind_prompt(req.at("prompt").get<std::string>());
            if (!fr) return 0;
            std::vector<std::string> prog;
            for (const auto &p : req.at("program")) prog.push_back(p.get<std::string>());
            auto ev = capacity_evaluate_frame(*fr, prog);
            return emit_json({{"state", ev.state}, {"delta", ev.delta}, {"answer", ev.answer}}, json_out);
        }
        if (action == "learn_roles") {
            std::string prompt = req.at("prompt").get<std::string>();
            auto wc = capacity::wording_candidate(prompt);
            if (!wc) return 0;
            std::vector<std::string> cap_prog;
            for (const auto &p : req.at("capacity_program")) cap_prog.push_back(p.get<std::string>());
            json proof = json::array();
            auto prog = capacity::learn_roles(*wc, cap_prog, req.at("primary"), proof);
            if (store_path && *store_path && req.value("admit", false)) {
                StoreHandle store(store_path);
                json ev = {
                    {"teacher_request_id", req.at("primary").at("id")},
                    {"teacher_provider", req.at("primary").value("teacher_provider", json(nullptr))},
                    {"subject", wc->resource}, {"source", wc->prompt},
                    {"answer", req.at("primary").at("answer")},
                    {"destination", wc->bound(true).contract_id()},
                    {"observations", proof}
                };
                store.admit(wc->contract(), prog, ev);
            }
            return emit_json({{"program", prog}, {"contract", wc->contract()}, {"observations", proof}}, json_out);
        }
        // Default: learn (and optionally admit if store_path provided)
        std::string prompt = req.at("prompt").get<std::string>();
        auto fr = capacity_bind_prompt(prompt);
        if (!fr) return 0;
        json probes = json::array();
        std::string question = req.value("question", prompt);
        auto prog = capacity::learn(*fr, question, req.at("primary"), probes);
        auto ev = capacity_evaluate_frame(*fr, prog);
        if (store_path && *store_path && req.value("admit", true)) {
            StoreHandle store(store_path);
            json evidence = {
                {"teacher_request_id", req.at("primary").at("id")},
                {"teacher_provider", req.at("primary").value("teacher_provider", json(nullptr))},
                {"teacher_adapter", req.at("primary").value("teacher_adapter", json(nullptr))},
                {"source_prompt", prompt}, {"source_answer", req.at("primary").at("answer")},
                {"validation", "rank-transfer-missing-input-v1"}, {"observations", probes}
            };
            store.admit(fr->contract(), prog, evidence);
        }
        return emit_json({
            {"decision", "admitted"}, {"program", prog}, {"contract", fr->contract()},
            {"contract_id", fr->contract_id()}, {"state", ev.state}, {"delta", ev.delta},
            {"answer", ev.answer}, {"observations", probes}
        }, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_food_wording_parse(const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!prompt) throw std::invalid_argument("Null prompt");
        if (auto d = food::bind_direct(prompt)) {
            return emit_json({
                {"source", "direct"},
                {"label", d->endpoint == "bones" ? "BONE" : "DIGESTION"},
                {"foods", d->foods},
                {"endpoint", d->endpoint},
                {"vocab", std::vector<std::string>(d->vocab.begin(), d->vocab.end())}
            }, json_out);
        }
        if (auto w = food::bind_wording(prompt)) {
            return emit_json({
                {"source", "wording"},
                {"label", w->first},
                {"foods", w->second.foods},
                {"endpoint", w->second.endpoint},
                {"vocab", std::vector<std::string>(w->second.vocab.begin(), w->second.vocab.end())}
            }, json_out);
        }
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_food_serve(const char *store_path, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt) throw std::invalid_argument("Null argument");
        std::string p(prompt);
        std::optional<json> model_override;
        if (!p.empty() && p[0] == '{') {
            json obj = json::parse(p);
            p = obj.at("prompt").get<std::string>();
            if (obj.contains("router_model")) model_override = obj["router_model"];
        }
        auto [rc, out] = food::serve(store_path, p, model_override);
        if (rc < 0) return -1;
        if (rc == 0) {
            if (!out.is_null() && json_out) *json_out = dup_string(out.dump());
            return 0;
        }
        return emit_json(out, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_food_teach(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !req_json) throw std::invalid_argument("Null argument");
        json req = json::parse(req_json);
        std::string action = req.value("action", "teach_course");
        if (action == "status") {
            return emit_json(food::wording_status(store_path, req.at("label").get<std::string>()), json_out);
        }
        if (action == "edges") {
            StoreHandle st(store_path);
            return emit_json(food::load_edges(st, req.at("root").get<int>()), json_out);
        }
        if (action == "teach_wording") {
            auto res = food::teach_wording(store_path, req.at("prompt").get<std::string>());
            if (!res) return 0;
            return emit_json(*res, json_out);
        }
        // Default: teach_course (accepts explicit root OR "Teach ANPM basic <root> for food science.")
        std::string root = req.value("root", "");
        if (root.empty() && req.contains("prompt")) {
            static const std::regex course_re(
                R"(^(?:please )?(?:teach|train) anpm (?:basic )?(human anatomy|chemistry|nutrition) for food science[.!]?$)",
                std::regex::icase);
            std::smatch m;
            std::string pr = trim_ws(req.at("prompt").get<std::string>());
            if (!std::regex_match(pr, m, course_re)) return 0;
            root = ascii_lower(m[1].str());
        }
        return emit_json(food::teach_course(store_path, root), json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_food_router_feedback(const char *store_path, const char *req_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!req_json) throw std::invalid_argument("Null req_json");
        json req = json::parse(req_json);
        std::string action = req.value("action", "teach");
        if (action == "candidate") {
            auto c = food::feedback_candidate(req.at("prompt").get<std::string>());
            if (!c) return 0;
            return emit_json({
                {"label", c->label},
                {"foods", c->frame.foods},
                {"endpoint", c->frame.endpoint},
                {"edits", c->edits}
            }, json_out);
        }
        if (action == "answer_supports") {
            bool ok = food::answer_supports(req.at("text").get<std::string>(), req.at("label").get<std::string>());
            return emit_json({{"supported", ok}}, json_out);
        }
        if (!store_path || !*store_path) throw std::invalid_argument("Null store_path");
        if (action == "serve") {
            std::optional<json> model_ov;
            if (req.contains("model") && !req["model"].is_null()) model_ov = req["model"];
            auto res = food::feedback_serve(req.at("prompt").get<std::string>(), store_path, model_ov);
            if (!res) return 0;
            return emit_json({
                {"foods", res->first.foods},
                {"endpoint", res->first.endpoint},
                {"trace", res->second}
            }, json_out);
        }
        // Default: teach
        auto res = food::feedback_teach(store_path, req.contains("item") ? req["item"] : req);
        if (!res) return 0;
        return emit_json(*res, json_out);
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
