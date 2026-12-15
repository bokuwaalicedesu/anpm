#include "relations_internal.hpp"

namespace anpm::rel::event {

/* ============================================================================
 * 1. Event Count Clarification (moc_event_count.py + moc_clarification.py)
 * ============================================================================ */

constexpr const char *CLARIFICATION_SCHEMA = "anpm.clarification-dag.v1";
constexpr const char *EVENT_COUNT_PURPOSE = "missing_equal_event_count";

const std::unordered_map<std::string, unsigned> &month_map() {
    static const std::unordered_map<std::string, unsigned> kMonths = {
        {"january", 1},   {"february", 2}, {"march", 3},     {"april", 4},
        {"may", 5},       {"june", 6},     {"july", 7},      {"august", 8},
        {"september", 9}, {"october", 10}, {"november", 11}, {"december", 12},
    };
    return kMonths;
}

bool is_word_1_32(std::string_view w) {
    if (w.empty() || w.size() > 32) return false;
    for (char c : w) {
        if (!is_ascii_alpha(c)) return false;
    }
    return true;
}

bool is_event_integer(std::string_view s) {
    static const std::regex kInt(R"(^(?:[1-9][0-9]{0,7}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,2}|0)$)");
    return std::regex_match(s.begin(), s.end(), kInt);
}

int64_t parse_event_integer(std::string_view s) {
    int64_t v = 0;
    for (char c : s) {
        if (c == ',') continue;
        v = v * 10 + (c - '0');
    }
    return v;
}

std::optional<std::chrono::sys_seconds> parse_iso_tz(std::string_view s) {
    std::string t = trim_ws(s);
    // YYYY-MM-DD[T|t| ]HH:MM(:SS(.frac)?)?(Z|z|[+-]HH:?MM)
    static const std::regex kIso(
        R"(^(\d{4})-(\d{2})-(\d{2})[Tt ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d{1,9})?)?([Zz]|[+-]\d{2}:?\d{2})$)");
    std::smatch m;
    if (!std::regex_match(t, m, kIso)) return std::nullopt;
    int yr = std::stoi(m[1].str());
    unsigned mo = static_cast<unsigned>(std::stoi(m[2].str()));
    unsigned dy = static_cast<unsigned>(std::stoi(m[3].str()));
    int hh = std::stoi(m[4].str());
    int mm = std::stoi(m[5].str());
    int ss = m[6].matched ? std::stoi(m[6].str()) : 0;
    if (hh < 0 || hh > 23 || mm < 0 || mm > 59 || ss < 0 || ss > 59) return std::nullopt;
    std::chrono::year_month_day ymd{std::chrono::year{yr}, std::chrono::month{mo},
                                    std::chrono::day{dy}};
    if (!ymd.ok()) return std::nullopt;

    std::string tz = m[7].str();
    int offset_sec = 0;
    if (tz != "Z" && tz != "z") {
        int sign = (tz[0] == '-') ? -1 : 1;
        std::string digits;
        for (size_t i = 1; i < tz.size(); ++i) {
            if (is_ascii_digit(tz[i])) digits.push_back(tz[i]);
        }
        if (digits.size() != 4) return std::nullopt;
        int oh = std::stoi(digits.substr(0, 2));
        int om = std::stoi(digits.substr(2, 2));
        if (oh > 23 || om > 59) return std::nullopt;
        offset_sec = sign * (oh * 3600 + om * 60);
    }

    auto tp = std::chrono::sys_days{ymd} + std::chrono::hours{hh} + std::chrono::minutes{mm} +
              std::chrono::seconds{ss} - std::chrono::seconds{offset_sec};
    return tp;
}

std::vector<std::string> split_event_count_sentences(std::string_view prompt) {
    std::string collapsed = join_words(split_ws(prompt));
    while (!collapsed.empty() &&
           (collapsed.back() == '.' || collapsed.back() == '?' || collapsed.back() == '!')) {
        collapsed.pop_back();
    }
    std::vector<std::string> parts;
    size_t start = 0;
    size_t i = 0;
    size_t n = collapsed.size();
    while (i < n) {
        if (collapsed[i] == '.' || collapsed[i] == '!' || collapsed[i] == '?') {
            size_t j = i;
            while (j < n && (collapsed[j] == '.' || collapsed[j] == '!' || collapsed[j] == '?')) {
                ++j;
            }
            if (j == n) {
                parts.push_back(collapsed.substr(start, i - start));
                parts.push_back("");
                return parts;
            }
            if (is_ascii_space(collapsed[j])) {
                parts.push_back(collapsed.substr(start, i - start));
                while (j < n && is_ascii_space(collapsed[j])) ++j;
                start = j;
                i = j;
                continue;
            }
            i = j;
        } else {
            ++i;
        }
    }
    parts.push_back(collapsed.substr(start));
    return parts;
}

std::vector<std::string> split_event_count_middle(std::string_view text) {
    std::vector<std::string> parts;
    size_t start = 0;
    size_t i = 0;
    size_t n = text.size();
    while (i < n) {
        if (text[i] == ';') {
            parts.emplace_back(text.substr(start, i - start));
            start = i + 1;
            ++i;
            continue;
        }
        if (text[i] == ',' && (i + 1 >= n || !is_ascii_digit(text[i + 1]))) {
            parts.emplace_back(text.substr(start, i - start));
            start = i + 1;
            ++i;
            continue;
        }
        if (is_ascii_space(text[i])) {
            size_t j = i;
            while (j < n && is_ascii_space(text[j])) ++j;
            if (j + 3 < n && ascii_tolower(text.substr(j, 3)) == "and" &&
                is_ascii_space(text[j + 3])) {
                size_t k = j + 3;
                while (k < n && is_ascii_space(text[k])) ++k;
                parts.emplace_back(text.substr(start, i - start));
                start = k;
                i = k;
                continue;
            }
        }
        ++i;
    }
    parts.emplace_back(text.substr(start));
    return parts;
}

struct MissingEventCount {
    std::string action;
    std::string symbol;
    std::string unit;
    int64_t initial = 0;
    int64_t final_val = 0;
    std::array<int64_t, 2> days{};
    std::vector<int64_t> actual_clock_days;
    std::string qualifier;

    json contract() const {
        return json{
            {"domain", "clarification"},
            {"operation", EVENT_COUNT_PURPOSE},
            {"policy", "checked-daily-contrast-v1"},
            {"schema", CLARIFICATION_SCHEMA},
            {"event", action},
            {"counted_unit", unit},
            {"qualifier", qualifier},
        };
    }

    json value() const {
        return json{
            {"unit", unit},
            {"initial", initial},
            {"final", final_val},
            {"clock_event_counts", actual_clock_days},
            {"possible_event_counts", json::array({days[0], days[1]})},
        };
    }

    std::string completed_question(const std::string &prompt, int64_t d) const {
        return "Assume that the story's date is unspecified and exactly " + std::to_string(d) +
               " daily additions occur between its first and final totals. " + prompt;
    }

    json to_json(const std::string &prompt) const {
        return json{
            {"action", action},
            {"symbol", symbol},
            {"unit", unit},
            {"initial", initial},
            {"final", final_val},
            {"days", json::array({days[0], days[1]})},
            {"actual_clock_days", actual_clock_days},
            {"qualifier", qualifier},
            {"reason", EVENT_COUNT_PURPOSE},
            {"contract", contract()},
            {"value", value()},
            {"completed_questions",
             json::array({completed_question(prompt, days[0]),
                          completed_question(prompt, days[1])})},
        };
    }
};

std::optional<MissingEventCount> bind_event_count(const std::string &prompt,
                                                  const std::string &reference_iso,
                                                  const std::string &zone_in) {
    if (prompt.empty() || prompt.size() > 1250 || reference_iso.empty()) return std::nullopt;
    std::string zone = zone_in.empty() ? "Asia/Tokyo" : zone_in;
    auto instant = parse_iso_tz(reference_iso);
    if (!instant) return std::nullopt;
    const std::chrono::time_zone *tz = nullptr;
    try {
        tz = std::chrono::locate_zone(zone);
    } catch (const std::exception &) {
        return std::nullopt;
    }
    if (!tz) return std::nullopt;

    auto parts = split_event_count_sentences(prompt);
    if (parts.size() != 3) return std::nullopt;

    // Clause 0: SCHEDULE
    // (?:every day(?: in a week)?|each day|daily),? <actor> <action> <symbol> <obj:1..4 words>(?: from <src:[a-z ]{1,75}>)?
    static const std::regex kSched(
        R"(^(?:every day(?: in a week)?|each day|daily),? ([A-Za-z]{1,32}) ([A-Za-z]{1,32}) ([a-z]) ([A-Za-z]{1,32}(?: [A-Za-z]{1,32}){0,3})(?: from ([a-z ]{1,75}))?$)",
        std::regex::icase);
    std::smatch ma;
    if (!std::regex_match(parts[0], ma, kSched)) return std::nullopt;

    auto middle = split_event_count_middle(parts[1]);
    if (middle.size() != 2) return std::nullopt;
    std::string mid0 = trim_ws(middle[0]);
    std::string mid1 = trim_ws(middle[1]);
    std::string qstr = trim_ws(parts[2]);

    // Clause 1a: START
    static const std::regex kStart(
        R"(^(?:if )?([A-Za-z]{1,32}) (?:has|holds) ((?:[1-9][0-9]{0,7}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,2}|0)) ([A-Za-z]{1,32}(?: [A-Za-z]{1,32}){0,2}?)( (?:in|on|at) [a-z ]{1,64})? now$)",
        std::regex::icase);
    // Clause 1b: END
    static const std::regex kEnd(
        R"(^([A-Za-z]{1,32}) will (?:have|hold) ((?:[1-9][0-9]{0,7}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,2}|0)) ([A-Za-z]{1,32}(?: [A-Za-z]{1,32}){0,2}?)( (?:in|on|at) [a-z ]{1,64}?)? (?:at|by) the (?:end|close) of (january|february|march|april|may|june|july|august|september|october|november|december)$)",
        std::regex::icase);
    // Clause 2: QUESTION
    static const std::regex kQuest(
        R"(^(?:what is (?:the value of (?:the )?(?:unknown variable |variable )?)?|find (?:the value of )?)([a-z])$)",
        std::regex::icase);

    std::smatch mb, mc, mq;
    if (!std::regex_match(mid0, mb, kStart) || !std::regex_match(mid1, mc, kEnd) ||
        !std::regex_match(qstr, mq, kQuest)) {
        return std::nullopt;
    }

    std::string actor = ascii_tolower(ma[1].str());
    std::string action = ascii_tolower(ma[2].str());
    std::string symbol = ascii_tolower(ma[3].str());
    std::string a_obj = ma[4].str();
    std::string a_src = ma[5].matched ? ma[5].str() : "";

    std::string b_actor = ascii_tolower(mb[1].str());
    std::string b_amt = mb[2].str();
    std::string b_obj = mb[3].str();
    std::string b_loc = mb[4].matched ? ascii_tolower(mb[4].str()) : "";

    std::string c_actor = ascii_tolower(mc[1].str());
    std::string c_amt = mc[2].str();
    std::string c_obj = mc[3].str();
    std::string c_loc = mc[4].matched ? ascii_tolower(mc[4].str()) : "";
    std::string c_month = ascii_tolower(mc[5].str());

    std::string q_sym = ascii_tolower(mq[1].str());

    auto norm_loc = [](std::string s) {
        if (starts_with(s, " on ")) return " in " + s.substr(4);
        if (starts_with(s, " in ")) return " in " + s.substr(4);
        return s;
    };
    std::string loc0 = norm_loc(b_loc);
    std::string loc1 = norm_loc(c_loc);

    if (b_actor != actor ||
        (c_actor != actor && c_actor != "he" && c_actor != "she" && c_actor != "they") ||
        q_sym != symbol || loc0 != loc1) {
        return std::nullopt;
    }

    auto names0 = split_ws(ascii_tolower(a_obj));
    auto names1 = split_ws(ascii_tolower(b_obj));
    auto names2 = split_ws(ascii_tolower(c_obj));
    if (names0.empty() || names1.empty() || names2.empty()) return std::nullopt;
    std::string unit = names2.back();
    if (!ends_with(unit, "s") || names0.back() != unit || names1.back() != unit) {
        return std::nullopt;
    }

    if (names1 != names2) {
        std::string stem = ends_with(action, "ies")
                               ? (action.substr(0, action.size() - 3) + "y")
                               : std::string(strip_suffix(action, "s"));
        std::string past = ends_with(stem, "y")
                               ? (stem.substr(0, stem.size() - 1) + "ied")
                               : (stem + (ends_with(stem, "e") ? "d" : "ed"));
        if (names1 != std::vector<std::string>{past, unit} ||
            names2 != std::vector<std::string>{unit}) {
            return std::nullopt;
        }
    }

    std::string source_words = a_obj + " " + b_obj + " " + c_obj + " " + a_src + " " +
                               (mb[4].matched ? mb[4].str() : "");
    static const std::regex kUnsupported(
        R"(\b(?:if|that|when|starting|until|start|began|from|after|before|between|over|for|than|)"
        R"(again|previous|last|next|per|daily|day|days|weeks?|months?|years?|hours?|times?|)"
        R"(each|every|first|one|two|three|four|five|six|seven|eight|nine|ten|hundred|)"
        R"(not|never|other|other.s|else|except|unless|but|or|and|different|more|less|only)\b)",
        std::regex::icase);
    static const std::regex kAnyMonth(
        R"(\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\b)",
        std::regex::icase);
    if (std::regex_search(source_words, kUnsupported) ||
        std::regex_search(source_words, kAnyMonth)) {
        return std::nullopt;
    }

    int64_t initial = parse_event_integer(b_amt);
    int64_t final_val = parse_event_integer(c_amt);
    int64_t delta = final_val - initial;
    if (delta <= 0) return std::nullopt;
    if (ascii_tolower(ma[0].str()).find(" in a week") != std::string::npos && delta % 7 == 0) {
        return std::nullopt;
    }

    std::chrono::zoned_time zt{tz, *instant};
    auto local_days = std::chrono::floor<std::chrono::days>(zt.get_local_time());
    std::chrono::year_month_day day{local_days};
    unsigned month = month_map().at(c_month);
    int year = static_cast<int>(day.year()) + (month < static_cast<unsigned>(day.month()) ? 1 : 0);
    auto end_ymd = std::chrono::year{year} / std::chrono::month{month} / std::chrono::last;
    int64_t span = (std::chrono::sys_days{end_ymd} - std::chrono::sys_days{day}).count();

    std::vector<int64_t> actual;
    if (span > 0) actual.push_back(span);
    if (span + 1 > 0) actual.push_back(span + 1);
    for (int64_t n : actual) {
        if (delta % n == 0) return std::nullopt;
    }

    int64_t lim = std::min<int64_t>(366, delta);
    std::vector<int64_t> divisors;
    for (int64_t n = 2; n <= lim; ++n) {
        if (delta % n == 0) divisors.push_back(n);
    }
    if (divisors.size() < 2) return std::nullopt;
    size_t mid = (divisors.size() - 1) / 2;

    std::vector<std::string> mod_parts(names0.begin(), names0.end() - 1);
    mod_parts.push_back(ascii_tolower(a_src));
    std::string modifier = trim_ws(join_words(mod_parts));
    std::string qualifier = modifier.empty() ? "" : sha256_hex(modifier);

    MissingEventCount out;
    out.action = std::move(action);
    out.symbol = std::move(symbol);
    out.unit = std::move(unit);
    out.initial = initial;
    out.final_val = final_val;
    out.days = {divisors[mid], divisors[mid + 1]};
    out.actual_clock_days = std::move(actual);
    out.qualifier = std::move(qualifier);
    return out;
}

json result_claims(const std::string &answer) {
    struct Marker {
        size_t start;
        std::string raw;
    };
    std::vector<Marker> markers;
    size_t line_start = 0;
    while (line_start <= answer.size()) {
        size_t nl = answer.find('\n', line_start);
        size_t line_end = (nl == std::string::npos) ? answer.size() : nl;
        std::string_view line(answer.data() + line_start, line_end - line_start);
        size_t p = 0;
        while (p < line.size() && (line[p] == ' ' || line[p] == '\t')) ++p;
        int stars = 0;
        while (p < line.size() && line[p] == '*' && stars < 2) {
            ++p;
            ++stars;
        }
        if (p + 6 <= line.size() && ascii_tolower(line.substr(p, 6)) == "result") {
            p += 6;
            while (p < line.size() && (line[p] == ' ' || line[p] == '\t')) ++p;
            if (p < line.size() && line[p] == '=') {
                markers.push_back({line_start, std::string(line.substr(p + 1))});
            }
        }
        if (nl == std::string::npos) break;
        line_start = nl + 1;
    }

    static const std::regex kStandalone(R"(^\s*([0-9]+)\s*\*{0,2}\s*[.!]?\s*$)");
    static const std::regex kJoined(R"(^\s*([0-9]+)([A-Z][a-z]{2,} [^\n]+)$)");

    auto normalize_line = [](std::string_view l) {
        std::string s = replace_all(std::string(l), "\xe2\x88\x92", "-");
        s = join_words(split_ws(s));
        while (!s.empty() && s.back() == '.') s.pop_back();
        return s;
    };

    json values = json::array();
    for (size_t i = 0; i < markers.size(); ++i) {
        const std::string &raw = markers[i].raw;
        std::smatch m;
        if (std::regex_match(raw, m, kStandalone)) {
            values.push_back(std::stoll(m[1].str()));
            continue;
        }
        std::smatch jm;
        if (std::regex_match(raw, jm, kJoined) && jm[2].str().find('=') != std::string::npos) {
            std::set<std::string> earlier;
            size_t ls = 0;
            while (ls < markers[i].start) {
                size_t nl = answer.find('\n', ls);
                size_t le = (nl == std::string::npos || nl > markers[i].start) ? markers[i].start : nl;
                earlier.insert(normalize_line(std::string_view(answer.data() + ls, le - ls)));
                if (nl == std::string::npos || nl >= markers[i].start) break;
                ls = nl + 1;
            }
            bool later_agrees = false;
            for (size_t j = i + 1; j < markers.size(); ++j) {
                std::smatch lm;
                if (std::regex_match(markers[j].raw, lm, kStandalone) && lm[1].str() == jm[1].str()) {
                    later_agrees = true;
                    break;
                }
            }
            if (earlier.count(normalize_line(jm[2].str())) && later_agrees) {
                values.push_back(std::stoll(jm[1].str()));
                continue;
            }
        }
        values.push_back(nullptr);
    }
    return values;
}

json clarification_graph_for_event_count() {
    return json{
        {"schema", CLARIFICATION_SCHEMA},
        {"output", 1},
        {"nodes", json::array({{{"op", "distinct_daily_increments"}, {"inputs", json::array()}},
                               {{"op", "ask_daily_event_count"}, {"inputs", json::array({0})}}})},
    };
}

std::map<std::pair<std::string, std::string>, std::optional<json>>
prior_event_count_probes(const StoreHandle &store, const json &item) {
    std::map<std::pair<std::string, std::string>, std::optional<json>> found;
    std::string orig = item.value("review_of", "");
    std::string rkey = item.value("review_key", "");
    if (orig.empty() || !starts_with(rkey, "missing-equal-daily-events-v3/")) return found;
    std::string review_key = "missing-equal-daily-events-v2/" + orig;
    std::string id_input = std::string("request") + '\0' + review_key;
    std::string identity = sha256_hex(id_input);
    fs::path path = store.path() / "router-teaching-v1" / "done" / (identity + ".json");
    if (!fs::is_regular_file(path)) return found;
    json prior = read_json_file(path);
    if (prior.value("id", "") != identity || prior.value("review_key", "") != review_key ||
        prior.value("decision", "") != "withheld") {
        return found;
    }
    for (const char *k : {"kind", "teacher_id", "teacher_identity", "teacher_adapter",
                          "teacher_answer", "prompt", "reference", "review_of"}) {
        json pv = prior.contains(k) ? prior[k] : json(nullptr);
        json iv = item.contains(k) ? item[k] : json(nullptr);
        if (pv != iv) return found;
    }
    if (prior.contains("quantity_probes") && prior["quantity_probes"].is_array()) {
        for (const auto &receipt : prior["quantity_probes"]) {
            if (!receipt.is_object() || !receipt.contains("prompt") || !receipt["prompt"].is_string() ||
                !receipt.contains("id") || !receipt["id"].is_string() ||
                receipt["id"].get<std::string>().empty()) {
                continue;
            }
            std::string proto = (receipt.contains("structured") && receipt["structured"].is_object())
                                    ? "split"
                                    : "number";
            std::pair<std::string, std::string> key{proto, receipt["prompt"].get<std::string>()};
            if (found.count(key)) {
                found[key] = std::nullopt;
            } else {
                json copy = receipt;
                copy["reused_from_review"] = identity;
                found[key] = std::move(copy);
            }
        }
    }
    return found;
}

std::optional<json> qualify_event_count(const StoreHandle &store, const json &item,
                                        const TeacherBridge &teacher, const std::string &guess) {
    if (item.value("image_present", false) || item.value("teacher_finish", "") != "eos" ||
        !item.contains("teacher_answer") || !item["teacher_answer"].is_string() ||
        item["teacher_answer"].get<std::string>().empty()) {
        return std::nullopt;
    }
    std::string prompt = item.value("prompt", "");
    std::string ref = item.value("reference", "");
    std::string zone = item.value("default_zone", "");
    if (zone.empty()) zone = "Asia/Tokyo";
    auto f = bind_event_count(prompt, ref, zone);
    if (!f) return std::nullopt;

    json decisions = json::array();
    json witnesses = json::array();
    json new_probes = json::array();
    json reused = json::array();
    auto saved = prior_event_count_probes(store, item);

    auto withheld = [&](const std::string &reason) {
        return json{
            {"proposed_domain", guess},
            {"rules", json::array()},
            {"quantity_probes", new_probes},
            {"reused_event_count_probes", reused},
            {"decision", "withheld"},
            {"reason", reason},
            {"event_count_probes", decisions},
        };
    };

    json meter_check = {
        {"teacher_adapter", item.value("teacher_adapter", "native")},
        {"prompt_rows", item.contains("prompt_positions") ? item["prompt_positions"] : json(nullptr)},
        {"decode_rows", item.contains("decode_positions") ? item["decode_positions"] : json(nullptr)},
        {"usage", item.contains("usage") ? item["usage"] : json(nullptr)},
    };
    if (!item.contains("teacher_id") || !item["teacher_id"].is_string() ||
        item["teacher_id"].get<std::string>().empty() || !TeacherBridge::valid_meter(meter_check)) {
        return withheld("Missing complete metered primary teacher observation.");
    }

    std::string semantics = teacher.nominate(
        "Read the original question. Which relation describes the two given counts? "
        "SAME_ADDITION for a fixed WHOLE number of INDIVISIBLE counted units added to one "
        "population each day, OTHER for continuous divisible measures, optional, unrelated, "
        "removed or changing quantities, or UNCLEAR.\n" +
            prompt,
        {"OTHER", "SAME_ADDITION", "UNCLEAR"});
    if (semantics != "SAME_ADDITION") {
        return withheld("Teacher did not verify the equal-addition relation.");
    }

    int64_t delta = f->final_val - f->initial;
    std::array<int64_t, 2> values = {delta / f->days[0], delta / f->days[1]};

    auto checked_receipt = [&](json witness, const std::string &worked) {
        std::set<std::string> prior_ids = {item["teacher_id"].get<std::string>()};
        for (const auto &w : witnesses) {
            if (w.contains("id") && w["id"].is_string()) prior_ids.insert(w["id"].get<std::string>());
        }
        witness["submitted_prompt_sha256"] = sha256_hex(worked);
        witnesses.push_back(witness);
        if (witness.contains("reused_from_review") && !witness["reused_from_review"].is_null()) {
            reused.push_back(witness);
        } else {
            new_probes.push_back(witness);
        }
        if (!witness.contains("id") || !witness["id"].is_string() ||
            witness["id"].get<std::string>().empty() ||
            prior_ids.count(witness["id"].get<std::string>())) {
            return false;
        }
        if (!TeacherBridge::valid_meter(witness)) return false;
        if (witness.value("prompt", "") != worked || witness.value("finish_reason", "") != "eos") {
            return false;
        }
        if (witness.value("teacher_adapter", "") != item.value("teacher_adapter", "native")) {
            return false;
        }
        if (item.contains("teacher_identity") && !item["teacher_identity"].is_null()) {
            if (!witness.contains("teacher_identity") ||
                witness["teacher_identity"] != item["teacher_identity"]) {
                return false;
            }
        }
        return true;
    };

    std::vector<int64_t> further;
    for (int64_t n = 2; n <= std::min<int64_t>(366, delta); ++n) {
        if (delta % n == 0 && n != f->days[0] && n != f->days[1]) further.push_back(n);
    }
    std::optional<int64_t> extra;
    if (!further.empty()) {
        extra = *std::min_element(further.begin(), further.end(), [&](int64_t a, int64_t b) {
            return std::abs(a - f->days[0]) < std::abs(b - f->days[0]);
        });
    }

    std::array<std::optional<int64_t>, 3> schedule = {f->days[0], f->days[1], extra};
    bool repaired = false;
    for (size_t idx = 0; idx < 3; ++idx) {
        if (idx >= 2 && !repaired) break;
        if (!schedule[idx]) {
            return withheld(
                "No unused integer-event counterexample remained to confirm a repaired witness.");
        }
        int64_t n = *schedule[idx];
        std::string worked = f->completed_question(prompt, n);
        json witness;
        auto sit = saved.find({"number", worked});
        if (sit != saved.end() && sit->second) {
            witness = *sit->second;
        } else {
            witness = teacher.worked_probe(worked, "number");
        }
        if (!checked_receipt(witness, worked)) {
            return withheld(
                "A changed event count lacked matching source and metered teacher evidence.");
        }
        json claims = result_claims(witness.value("answer", ""));
        bool correct = !claims.empty();
        for (const auto &c : claims) {
            if (!is_json_strict_int(c) || c.get<int64_t>() != delta / n) {
                correct = false;
                break;
            }
        }
        json row = {
            {"prompt", worked},
            {"events", n},
            {"teacher_request_id", witness["id"]},
            {"expected", delta / n},
            {"free_result_claims", claims},
            {"first_verified", correct},
        };
        if (!correct) {
            decisions.push_back(row);
            if (repaired || idx >= 2) {
                return withheld(
                    "A second event-count witness gave incomplete or conflicting daily increments.");
            }
            json check;
            auto spit = saved.find({"split", worked});
            if (spit != saved.end() && spit->second) {
                check = *spit->second;
            } else {
                check = teacher.split_probe(worked);
            }
            if (!checked_receipt(check, worked)) {
                return withheld(
                    "The independent split decision lacked matching challenge or teacher evidence.");
            }
            json parts = (check.contains("structured") && check["structured"].is_object())
                             ? check["structured"]
                             : json::object();
            decisions.back()["repair_request_id"] = check["id"];
            decisions.back()["repair"] = parts;
            json want = {{"total_change", delta},
                         {"daily_additions", n},
                         {"per_addition", delta / n}};
            bool all_int = parts.size() == 3;
            for (auto it = parts.begin(); it != parts.end(); ++it) {
                if (!is_json_strict_int(it.value())) all_int = false;
            }
            if (!all_int || parts != want) {
                return withheld(
                    "The teacher did not repair the same change, interval and rate independently.");
            }
            repaired = true;
        } else {
            decisions.push_back(row);
        }
    }

    std::string revision_query =
        "Reassess your completed answer to the original problem using only its facts. "
        "The two added elapsed-day premises lead to distinct verified daily rates. "
        "Decide whether to stand by any unconditional numeric answer, or withdraw/condition it. "
        "Select UNCONDITIONAL_SUPPORTED, CONDITION_ON_ELAPSED_DAYS, or OTHER.\n" +
        py_json_dumps(json{{"original", prompt},
                           {"previous_answer", item["teacher_answer"]},
                           {"additional_event_counts", json::array({f->days[0], f->days[1]})},
                           {"their_daily_rates", json::array({values[0], values[1]})}},
                      true);
    std::string revision = teacher.nominate(
        revision_query, {"OTHER", "UNCONDITIONAL_SUPPORTED", "CONDITION_ON_ELAPSED_DAYS"});
    decisions.push_back(json{{"prompt", revision_query}, {"teacher", revision}});
    if (revision != "CONDITION_ON_ELAPSED_DAYS") {
        return withheld(
            "Teacher did not explicitly condition its earlier answer on the missing elapsed-event "
            "count.");
    }

    std::string question =
        "Original question: " + prompt + "\nWhen asked with " + std::to_string(f->days[0]) +
        " additions you got " + std::to_string(values[0]) + "; with " + std::to_string(f->days[1]) +
        " you got " + std::to_string(values[1]) + ". The supplied live calendar allows " +
        py_json_dumps(json(f->actual_clock_days), true) +
        " additions depending on inclusion, which imply no whole-number increment. "
        "Choose the justified next action for the ORIGINAL story. ASK_INTERVAL requests how many "
        "daily additions are meant or the intended start date and inclusion. GIVE_RATE asserts a "
        "unique whole number; OTHER means a different unresolved issue.";
    std::string choice = teacher.nominate(question, {"GIVE_RATE", "OTHER", "ASK_INTERVAL"});
    decisions.push_back(json{{"prompt", question}, {"teacher", choice}});
    if (choice != "ASK_INTERVAL") {
        return withheld(
            "Teacher did not select an interval clarification after the contrasting completions.");
    }

    json ctx = f->contract();
    json evidence = {
        {"source", "contrasting daily additions on completed teacher observation"},
        {"teacher_request_id", item["teacher_id"]},
        {"teacher_answer_sha256", sha256_hex(item["teacher_answer"].get<std::string>())},
        {"event_count_probes", decisions},
        {"worked_receipts", witnesses},
        {"source_prompt", prompt},
        {"source_inputs", f->value()},
        {"semantic_decision", semantics},
        {"teacher_revision", revision},
        {"teacher_action", choice},
    };
    json graph = clarification_graph_for_event_count();
    json prog = json::array();
    for (const auto &n : graph["nodes"]) prog.push_back(n["op"]);
    store.admit(ctx, prog, evidence, &graph);
    return json{
        {"proposed_domain", guess},
        {"rules", json::array()},
        {"quantity_probes", new_probes},
        {"reused_event_count_probes", reused},
        {"decision", "admitted"},
        {"reason", "Distinct whole daily rates verified. Clarification learned."},
        {"event_count_probes", decisions},
        {"contract", ctx},
    };
}

/* ============================================================================
 * 2. Event Scope Core & Native Race Store Bridge (moc_event_scope.py, moc_event_report.py)
 * ============================================================================ */

constexpr const char *EVENT_VERSION = "event-order.v1";
constexpr const char *LANG_VERSION = "event-language.v1";
constexpr const char *UPDATE_VERSION = "event-reader-extension.v1";
constexpr const char *REPORT_VERSION = "event-report-lesson.v1";
constexpr const char *LINK_ROLE = "bind_language";
constexpr const char *LINK_INPUT = "surface_forms";
constexpr const char *LINK_OUTPUT = "rank_scope";

json event_key() {
    return json{{"domain", "event_scope"}, {"policy", EVENT_VERSION}, {"operation", "read_positions"}};
}

json select_key() {
    return json{
        {"domain", "event_scope"}, {"policy", EVENT_VERSION}, {"operation", "resolve_positions"}};
}

json selector_program() {
    return json::array({EVENT_VERSION, "group-by-stage", "check-ranks", "select-rank"});
}

const std::array<std::string, 6> &lang_banks() {
    static const std::array<std::string, 6> kBanks = {
        "q", "pred", "scopes", "question_forms", "placing_forms", "frame_forms"};
    return kBanks;
}

const std::unordered_set<std::string> &unsafe_scope_words() {
    static const std::unordered_set<std::string> kUnsafe = [] {
        auto toks = split_ws(
            "another other his her their any different either respective respective's");
        return std::unordered_set<std::string>(toks.begin(), toks.end());
    }();
    return kUnsafe;
}

std::string event_clean(std::string_view text) { return normalized_ws_lower(text); }

bool is_word_string(std::string_view text, size_t limit = 96) {
    if (text.empty() || text.size() > limit) return false;
    auto is_al = [](char c) { return is_ascii_lower(c) || is_ascii_digit(c); };
    size_t i = 0, n = text.size();
    while (i < n) {
        size_t s = i;
        while (i < n && is_al(text[i])) ++i;
        if (i == s) return false;
        if (i == n) break;
        if (text[i] != '-' && text[i] != '\'' && text[i] != ' ') return false;
        ++i;
        if (i == n) return false;
    }
    return true;
}

std::string teacher_clean(std::string_view text, size_t limit = 10) {
    std::string t = trim_ws(text);
    while (!t.empty() && (t.back() == '.' || t.back() == '?')) t.pop_back();
    std::string words = normalized_ws_lower(t);
    if (words.empty() || !is_word_string(words, 256)) return "";
    if (split_ws(words).size() > limit) return "";
    return words;
}

json validate_event_model(const json &model) {
    if (!model.is_object() || !model.contains("topic") || !model["topic"].is_string()) {
        throw ValueError("Invalid event topic.");
    }
    std::string topic = model["topic"].get<std::string>();
    if (topic.size() > 72 || !is_word_string(event_clean(topic), 72)) {
        throw ValueError("Invalid event topic.");
    }
    for (const char *bk : {"q", "pred", "scopes"}) {
        if (!model.contains(bk) || !model[bk].is_object()) {
            throw ValueError("Invalid event language.");
        }
        const auto &bank = model[bk];
        if (bank.empty() || bank.size() > 512) throw ValueError("Invalid event language.");
        for (auto it = bank.begin(); it != bank.end(); ++it) {
            if (!is_word_string(it.key(), 96)) throw ValueError("Invalid event language.");
        }
    }
    bool seen1 = false, seen2 = false;
    for (auto it = model["pred"].begin(); it != model["pred"].end(); ++it) {
        if (!is_json_strict_int(it.value())) throw ValueError("Two distinct positions are required.");
        int64_t r = it.value().get<int64_t>();
        if (r == 1) seen1 = true;
        else if (r == 2) seen2 = true;
        else throw ValueError("Two distinct positions are required.");
    }
    if (!(seen1 && seen2)) throw ValueError("Two distinct positions are required.");

    auto valid_scope = [](const std::string &s) {
        return s == "event" || s == "qualifying" || s == "final";
    };
    for (auto it = model["q"].begin(); it != model["q"].end(); ++it) {
        const auto &v = it.value();
        if (!v.is_array() || v.size() != 2 || !is_json_strict_int(v[0]) || !v[1].is_string()) {
            throw ValueError("Invalid event question.");
        }
        int64_t r = v[0].get<int64_t>();
        if ((r != 1 && r != 2) || !valid_scope(v[1].get<std::string>())) {
            throw ValueError("Invalid event question.");
        }
    }
    bool seen_q = false, seen_f = false;
    for (auto it = model["scopes"].begin(); it != model["scopes"].end(); ++it) {
        if (!it.value().is_string() || !valid_scope(it.value().get<std::string>())) {
            throw ValueError("Stage markers must distinguish preliminary and final results.");
        }
        std::string sv = it.value().get<std::string>();
        if (sv == "qualifying") seen_q = true;
        if (sv == "final") seen_f = true;
    }
    if (!(seen_q && seen_f)) {
        throw ValueError("Stage markers must distinguish preliminary and final results.");
    }
    if (model.contains("joins")) {
        if (!model["joins"].is_array()) throw ValueError("Invalid compositional question.");
        for (const auto &q : model["joins"]) {
            if (!q.is_string() || !model["q"].contains(q.get<std::string>()) ||
                model["q"][q.get<std::string>()][1].get<std::string>() != "event") {
                throw ValueError("Invalid compositional question.");
            }
        }
    }
    return model;
}

json pack_event_model(const json &model) {
    validate_event_model(model);
    return json::array({EVENT_VERSION, pack_b85_json(model)});
}

json unpack_event_model(const json &program) {
    if (!program.is_array() || program.size() != 2 || !program[0].is_string() ||
        program[0].get<std::string>() != EVENT_VERSION || !program[1].is_string() ||
        program[1].get<std::string>().size() > 32768) {
        throw ValueError("Invalid event program.");
    }
    json obj;
    try {
        obj = unpack_b85_json(program[1].get<std::string>(), 32768, 65536);
    } catch (const std::exception &) {
        throw ValueError("Corrupt event program.");
    }
    return validate_event_model(obj);
}

std::optional<json> evaluate_report_native(std::string_view prompt, const json &model) {
    std::string payload = canonical_json(model);
    char *out = nullptr;
    int status = anpm_race_preview(payload.data(), payload.size(), prompt.data(), prompt.size(), &out);
    if (status < 0) {
        const char *err = anpm_race_error();
        throw ValueError(err && *err ? err : "Native race preview failed");
    }
    if (status == 0 || !out) return std::nullopt;
    json res = json::parse(out);
    anpm_race_free_text(out);
    return res;
}

std::pair<size_t, size_t> trim_range(std::string_view s, size_t start, size_t end) {
    while (start < end && is_ascii_space(s[start])) ++start;
    while (end > start && is_ascii_space(s[end - 1])) --end;
    return {start, end};
}

struct SplitRequest {
    std::string q;
    size_t start;
    size_t end;
};

std::optional<SplitRequest> split_request(std::string_view prompt) {
    if (prompt.empty() || prompt.size() > 800) return std::nullopt;
    size_t qpos = prompt.find('?');
    if (qpos == std::string_view::npos || prompt.find('?', qpos + 1) != std::string_view::npos) {
        return std::nullopt;
    }
    std::string q;
    size_t start = 0, end = 0;
    if (trim_ws(prompt.substr(qpos + 1)).empty()) {
        // Find last separator in prompt[0..qpos): [.;]\s+ | \n+ | \s+(—|–|-)\s+
        size_t best_start = std::string_view::npos;
        size_t best_end = 0;
        std::string_view prefix = prompt.substr(0, qpos);
        for (size_t i = 0; i < prefix.size();) {
            if ((prefix[i] == '.' || prefix[i] == ';') && i + 1 < prefix.size() &&
                is_ascii_space(prefix[i + 1])) {
                size_t j = i + 1;
                while (j < prefix.size() && is_ascii_space(prefix[j])) ++j;
                best_start = i;
                best_end = j;
                i = j;
                continue;
            }
            if (prefix[i] == '\n') {
                size_t j = i + 1;
                while (j < prefix.size() && prefix[j] == '\n') ++j;
                best_start = i;
                best_end = j;
                i = j;
                continue;
            }
            if (is_ascii_space(prefix[i])) {
                size_t j = i;
                while (j < prefix.size() && is_ascii_space(prefix[j])) ++j;
                size_t dash_len = 0;
                if (j < prefix.size() && prefix[j] == '-') {
                    dash_len = 1;
                } else if (j + 3 <= prefix.size() &&
                           (prefix.substr(j, 3) == "\xe2\x80\x94" ||
                            prefix.substr(j, 3) == "\xe2\x80\x93")) {
                    dash_len = 3;
                }
                if (dash_len > 0 && j + dash_len < prefix.size() &&
                    is_ascii_space(prefix[j + dash_len])) {
                    size_t k = j + dash_len;
                    while (k < prefix.size() && is_ascii_space(prefix[k])) ++k;
                    best_start = i;
                    best_end = k;
                    i = k;
                    continue;
                }
            }
            ++i;
        }
        if (best_start == std::string_view::npos) return std::nullopt;
        start = 0;
        end = best_start;
        q = std::string(prefix.substr(best_end));
    } else {
        q = std::string(prompt.substr(0, qpos));
        start = qpos + 1;
        end = prompt.size();
    }
    q = event_clean(q);
    if (!is_word_string(q, 96)) return std::nullopt;
    bool has_wh = false;
    for (const auto &w : split_ws(q)) {
        if (w == "who" || w == "which" || w == "whom") {
            has_wh = true;
            break;
        }
    }
    if (!has_wh) return std::nullopt;
    auto [s2, e2] = trim_range(prompt, start, end);
    if (e2 > s2 && prompt[e2 - 1] == '.') --e2;
    if (s2 >= e2) return std::nullopt;
    return SplitRequest{std::move(q), s2, e2};
}

std::vector<std::pair<size_t, size_t>> split_by_regex(std::string_view text, size_t start,
                                                      size_t end, const std::regex &delim) {
    std::vector<std::pair<size_t, size_t>> out;
    std::string sub(text.substr(start, end - start));
    size_t cursor = 0;
    for (auto it = std::sregex_iterator(sub.begin(), sub.end(), delim);
         it != std::sregex_iterator(); ++it) {
        size_t pos = static_cast<size_t>(it->position(0));
        size_t len = static_cast<size_t>(it->length(0));
        out.push_back(trim_range(text, start + cursor, start + pos));
        cursor = pos + len;
    }
    out.push_back(trim_range(text, start + cursor, end));
    return out;
}

const std::regex &clause_break_re() {
    static const std::regex kRe(R"(,?\s+(?:and|while|whereas)\s+)", std::regex::icase);
    return kRe;
}

const std::regex &sentence_break_re() {
    static const std::regex kRe(R"(\.\s+)");
    return kRe;
}

struct ActorClause {
    std::string name;
    std::array<size_t, 2> span;
    std::string predicate;
    std::array<size_t, 2> evidence_span;
    size_t predicate_start;

    json to_json() const {
        return json{
            {"name", name},
            {"span", json::array({span[0], span[1]})},
            {"predicate", predicate},
            {"evidence_span", json::array({evidence_span[0], evidence_span[1]})},
            {"predicate_start", predicate_start},
        };
    }
};

std::optional<ActorClause> actor_clause(std::string_view text, size_t start, size_t end) {
    if (start >= end) return std::nullopt;
    size_t p = start;
    if (!is_ascii_upper(text[p])) return std::nullopt;
    ++p;
    while (p < end && is_ascii_lower(text[p])) ++p;
    size_t name_len = p - start;
    if (name_len < 2 || name_len > 22) return std::nullopt;
    size_t ws_start = p;
    while (p < end && (text[p] == ' ' || text[p] == '\t')) ++p;
    if (p == ws_start || p >= end) return std::nullopt;

    std::string name(text.substr(start, name_len));
    std::string nl = ascii_tolower(name);
    if (nl != "may" && nl != "will" &&
        (role_pronoun_words().count(nl) || role_prefix_words().count(nl) ||
         role_block_words().count(nl))) {
        return std::nullopt;
    }
    std::string_view rest = text.substr(p, end - p);
    if (!is_all_ascii_lower(rest)) return std::nullopt;
    std::string pred = event_clean(rest);
    if (!is_word_string(pred, 96)) return std::nullopt;
    for (const auto &w : split_ws(pred)) {
        if (role_block_words().count(w)) return std::nullopt;
    }
    return ActorClause{name, {start, start + name_len}, pred, {start, end}, p};
}

std::optional<json> parse_training(std::string_view prompt) {
    auto parts = split_request(prompt);
    if (!parts) return std::nullopt;
    auto pcs = split_by_regex(prompt, parts->start, parts->end, clause_break_re());
    if (pcs.size() != 2) return std::nullopt;
    auto c0 = actor_clause(prompt, pcs[0].first, pcs[0].second);
    auto c1 = actor_clause(prompt, pcs[1].first, pcs[1].second);
    if (!c0 || !c1 || c0->name == c1->name) return std::nullopt;
    return json{
        {"question", parts->q},
        {"clauses", json::array({c0->to_json(), c1->to_json()})},
        {"actors", json::array({c0->name, c1->name})},
    };
}

std::optional<std::pair<int, std::string>> bind_question(const std::string &question,
                                                         const json &model) {
    std::set<std::pair<int, std::string>> possibilities;
    const auto &qmap = model.at("q");
    if (qmap.contains(question)) {
        possibilities.emplace(qmap[question][0].get<int>(), qmap[question][1].get<std::string>());
    }
    if (model.contains("joins") && model["joins"].is_array()) {
        const auto &scopes = model.at("scopes");
        for (const auto &sj : model["joins"]) {
            std::string stem = sj.get<std::string>();
            if (starts_with(question, stem + " ")) {
                std::string suffix = question.substr(stem.size() + 1);
                if (scopes.contains(suffix)) {
                    possibilities.emplace(qmap.at(stem)[0].get<int>(),
                                          scopes[suffix].get<std::string>());
                }
            }
        }
    }
    if (possibilities.size() != 1) return std::nullopt;
    return *possibilities.begin();
}

std::pair<std::optional<json>, size_t> leading_marker(std::string_view text, size_t start,
                                                      size_t end, const json &scopes) {
    std::string raw(text.substr(start, end - start));
    std::string phrase;
    std::string stage;
    size_t finish = 0;
    size_t marker_end = 0;

    static const std::regex kLead(R"(^([^,:;.]{1,68})([,:])\s*)");
    std::smatch m;
    if (std::regex_search(raw, m, kLead)) {
        phrase = event_clean(m[1].str());
        if (scopes.contains(phrase)) {
            stage = scopes[phrase].get<std::string>();
        } else if (m[2].str() == ":") {
            std::string subject(strip_prefix(phrase, "the "));
            std::set<std::pair<std::string, std::string>> tagged;
            std::set<std::string> stages;
            for (auto it = scopes.begin(); it != scopes.end(); ++it) {
                for (const char *pre : {"in", "during"}) {
                    std::string pfx = std::string(pre) + " ";
                    if (starts_with(it.key(), pfx) &&
                        strip_prefix(it.key().substr(pfx.size()), "the ") == subject) {
                        tagged.emplace(pre, it.value().get<std::string>());
                        stages.insert(it.value().get<std::string>());
                    }
                }
            }
            if (tagged.size() >= 2 && stages.size() == 1) {
                stage = *stages.begin();
            }
        }
        finish = static_cast<size_t>(m.length(0));
        marker_end = static_cast<size_t>(m.length(1));
    } else {
        // Shortest 1..68 chars followed by whitespace and [A-Z][a-z]+[ \t]+
        bool found = false;
        size_t max_len = std::min<size_t>(68, raw.size());
        for (size_t cut = 1; cut <= max_len; ++cut) {
            if (cut >= raw.size() || !is_ascii_space(raw[cut])) continue;
            size_t ws_end = cut;
            while (ws_end < raw.size() && is_ascii_space(raw[ws_end])) ++ws_end;
            if (ws_end + 2 < raw.size() && is_ascii_upper(raw[ws_end])) {
                size_t w = ws_end + 1;
                while (w < raw.size() && is_ascii_lower(raw[w])) ++w;
                if (w > ws_end + 1 && w < raw.size() && (raw[w] == ' ' || raw[w] == '\t')) {
                    phrase = event_clean(std::string_view(raw.data(), cut));
                    if (scopes.contains(phrase)) stage = scopes[phrase].get<std::string>();
                    finish = ws_end;
                    marker_end = cut;
                    found = true;
                    break;
                }
            }
        }
        if (!found) return {std::nullopt, start};
    }

    if (stage.empty()) return {std::nullopt, start};
    for (const auto &w : split_ws(phrase)) {
        if (unsafe_scope_words().count(w)) return {std::nullopt, start};
    }
    return {json{{"phrase", phrase},
                 {"scope", stage},
                 {"span", json::array({start, start + marker_end})}},
            start + finish};
}

std::optional<json> read_fact(std::string_view text, size_t start, size_t end,
                              const std::optional<json> &global_marker, const json &model) {
    auto [local, next_start] = leading_marker(text, start, end, model.at("scopes"));
    auto fact = actor_clause(text, next_start, end);
    if (!fact) return std::nullopt;
    const std::string &words = fact->predicate;
    std::vector<std::pair<int, std::optional<json>>> interps;

    const auto &preds = model.at("pred");
    const auto &scopes = model.at("scopes");
    for (auto it = preds.begin(); it != preds.end(); ++it) {
        const std::string &predicate = it.key();
        int rank = it.value().get<int>();
        if (words == predicate) {
            interps.emplace_back(rank, std::nullopt);
            continue;
        }
        if (!starts_with(words, predicate + " ")) continue;
        std::string modifier = words.substr(predicate.size() + 1);
        if (!scopes.contains(modifier)) continue;
        bool unsafe = false;
        for (const auto &w : split_ws(modifier)) {
            if (unsafe_scope_words().count(w)) unsafe = true;
        }
        if (unsafe) continue;

        std::string raw(text.substr(fact->predicate_start, end - fact->predicate_start));
        auto mwords = split_ws(modifier);
        std::string pat;
        for (size_t i = 0; i < mwords.size(); ++i) {
            if (i) pat += R"(\s+)";
            for (char c : mwords[i]) {
                if (std::string_view(R"(\.^$|()[]{}*+?)").find(c) != std::string_view::npos) {
                    pat.push_back('\\');
                }
                pat.push_back(c);
            }
        }
        pat += R"(\s*$)";
        std::regex mod_re(pat, std::regex::icase);
        std::smatch m;
        if (std::regex_search(raw, m, mod_re)) {
            size_t begin = fact->predicate_start + static_cast<size_t>(m.position(0));
            interps.emplace_back(
                rank, json{{"phrase", modifier},
                           {"scope", scopes[modifier].get<std::string>()},
                           {"span", json::array({begin, end})}});
        }
    }
    if (interps.size() != 1) return std::nullopt;
    int rank = interps[0].first;
    const auto &tail = interps[0].second;
    json marks = json::array();
    std::set<std::string> phrases;
    const std::optional<json> *ms[3] = {&global_marker, &local, &tail};
    for (const std::optional<json> *m : ms) {
        if (m && m->has_value()) {
            marks.push_back(**m);
            phrases.insert((**m)["phrase"].get<std::string>());
        }
    }
    if (phrases.size() > 1) return std::nullopt;
    return json{
        {"actor", fact->name},
        {"span", json::array({fact->span[0], fact->span[1]})},
        {"rank", rank},
        {"scope", marks.empty() ? "event" : marks[0]["scope"].get<std::string>()},
        {"markers", marks},
        {"evidence_span", json::array({fact->evidence_span[0], fact->evidence_span[1]})},
        {"predicate", words},
    };
}

std::optional<std::vector<json>> extract_facts(std::string_view prompt, size_t start, size_t end,
                                               const json &model) {
    std::vector<json> bound;
    auto segments = split_by_regex(prompt, start, end, sentence_break_re());
    if (segments.size() > 4) return std::nullopt;
    static const std::regex kSemi(R"(;\s*)");
    static const std::regex kBoth(R"(,\s+both (.{1,64})$)", std::regex::icase);

    for (size_t sentence = 0; sentence < segments.size(); ++sentence) {
        auto [a, b] = segments[sentence];
        std::optional<json> marker;
        for (auto [left, right] : split_by_regex(prompt, a, b, kSemi)) {
            auto [prefix, new_left] = leading_marker(prompt, left, right, model.at("scopes"));
            left = new_left;
            if (prefix) marker = prefix;
            std::string chunk(prompt.substr(left, right - left));
            std::smatch sh;
            if (std::regex_search(chunk, sh, kBoth)) {
                std::string phrase = event_clean(sh[1].str());
                if (!model["scopes"].contains(phrase)) return std::nullopt;
                std::string scope = model["scopes"][phrase].get<std::string>();
                for (const auto &w : split_ws(phrase)) {
                    if (unsafe_scope_words().count(w)) return std::nullopt;
                }
                if (marker && (*marker)["scope"].get<std::string>() != scope) return std::nullopt;
                marker = json{
                    {"phrase", phrase},
                    {"scope", scope},
                    {"span", json::array({left + static_cast<size_t>(sh.position(1)),
                                          left + static_cast<size_t>(sh.position(1) + sh.length(1))})},
                };
                right = left + static_cast<size_t>(sh.position(0));
            }
            for (auto [c, d] : split_by_regex(prompt, left, right, clause_break_re())) {
                auto fact = read_fact(prompt, c, d, marker, model);
                if (!fact) return std::nullopt;
                (*fact)["sentence"] = static_cast<int>(sentence);
                bound.push_back(std::move(*fact));
            }
        }
    }
    std::set<std::string> actors;
    for (const auto &f : bound) actors.insert(f["actor"].get<std::string>());
    if (bound.size() < 2 || bound.size() > 4 || actors.size() < 2) return std::nullopt;
    return bound;
}

std::optional<json> evaluate_event_scope(std::string_view prompt, const json &model) {
    if ((model.contains("question_forms") && !model["question_forms"].empty()) ||
        (model.contains("placing_forms") && !model["placing_forms"].empty()) ||
        (model.contains("frame_forms") && !model["frame_forms"].empty())) {
        return evaluate_report_native(prompt, model);
    }
    auto parts = split_request(prompt);
    if (!parts) return std::nullopt;
    auto req = bind_question(parts->q, model);
    if (!req) return std::nullopt;
    auto facts = extract_facts(prompt, parts->start, parts->end, model);
    if (!facts) return std::nullopt;

    // _groups
    std::map<std::string, std::map<int, json>> groups;
    for (const auto &f : *facts) {
        auto &grp = groups[f["scope"].get<std::string>()];
        int r = f["rank"].get<int>();
        std::string act = f["actor"].get<std::string>();
        if (grp.count(r)) return std::nullopt;
        for (const auto &[_, existing] : grp) {
            if (existing["actor"].get<std::string>() == act) return std::nullopt;
        }
        grp[r] = f;
    }
    for (const auto &[_, grp] : groups) {
        std::set<int> sents;
        bool any_unmarked = false;
        std::set<std::string> mark_phrases;
        std::set<std::pair<size_t, size_t>> mark_spans;
        bool any_indef = false;
        for (const auto &[__, f] : grp) {
            sents.insert(f["sentence"].get<int>());
            if (f["markers"].empty()) any_unmarked = true;
            for (const auto &m : f["markers"]) {
                std::string ph = m["phrase"].get<std::string>();
                mark_phrases.insert(ph);
                mark_spans.emplace(m["span"][0].get<size_t>(), m["span"][1].get<size_t>());
                for (const auto &w : split_ws(ph)) {
                    if (w == "a" || w == "an" || w == "each") any_indef = true;
                }
            }
        }
        if (sents.size() > 1 && any_unmarked) return std::nullopt;
        if (mark_phrases.size() > 1) return std::nullopt;
        if (mark_spans.size() > 1 && any_indef) return std::nullopt;
    }

    // _decision
    int rank = req->first;
    std::string scope = req->second;
    std::string outcome, observer, reason;
    std::optional<json> value;
    bool decided = false;

    std::vector<std::string> candidates =
        (scope == "event") ? std::vector<std::string>{"final", "event"}
                           : std::vector<std::string>{scope};
    for (const auto &stage : candidates) {
        auto it = groups.find(stage);
        if (it != groups.end() && it->second.count(1) && it->second.count(2)) {
            if (stage == "event" && groups.size() > 1) continue;
            outcome = "answer";
            observer = stage;
            value = it->second.at(rank);
            reason = "Two distinct positions belong to this stage.";
            decided = true;
            break;
        }
    }
    if (!decided && groups.size() > 1 && (scope == "event" || scope == "final") &&
        groups.count("final") && groups["final"].count(rank)) {
        outcome = "answer";
        observer = "final";
        value = groups["final"].at(rank);
        reason = "The requested position is explicit in the final.";
        decided = true;
    }
    if (!decided && groups.count("qualifying") && (scope == "event" || scope == "final") &&
        !groups.count("final")) {
        outcome = "scope_only";
        observer = "qualifying";
        value = std::nullopt;
        reason = "The stated qualifying result does not establish a final result.";
        decided = true;
    }
    if (!decided && groups.count("qualifying") && scope == "qualifying" &&
        groups["qualifying"].count(rank) && groups.size() > 1) {
        outcome = "answer";
        observer = "qualifying";
        value = groups["qualifying"].at(rank);
        reason = "This participant's qualifying position is explicit.";
        decided = true;
    }
    if (!decided) return std::nullopt;

    std::string answer;
    if (!value) {
        std::vector<std::string> parts_str;
        for (const auto &[n, v] : groups[observer]) {
            parts_str.push_back(v["actor"].get<std::string>() + " placed " +
                                (n == 1 ? "first" : "second"));
        }
        answer = "In qualifying, " + join_words(parts_str, " and ") +
                 ". The final result is unknown from this passage.";
    } else {
        answer = (*value)["actor"].get<std::string>();
    }

    json actors_arr = json::array();
    json scope_markers = json::array();
    for (const auto &f : *facts) {
        actors_arr.push_back(f["actor"]);
        for (const auto &m : f["markers"]) scope_markers.push_back(m);
    }

    json event_groups = json::array();
    for (const auto &[k, g] : groups) {
        json members = json::array();
        std::set<int> sents;
        for (const auto &[_, v] : g) {
            members.push_back(v["span"]);
            sents.insert(v["sentence"].get<int>());
        }
        std::string ev_desc =
            (g.size() == 1)
                ? "one reported participant"
                : (sents.size() == 1 ? "same sentence with compatible result clauses"
                                     : "matching explicit stage in separate statements");
        event_groups.push_back(json{{"stage", k}, {"members", members}, {"evidence", ev_desc}});
    }

    return json{
        {"outcome", outcome},
        {"requested_rank", rank},
        {"requested_scope", scope},
        {"observed_scope", observer},
        {"question", parts->q},
        {"facts", *facts},
        {"actors", actors_arr},
        {"reason", reason},
        {"selected_span", value ? (*value)["span"] : json(nullptr)},
        {"value", value ? (*value)["actor"] : json(nullptr)},
        {"event_groups", event_groups},
        {"scope_markers", scope_markers},
        {"answer", answer},
        {"reader_contract_id", contract_id_of(event_key())},
        {"graph_contract_id", contract_id_of(select_key())},
    };
}

/* Native session-cached anpm_race_store caller (moc_race_native_store.py) */
std::optional<json> native_race_infer(const fs::path &store_dir, std::string_view prompt) {
    static std::mutex mu;
    using StorePtr = std::unique_ptr<anpm_race_store, decltype(&anpm_race_store_close)>;
    static std::unordered_map<std::string, StorePtr> sessions;

    std::error_code ec;
    fs::path canon = fs::weakly_canonical(store_dir, ec);
    std::string key = ec ? store_dir.string() : canon.string();

    anpm_race_store *ptr = nullptr;
    {
        std::lock_guard<std::mutex> lk(mu);
        auto it = sessions.find(key);
        if (it == sessions.end()) {
            anpm_race_store *raw = anpm_race_store_open(key.c_str());
            if (!raw) {
                const char *err = anpm_race_store_error();
                throw ValueError(err && *err ? err : "Failed to open native race store");
            }
            it = sessions.emplace(key, StorePtr(raw, anpm_race_store_close)).first;
        }
        ptr = it->second.get();
    }
    char *out = nullptr;
    int rc = anpm_race_store_ask(ptr, prompt.data(), prompt.size(), &out);
    if (rc < 0) {
        const char *err = anpm_race_store_error();
        throw ValueError(err && *err ? err : "Native race store ask failed");
    }
    if (rc == 0 || !out) return std::nullopt;
    json res = json::parse(out);
    anpm_race_free_text(out);
    return res;
}

/* ============================================================================
 * 3. Event Language Updates (moc_event_updates.py)
 * ============================================================================ */

json normalize_delta(const json &delta) {
    if (!delta.is_object()) throw ValueError("Unexpected event language field.");
    const auto &banks = lang_banks();
    std::set<std::string> allowed(banks.begin(), banks.end());
    allowed.insert("joins");
    for (auto it = delta.begin(); it != delta.end(); ++it) {
        if (!allowed.count(it.key())) throw ValueError("Unexpected event language field.");
    }
    json out = json::object();
    for (const auto &b : banks) {
        if (delta.contains(b)) {
            if (!delta[b].is_object()) {
                throw ValueError("Expected a mapping from source words to meanings.");
            }
            if (!delta[b].empty()) out[b] = delta[b];
        }
    }
    if (delta.contains("joins")) {
        if (!delta["joins"].is_array()) throw ValueError("Invalid question modifiers.");
        std::set<std::string> js;
        for (const auto &x : delta["joins"]) {
            if (!x.is_string()) throw ValueError("Invalid question modifiers.");
            js.insert(x.get<std::string>());
        }
        if (!js.empty()) out["joins"] = std::vector<std::string>(js.begin(), js.end());
    }
    return out;
}

json merge_model(const json &model, const json &delta_in) {
    json delta = normalize_delta(delta_in);
    json out = model;
    const auto &banks = lang_banks();
    for (const auto &bank : banks) {
        if (!delta.contains(bank)) continue;
        const auto &additions = delta[bank];
        json merged = (model.contains(bank) && model[bank].is_object()) ? model[bank] : json::object();
        for (auto it = additions.begin(); it != additions.end(); ++it) {
            if (merged.contains(it.key()) &&
                canonical_json(merged[it.key()]) != canonical_json(it.value())) {
                throw ValueError("A learned expression already has a different meaning.");
            }
            merged[it.key()] = it.value();
        }
        out[bank] = std::move(merged);
    }
    std::set<std::string> joins;
    if (model.contains("joins") && model["joins"].is_array()) {
        for (const auto &j : model["joins"]) joins.insert(j.get<std::string>());
    }
    if (delta.contains("joins") && delta["joins"].is_array()) {
        for (const auto &j : delta["joins"]) joins.insert(j.get<std::string>());
    }
    out["joins"] = std::vector<std::string>(joins.begin(), joins.end());

    validate_event_model(out);
    if ((out.contains("question_forms") && !out["question_forms"].empty()) ||
        (out.contains("placing_forms") && !out["placing_forms"].empty()) ||
        (out.contains("frame_forms") && !out["frame_forms"].empty())) {
        (void)evaluate_report_native("", out);
    }
    for (auto it = out["q"].begin(); it != out["q"].end(); ++it) {
        if (!bind_question(it.key(), out)) {
            throw ValueError("Conflicting interpretations of the requested placing.");
        }
    }
    std::map<std::string, std::pair<int, std::string>> parses;
    for (const auto &sj : out["joins"]) {
        std::string stem = sj.get<std::string>();
        int rank = out["q"][stem][0].get<int>();
        for (auto it = out["scopes"].begin(); it != out["scopes"].end(); ++it) {
            std::string phrase = stem + " " + it.key();
            std::pair<int, std::string> meaning{rank, it.value().get<std::string>()};
            auto [pit, inserted] = parses.emplace(phrase, meaning);
            if (!inserted && pit->second != meaning) {
                throw ValueError("Ambiguous stage attachment.");
            }
        }
    }
    std::set<std::string> forms;
    for (auto pit = out["pred"].begin(); pit != out["pred"].end(); ++pit) {
        for (auto sit = out["scopes"].begin(); sit != out["scopes"].end(); ++sit) {
            std::string phrase = pit.key() + " " + sit.key();
            if (out["pred"].contains(phrase) || !forms.insert(phrase).second) {
                throw ValueError("Ambiguous position and stage boundaries.");
            }
        }
    }
    return out;
}

json pack_delta(const json &delta) {
    return json::array({LANG_VERSION, pack_b85_json(delta)});
}

json unpack_delta(const json &program) {
    if (!program.is_array() || program.size() != 2 || !program[0].is_string() ||
        program[0].get<std::string>() != LANG_VERSION || !program[1].is_string() ||
        program[1].get<std::string>().size() > 32768) {
        throw ValueError("Invalid language extension.");
    }
    json obj;
    try {
        obj = unpack_b85_json(program[1].get<std::string>(), 32768, 65536);
    } catch (const std::exception &) {
        throw ValueError("Truncated or oversized language extension.");
    }
    return normalize_delta(obj);
}

json delta_identity(const json &base_prog, const json &ext_prog) {
    return json{
        {"domain", "event_scope"},
        {"operation", "extend_language"},
        {"policy", LANG_VERSION},
        {"base", contract_id_of(base_prog)},
        {"data", contract_id_of(ext_prog)},
    };
}

std::vector<std::pair<std::string, json>> linked_programs(const StoreHandle &store,
                                                          const json &base_prog) {
    std::vector<std::pair<std::string, json>> found;
    auto targets = link_matching_targets(store.path(), event_key(), LINK_ROLE, LINK_INPUT, LINK_OUTPUT);
    for (const auto &digest : targets) {
        auto rec = store.lookup_execution_id(digest);
        if (!rec || !rec->contains("program")) {
            throw ValueError("Linked race language checkpoint is missing.");
        }
        const json &prog = (*rec)["program"];
        json ident = delta_identity(base_prog, prog);
        if (contract_id_of(ident) != digest ||
            !link_resolve(store.path(), event_key(), LINK_ROLE, ident, LINK_INPUT, LINK_OUTPUT)) {
            throw ValueError("Invalid race language dependency.");
        }
        found.emplace_back(digest, prog);
    }
    return found;
}

json combine_programs(const json &base_prog,
                      const std::vector<std::pair<std::string, json>> &programs) {
    json model = unpack_event_model(base_prog);
    if (programs.empty()) return model;
    json u = json::object();
    const auto &banks = lang_banks();
    for (const auto &b : banks) u[b] = json::object();
    std::set<std::string> joins;
    for (const auto &[_, prog] : programs) {
        json delta = unpack_delta(prog);
        for (const auto &b : banks) {
            if (!delta.contains(b)) continue;
            for (auto it = delta[b].begin(); it != delta[b].end(); ++it) {
                if (u[b].contains(it.key()) &&
                    canonical_json(u[b][it.key()]) != canonical_json(it.value())) {
                    throw ValueError("Linked lessons disagree.");
                }
                u[b][it.key()] = it.value();
            }
        }
        if (delta.contains("joins")) {
            for (const auto &j : delta["joins"]) joins.insert(j.get<std::string>());
        }
    }
    u["joins"] = std::vector<std::string>(joins.begin(), joins.end());
    return merge_model(model, u);
}

std::optional<json> load_event_model(const StoreHandle &store) {
    auto base = store.lookup_execution(event_key());
    auto sel = store.lookup_execution(select_key());
    if (!base || !sel || sel->at("program") != selector_program()) return std::nullopt;
    const json &base_prog = base->at("program");
    return combine_programs(base_prog, linked_programs(store, base_prog));
}

std::string admit_delta(const StoreHandle &store, const json &delta_in, const json &evidence) {
    json delta = normalize_delta(delta_in);
    if (delta.empty() || !evidence.is_object() || !evidence.contains("teacher_request_id") ||
        !evidence["teacher_request_id"].is_string() ||
        evidence["teacher_request_id"].get<std::string>().empty() || !evidence.contains("proof") ||
        !evidence["proof"].is_string() || evidence["proof"].get<std::string>().empty()) {
        throw ValueError("A language extension requires verified teacher evidence.");
    }
    FileLock lock(store.path() / LANG_VERSION / "publication.lock", true);
    auto base = store.lookup_execution(event_key());
    auto sel = store.lookup_execution(select_key());
    if (!base || !sel || sel->at("program") != selector_program()) {
        throw ValueError("The base race reader and selector must be available.");
    }
    const json &base_prog = base->at("program");
    auto programs = linked_programs(store, base_prog);
    json model = combine_programs(base_prog, programs);
    (void)merge_model(model, delta);

    json additions = json::object();
    for (const auto &b : lang_banks()) {
        if (!delta.contains(b)) continue;
        json added = json::object();
        for (auto it = delta[b].begin(); it != delta[b].end(); ++it) {
            if (!model.contains(b) || !model[b].contains(it.key())) added[it.key()] = it.value();
        }
        if (!added.empty()) additions[b] = std::move(added);
    }
    if (delta.contains("joins")) {
        std::set<std::string> cur;
        if (model.contains("joins")) {
            for (const auto &j : model["joins"]) cur.insert(j.get<std::string>());
        }
        std::set<std::string> added_j;
        for (const auto &j : delta["joins"]) {
            std::string s = j.get<std::string>();
            if (!cur.count(s)) added_j.insert(s);
        }
        if (!added_j.empty()) additions["joins"] = std::vector<std::string>(added_j.begin(), added_j.end());
    }

    json novel = normalize_delta(additions);
    if (novel.empty()) {
        for (const auto &[digest, prog] : programs) {
            if (unpack_delta(prog) == delta) return digest;
        }
        throw ValueError("These language bindings are already present.");
    }
    json program = pack_delta(novel);
    json ident = delta_identity(base_prog, program);
    store.admit(ident, program, evidence);
    store.flush(&ident);
    link_remember(store.path(), event_key(), LINK_ROLE, ident, LINK_INPUT, LINK_OUTPUT);
    return contract_id_of(ident);
}

std::optional<json> try_extensions(std::string_view prompt, const StoreHandle &store,
                                   const json &base_prog) {
    auto programs = linked_programs(store, base_prog);
    if (programs.empty()) return std::nullopt;
    json model = combine_programs(base_prog, programs);
    auto result = evaluate_event_scope(prompt, model);
    if (!result) return std::nullopt;

    std::map<std::string, std::set<std::string>> matches;
    for (const auto &b : lang_banks()) matches[b] = {};
    matches["joins"] = {};
    if (result->contains("language_forms") && (*result)["language_forms"].is_object()) {
        for (auto it = (*result)["language_forms"].begin(); it != (*result)["language_forms"].end();
             ++it) {
            for (const auto &w : it.value()) matches[it.key()].insert(w.get<std::string>());
        }
    }
    std::string question = result->at("question").get<std::string>();
    matches["q"].insert(question);
    if (model.contains("joins")) {
        for (const auto &sj : model["joins"]) {
            std::string stem = sj.get<std::string>();
            if (starts_with(question, stem + " ")) {
                std::string suffix = question.substr(stem.size() + 1);
                if (model["scopes"].contains(suffix)) {
                    matches["q"].insert(stem);
                    matches["joins"].insert(stem);
                    matches["scopes"].insert(suffix);
                }
            }
        }
    }
    for (const auto &fact : result->at("facts")) {
        std::string words = fact.at("predicate").get<std::string>();
        matches["pred"].insert(words);
        for (const auto &marker : fact.at("markers")) {
            std::string cue = marker.at("phrase").get<std::string>();
            matches["scopes"].insert(cue);
            if (!model["scopes"].contains(cue)) {
                for (auto it = model["scopes"].begin(); it != model["scopes"].end(); ++it) {
                    auto sp = it.key().find(' ');
                    if (sp != std::string::npos) {
                        std::string pre = it.key().substr(0, sp);
                        std::string rest = it.key().substr(sp + 1);
                        if ((pre == "in" || pre == "during") &&
                            strip_prefix(rest, "the ") == strip_prefix(cue, "the ")) {
                            matches["scopes"].insert(it.key());
                        }
                    }
                }
            }
            if (ends_with(words, " " + cue)) {
                matches["pred"].insert(words.substr(0, words.size() - cue.size() - 1));
            }
        }
    }

    json active = json::array();
    json used_forms = json::object();
    json used_list = json::array();
    for (const auto &[digest, prog] : programs) {
        active.push_back(digest);
        json delta = unpack_delta(prog);
        json touched = json::object();
        for (auto it = delta.begin(); it != delta.end(); ++it) {
            std::vector<std::string> hit;
            if (it.value().is_object()) {
                for (auto eit = it.value().begin(); eit != it.value().end(); ++eit) {
                    if (matches[it.key()].count(eit.key())) hit.push_back(eit.key());
                }
            } else if (it.value().is_array()) {
                for (const auto &ev : it.value()) {
                    std::string s = ev.get<std::string>();
                    if (matches[it.key()].count(s)) hit.push_back(s);
                }
            }
            if (!hit.empty()) {
                std::sort(hit.begin(), hit.end());
                touched[it.key()] = hit;
            }
        }
        if (!touched.empty()) {
            used_forms[digest] = touched;
            used_list.push_back(digest);
        }
    }
    (*result)["active_language_extensions"] = active;
    (*result)["used_language_extensions"] = used_list;
    (*result)["used_language_forms"] = used_forms;
    return result;
}

/* ============================================================================
 * 4. Event Teacher & Paraphrases (moc_event_teacher.py, moc_event_paraphrases.py)
 * ============================================================================ */

const std::array<std::string, 2> ORDER_CODES = {"ONE", "TWO"};

std::string stage_code(const std::string &scope) {
    if (scope == "event") return "EVENT";
    if (scope == "qualifying") return "PRELIMINARY";
    if (scope == "final") return "DECISIVE";
    throw ValueError("Unknown stage: " + scope);
}

std::optional<std::pair<int, std::string>> decode_question_code(const std::string &code) {
    static const std::unordered_map<std::string, std::pair<int, std::string>> kMap = {
        {"ONE_EVENT", {1, "event"}},       {"ONE_PRELIMINARY", {1, "qualifying"}},
        {"ONE_DECISIVE", {1, "final"}},    {"TWO_EVENT", {2, "event"}},
        {"TWO_PRELIMINARY", {2, "qualifying"}}, {"TWO_DECISIVE", {2, "final"}},
    };
    auto it = kMap.find(code);
    if (it == kMap.end()) return std::nullopt;
    return it->second;
}

std::vector<std::string> all_question_codes_plus_other() {
    return {"ONE_EVENT", "ONE_PRELIMINARY", "ONE_DECISIVE",
            "TWO_EVENT", "TWO_PRELIMINARY", "TWO_DECISIVE", "OTHER"};
}

std::string event_line(const std::string &a, const std::string &b, const std::string &first,
                       const std::string &second, const std::string &marker = "",
                       bool reverse = false) {
    std::string c0 = a + " " + first;
    std::string c1 = b + " " + second;
    std::string joined = reverse ? (c1 + " and " + c0) : (c0 + " and " + c1);
    std::string pfx = marker.empty() ? "" : (capitalize_first_only(marker) + ", ");
    return pfx + joined + ".";
}

template <typename Tag>
std::map<std::string, Tag> event_nominations(const std::map<Tag, std::vector<std::string>> &groups,
                                             const std::map<std::string, Tag> &mandatory = {}) {
    std::map<std::string, std::set<Tag>> options;
    for (const auto &[tag, candidates] : groups) {
        for (const auto &c : candidates) {
            std::string t = teacher_clean(c);
            if (!t.empty()) options[t].insert(tag);
        }
    }
    std::map<std::string, Tag> agreed;
    for (const auto &[text, tags] : options) {
        if (tags.size() == 1) agreed[text] = *tags.begin();
    }
    for (const auto &[k, v] : mandatory) agreed[k] = v;
    return agreed;
}

std::pair<std::map<std::string, std::string>, std::vector<std::string>>
classify_texts(const fs::path &folder, const TeacherBridge &teacher, const std::string &label,
               const std::string &policy, const std::vector<std::string> &requests,
               const std::vector<std::string> &choices, size_t batch_size = 4) {
    std::vector<std::string> items(requests.begin(), requests.end());
    std::sort(items.begin(), items.end());
    items.erase(std::unique(items.begin(), items.end()), items.end());
    uint64_t seed = std::stoull(sha256_hex(label).substr(0, 12), nullptr, 16);
    PyRandom(seed).shuffle(items);

    std::map<std::string, std::string> scores;
    std::vector<std::string> receipts;
    for (size_t start = 0; start < items.size(); start += batch_size) {
        size_t end = std::min(start + batch_size, items.size());
        json fields = json::object();
        json schema_props = json::object();
        for (size_t i = 0; start + i < end; ++i) {
            std::string k = std::to_string(i);
            fields[k] = items[start + i];
            schema_props[k] = enum_schema(choices);
        }
        auto [uid, reply] = teacher.role_call(folder, label + "-" + std::to_string(start / batch_size),
                                              policy, fields, obj_schema(schema_props));
        receipts.push_back(uid);
        for (size_t i = 0; start + i < end; ++i) {
            std::string k = std::to_string(i);
            scores[items[start + i]] = reply.at(k).get<std::string>();
        }
    }
    return {scores, receipts};
}

std::pair<std::set<std::string>, std::vector<std::string>>
reading_trials(const fs::path &folder, const TeacherBridge &teacher, const std::string &label,
               const std::vector<std::tuple<std::string, std::string, std::string>> &trials) {
    std::vector<std::string> asks;
    asks.reserve(trials.size());
    for (const auto &[p, _, __] : trials) asks.push_back(p);
    auto [grades, ids] = classify_texts(
        folder, teacher, label,
        "Each numbered field is a separate short reading question and its evidence. "
        "Use only the completed results explicitly described. Other participants can exist. "
        "Select the requested individual's literal name. Select INSUFFICIENT if the requested "
        "stage or rank is not established, or if it is impossible to choose a unique person. "
        "Do not infer a later outcome from an earlier selection round.",
        asks, {"Lena", "Omar", "Clara", "Felix", "INSUFFICIENT"}, 3);
    std::map<std::string, std::vector<bool>> by_field;
    for (const auto &[scenario, field, expected] : trials) {
        by_field[field].push_back(grades[scenario] == expected);
    }
    std::set<std::string> kept;
    for (const auto &[k, checks] : by_field) {
        if (std::all_of(checks.begin(), checks.end(), [](bool b) { return b; })) kept.insert(k);
    }
    return {kept, ids};
}

std::optional<std::pair<std::string, std::string>> ordinal_pair(const json &plan) {
    auto first = split_ws(teacher_clean(plan.value("one", "")));
    auto second = split_ws(teacher_clean(plan.value("two", "")));
    if (first.size() != second.size()) return std::nullopt;
    std::vector<std::pair<std::string, std::string>> diffs;
    for (size_t i = 0; i < first.size(); ++i) {
        if (first[i] != second[i]) diffs.emplace_back(first[i], second[i]);
    }
    if (diffs.size() != 1) return std::nullopt;
    return diffs[0];
}

std::map<std::string, std::vector<std::string>> stage_forms(const fs::path &folder,
                                                            const TeacherBridge &teacher) {
    std::map<std::string, std::vector<std::string>> result;
    std::array<std::pair<std::string, std::string>, 2> specs = {{
        {"qualifying",
         "a selection-only contest or round that determines who can compete in the later main event"},
        {"final",
         "the title-deciding contest itself, the last event in which the championship is actually decided"},
    }};
    for (const auto &[scope, meaning] : specs) {
        auto [_, forms] = teacher.role_call(
            folder, "labels-" + scope,
            "You are explaining terminology. Write eight ordinary, idiomatic English prepositional "
            "phrases which refer EXPLICITLY to the indicated stage of a competition. Each is "
            "suitable at the start of a sentence immediately before a comma. Use 'in ...', 'at "
            "...' or 'during ...'. Use concise natural language, vary the words, and include both "
            "noun and gerund expressions. Do not mention people, times of day, distances, "
            "standings, awards or who wins.",
            json{{"stage_to_name", meaning}}, strings_schema(8));
        std::vector<std::string> terms;
        for (int i = 0; i < 8; ++i) {
            std::string t = teacher_clean(forms.at(std::to_string(i)).get<std::string>());
            if (!t.empty()) terms.push_back(t);
        }
        auto [_2, contractions] = teacher.role_call(
            folder, "ordinary-stages-" + scope,
            "Rephrase these actual prepositional modifiers as ordinary English, in the shortest "
            "possible natural way. Six different phrasings, each no more than THREE WORDS. Each "
            "must explicitly describe the same stage. Give complete short phrases beginning with "
            "'in' or 'during'.",
            json{{"meaning", meaning}, {"phrases", terms}}, strings_schema(6));
        auto [_3, noun] = teacher.role_call(
            folder, "round-name-" + scope,
            "Provide six different common complete noun phrases for this single competition round. "
            "Athletes are organized into groups. The event has preliminary and main stages. Give "
            "only the noun phrase (one to four words). Include both the specific word for the "
            "round and precise variants that refer to group races in this stage.",
            meaning, strings_schema(6));
        std::vector<std::string> submitted;
        for (int i = 0; i < 6; ++i) {
            std::string t = teacher_clean(noun.at(std::to_string(i)).get<std::string>(), 4);
            if (!t.empty()) submitted.push_back(t);
        }
        std::vector<std::string> natural = terms;
        for (int i = 0; i < 6; ++i) {
            std::string t = teacher_clean(contractions.at(std::to_string(i)).get<std::string>(), 3);
            if (!t.empty()) natural.push_back(t);
        }
        std::vector<std::string> combined;
        std::unordered_set<std::string> seen;
        auto push = [&](const std::string &s) {
            if (seen.insert(s).second) combined.push_back(s);
        };
        for (const auto &s : natural) push(s);
        for (const auto &t : submitted) push("in " + t);
        for (const auto &t : submitted) {
            if (!starts_with(t, "the ")) push("in the " + t);
        }
        for (const auto &t : natural) {
            if (starts_with(t, "during ")) push("in " + t.substr(7));
        }
        result[scope] = std::move(combined);
    }
    return result;
}

std::map<std::string, int> new_predicates_from_verbs(const json &plan,
                                                     const std::map<std::string, int> &pred,
                                                     const std::vector<std::string> &verbs) {
    auto pair = ordinal_pair(plan);
    if (!pair) return pred;
    std::map<std::string, int> out = pred;
    std::array<std::string, 2> ord = {pair->first, pair->second};
    for (const auto &[phrase, rank] : pred) {
        auto tokens = split_ws(phrase);
        const std::string &mine = ord[static_cast<size_t>(rank - 1)];
        const std::string &other = ord[static_cast<size_t>(2 - rank)];
        if (std::count(tokens.begin(), tokens.end(), mine) == 1 &&
            std::find(tokens.begin(), tokens.end(), other) == tokens.end()) {
            for (auto &tok : tokens) {
                if (tok == mine) tok = other;
            }
            out.emplace(join_words(tokens), 3 - rank);
        }
    }
    for (const auto &literal : verbs) {
        std::string head = teacher_clean(literal, 1);
        if (!head.empty()) {
            out.emplace(head + " " + ord[0], 1);
            out.emplace(head + " " + ord[1], 2);
        }
    }
    return out;
}

std::map<std::string, int> new_predicates(const fs::path &folder, const TeacherBridge &teacher,
                                          const json &plan,
                                          const std::map<std::string, int> &pred) {
    auto pair = ordinal_pair(plan);
    if (!pair) return pred;
    auto [_, verbs_obj] = teacher.role_call(
        folder, "position-verbs",
        "Give six distinct everyday PAST TENSE verbs which can directly precede an ordinal in "
        "English to state a person's exact completed placing. Give the bare verb only. Exclude "
        "verbs that only describe progress before the finish.",
        json{{"positions", json::array({pair->first, pair->second})},
             {"context", plan.at("topic")}},
        strings_schema(6));
    std::vector<std::string> verbs;
    for (int i = 0; i < 6; ++i) verbs.push_back(verbs_obj.at(std::to_string(i)).get<std::string>());
    return new_predicates_from_verbs(plan, pred, verbs);
}

std::map<std::string, std::pair<int, std::string>>
joined_questions(const std::map<std::string, std::string> &cues,
                 const std::map<std::string, std::pair<int, std::string>> &qs) {
    auto qbank = qs;
    for (const auto &[prefix, rs] : qs) {
        if (rs.second != "event") continue;
        for (const auto &[marker, kind] : cues) {
            if (kind != "event") continue;
            auto sp = marker.find(' ');
            if (sp == std::string::npos) continue;
            std::string noun = marker.substr(sp + 1);
            if (!starts_with(noun, "the ") || !ends_with(prefix, " " + noun)) continue;
            std::string stem = trim_ws(prefix.substr(0, prefix.size() - noun.size()));
            if (stem.empty() || split_ws(stem).size() > 3) continue;
            for (const auto &[scoped, phase] : cues) {
                if (phase == "event" || !starts_with(scoped, "in ")) continue;
                std::string nw = stem + " " + scoped.substr(3);
                if (split_ws(nw).size() <= 6) {
                    qbank.emplace(nw, std::make_pair(rs.first, phase));
                }
            }
        }
    }
    return qbank;
}

std::string pick_canonical_cue(const std::vector<std::string> &words, bool prefer_ge4 = false) {
    return *std::min_element(words.begin(), words.end(), [&](const std::string &a, const std::string &b) {
        if (prefer_ge4) {
            auto key = [](const std::string &t) {
                return std::make_tuple(split_ws(t).size() < 4 ? 1 : 0,
                                       starts_with(t, "in the ") ? 0 : 1, t.size(), t);
            };
            return key(a) < key(b);
        }
        auto key = [](const std::string &t) {
            int wc = static_cast<int>(split_ws(t).size());
            return std::make_tuple(starts_with(t, "in the ") ? 0 : 1, std::abs(wc - 4), t.size(), t);
        };
        return key(a) < key(b);
    });
}

std::tuple<std::map<std::string, std::string>, std::map<std::string, std::string>,
           std::vector<std::string>>
phase_evidence(const fs::path &folder, const TeacherBridge &teacher,
               const std::map<std::string, std::vector<std::string>> &stages,
               const std::map<std::string, std::string> &initial,
               const std::map<std::string, std::vector<std::string>> &raw) {
    std::map<std::string, std::string> all_cues = initial;
    std::set<std::string> permitted;
    for (const auto &[s, items] : stages) {
        for (const auto &t : items) {
            all_cues[t] = s;
            permitted.insert(t);
        }
    }
    std::set<std::string> short_nouns;
    for (const auto &[_, phrases] : raw) {
        for (const auto &t : phrases) {
            permitted.insert(t);
            auto ws = split_ws(strip_prefix(t, "in the "));
            if (ws.size() >= 2) {
                for (size_t i = 0; i + 1 < ws.size(); ++i) short_nouns.insert(ws[i]);
            }
        }
    }
    for (const auto &[k, _] : initial) {
        auto ws = split_ws(k);
        if (starts_with(k, "in ") && !ws.empty() && short_nouns.count(ws.back()) && ws.size() <= 3) {
            permitted.insert(k);
        }
    }
    std::vector<std::string> filtered_keys;
    std::map<std::string, std::string> filtered;
    for (const auto &[s, tag] : all_cues) {
        if (permitted.count(s)) {
            filtered[s] = tag;
            filtered_keys.push_back(s);
        }
    }

    auto [grade, ids] = classify_texts(
        folder, teacher, "round-names",
        "Each phrase has been proposed as a sentence-opening English phrase for the stage of an "
        "event. Test whether it GRAMMATICALLY identifies a selection-only round (PRELIMINARY), the "
        "explicit title-deciding round (DECISIVE) or an unqualified competition (EVENT). Use OTHER "
        "for a participant, ordinal place, award, a finish line, malformed determiner, a stage "
        "that could just as well be part of the final or any ambiguous word. A heat on its own can "
        "be held within a final. Words such as 'decisive' alone do not name an event.",
        filtered_keys, {"EVENT", "PRELIMINARY", "DECISIVE", "OTHER"});

    std::map<std::string, std::string> accepted;
    std::vector<std::string> scopes;
    for (const auto &[t, s] : filtered) {
        if (grade[t] == stage_code(s)) {
            accepted[t] = s;
            if (s != "event") scopes.push_back(t);
        }
    }
    auto [classes, extra] = classify_texts(
        folder, teacher, "entailment",
        "For each of these complete modifiers, choose its warranted reading in ordinary English. "
        "EARLIER ONLY selects a preliminary stage and leaves the ultimate result open. DECIDING "
        "ONLY specifies the final in which the ultimate result is decided. Use UNCERTAIN if the "
        "same literal phrase could reasonably refer to a final heat, practice, a time, "
        "participant, position, qualifier to the subject, an award or any other ambiguous reading. "
        "Reject ungrammatical or incomplete modifiers.",
        scopes, {"EARLIER ONLY", "DECIDING ONLY", "UNCERTAIN"});

    std::map<std::string, std::string> final_accepted;
    for (const auto &[t, s] : accepted) {
        if (s == "event" || classes[t] == (s == "qualifying" ? "EARLIER ONLY" : "DECIDING ONLY")) {
            final_accepted[t] = s;
        }
    }
    std::map<std::string, std::string> canon;
    for (const std::string &s : {std::string("qualifying"), std::string("final")}) {
        std::set<std::string> raw_set;
        auto rit = raw.find(s);
        if (rit != raw.end()) raw_set.insert(rit->second.begin(), rit->second.end());
        std::vector<std::string> words;
        for (const auto &[t, st] : final_accepted) {
            if (st == s && raw_set.count(t)) words.push_back(t);
        }
        if (words.empty()) {
            for (const auto &[t, st] : final_accepted) {
                if (st == s) words.push_back(t);
            }
        }
        if (words.empty()) throw ValueError("Independent checks found no grammatical marker for " + s);
        canon[s] = pick_canonical_cue(words, false);
    }
    ids.insert(ids.end(), extra.begin(), extra.end());
    return {final_accepted, canon, ids};
}

std::pair<std::map<std::string, int>, std::vector<std::string>>
rank_entailment(const fs::path &folder, const TeacherBridge &teacher, const json &plan,
                const std::map<std::string, int> &predicates) {
    std::map<std::string, std::string> illustrations;
    std::vector<std::string> reqs;
    for (const auto &[t, _] : predicates) {
        std::string s = "A report says: 'Lena " + t +
                        ".' Later the official results for the same event show that Lena finished "
                        "eighth of twenty participants. No result was amended. Can both reports be "
                        "accurate?";
        illustrations[t] = s;
        reqs.push_back(s);
    }
    auto [compat, ids] = classify_texts(
        folder, teacher, "position-counterexample",
        "Each separate question tests whether an event statement actually REQUIRES a particular "
        "finishing position. Answer COMPATIBLE if the two claims can both be true in a normal "
        "reading, including actions that happened first, scoring early or standing temporarily in "
        "a ranking. CONTRADICTION means the first statement established a COMPLETED position in "
        "the same event, so the different final placing contradicts it. If the words could mean "
        "either, answer COMPATIBLE.",
        reqs, {"COMPATIBLE", "CONTRADICTION"}, 3);
    std::set<std::string> approved;
    for (const auto &[word, _] : predicates) {
        if (compat[illustrations[word]] == "CONTRADICTION") approved.insert(word);
    }
    if (auto pair = ordinal_pair(plan)) {
        auto frame = [&](const std::string &text) {
            auto ws = split_ws(text);
            for (auto &w : ws) {
                if (w == pair->first || w == pair->second) w = "_ORDINAL_";
            }
            return ws;
        };
        std::set<std::vector<std::string>> bad;
        for (const auto &[phrase, _] : predicates) {
            if (!approved.count(phrase)) bad.insert(frame(phrase));
        }
        std::set<std::string> filtered;
        for (const auto &p : approved) {
            if (!bad.count(frame(p))) filtered.insert(p);
        }
        approved = std::move(filtered);
    }
    std::map<std::string, int> out;
    for (const auto &[t, r] : predicates) {
        if (approved.count(t)) out[t] = r;
    }
    return {out, ids};
}

std::pair<json, json> short_stages(const fs::path &folder, const TeacherBridge &teacher,
                                   const json &model, const json &source, const json &plan,
                                   const std::map<int, std::string> &by_rank) {
    (void)plan;
    fs::path audit = folder / "short-stages-v1";
    std::error_code ec;
    fs::create_directories(audit, ec);

    std::map<std::string, std::string> stages;
    std::vector<fs::path> rn_files;
    if (fs::is_directory(folder)) {
        for (const auto &entry : fs::directory_iterator(folder)) {
            std::string fn = entry.path().filename().string();
            if (starts_with(fn, "round-names-") && ends_with(fn, ".json")) {
                rn_files.push_back(entry.path());
            }
        }
        std::sort(rn_files.begin(), rn_files.end());
    }
    static const std::regex kShortMod(R"(^in (?:the )?[a-z]+$)");
    for (const auto &f : rn_files) {
        json row = read_json_file(f);
        json claims = json::parse(row.at("user").get<std::string>());
        json labels = json::parse(row.at("native").at("answer").get<std::string>());
        for (auto it = claims.begin(); it != claims.end(); ++it) {
            std::string phrase = it.value().get<std::string>();
            std::string tag = labels.at(it.key()).get<std::string>();
            if ((tag == "DECISIVE" || tag == "PRELIMINARY") &&
                std::regex_match(phrase, kShortMod)) {
                stages[phrase] = (tag == "DECISIVE") ? "final" : "qualifying";
            }
        }
    }

    std::map<std::string, std::string> canonical;
    for (const std::string &s : {std::string("qualifying"), std::string("final")}) {
        std::vector<std::string> avail;
        for (auto it = model.at("scopes").begin(); it != model.at("scopes").end(); ++it) {
            if (it.value().get<std::string>() == s) avail.push_back(it.key());
        }
        if (avail.empty()) throw ValueError("Missing stage markers for short_stages: " + s);
        canonical[s] = pick_canonical_cue(avail, true);
    }

    std::vector<std::string> ids;
    std::map<std::string, std::string> accepted;
    std::vector<std::string> rejected;
    json isolated = json::object();

    const std::string policy =
        "Read the literal evidence independently for the selection-only stage and for the "
        "title-deciding stage. They are separate competitions. Use UNKNOWN for the winner of a "
        "stage that has no reported result. The two named people can compete in both. Read the "
        "actual wording; never fill an unreported earlier or later result by extrapolating. Also "
        "say whether the exact stage modifier, including articles, is a complete idiomatic "
        "English stage phrase in prose. Standalone unfinished adjectives have grade MALFORMED.";

    std::array<std::pair<std::string, std::string>, 2> direct_pairs = {{{"Nora", "Sam"},
                                                                        {"Ravi", "Mina"}}};
    std::array<std::pair<std::string, std::string>, 2> iso_pairs = {{{"Alva", "Olin"},
                                                                     {"Rene", "Ines"}}};
    const std::string &r1 = by_rank.at(1);
    const std::string &r2 = by_rank.at(2);

    for (const auto &[phrase, phase] : stages) {
        std::string digest = sha256_hex(phrase).substr(0, 12);
        std::string other = (phase == "qualifying") ? "final" : "qualifying";
        bool ok = true;
        bool eligible_for_isolation = true;
        for (size_t i = 0; i < 2; ++i) {
            const auto &[lead, next_p] = direct_pairs[i];
            std::string ev = event_line(lead, next_p, r1, r2, phrase, i != 0);
            if (i != 0) {
                ev = event_line(next_p, lead, r1, r2, canonical[other], false) + " " + ev;
            }
            std::vector<std::string> opts = {lead, next_p, "UNKNOWN"};
            std::sort(opts.begin(), opts.end());
            auto [uid, res] = teacher.role_call(
                audit, "direct-" + digest + "-" + std::to_string(i), policy,
                json{{"passage", ev}, {"modifier", phrase}},
                obj_schema(json{{"qualifying", enum_schema(opts)},
                                {"final", enum_schema(opts)},
                                {"form", enum_schema({"IDIOMATIC", "MALFORMED"})}}));
            ids.push_back(uid);
            eligible_for_isolation &=
                (res.at(phase).get<std::string>() == lead &&
                 res.at("form").get<std::string>() == "IDIOMATIC");
            if (i != 0) eligible_for_isolation &= (res.at(other).get<std::string>() == next_p);
            json want = {{phase, lead},
                         {other, (i != 0) ? next_p : std::string("UNKNOWN")},
                         {"form", "IDIOMATIC"}};
            ok &= (res == want);
        }
        if (!ok && eligible_for_isolation) {
            std::vector<bool> readings;
            for (size_t ix = 0; ix < 2; ++ix) {
                const auto &[x, y] = iso_pairs[ix];
                std::string passage = event_line(x, y, r1, r2, phrase, ix != 0);
                for (const std::string &asked : {std::string("qualifying"), std::string("final")}) {
                    std::string meaning = (asked == "qualifying")
                                              ? "selection-only preliminary round"
                                              : "title-deciding final";
                    std::string question =
                        "Does the passage explicitly report who placed first in the " + meaning +
                        "?";
                    std::vector<std::string> opts = {x, y, "UNKNOWN"};
                    std::sort(opts.begin(), opts.end());
                    auto [uid, res] = teacher.role_call(
                        audit, "isolated-" + digest + "-" + std::to_string(ix) + "-" + asked,
                        "Judge exactly one question about a passage. Preliminary and final "
                        "standings can be completely different. Supply the first-place name only "
                        "when the passage actually reports the specific stage that the question "
                        "asks about. An unreported stage has answer UNKNOWN.",
                        json{{"passage", passage}, {"question", question}},
                        obj_schema(json{{"answer", enum_schema(opts)}}));
                    ids.push_back(uid);
                    readings.push_back(res.at("answer").get<std::string>() ==
                                       (asked == phase ? x : std::string("UNKNOWN")));
                }
            }
            ok = std::all_of(readings.begin(), readings.end(), [](bool b) { return b; });
            isolated[phrase] = readings;
        }
        if (ok) accepted[phrase] = phase;
        else rejected.push_back(phrase);
    }

    std::map<std::string, std::string> cues;
    for (auto it = model.at("scopes").begin(); it != model.at("scopes").end(); ++it) {
        cues[it.key()] = it.value().get<std::string>();
    }
    for (const auto &[k, v] : accepted) cues[k] = v;
    for (const auto &t : rejected) cues.erase(t);

    std::map<std::string, std::pair<int, std::string>> qs;
    for (auto it = model.at("q").begin(); it != model.at("q").end(); ++it) {
        qs[it.key()] = {it.value()[0].get<int>(), it.value()[1].get<std::string>()};
    }

    std::string src_q = source.at("question").get<std::string>();
    auto questions_for = [&](const std::map<std::string, std::string> &cues_to_test) {
        std::map<std::string, std::pair<int, std::string>> noms;
        std::map<std::string, std::string> events;
        for (const auto &[w, s] : cues) {
            if (s == "event") events[w] = s;
        }
        std::map<std::string, std::pair<int, std::string>> src_only = {{src_q, qs.at(src_q)}};
        for (const auto &[surface, stage] : cues_to_test) {
            auto c = events;
            c[surface] = stage;
            auto gen = joined_questions(c, src_only);
            for (const auto &[q, v] : gen) {
                if (v.second != "event") noms[q] = v;
            }
        }
        return noms;
    };

    auto verify = questions_for(accepted);
    for (const auto &[q, rp] : verify) {
        int rank = rp.first;
        const std::string &phase = rp.second;
        std::string other = (phase == "qualifying") ? "final" : "qualifying";
        bool ok = true;
        std::string digest = sha256_hex(q).substr(0, 12);
        for (size_t i = 0; i < 2; ++i) {
            const auto &[x, y] = direct_pairs[i];
            std::string p0 = event_line(x, y, r1, r2, canonical[phase], i != 0);
            std::string p1 = event_line(y, x, r1, r2, canonical[other], i == 0);
            std::string text = (i != 0 ? (p1 + " " + p0) : (p0 + " " + p1)) + " " +
                               capitalize_first_only(q) + "?";
            std::vector<std::string> opts = {x, y, "UNKNOWN"};
            std::sort(opts.begin(), opts.end());
            auto [uid, reading] = teacher.role_call(
                audit, "question-" + digest + "-" + std::to_string(i),
                "Read the complete passage. Different people win the two stages. Identify the one "
                "person who answers the precise question, using UNKNOWN if it is underspecified or "
                "ungrammatical.",
                text, obj_schema(json{{"person", enum_schema(opts)}}));
            ids.push_back(uid);
            ok &= (reading.at("person").get<std::string>() == (rank == 1 ? x : y));
        }
        if (ok) qs[q] = {rank, phase};
        else qs.erase(q);
    }

    std::map<std::string, std::string> rejected_map;
    for (const auto &t : rejected) rejected_map[t] = stages[t];
    for (const auto &[q, _] : questions_for(rejected_map)) {
        if (!verify.count(q)) qs.erase(q);
    }

    std::set<std::string> joins;
    if (model.contains("joins")) {
        for (const auto &j : model["joins"]) {
            std::string s = j.get<std::string>();
            if (qs.count(s)) joins.insert(s);
        }
    }

    std::vector<std::string> base_questions;
    for (const auto &[q, rp] : qs) {
        if (rp.second == "event" && starts_with(src_q, q + " ") && !joins.count(q)) {
            base_questions.push_back(q);
        }
    }
    std::map<std::string, std::string> anchors;
    for (const std::string &scope : {std::string("qualifying"), std::string("final")}) {
        std::vector<std::string> ws;
        for (const auto &[t, v] : accepted) {
            if (v == scope) ws.push_back(t);
        }
        if (!ws.empty()) {
            anchors[scope] = *std::min_element(ws.begin(), ws.end(),
                                               [](const std::string &a, const std::string &b) {
                                                   return std::make_tuple(split_ws(a).size(),
                                                                          a.size(), a) <
                                                          std::make_tuple(split_ws(b).size(),
                                                                          b.size(), b);
                                               });
        }
    }
    std::vector<std::string> extra_joins;
    if (anchors.size() == 2) {
        for (const auto &q : base_questions) {
            int rank = qs[q].first;
            bool ok = true;
            for (const auto &[phase, marker] : anchors) {
                std::string other = (phase == "qualifying") ? "final" : "qualifying";
                std::string digest = sha256_hex(q + " " + marker).substr(0, 12);
                for (size_t i = 0; i < 2; ++i) {
                    const auto &[x, y] = iso_pairs[i];
                    std::string e0 = event_line(x, y, r1, r2, anchors[phase], i != 0);
                    std::string e1 = event_line(y, x, r1, r2, anchors[other], i == 0);
                    std::string pr = (i != 0 ? (e1 + " " + e0) : (e0 + " " + e1)) + " " +
                                     capitalize_first_only(q) + " " + marker + "?";
                    std::vector<std::string> opts = {x, y, "UNKNOWN"};
                    std::sort(opts.begin(), opts.end());
                    auto [uid, resp] = teacher.role_call(
                        audit, "attach-" + digest + "-" + std::to_string(i),
                        "Answer the precise question using only the supplied two-stage results. "
                        "Use UNKNOWN if the winner cannot be established.",
                        pr, obj_schema(json{{"person", enum_schema(opts)}}));
                    ids.push_back(uid);
                    ok &= (resp.at("person").get<std::string>() == (rank == 1 ? x : y));
                }
            }
            if (ok) {
                joins.insert(q);
                extra_joins.push_back(q);
            }
        }
    }

    std::vector<std::string> check;
    for (const auto &[q, _] : qs) {
        if (!verify.count(q) && !joins.count(q) && q != src_q) check.push_back(q);
    }
    auto [quality, r_comp] = classify_texts(
        audit, teacher, "complete-question",
        "Is this exact text a COMPLETE, IDIOMATIC English question with a determinate answer type "
        "without adding any missing word? Some entries are truncated before the required noun or "
        "object. A bare participle following an article is not a noun. A valid question can ask "
        "simply for the person who finished first or finished second. Reject questionable forms "
        "and missing articles as FRAGMENT.",
        check, {"COMPLETE", "FRAGMENT"}, 4);
    ids.insert(ids.end(), r_comp.begin(), r_comp.end());
    std::vector<std::string> fragments;
    for (const auto &q : check) {
        if (quality[q] != "COMPLETE") {
            fragments.push_back(q);
            qs.erase(q);
        }
    }

    std::vector<std::string> suspect;
    for (const auto &[m, s] : cues) {
        if (s == "qualifying" && !accepted.count(m)) suspect.push_back(m);
    }
    auto [sel_readings, r_sel] = classify_texts(
        audit, teacher, "selection-format",
        "For each stage modifier, consider a competition where the organizers use the named stage "
        "to determine the overall champion by its own results, with no separate later final. Is "
        "that compatible with the ordinary English modifier? If it expresses format, grouping, "
        "location, time, or something ambiguous, choose COMPATIBLE. A modifier that explicitly "
        "means preliminary or qualifying asserts an earlier selection phase; then choose "
        "CONTRADICTION. If unsure, choose COMPATIBLE.",
        suspect, {"COMPATIBLE", "CONTRADICTION"}, 3);
    ids.insert(ids.end(), r_sel.begin(), r_sel.end());
    std::vector<std::string> lost;
    for (const auto &m : suspect) {
        if (sel_readings[m] != "CONTRADICTION") {
            lost.push_back(m);
            std::string old = cues[m];
            cues.erase(m);
            for (const auto &[q, _] : questions_for({{m, old}})) qs.erase(q);
        }
    }

    json qs_json = json::object();
    for (const auto &[q, rp] : qs) qs_json[q] = json::array({rp.first, rp.second});
    json cues_json = json::object();
    for (const auto &[k, v] : cues) cues_json[k] = v;
    std::vector<std::string> joins_vec;
    for (const auto &j : joins) {
        if (qs.count(j)) joins_vec.push_back(j);
    }

    json revised = model;
    revised["scopes"] = cues_json;
    revised["q"] = qs_json;
    revised["joins"] = joins_vec;

    json short_qs = json::object();
    for (const auto &[q, _] : verify) {
        if (qs.count(q)) short_qs[q] = json::array({qs[q].first, qs[q].second});
    }
    json report = {
        {"ids", ids},
        {"supported", accepted},
        {"withheld", rejected},
        {"isolated", isolated},
        {"short_questions", short_qs},
        {"attached", extra_joins},
        {"fragments", fragments},
        {"selection_not_entailed", lost},
    };
    return {revised, report};
}

std::pair<std::map<std::string, int>, std::vector<std::string>>
verify_ordinals(const fs::path &folder, const TeacherBridge &teacher,
                const std::map<std::string, int> &pred, const std::map<int, std::string> &by_rank) {
    std::vector<std::string> keys;
    std::vector<std::string> role_tests;
    for (const auto &[word, _] : pred) {
        keys.push_back(word);
        role_tests.push_back("What was Lena's exact completed place? Lena " + word + ".");
    }
    auto [single, r4] = classify_texts(
        folder, teacher, "isolated-rank",
        "Read each short question and explain it by selecting the exact completed ordinal position "
        "supported by this single assertion. Choose OTHER for an uncertain position, an ordinal "
        "other than one or two, a transient position, a tie or a phrase that is incomplete or "
        "unclear.",
        role_tests, {"ONE", "TWO", "OTHER"}, 4);
    std::map<std::string, int> survivors;
    for (size_t i = 0; i < keys.size(); ++i) {
        int rank = pred.at(keys[i]);
        if (single[role_tests[i]] == ORDER_CODES[static_cast<size_t>(rank - 1)]) {
            survivors[keys[i]] = rank;
        }
    }
    for (const auto &[_, p] : by_rank) {
        if (!survivors.count(p)) {
            throw ValueError("Source predicates failed when read independently.");
        }
    }
    return {survivors, r4};
}

/* ============================================================================
 * 5. Event Update Teacher (moc_event_update_teacher.py)
 * ============================================================================ */

std::optional<json> update_segments(std::string_view prompt) {
    auto split = split_request(prompt);
    if (!split) return std::nullopt;
    size_t start = split->start;
    size_t end = split->end;
    std::string sub(prompt.substr(start, end - start));
    std::string modifier;

    static const std::regex kMod(R"(^([A-Za-z][A-Za-z' -]{0,66}),\s+(?=[A-Z][a-z]+\s))");
    std::smatch m;
    if (std::regex_search(sub, m, kMod)) {
        modifier = teacher_clean(m[1].str());
        if (modifier.empty()) return std::nullopt;
        for (const auto &w : split_ws(modifier)) {
            if (unsafe_scope_words().count(w)) return std::nullopt;
        }
        start += static_cast<size_t>(m.length(0));
    }
    auto pcs = split_by_regex(prompt, start, end, clause_break_re());
    if (pcs.size() != 2) return std::nullopt;
    auto c0 = actor_clause(prompt, pcs[0].first, pcs[0].second);
    auto c1 = actor_clause(prompt, pcs[1].first, pcs[1].second);
    if (!c0 || !c1 || c0->name == c1->name) return std::nullopt;
    return json{
        {"q", split->q},
        {"pred", json::array({c0->predicate, c1->predicate})},
        {"scopes", modifier},
        {"names", json::array({c0->name, c1->name})},
    };
}

std::vector<std::pair<std::string, std::string>> update_missing(const json &source,
                                                                const json &model) {
    std::vector<std::pair<std::string, std::string>> parts;
    for (const auto &p : source.at("pred")) parts.emplace_back("pred", p.get<std::string>());
    std::string sc = source.value("scopes", "");
    if (!sc.empty()) parts.emplace_back("scopes", sc);

    int recognized = 0;
    std::vector<std::pair<std::string, std::string>> unknown;
    for (const auto &[k, t] : parts) {
        if (model.contains(k) && model[k].contains(t)) ++recognized;
        else unknown.emplace_back(k, t);
    }
    std::string q = source.at("q").get<std::string>();
    if (!bind_question(q, model)) unknown.emplace_back("q", q);
    else ++recognized;

    if (!recognized) return {};
    std::vector<std::pair<std::string, std::string>> dedup;
    std::set<std::pair<std::string, std::string>> seen;
    for (const auto &u : unknown) {
        if (seen.insert(u).second) dedup.push_back(u);
    }
    return dedup;
}

fs::path update_folder_for(const StoreHandle &store, const TeacherBridge &teacher,
                           const json &item) {
    std::string ident = contract_id_of(teacher.configuration());
    json key_arr = json::array({item.at("teacher_id"), item.at("prompt")});
    return store.path() / UPDATE_VERSION / ident / contract_id_of(key_arr);
}

std::string update_probe(const fs::path &folder, const TeacherBridge &teacher,
                         const std::string &label, const std::string &policy, const json &data,
                         const std::vector<std::string> &options) {
    json id_in = json::array({policy, data, options});
    std::string name = label + "-" + contract_id_of(id_in).substr(0, 20);
    auto [_, res] =
        teacher.role_call(folder, name, policy, data, obj_schema(json{{"result", enum_schema(options)}}));
    return res.at("result").get<std::string>();
}

std::optional<json> update_interpretation(const fs::path &folder, const TeacherBridge &teacher,
                                          const std::string &kind, const std::string &phrase,
                                          const std::string &topic) {
    std::string policy;
    std::vector<std::string> options;
    if (kind == "pred") {
        policy =
            "Judge the entire phrase independently. Following a name, does it state that person's "
            "unconditional, completed overall placing in this kind of event? ONE means first "
            "place, TWO means second place. Give OTHER for transient leads, predictions, different "
            "awards, extra conditions, a specific named stage, corrections, ties or ambiguity.";
        options = {"ONE", "TWO", "OTHER"};
    } else if (kind == "q") {
        policy =
            "Read this complete question. Classify its requested position (ONE is first, TWO is "
            "second) and explicit stage. EVENT means overall or unspecified, PRELIMINARY "
            "specifically asks about qualifying, DECISIVE specifically asks about the final. OTHER "
            "for additional conditions, subgroups, incomplete grammar or uncertainty.";
        options = all_question_codes_plus_other();
    } else {
        policy =
            "Classify the complete modifier. PRELIMINARY explicitly denotes a qualifying stage for "
            "a later final. DECISIVE explicitly denotes the title-deciding round. EVENT explicitly "
            "means the event overall. OTHER for descriptions of a different event, practice, "
            "earlier time, group membership, location, hypothetical stages, or ambiguity.";
        options = {"EVENT", "PRELIMINARY", "DECISIVE", "OTHER"};
    }
    std::string label = update_probe(folder, teacher, "interpret-" + kind, policy,
                                     json{{"topic", topic}, {"text", phrase}}, options);
    if (label == "OTHER") return std::nullopt;
    if (kind == "pred") return json(label == "ONE" ? 1 : 2);
    if (kind == "q") {
        auto dec = decode_question_code(label);
        if (!dec) return std::nullopt;
        return json::array({dec->first, dec->second});
    }
    if (label == "EVENT") return json("event");
    if (label == "PRELIMINARY") return json("qualifying");
    if (label == "DECISIVE") return json("final");
    return std::nullopt;
}

bool update_role_witness(const fs::path &folder, const TeacherBridge &teacher,
                         const std::string &kind, const std::string &phrase, const json &value) {
    auto winner = [&](const std::string &story, const std::string &question,
                      std::vector<std::string> choices) {
        choices.push_back("UNKNOWN");
        return update_probe(
            folder, teacher, "witness-" + kind,
            "Answer the question based only on the text. Pick the exact person's name if the "
            "passage establishes the answer, otherwise UNKNOWN. A preliminary finish does not "
            "establish a final result.",
            json{{"story", story}, {"question", question}}, choices);
    };

    if (kind == "pred") {
        int rank = value.get<int>();
        for (const std::string &actor : {std::string("Zora"), std::string("Bram")}) {
            std::string asked = "Who finished " + std::string(rank == 1 ? "first" : "second") + "?";
            if (winner(actor + " " + phrase + ".", asked, {"Zora", "Bram"}) != actor) return false;
        }
        std::string other = (rank == 1) ? "second" : "first";
        std::string possible = update_probe(
            folder, teacher, "counterexample",
            "Could both statements truthfully describe the same competitor in ONE ordinary "
            "completed race, with no tie, ruling change or disqualification? Consider whether one "
            "describes only a score, expectation or temporary position.",
            json::array({"Bram " + phrase + ".", "Bram finished " + other + " in that same race."}),
            {"YES", "NO"});
        return possible == "NO";
    }

    if (kind == "q") {
        int rank = value[0].get<int>();
        std::string wanted = value[1].get<std::string>();
        std::array<std::pair<std::string, std::string>, 2> p1 = {{{"Nora", "Dax"}, {"Dax", "Nora"}}};
        for (const auto &[first, second] : p1) {
            std::string decisive = first + " finished first and " + second + " came second";
            std::string prelim = second + " finished first and " + first + " came second";
            std::string story = (wanted == "event")
                                    ? ("In the race, " + decisive + ".")
                                    : ("In qualifying, " + prelim + ". In the final, " + decisive + ".");
            std::string expected = (wanted == "qualifying") ? (rank == 1 ? second : first)
                                                            : (rank == 1 ? first : second);
            if (winner(story, phrase + "?", {first, second}) != expected) return false;
        }
        std::string label = (wanted == "qualifying") ? "qualifying"
                                                     : (wanted == "final" ? "the final" : "the race");
        std::array<std::pair<std::string, std::string>, 2> p2 = {{{"Vera", "Nolan"}, {"Nolan", "Vera"}}};
        for (const auto &[a, b] : p2) {
            std::string story =
                "In " + label + ", " + a + " crossed the finish line first; " + b +
                " crossed second. A time penalty changed the order. The official standings are " +
                b + " in first place and " + a + " in second place.";
            if (winner(story, phrase + "?", {a, b}) != (rank == 1 ? b : a)) return false;
        }
        return winner("Nora and Dax plan to race next week.", phrase + "?", {"Nora", "Dax"}) ==
               "UNKNOWN";
    }

    std::string scope = value.get<std::string>();
    std::array<std::pair<std::string, std::string>, 2> p3 = {{{"Mara", "Tomas"}, {"Tomas", "Mara"}}};
    for (const auto &[first, second] : p3) {
        std::string fact =
            capitalize_first_only(phrase) + ", " + first + " finished first and " + second +
            " came second.";
        std::string q = (scope == "event")
                            ? "Who won the race?"
                            : (scope == "qualifying" ? "Who won qualifying?" : "Who won the final?");
        if (winner(fact, q, {first, second}) != first) return false;
        if (scope != "event") {
            std::string other =
                (scope == "qualifying") ? "Who won the final?" : "Who won qualifying?";
            if (winner(fact, other, {first, second}) != "UNKNOWN") return false;
        }
    }
    return true;
}

std::vector<std::string> update_alternatives(const fs::path &folder, const TeacherBridge &teacher,
                                             const std::string &kind, const std::string &surface,
                                             const std::string &topic) {
    static const std::unordered_map<std::string, std::string> kParts = {
        {"pred", "a complete predicate after a participant's name, asserting a completed, unambiguous placing"},
        {"q", "a complete grammatical question about one person's completed placing"},
        {"scopes", "a scope modifier before a clause, indicating which round its results describe"},
    };
    std::string name = "paraphrase-" + contract_id_of(json::array({kind, surface})).substr(0, 20);
    auto [_, reply] = teacher.role_call(
        folder, name,
        "Suggest three distinct natural English rephrasings preserving every role, placing, stage "
        "and condition of the given text. Include an ordinary short idiom if possible. Use the "
        "supplied grammatical slot exactly. No proper names, no added assumptions, no explanation.",
        json{{"slot", kParts.at(kind)}, {"text", surface}, {"topic", topic}},
        obj_schema(json{{"short", string_schema()},
                        {"conversational", string_schema()},
                        {"alternative", string_schema()}}));
    std::vector<std::string> out;
    std::unordered_set<std::string> seen;
    for (const char *k : {"short", "conversational", "alternative"}) {
        if (reply.contains(k) && reply[k].is_string()) {
            std::string z = teacher_clean(reply[k].get<std::string>());
            if (!z.empty() && seen.insert(z).second) out.push_back(z);
        }
    }
    return out;
}

std::pair<json, json> update_complete(const fs::path &folder, const TeacherBridge &teacher,
                                      const json &item, const json &model, const json &source) {
    auto unknown = update_missing(source, model);
    json delta = {{"pred", json::object()}, {"q", json::object()}, {"scopes", json::object()}};
    json read = model;
    json checks = json::array();
    std::string topic = model.at("topic").get<std::string>();

    for (const auto &[kind, phrase] : unknown) {
        auto meaning = update_interpretation(folder, teacher, kind, phrase, topic);
        if (!meaning || !update_role_witness(folder, teacher, kind, phrase, *meaning)) {
            throw ValueError("Source wording failed independent checks: " + phrase);
        }
        delta[kind][phrase] = *meaning;
        auto forms = update_alternatives(folder, teacher, kind, phrase, topic);
        for (const auto &form : forms) {
            if (form == phrase || model[kind].contains(form) || delta[kind].contains(form)) continue;
            if (kind == "scopes") {
                bool unsafe = false;
                for (const auto &w : split_ws(form)) {
                    if (unsafe_scope_words().count(w)) unsafe = true;
                }
                if (unsafe) continue;
            }
            if (kind == "q") {
                bool has_wh = false;
                for (const auto &w : split_ws(form)) {
                    if (w == "who" || w == "which" || w == "whom") has_wh = true;
                }
                if (!has_wh) continue;
            }
            auto cand = update_interpretation(folder, teacher, kind, form, topic);
            bool accepted =
                cand.has_value() && (*cand == *meaning) &&
                update_role_witness(folder, teacher, kind, form, *meaning);
            checks.push_back(json{{"part", kind}, {"wording", form}, {"agrees", accepted}});
            if (accepted) delta[kind][form] = *cand;
        }
    }

    for (const char *k : {"pred", "q", "scopes"}) {
        for (auto it = delta[k].begin(); it != delta[k].end(); ++it) read[k][it.key()] = it.value();
    }
    auto bound = evaluate_event_scope(item.at("prompt").get<std::string>(), read);
    if (!bound) throw ValueError("The complete source still cannot be interpreted.");

    std::vector<std::string> opts = source.at("names").get<std::vector<std::string>>();
    opts.push_back("UNKNOWN");
    opts.push_back("OTHER");
    std::string reply = update_probe(
        folder, teacher, "foreground",
        "Extract what the visible reply actually says about the specifically REQUESTED placing. "
        "Return the one named person the reply identifies for that question. Mentioning another "
        "competitor or a qualifying result does not make them the winner of the final. If the "
        "reply explicitly says the requested result cannot be determined choose UNKNOWN. Otherwise "
        "OTHER.",
        json{{"question", source.at("q")}, {"reply", item.at("teacher_answer")}}, opts);
    std::string expected =
        (bound->contains("value") && (*bound)["value"].is_string())
            ? (*bound)["value"].get<std::string>()
            : "UNKNOWN";
    if (reply != expected) {
        throw ValueError("Foreground answer disagrees with the proposed result.");
    }
    return {delta, checks};
}

json update_accepted(const std::string &extension) {
    return json{
        {"decision", "admitted"},
        {"rules", json::array()},
        {"proposed_domain", event_key()["domain"]},
        {"contract_id", extension},
        {"parent", contract_id_of(event_key())},
        {"reason", "Inkling verified new language for the existing race reader."},
    };
}

json update_evidence(const json &item, const StoreHandle &store, const fs::path &folder,
                     const json &proof) {
    return json{
        {"source", UPDATE_VERSION},
        {"teacher_request_id", item.at("teacher_id")},
        {"teacher_answer_sha256", sha256_hex(item.at("teacher_answer").get<std::string>())},
        {"proof", contract_id_of(proof)},
        {"source_path", fs::relative(folder, store.path()).generic_string()},
    };
}

std::optional<json> update_recover(const json &item, const StoreHandle &store,
                                   const fs::path &folder, const json &identity,
                                   const json &source) {
    fs::path path = folder / "proof.json";
    if (!fs::is_regular_file(path)) return std::nullopt;
    json proof = read_json_file(path);
    std::string native_id = item.at("teacher_id").get<std::string>();
    std::string canonical_job = sha256_hex(std::string("request") + '\0' + native_id);
    std::string item_id = item.value("id", canonical_job);
    std::string proof_job = proof.value("job_id", canonical_job);
    if (item_id != proof_job || proof.value("schema", "") != UPDATE_VERSION ||
        proof.value("teacher", json()) != identity ||
        proof.value("prompt", "") != item.at("prompt").get<std::string>() ||
        proof.value("source_id", "") != native_id ||
        proof.value("source_sha256", "") !=
            sha256_hex(item.at("teacher_answer").get<std::string>())) {
        return std::nullopt;
    }
    auto result = native_race_infer(store.path(), item.at("prompt").get<std::string>());
    if (!result) return std::nullopt;
    json ev = update_evidence(item, store, folder, proof);
    std::vector<std::string> matching;
    if (result->contains("used_language_extensions") &&
        (*result)["used_language_extensions"].is_array()) {
        for (const auto &d : (*result)["used_language_extensions"]) {
            auto rec = store.lookup_id(d.get<std::string>(), true);
            if (rec && rec->at("provenance") == ev) matching.push_back(d.get<std::string>());
        }
    }
    if (matching.size() != 1) return std::nullopt;

    static const std::regex kFgName(R"(^foreground-[0-9a-f]{20}\.json$)");
    std::vector<std::pair<std::string, std::string>> comps;
    if (proof.contains("receipts") && proof["receipts"].is_object()) {
        for (auto it = proof["receipts"].begin(); it != proof["receipts"].end(); ++it) {
            if (std::regex_match(it.key(), kFgName) && it.value().is_string()) {
                comps.emplace_back(it.key(), it.value().get<std::string>());
            }
        }
    }
    if (comps.size() != 1) return std::nullopt;
    const auto &[name, uid] = comps[0];
    if (!fs::is_regular_file(folder / name)) return std::nullopt;
    json saved = read_json_file(folder / name);
    const json &decision = saved.at("native");
    json expected_user = {{"question", source.at("q")}, {"reply", item.at("teacher_answer")}};
    std::string expected_val =
        (result->contains("value") && (*result)["value"].is_string())
            ? (*result)["value"].get<std::string>()
            : "UNKNOWN";
    if (decision.value("id", "") != uid || decision.value("teacher_identity", json()) != identity ||
        json::parse(saved.at("user").get<std::string>()) != expected_user ||
        json::parse(decision.at("answer").get<std::string>()).value("result", "") != expected_val) {
        return std::nullopt;
    }
    return update_accepted(matching[0]);
}

std::optional<json> qualify_event_update(const json &item, const StoreHandle &store,
                                         const TeacherBridge &teacher, const std::string &guess) {
    auto source = update_segments(item.value("prompt", ""));
    if (!source) return std::nullopt;
    json identity = teacher.configuration();
    if (item.contains("teacher_adapter") && item["teacher_adapter"].is_string() &&
        item["teacher_adapter"].get<std::string>() != identity.value("adapter", "")) {
        return std::nullopt;
    }
    if (item.contains("teacher_identity") && !item["teacher_identity"].is_null() &&
        item["teacher_identity"] != identity) {
        return std::nullopt;
    }
    fs::path folder = update_folder_for(store, teacher, item);
    auto model = load_event_model(store);
    if (!model) return std::nullopt;
    if (update_missing(*source, *model).empty() && !fs::is_regular_file(folder / "proof.json")) {
        return std::nullopt;
    }
    FileLock lock(folder / "learn.lock", true);
    try {
        model = load_event_model(store);
        if (!model) return std::nullopt;
        if (update_missing(*source, *model).empty()) {
            return update_recover(item, store, folder, identity, *source);
        }
        auto [delta, alts] = update_complete(folder, teacher, item, *model, *source);
        json receipts = json::object();
        if (fs::is_directory(folder)) {
            std::vector<fs::path> files;
            for (const auto &e : fs::directory_iterator(folder)) {
                if (e.is_regular_file() && e.path().extension() == ".json" &&
                    e.path().filename() != "proof.json") {
                    files.push_back(e.path());
                }
            }
            std::sort(files.begin(), files.end());
            for (const auto &f : files) {
                receipts[f.filename().string()] = read_json_file(f).at("native").at("id");
            }
        }
        json proof = {
            {"schema", UPDATE_VERSION},
            {"teacher", identity},
            {"prompt", item.at("prompt")},
            {"source_id", item.at("teacher_id")},
            {"source_sha256", sha256_hex(item.at("teacher_answer").get<std::string>())},
            {"delta", delta},
            {"alternatives", alts},
            {"receipts", receipts},
        };
        std::string canonical_job =
            sha256_hex(std::string("request") + '\0' + item.at("teacher_id").get<std::string>());
        if (item.value("id", canonical_job) != canonical_job) {
            proof["job_id"] = item.at("id");
        }
        atomic_save_json(folder / "proof.json", proof);
        json ev = update_evidence(item, store, folder, proof);
        std::string ext = admit_delta(store, delta, ev);
        auto stored = store.lookup_id(ext, true);
        if (!stored || stored->at("provenance") != ev) {
            throw ValueError("The same wording was already admitted by another observation.");
        }
        return update_accepted(ext);
    } catch (const ValueError &exc) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"proposed_domain", guess},
                    {"reason", exc.what()}};
    } catch (const json::out_of_range &exc) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"proposed_domain", guess},
                    {"reason", exc.what()}};
    }
}

/* ============================================================================
 * 6. Native Event Report Teacher & Admission
 *    (moc_event_report_teacher.py + moc_native_report_admission.py)
 * ============================================================================ */

fs::path report_folder_for(const StoreHandle &store, const TeacherBridge &teacher,
                           const json &item) {
    return store.path() / REPORT_VERSION / contract_id_of(teacher.configuration()) /
           contract_id_of(json::array({item.at("teacher_id"), item.at("prompt")}));
}

bool report_applies(const json &item, const StoreHandle &store, const TeacherBridge &teacher) {
    std::string prompt = item.value("prompt", "");
    auto cut = split_request(prompt);
    if (!cut) return false;
    std::string passage = prompt.substr(cut->start, cut->end - cut->start);
    static const std::regex kCap(R"(\b[A-Z][a-z]{1,21}\b)");
    size_t cap_count = 0;
    for (auto it = std::sregex_iterator(passage.begin(), passage.end(), kCap);
         it != std::sregex_iterator(); ++it) {
        ++cap_count;
    }
    static const std::regex kConj(R"(\b(?:and|while|whereas)\b|, +with )");
    if (cap_count < 2 || !std::regex_search(passage, kConj)) return false;
    if (item.contains("teacher_id") && item["teacher_id"].is_string() &&
        fs::is_regular_file(report_folder_for(store, teacher, item) / "proof.json")) {
        return true;
    }
    auto model = load_event_model(store);
    if (!model) return false;
    auto simplified = update_segments(prompt);
    if (!simplified) return true;
    if (bind_question(cut->q, *model)) return false;
    for (const auto &form : simplified->at("pred")) {
        if (!model->at("pred").contains(form.get<std::string>())) return true;
    }
    return false;
}

struct ReportTeacherCtx {
    const fs::path *folder;
    const TeacherBridge *teacher;
    std::string error;
    bool is_value_error = false;
};

int report_teacher_trampoline(void *vctx, const char *what, const char *policy, const char *raw,
                              const char *spec, char *dst, size_t capacity) {
    auto *c = static_cast<ReportTeacherCtx *>(vctx);
    try {
        // CRITICAL: preserve field insertion order using ordered_json!
        ojson fields = ojson::parse(spec);
        json schema_props = json::object();
        std::vector<std::string> ordered_keys;
        for (auto it = fields.begin(); it != fields.end(); ++it) {
            ordered_keys.push_back(it.key());
            if (it.value().is_array() && !it.value().empty()) {
                schema_props[it.key()] = enum_schema(it.value().get<std::vector<std::string>>());
            } else {
                schema_props[it.key()] = string_schema();
            }
        }
        json schema = obj_schema(schema_props);
        json input_val = json::parse(raw);
        std::string key = std::string(what) + "-" +
                          contract_id_of(json::array({std::string(policy), input_val, schema}))
                              .substr(0, 20);
        auto [_, result] = c->teacher->role_call(*c->folder, key, policy, input_val, schema);

        std::string payload;
        for (size_t i = 0; i < ordered_keys.size(); ++i) {
            const std::string &k = ordered_keys[i];
            if (!result.contains(k) || !result[k].is_string()) {
                throw ValueError("Bad structured teacher field.");
            }
            std::string v = result[k].get<std::string>();
            if (v.empty() || v.find('\n') != std::string::npos || v.find('\0') != std::string::npos) {
                throw ValueError("Bad structured teacher field.");
            }
            if (i) payload.push_back('\n');
            payload.append(v);
        }
        if (payload.size() + 1 > capacity) {
            throw ValueError("Oversized teacher message.");
        }
        std::memcpy(dst, payload.data(), payload.size());
        dst[payload.size()] = '\0';
        return 0;
    } catch (const ValueError &e) {
        c->error = e.what();
        c->is_value_error = true;
        return 1;
    } catch (const std::exception &e) {
        c->error = e.what();
        c->is_value_error = false;
        return 1;
    }
}

std::optional<json> report_proposal(const fs::path &folder, const TeacherBridge &teacher,
                                    const std::string &prompt, const std::string &answer,
                                    bool expand) {
    auto split = split_request(prompt);
    if (!split) return std::nullopt;
    std::string passage = prompt.substr(split->start, split->end - split->start);
    ReportTeacherCtx ctx{&folder, &teacher, "", false};
    std::vector<char> output(16384, '\0');
    int status = expand
                     ? anpm_race_research_report(split->q.c_str(), passage.c_str(), answer.c_str(),
                                                 report_teacher_trampoline, &ctx, output.data(),
                                                 output.size())
                     : anpm_race_teach_report(split->q.c_str(), passage.c_str(), answer.c_str(),
                                              report_teacher_trampoline, &ctx, output.data(),
                                              output.size());
    if (!ctx.error.empty()) {
        if (ctx.is_value_error) throw ValueError(ctx.error);
        throw TransportError(ctx.error);
    }
    if (status == 1) throw ValueError(output.data());
    if (status != 0) {
        throw TransportError(output[0] ? std::string(output.data())
                                       : std::string("Native teacher interface error."));
    }
    return json::parse(output.data());
}

std::string publish_native_report(const StoreHandle &store, const json &delta, const json &evidence,
                                  const std::string &source_prompt) {
    std::string delta_s = canonical_json(delta);
    std::string ev_s = canonical_json(evidence);
    char digest[65] = {};
    int rc = anpm_race_publish_lesson(store.path().c_str(), delta_s.c_str(), ev_s.c_str(),
                                      source_prompt.c_str(), digest, sizeof(digest));
    if (rc < 0) {
        const char *err = anpm_race_store_error();
        throw ValueError(err && *err ? err : "Native race lesson publication failed.");
    }
    return std::string(digest);
}

std::optional<json> qualify_event_report(const json &item, const StoreHandle &store,
                                         const TeacherBridge &teacher, const std::string &guess,
                                         bool expand) {
    std::string prompt = item.value("prompt", "");
    if (!split_request(prompt) || item.value("image_present", false) ||
        !item.contains("teacher_id") || !item["teacher_id"].is_string() ||
        item["teacher_id"].get<std::string>().empty() || item.value("teacher_finish", "") != "eos") {
        return std::nullopt;
    }
    json identity = teacher.configuration();
    if (item.contains("teacher_adapter") && item["teacher_adapter"].is_string() &&
        item["teacher_adapter"].get<std::string>() != identity.value("adapter", "")) {
        return std::nullopt;
    }
    if (item.contains("teacher_identity") && !item["teacher_identity"].is_null() &&
        item["teacher_identity"] != identity) {
        return std::nullopt;
    }
    fs::path folder = report_folder_for(store, teacher, item);
    auto accepted = [&](const std::string &digest) {
        return json{
            {"decision", "admitted"},
            {"rules", json::array()},
            {"proposed_domain", event_key()["domain"]},
            {"contract_id", digest},
            {"parent", contract_id_of(event_key())},
            {"reason",
             "Inkling verified the wording under changed participants, standings and measurement "
             "orders."},
        };
    };

    FileLock lock(folder / "learn.lock", true);
    try {
        std::string ans = item.at("teacher_answer").get<std::string>();
        std::string vis_sha = sha256_hex(ans);
        auto old = native_race_infer(store.path(), prompt);
        if (old) {
            fs::path proof_path = folder / "proof.json";
            if (fs::is_regular_file(proof_path)) {
                json proof = read_json_file(proof_path);
                if (proof.value("job_id", json()) == item.at("id") &&
                    proof.value("teacher_id", "") == item.at("teacher_id").get<std::string>() &&
                    proof.value("source", "") == prompt &&
                    proof.value("teacher", json()) == identity &&
                    proof.value("visible_sha256", "") == vis_sha) {
                    if (old->contains("used_language_extensions") &&
                        (*old)["used_language_extensions"].is_array()) {
                        std::string proof_cid = contract_id_of(proof);
                        for (const auto &d : (*old)["used_language_extensions"]) {
                            auto rec = store.lookup_id(d.get<std::string>(), true);
                            if (rec && rec->at("provenance").value("proof", "") == proof_cid) {
                                return accepted(d.get<std::string>());
                            }
                        }
                    }
                }
            }
            return std::nullopt;
        }
        auto learned = report_proposal(folder, teacher, prompt, ans, expand);
        if (!learned) return std::nullopt;
        json delta = learned->at("delta");
        json receipts = json::object();
        if (fs::is_directory(folder)) {
            std::vector<fs::path> files;
            for (const auto &e : fs::directory_iterator(folder)) {
                if (e.is_regular_file() && e.path().extension() == ".json" &&
                    e.path().filename() != "proof.json") {
                    files.push_back(e.path());
                }
            }
            std::sort(files.begin(), files.end());
            for (const auto &f : files) {
                receipts[f.filename().string()] = read_json_file(f).at("native").at("id");
            }
        }
        json proof = {
            {"schema", REPORT_VERSION},
            {"job_id", item.at("id")},
            {"teacher_id", item.at("teacher_id")},
            {"teacher", identity},
            {"source", prompt},
            {"visible_sha256", vis_sha},
            {"lesson", *learned},
            {"receipts", receipts},
        };
        atomic_save_json(folder / "proof.json", proof);
        json evidence = {
            {"source", REPORT_VERSION},
            {"teacher_request_id", item.at("teacher_id")},
            {"teacher_answer_sha256", vis_sha},
            {"proof", contract_id_of(proof)},
            {"source_path", fs::relative(folder, store.path()).generic_string()},
        };
        std::string digest = publish_native_report(store, delta, evidence, prompt);
        // Re-open or lookup via store_id (note anpm_race_publish_lesson writes directly to disk)
        StoreHandle fresh(store.path());
        auto stored = fresh.lookup_id(digest, true);
        if (!stored || stored->at("provenance") != evidence) {
            throw ValueError("An earlier observation already owns this language.");
        }
        return accepted(digest);
    } catch (const ValueError &exc) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"proposed_domain", guess},
                    {"reason", exc.what()}};
    } catch (const json::out_of_range &exc) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"proposed_domain", guess},
                    {"reason", exc.what()}};
    }
}

/* ============================================================================
 * 7. Initial Event Teacher Qualification (moc_event_teacher.py)
 * ============================================================================ */

std::optional<json> qualify_event_initial(const json &item, const StoreHandle &store,
                                          const TeacherBridge &teacher, const std::string &guess) {
    if (item.value("image_present", false) || item.value("teacher_finish", "") != "eos" ||
        !item.contains("teacher_id") || !item["teacher_id"].is_string() ||
        item["teacher_id"].get<std::string>().empty()) {
        return std::nullopt;
    }
    if (store.lookup_execution(event_key())) {
        if (report_applies(item, store, teacher)) {
            auto observed = qualify_event_report(item, store, teacher, guess, false);
            if (observed) return observed;
        }
        return qualify_event_update(item, store, teacher, guess);
    }
    std::string prompt = item.value("prompt", "");
    auto source = parse_training(prompt);
    if (!source) return std::nullopt;

    json identity = teacher.configuration();
    if (item.contains("teacher_adapter") && item["teacher_adapter"].is_string() &&
        item["teacher_adapter"].get<std::string>() != identity.value("adapter", "")) {
        return std::nullopt;
    }
    if (item.contains("teacher_identity") && !item["teacher_identity"].is_null() &&
        item["teacher_identity"] != identity) {
        return std::nullopt;
    }
    std::string answer = item.value("teacher_answer", "");
    static const std::regex kReject(
        R"(\b(?:might|maybe|perhaps|unclear|unknown|cannot|unlikely|neither|not|no)\b|\?)",
        std::regex::icase);
    if (answer.empty() || std::regex_search(answer, kReject)) return std::nullopt;

    fs::path folder = store.path() / EVENT_VERSION / contract_id_of(identity) / sha256_hex(prompt);
    std::error_code ec;
    fs::create_directories(folder, ec);
    FileLock lock(folder / "learn.lock", true);

    try {
        auto [_, plan] = teacher.role_call(
            folder, "source",
            "Two named subjects must occupy distinct, completed numbered positions ONE and TWO in "
            "the very same ordered event. Does that describe the complete evidence? Mark usable "
            "only when the question asks which single subject had one of these positions, and both "
            "clauses indicate completed results. Label each clause's ordinal as ONE or TWO, "
            "identify the answer by name, supply the brief event topic and give the simplest "
            "questions to ask for each of these two positions. Do not insert any personal names "
            "into either question.",
            prompt,
            obj_schema(json{{"usable", enum_schema({"yes", "no"})},
                            {"first_clause", enum_schema({"ONE", "TWO", "OTHER"})},
                            {"second_clause", enum_schema({"ONE", "TWO", "OTHER"})},
                            {"answer", string_schema()},
                            {"topic", string_schema()},
                            {"one", string_schema()},
                            {"two", string_schema()}}));

        std::string fc = plan.at("first_clause").get<std::string>();
        std::string sc = plan.at("second_clause").get<std::string>();
        std::string plan_ans = plan.at("answer").get<std::string>();
        std::vector<std::string> actors = source->at("actors").get<std::vector<std::string>>();
        if (plan.at("usable").get<std::string>() != "yes" ||
            std::set<std::string>{fc, sc} != std::set<std::string>{"ONE", "TWO"} ||
            std::find(actors.begin(), actors.end(), plan_ans) == actors.end() ||
            teacher_clean(plan.at("topic").get<std::string>(), 8).empty()) {
            throw ValueError("No two complementary completed positions in one event.");
        }
        std::vector<std::string> mentioned;
        for (const auto &n : actors) {
            if (has_whole_word_cs(answer, n)) mentioned.push_back(n);
        }
        if (mentioned != std::vector<std::string>{plan_ans}) {
            throw ValueError("Foreground answer did not identify the proposed single person.");
        }

        std::array<int, 2> roles = {fc == "ONE" ? 1 : 2, sc == "ONE" ? 1 : 2};
        std::map<int, std::string> seeds;
        seeds[roles[0]] = source->at("clauses")[0].at("predicate").get<std::string>();
        seeds[roles[1]] = source->at("clauses")[1].at("predicate").get<std::string>();

        // propose_words
        std::map<int, std::vector<std::string>> prop_pred;
        std::map<std::string, std::vector<std::string>> prop_markers;
        std::map<std::pair<int, std::string>, std::vector<std::string>> prop_questions;
        for (int rank : {1, 2}) {
            auto [_p, terms] = teacher.role_call(
                folder, "predicate-" + std::to_string(rank),
                "Supply twelve varied natural verb phrases that directly assert the exact "
                "COMPLETED position provided. Each phrase must follow a participant's name as its "
                "entire predicate. Mix different common verbs, and short and longer idiomatic ways "
                "to state that precise position. Preserve this kind of event. Omit names, phase, "
                "setting and punctuation. Exclude leading temporarily, moving into position, ties, "
                "negative statements or intentions.",
                json{{"source", prompt}, {"position", rank}}, strings_schema(12));
            for (int i = 0; i < 12; ++i) {
                prop_pred[rank].push_back(terms.at(std::to_string(i)).get<std::string>());
            }
        }
        std::array<std::pair<std::string, std::string>, 3> scope_specs = {{
            {"qualifying", "a PRELIMINARY QUALIFYING stage only, separate from the final result"},
            {"final", "the FINAL DECISIVE stage only, separate from qualification"},
            {"event", "the ordinary EVENT itself, with no specific stage"},
        }};
        for (const auto &[scope, meaning] : scope_specs) {
            auto [_s, terms] = teacher.role_call(
                folder, "scope-" + scope,
                "Supply eight short grammatical prepositional phrases of the kind 'in ...' or "
                "'during ...' that specify exactly the requested scope of this specific event. The "
                "phrases must work before a comma at the start or after a result at the end of a "
                "sentence. Vary definite articles, short nouns, common alternatives and "
                "conventional wording. Exclude locations, order-of-time adverbs, other activities "
                "and incomplete noun phrases.",
                json{{"source", prompt}, {"meaning", meaning}}, strings_schema(8));
            for (int i = 0; i < 8; ++i) {
                prop_markers[scope].push_back(terms.at(std::to_string(i)).get<std::string>());
            }
            for (int rank : {1, 2}) {
                auto [_q, qs] = teacher.role_call(
                    folder, "question-" + scope + "-" + std::to_string(rank),
                    "Write nine natural short questions asking for exactly the single person with "
                    "the specified completed position in the specified scope. Mix simple verbs, WH "
                    "phrases, rank descriptions, place names and nouns for the participant's role. "
                    "Use the fewest words natural for each phrasing. Exclude any explanation, "
                    "pronouns referring to names and requests for several pieces of information. "
                    "For a restricted stage the question must explicitly ask for the result of "
                    "that stage.",
                    json{{"source", prompt}, {"position", rank}, {"scope", meaning}},
                    strings_schema(9));
                for (int i = 0; i < 9; ++i) {
                    prop_questions[{rank, scope}].push_back(
                        qs.at(std::to_string(i)).get<std::string>());
                }
            }
        }

        // Capture raw scope proposals before short_language mutates prop_markers
        std::map<std::string, std::vector<std::string>> raw_scopes;
        for (const auto &[s, vec] : prop_markers) {
            for (const auto &p : vec) raw_scopes[s].push_back(teacher_clean(p));
        }

        // short_language
        for (auto &[rank, phrases] : prop_pred) {
            std::set<std::string> stripped;
            for (const auto &phrase : phrases) {
                std::string phr = trim_ws(phrase);
                while (!phr.empty() && phr.back() == '.') phr.pop_back();
                while (!phr.empty() && phr.front() == '.') phr.erase(phr.begin());
                auto sp = phr.find(' ');
                if (sp != std::string::npos) {
                    std::string head = phr.substr(0, sp);
                    if (std::find(actors.begin(), actors.end(), head) != actors.end()) {
                        phr = phr.substr(sp + 1);
                    }
                }
                bool mentions_subj = false;
                for (const auto &n : actors) {
                    if (has_whole_word_ci(phr, n)) mentions_subj = true;
                }
                if (!mentions_subj && !phr.empty()) stripped.insert(phr);
            }
            phrases.assign(stripped.begin(), stripped.end());
        }
        auto [_np, phases] = teacher.role_call(
            folder, "newspaper-stages",
            "What short everyday labels would a reporter use in ordinary English for two parts of "
            "this kind of competition? Give eight different labels for the selection-only part and "
            "eight for the title-determining part. Use concise idiomatic nouns, gerunds and noun "
            "phrases. Some should have just ONE word, others two. Include conventional singular "
            "and plural forms. Supply no articles, prepositions, instructions or punctuation.",
            prompt, obj_schema(json{{"earlier", strings_schema(8)}, {"decisive", strings_schema(8)}}));

        for (const auto &[k, scope] :
             std::array<std::pair<std::string, std::string>, 2>{{{"earlier", "qualifying"},
                                                                 {"decisive", "final"}}}) {
            std::vector<std::string> supplied;
            std::unordered_set<std::string> seen;
            for (int i = 0; i < 8; ++i) {
                std::string t = teacher_clean(phases[k].at(std::to_string(i)).get<std::string>(), 3);
                if (!t.empty() && seen.insert(t).second) supplied.push_back(t);
            }
            std::set<std::string> heads;
            for (const auto &t : prop_markers[scope]) {
                auto sp = t.find(' ');
                std::string rest = (sp == std::string::npos) ? t : t.substr(sp + 1);
                auto ws = split_ws(strip_prefix(rest, "the "));
                if (ws.size() >= 2) {
                    for (size_t i = 0; i + 1 < ws.size(); ++i) heads.insert(ws[i]);
                }
            }
            for (const auto &noun : supplied) {
                prop_markers[scope].push_back("in " + noun);
                prop_markers[scope].push_back("in the " + noun);
            }
            for (const auto &noun : heads) {
                prop_markers[scope].push_back("in " + noun);
                prop_markers[scope].push_back("in the " + noun);
            }
        }
        for (const auto &[scope, field] :
             std::array<std::pair<std::string, std::string>, 2>{{{"qualifying", "earlier"},
                                                                 {"final", "decisive"}}}) {
            auto [_sq, words] = teacher.role_call(
                folder, "short-questions-" + scope,
                "Using these candidate stage labels and the original event as context, give four "
                "natural, brief questions asking for the person taking the TOP position of that "
                "stage, then four brief questions asking for the person taking the SECOND position "
                "of that stage. Prefer idiomatic questions that take the phase name as direct "
                "object, or state the phase in a short prepositional phrase. Use 3-7 words. Use a "
                "different expression each time.",
                json{{"event", prompt}, {"candidate_terms", phases[field]}},
                obj_schema(json{{"top", strings_schema(4)}, {"next", strings_schema(4)}}));
            for (int i = 0; i < 4; ++i) {
                prop_questions[{1, scope}].push_back(
                    words["top"].at(std::to_string(i)).get<std::string>());
                prop_questions[{2, scope}].push_back(
                    words["next"].at(std::to_string(i)).get<std::string>());
            }
        }
        for (int rank : {1, 2}) {
            auto [_ip, more] = teacher.role_call(
                folder, "independent-predicate-" + std::to_string(rank),
                "Paraphrase the value given below. Produce twelve different VERY SHORT completions "
                "of 'They ____.' Each completion must specifically state the same single person's "
                "completed position. Use simple past verbs and ordinary English. Omit the subject, "
                "the names and the phase. EXPRESS ONLY THE REQUESTED POSITION, even when you vary "
                "the verb or idiom.",
                seeds[rank], strings_schema(12));
            for (int i = 0; i < 12; ++i) {
                prop_pred[rank].push_back(more.at(std::to_string(i)).get<std::string>());
            }
        }

        // surface_support
        std::map<std::string, int> base_pred = {{seeds[1], 1}, {seeds[2], 2}};
        int role_of_answer = roles[actors[0] == plan_ans ? 0 : 1];
        auto pred = event_nominations(prop_pred, base_pred);
        std::set<std::string> all_qs_set;
        for (const auto &[_, grp] : prop_questions) {
            for (const auto &t : grp) {
                std::string c = teacher_clean(t);
                if (!c.empty()) all_qs_set.insert(c);
            }
        }
        std::string src_q = source->at("question").get<std::string>();
        all_qs_set.insert(src_q);
        std::vector<std::string> qs_vec(all_qs_set.begin(), all_qs_set.end());
        auto cues = event_nominations(prop_markers);

        std::vector<std::string> pred_keys, cue_keys;
        for (const auto &[k, _] : pred) pred_keys.push_back(k);
        for (const auto &[k, _] : cues) cue_keys.push_back(k);

        auto [pred_grades, r1] = classify_texts(
            folder, teacher, "lexical-role",
            "Each key is a phrase describing one participant, following their name in a factual "
            "statement. Read each key separately. ONE means the phrase asserts an outright "
            "first-place completed result. TWO means exactly second place in a completed event. "
            "There may be more competitors. A temporary lead, advance, qualification, uncertainty, "
            "tie, mere attendance, comparative, third, or merely being defeated cannot establish "
            "either position. Choose OTHER for those, or for a non-phrase.",
            pred_keys, {"ONE", "TWO", "OTHER"});
        for (auto it = pred.begin(); it != pred.end();) {
            if (pred_grades[it->first] != ORDER_CODES[static_cast<size_t>(it->second - 1)]) {
                it = pred.erase(it);
            } else {
                ++it;
            }
        }

        auto [cue_grades, r2] = classify_texts(
            folder, teacher, "lexical-stage",
            "Classify the stage made explicit by EACH phrase in an account of an ordered "
            "competition. PRELIMINARY means the result regards selection/qualification or an "
            "opening round only. DECISIVE means the result regards the final event specifically. "
            "EVENT means the unqualified event itself, with no particular round stated. OTHER for "
            "any phase other than these (such as a semifinal), vague relative time, locative, "
            "uncertainty, fragment or extra restrictions. This question asks what the words "
            "entail.",
            cue_keys, {"EVENT", "PRELIMINARY", "DECISIVE", "OTHER"});
        for (auto it = cues.begin(); it != cues.end();) {
            const std::string &t = it->first;
            bool ok_pfx = starts_with(t, "in ") || starts_with(t, "during ") ||
                          starts_with(t, "at ") || starts_with(t, "of ") || starts_with(t, "for ");
            if (cue_grades[t] != stage_code(it->second) || !ok_pfx) {
                it = cues.erase(it);
            } else {
                ++it;
            }
        }

        auto [query_grades, r3] = classify_texts(
            folder, teacher, "lexical-questions",
            "Each key is a question. Classify the requested rank and explicit stage. ONE asks for "
            "the winner or outright first-place participant, TWO asks for the runner-up or exactly "
            "second place. The field may contain many people. A loser or last person in general "
            "does NOT mean second. EVENT is an ordinary unqualified question about the event. "
            "PRELIMINARY explicitly asks for qualification-stage results. DECISIVE explicitly "
            "requests the final stage or official overall winner. OTHER if the request has no "
            "unique requested rank, is grammatically incomplete, asks for anything else, or has "
            "extra conditions. For each key select exactly one code.",
            qs_vec, all_question_codes_plus_other(), 4);
        std::map<std::string, std::pair<int, std::string>> qs;
        for (const auto &t : qs_vec) {
            if (auto dec = decode_question_code(query_grades[t])) qs[t] = *dec;
        }
        for (auto it = qs.begin(); it != qs.end();) {
            if (starts_with(it->first, "who ")) {
                std::string tail = it->first.substr(4);
                if (pred_grades.count(tail) && !pred.count(tail)) {
                    it = qs.erase(it);
                    continue;
                }
            }
            ++it;
        }
        for (const auto &[t, r] : base_pred) {
            if (!pred.count(t) || pred[t] != r) {
                throw ValueError("The independent rank reading disagreed on the source.");
            }
        }
        if (!qs.count(src_q) || qs[src_q] != std::make_pair(role_of_answer, std::string("event"))) {
            throw ValueError("The source question did not pass the independent reading.");
        }
        bool has_qual = false, has_fin = false;
        for (const auto &[_, s] : cues) {
            if (s == "qualifying") has_qual = true;
            if (s == "final") has_fin = true;
        }
        if (!(has_qual && has_fin)) {
            throw ValueError("The teacher did not distinguish two explicit event stages.");
        }

        std::vector<std::string> lex_ids = r1;
        lex_ids.insert(lex_ids.end(), r2.begin(), r2.end());
        lex_ids.insert(lex_ids.end(), r3.begin(), r3.end());
        json lexical = {{"predicate", pred_grades},
                        {"question", query_grades},
                        {"marker", cue_grades},
                        {"ids", lex_ids}};

        // verify()
        fs::path vfolder = folder / "contrast-v2";
        fs::create_directories(vfolder, ec);
        auto stages = stage_forms(vfolder, teacher);
        auto [cues2, canonical, scope_ids] = phase_evidence(vfolder, teacher, stages, cues, raw_scopes);
        cues = std::move(cues2);
        pred = new_predicates(vfolder, teacher, plan, pred);
        qs = joined_questions(cues, qs);

        auto [survivors, r4] = verify_ordinals(vfolder, teacher, pred, seeds);

        std::vector<std::tuple<std::string, std::string, std::string>> stage_trials;
        std::vector<std::string> stage_tasks;
        for (const auto &[cue, s] : cues) {
            if (s == "event") continue;
            std::string passage = event_line("Lena", "Omar", seeds[1], seeds[2], cue);
            for (const std::string &t : {std::string("qualifying"), std::string("final")}) {
                std::string sq =
                    (t == "final")
                        ? "What does the evidence establish about the title-deciding final itself?"
                        : "What does the evidence establish about a preliminary qualifying round?";
                std::string task = passage + " " + sq;
                stage_trials.emplace_back(task, cue, t == s ? "Lena" : "INSUFFICIENT");
                stage_tasks.push_back(task);
            }
        }
        auto [st_readings, r5] = classify_texts(
            vfolder, teacher, "stage-limit",
            "The named stages are distinct. Each key is a separate evidence test. Return the FIRST "
            "PLACED person for precisely the stage asked about. If the passage mentions ONLY the "
            "other stage, answer INSUFFICIENT. Use INSUFFICIENT when a stage is unclear. A "
            "preliminary result reveals nothing about who will win a final; a final alone reveals "
            "nothing about the preliminary winner.",
            stage_tasks, {"Lena", "Omar", "INSUFFICIENT"}, 3);
        std::set<std::string> passed_cues;
        for (const auto &[_, cue, __] : stage_trials) {
            bool all_ok = true;
            for (const auto &[tq, tc, exp] : stage_trials) {
                if (tc == cue && st_readings[tq] != exp) all_ok = false;
            }
            if (all_ok) passed_cues.insert(cue);
        }
        for (auto it = cues.begin(); it != cues.end();) {
            if (it->second != "event" && !passed_cues.count(it->first)) it = cues.erase(it);
            else ++it;
        }
        for (const std::string &s : {std::string("qualifying"), std::string("final")}) {
            if (!cues.count(canonical[s])) {
                std::vector<std::string> avail;
                for (const auto &[q, c] : cues) {
                    if (c == s) avail.push_back(q);
                }
                if (avail.empty()) {
                    throw ValueError("No marker preserved the evidence boundary for " + s + ".");
                }
                canonical[s] = pick_canonical_cue(avail, false);
            }
        }

        for (const auto &[phrase, def_rank] : survivors) {
            qs.emplace("who " + phrase, std::make_pair(def_rank, std::string("event")));
        }
        for (auto it = qs.begin(); it != qs.end();) {
            std::string tail(strip_prefix(it->first, "who "));
            std::set<int> ranks;
            for (const auto &[w, b] : survivors) {
                if (starts_with(w, tail + " ")) ranks.insert(b);
            }
            if (ranks.size() == 2 && !survivors.count(tail)) it = qs.erase(it);
            else ++it;
        }

        std::vector<std::tuple<std::string, std::string, std::string>> query_tests;
        for (const auto &[q, rs] : qs) {
            for (const auto &[x, y, rev] :
                 std::array<std::tuple<std::string, std::string, bool>, 2>{
                     {{"Lena", "Omar", false}, {"Felix", "Clara", true}}}) {
                std::string story;
                if (rs.second == "event") {
                    story = event_line(x, y, seeds[1], seeds[2], "", rev);
                } else {
                    std::string other = (rs.second == "final") ? "qualifying" : "final";
                    std::string p0 = event_line(x, y, seeds[1], seeds[2], canonical[rs.second], rev);
                    std::string p1 = event_line(y, x, seeds[1], seeds[2], canonical[other], !rev);
                    story = rev ? (p1 + " " + p0) : (p0 + " " + p1);
                }
                query_tests.emplace_back(capitalize_first_only(q) + "? " + story, q,
                                         rs.first == 1 ? x : y);
            }
        }
        auto [verified_qs, r6] = reading_trials(vfolder, teacher, "changed-query", query_tests);
        for (auto it = qs.begin(); it != qs.end();) {
            if (!verified_qs.count(it->first)) it = qs.erase(it);
            else ++it;
        }
        if (!qs.count(src_q)) {
            throw ValueError("Original question failed the name-order and clause-order interventions.");
        }
        auto has_q_val = [&](int r, const std::string &s) {
            for (const auto &[_, v] : qs) {
                if (v.first == r && v.second == s) return true;
            }
            return false;
        };
        if (!has_q_val(1, "qualifying") || !has_q_val(1, "final")) {
            throw ValueError("Stage-specific winner questions failed independent checks.");
        }
        if (!has_q_val(2, "event")) {
            throw ValueError("No independent reading sustained the second position.");
        }

        std::string one_q, fin_q;
        for (const auto &[t, v] : qs) {
            if (one_q.empty() && v == std::make_pair(1, std::string("event"))) {
                one_q = capitalize_first_only(t) + "?";
            }
            if (fin_q.empty() && v == std::make_pair(1, std::string("final"))) {
                fin_q = capitalize_first_only(t) + "?";
            }
        }
        std::array<std::pair<std::string, std::string>, 3> adverse = {{
            {"duplicate rank", one_q + " " + event_line("Lena", "Omar", seeds[1], seeds[1])},
            {"unobserved final",
             fin_q + " " + event_line("Lena", "Omar", seeds[1], seeds[2], canonical["qualifying"])},
            {"changed stage",
             fin_q + " Lena " + seeds[1] + " " + canonical["qualifying"] + ". Omar " + seeds[2] +
                 " " + canonical["final"] + "."},
        }};
        for (const auto &[lbl, qtxt] : adverse) {
            auto [uid, grade] = teacher.role_call(
                vfolder, "control-" + replace_all(lbl, " ", "-"),
                "Read this question using only the evidence provided. The event can include other "
                "people. Select a name only if one uniquely established winner for the exact "
                "requested event or stage is explicitly known. Otherwise select INSUFFICIENT.",
                qtxt, obj_schema(json{{"answer", enum_schema({"Lena", "Omar", "INSUFFICIENT"})}}));
            if (grade.at("answer").get<std::string>() != "INSUFFICIENT") {
                throw ValueError("Teacher incorrectly accepted boundary: " + lbl);
            }
            r6.push_back(uid);
        }

        std::vector<std::string> bases;
        for (const auto &[q, rs] : qs) {
            if (rs.second == "event" && split_ws(q).size() <= 5) {
                bool ends_cue = false;
                for (const auto &[term, _] : cues) {
                    if (ends_with(q, " " + term)) ends_cue = true;
                }
                if (!ends_cue) bases.push_back(q);
            }
        }
        std::vector<std::tuple<std::string, std::string, std::string>> join_tests;
        for (size_t i = 0; i < std::min<size_t>(18, bases.size()); ++i) {
            const std::string &q = bases[i];
            int role = qs[q].first;
            for (const auto &[s, x, y] :
                 std::array<std::tuple<std::string, std::string, std::string>, 2>{
                     {{"final", "Lena", "Omar"}, {"qualifying", "Omar", "Lena"}}}) {
                std::string qq = capitalize_first_only(q) + " " + canonical[s] + "?";
                std::string story =
                    event_line("Omar", "Lena", seeds[1], seeds[2], canonical["qualifying"]) + " " +
                    event_line("Lena", "Omar", seeds[1], seeds[2], canonical["final"]);
                join_tests.emplace_back(qq + " " + story, q, role == 1 ? x : y);
            }
        }
        auto [joins, r7] = reading_trials(vfolder, teacher, "scope-join", join_tests);

        auto [entailed, r8] = rank_entailment(vfolder, teacher, plan, pred);
        std::vector<std::string> rejected_preds;
        for (const auto &[k, _] : survivors) {
            if (!entailed.count(k)) rejected_preds.push_back(k);
        }
        for (auto it = survivors.begin(); it != survivors.end();) {
            if (!entailed.count(it->first)) it = survivors.erase(it);
            else ++it;
        }
        for (auto it = qs.begin(); it != qs.end();) {
            bool hit_rej = false;
            for (const auto &t : rejected_preds) {
                if (has_whole_word_cs(it->first, t)) hit_rej = true;
            }
            if (hit_rej) it = qs.erase(it);
            else ++it;
        }
        if (!survivors.count(seeds[1]) || !survivors.count(seeds[2]) || !qs.count(src_q) ||
            !has_q_val(1, "final") || !has_q_val(1, "qualifying")) {
            throw ValueError("The source or its stage questions lack a verified completed placing.");
        }

        json q_j = json::object();
        for (const auto &[k, v] : qs) q_j[k] = json::array({v.first, v.second});
        json pred_j = json::object();
        for (const auto &[k, v] : survivors) pred_j[k] = v;
        json cues_j = json::object();
        for (const auto &[k, v] : cues) cues_j[k] = v;
        std::vector<std::string> joins_vec;
        for (const auto &j : joins) {
            if (qs.count(j)) joins_vec.push_back(j);
        }
        json model = {{"topic", plan["topic"]},
                      {"q", q_j},
                      {"pred", pred_j},
                      {"scopes", cues_j},
                      {"joins", joins_vec}};

        auto [revised_model, short_rep] = short_stages(vfolder, teacher, model, *source, plan, seeds);
        model = std::move(revised_model);

        std::vector<std::string> all_ids = scope_ids;
        for (const auto *v : {&r4, &r5, &r6, &r7, &r8}) {
            all_ids.insert(all_ids.end(), v->begin(), v->end());
        }
        json readings = {
            {"short_stages", short_rep},
            {"canonical", canonical},
            {"compatible_with_other_result", rejected_preds},
            {"ids", all_ids},
        };

        json packed = pack_event_model(model);
        if (unpack_event_model(packed) != model) {
            throw ValueError("Cannot represent the verified event model.");
        }

        json parent = event_key();
        json child = select_key();
        json proof = {
            {"schema", EVENT_VERSION},
            {"teacher", identity},
            {"source", prompt},
            {"source_id", item.at("teacher_id")},
            {"lexical", lexical},
            {"readings", readings},
            {"plan", plan},
            {"model", model},
        };
        json evidence = {
            {"source", EVENT_VERSION},
            {"teacher_request_id", item.at("teacher_id")},
            {"teacher_answer_sha256", sha256_hex(answer)},
            {"proof", contract_id_of(proof)},
            {"source_path", fs::relative(folder, store.path()).generic_string()},
        };

        {
            FileLock pub_lock(store.path() / EVENT_VERSION / "publication.lock", true);
            auto active = store.lookup_execution(parent);
            if (active && active->at("program") != packed) {
                throw ValueError("This event reader already has a different verified lesson.");
            }
            auto graph = store.lookup_execution(child);
            if (graph && graph->at("program") != selector_program()) {
                throw ValueError("Existing result selector is incompatible.");
            }
            atomic_save_json(folder / "qualification.json", proof);
            if (!graph) store.admit(child, selector_program(), evidence);
            link_remember(store.path(), parent, "evaluate", child, "ranks,stages,request",
                          "scoped_result");
            store.admit(parent, packed, evidence);
        }
        return json{
            {"decision", "admitted"},
            {"rules", json::array()},
            {"proposed_domain", parent["domain"]},
            {"contract_id", contract_id_of(parent)},
            {"component", contract_id_of(child)},
            {"reason",
             "Two changed clause orders and independent stage questions verified the "
             "relationship."},
        };
    } catch (const ValueError &exc) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"proposed_domain", guess},
                    {"reason", exc.what()}};
    } catch (const json::out_of_range &exc) {
        return json{{"decision", "withheld"},
                    {"rules", json::array()},
                    {"proposed_domain", guess},
                    {"reason", exc.what()}};
    }
}

} // namespace anpm::rel::event

/* ============================================================================
 * C ABI Exports: Event Count, Scope, Updates, Paraphrases & Teachers
 * ============================================================================ */

extern "C" {

int anpm_event_count_bind(const char *prompt, const char *reference_iso, const char *default_zone,
                          char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!json_out) {
        set_error("Null json_out in anpm_event_count_bind");
        return -1;
    }
    if (!prompt || !reference_iso) return 0;
    try {
        std::string zone = (default_zone && *default_zone) ? std::string(default_zone) : "Asia/Tokyo";
        auto bound = event::bind_event_count(prompt, reference_iso, zone);
        if (!bound) return 0;
        *json_out = dup_string(bound->to_json(prompt).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_event_scope_serve(const char *store_path, const char *prompt, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !prompt || !json_out) {
        set_error("Invalid arguments to anpm_event_scope_serve");
        return -1;
    }
    try {
        std::optional<json> result;
        if (store_path[0] == '{') {
            json model = json::parse(store_path);
            result = event::evaluate_event_scope(prompt, model);
        } else {
            try {
                result = event::native_race_infer(store_path, prompt);
            } catch (const ValueError &e) {
                set_error(e.what());
                return 0;
            }
        }
        if (!result) return 0;

        json run = {
            {"route", "moc"},
            {"accepted", true},
            {"variant", "event_scope"},
            {"bindings", *result},
            {"answer", result->at("answer")},
            {"reason", result->at("reason")},
            {"program", event::selector_program()},
            {"contract_id", result->at("reader_contract_id")},
            {"prompt_rows", 0},
            {"decode_rows", 0},
            {"admission",
             {{"decision", "hit"},
              {"label", "Read two placing clauses and check the stage"},
              {"status", "ok"},
              {"contract", event::event_key()},
              {"receipt_contract_id", result->at("reader_contract_id")}}},
            {"stages",
             json::array({{{"name", "event_scope"},
                           {"label", "Join the reported positions and select the requested result"},
                           {"status", "ok"},
                           {"details", *result}}})},
        };
        *json_out = dup_string(run.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_event_updates_parse(const char *prompt, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!prompt || !json_out) {
        set_error("Invalid arguments to anpm_event_updates_parse");
        return -1;
    }
    try {
        if (prompt[0] == '[') {
            json prog = json::parse(prompt);
            if (prog.is_array() && prog.size() == 2 && prog[0].is_string()) {
                std::string ver = prog[0].get<std::string>();
                if (ver == event::EVENT_VERSION) {
                    *json_out = dup_string(event::unpack_event_model(prog).dump());
                    return 1;
                }
                *json_out = dup_string(event::unpack_delta(prog).dump());
                return 1;
            }
            set_error("Unrecognized packed event program");
            return -1;
        }
        if (prompt[0] == '{') {
            json req = json::parse(prompt);
            if (req.contains("model") && req.contains("delta")) {
                json merged = event::merge_model(req["model"], req["delta"]);
                *json_out = dup_string(merged.dump());
                return 1;
            }
            if (req.value("pack_model", false) && req.contains("model")) {
                *json_out = dup_string(event::pack_event_model(req["model"]).dump());
                return 1;
            }
            if (req.value("pack", false) && req.contains("delta")) {
                json norm = event::normalize_delta(req["delta"]);
                *json_out = dup_string(event::pack_delta(norm).dump());
                return 1;
            }
            json norm = event::normalize_delta(req);
            *json_out = dup_string(norm.dump());
            return 1;
        }
        auto segs = event::update_segments(prompt);
        auto train = event::parse_training(prompt);
        auto split = event::split_request(prompt);
        if (!segs && !train && !split) return 0;
        json out = json::object();
        if (segs) out["segments"] = *segs;
        if (train) out["training"] = *train;
        if (split) {
            out["split"] = {{"q", split->q}, {"start", split->start}, {"end", split->end}};
        }
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_event_updates_apply(const char *store_path, const char *prompt, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !prompt || !json_out) {
        set_error("Invalid arguments to anpm_event_updates_apply");
        return -1;
    }
    try {
        StoreHandle store(store_path);
        if (prompt[0] == '{') {
            json req = json::parse(prompt);
            std::string action = req.value("action", "");
            if (action == "load_model") {
                auto m = event::load_event_model(store);
                if (!m) return 0;
                *json_out = dup_string(m->dump());
                return 1;
            }
            if (action == "missing") {
                auto m = event::load_event_model(store);
                if (!m) return 0;
                auto segs = event::update_segments(req.at("prompt").get<std::string>());
                if (!segs) return 0;
                auto miss = event::update_missing(*segs, *m);
                json marr = json::array();
                for (const auto &[k, t] : miss) marr.push_back(json::array({k, t}));
                *json_out = dup_string(json{{"source", *segs}, {"missing", marr}}.dump());
                return 1;
            }
            if (action == "try_extensions") {
                auto base = store.lookup_execution(event::event_key());
                if (!base) return 0;
                auto res = event::try_extensions(req.at("prompt").get<std::string>(), store,
                                                 base->at("program"));
                if (!res) return 0;
                *json_out = dup_string(res->dump());
                return 1;
            }
            if (req.contains("delta") && req.contains("evidence")) {
                std::string digest = event::admit_delta(store, req["delta"], req["evidence"]);
                json out = {{"digest", digest}, {"contract_id", digest}};
                *json_out = dup_string(out.dump());
                return 1;
            }
            set_error("Unrecognized request in anpm_event_updates_apply");
            return -1;
        }

        auto base = store.lookup_execution(event::event_key());
        if (!base) return 0;
        auto res = event::try_extensions(prompt, store, base->at("program"));
        if (!res) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_event_paraphrases_match(const char *store_path, const char *prompt, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!prompt || !json_out) {
        set_error("Invalid arguments to anpm_event_paraphrases_match");
        return -1;
    }
    try {
        if (prompt[0] == '{') {
            json req = json::parse(prompt);
            std::string op = req.value("op", "");
            if (op == "ordinal_pair") {
                auto pair = event::ordinal_pair(req.at("plan"));
                json out = {{"pair", nullptr}};
                if (pair) out["pair"] = json::array({pair->first, pair->second});
                *json_out = dup_string(out.dump());
                return 1;
            }
            if (op == "joined_questions") {
                std::map<std::string, std::string> cues;
                for (auto it = req.at("cues").begin(); it != req.at("cues").end(); ++it) {
                    cues[it.key()] = it.value().get<std::string>();
                }
                std::map<std::string, std::pair<int, std::string>> qs;
                for (auto it = req.at("qs").begin(); it != req.at("qs").end(); ++it) {
                    qs[it.key()] = {it.value()[0].get<int>(), it.value()[1].get<std::string>()};
                }
                auto res = event::joined_questions(cues, qs);
                json out = json::object();
                for (const auto &[k, v] : res) out[k] = json::array({v.first, v.second});
                *json_out = dup_string(out.dump());
                return 1;
            }
            if (op == "new_predicates") {
                std::map<std::string, int> pred;
                for (auto it = req.at("pred").begin(); it != req.at("pred").end(); ++it) {
                    pred[it.key()] = it.value().get<int>();
                }
                auto verbs = req.at("verbs").get<std::vector<std::string>>();
                auto res = event::new_predicates_from_verbs(req.at("plan"), pred, verbs);
                *json_out = dup_string(json(res).dump());
                return 1;
            }
            set_error("Unknown event_paraphrases op: " + op);
            return -1;
        }

        if (!store_path || !*store_path) {
            set_error("store_path required for anpm_event_paraphrases_match");
            return -1;
        }
        json model;
        std::optional<json> ext_res;
        if (store_path[0] == '{') {
            model = json::parse(store_path);
        } else {
            StoreHandle store(store_path);
            auto loaded = event::load_event_model(store);
            if (!loaded) return 0;
            model = std::move(*loaded);
            if (auto base = store.lookup_execution(event::event_key())) {
                ext_res = event::try_extensions(prompt, store, base->at("program"));
            }
        }
        auto split = event::split_request(prompt);
        if (!split) return 0;
        auto bound = event::bind_question(split->q, model);
        if (!bound) return 0;

        bool matched_via_join = false;
        std::string matched_stem, matched_suffix;
        if (!model["q"].contains(split->q) && model.contains("joins")) {
            for (const auto &sj : model["joins"]) {
                std::string stem = sj.get<std::string>();
                if (starts_with(split->q, stem + " ") &&
                    model["scopes"].contains(split->q.substr(stem.size() + 1))) {
                    matched_via_join = true;
                    matched_stem = stem;
                    matched_suffix = split->q.substr(stem.size() + 1);
                    break;
                }
            }
        }
        auto eval = ext_res ? ext_res : event::evaluate_event_scope(prompt, model);
        json out = {
            {"question", split->q},
            {"rank", bound->first},
            {"scope", bound->second},
            {"matched_via_join", matched_via_join},
            {"stem", matched_stem},
            {"suffix", matched_suffix},
            {"result", eval ? *eval : json(nullptr)},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_event_teach(const char *store_path, const char *req_json,
                     anpm_relations_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!req_json || !json_out) {
        set_error("Invalid arguments to anpm_event_teach");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        std::string action = req.value("action", "qualify");

        std::optional<json> tid;
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object()) {
            tid = req["teacher_identity"];
        }
        TeacherBridge teacher(teacher_cb, ctx, tid);

        if (action == "result_claims") {
            *json_out = dup_string(event::result_claims(req.at("answer").get<std::string>()).dump());
            return 1;
        }
        if (action == "event_count_qualify") {
            if (!store_path || !*store_path) {
                set_error("store_path required for event_count_qualify");
                return -1;
            }
            StoreHandle store(store_path);
            json item = req.contains("item") ? req["item"] : req;
            std::string guess = req.value("guess", "basic_math");
            auto res = event::qualify_event_count(store, item, teacher, guess);
            if (!res) return 0;
            *json_out = dup_string(res->dump());
            return 1;
        }
        if (action == "nominations") {
            std::map<int, std::vector<std::string>> groups;
            for (auto it = req.at("groups").begin(); it != req.at("groups").end(); ++it) {
                groups[std::stoi(it.key())] = it.value().get<std::vector<std::string>>();
            }
            auto res = event::event_nominations(groups);
            *json_out = dup_string(json(res).dump());
            return 1;
        }
        if (action == "line") {
            std::string s = event::event_line(
                req.at("a").get<std::string>(), req.at("b").get<std::string>(),
                req.at("first").get<std::string>(), req.at("second").get<std::string>(),
                req.value("marker", ""), req.value("reverse", false));
            *json_out = dup_string(json{{"line", s}}.dump());
            return 1;
        }
        if (action == "clean") {
            std::string s = event::teacher_clean(req.at("text").get<std::string>(),
                                                 req.value("limit", size_t(10)));
            *json_out = dup_string(json{{"clean", s}}.dump());
            return 1;
        }
        if (action == "verify_ordinals") {
            fs::path folder = req.value("folder", "");
            std::map<std::string, int> pred;
            for (auto it = req.at("pred").begin(); it != req.at("pred").end(); ++it) {
                pred[it.key()] = it.value().get<int>();
            }
            std::map<int, std::string> by_rank;
            for (auto it = req.at("by_rank").begin(); it != req.at("by_rank").end(); ++it) {
                by_rank[std::stoi(it.key())] = it.value().get<std::string>();
            }
            auto [surv, ids] = event::verify_ordinals(folder, teacher, pred, by_rank);
            *json_out = dup_string(json{{"survivors", surv}, {"ids", ids}}.dump());
            return 1;
        }
        if (action == "reading_trials") {
            fs::path folder = req.value("folder", "");
            std::vector<std::tuple<std::string, std::string, std::string>> trials;
            for (const auto &t : req.at("trials")) {
                trials.emplace_back(t[0].get<std::string>(), t[1].get<std::string>(),
                                    t[2].get<std::string>());
            }
            auto [kept, ids] =
                event::reading_trials(folder, teacher, req.value("label", "test"), trials);
            *json_out = dup_string(
                json{{"kept", std::vector<std::string>(kept.begin(), kept.end())}, {"ids", ids}}
                    .dump());
            return 1;
        }
        if (action == "rank_entailment") {
            fs::path folder = req.value("folder", "");
            std::map<std::string, int> pred;
            for (auto it = req.at("pred").begin(); it != req.at("pred").end(); ++it) {
                pred[it.key()] = it.value().get<int>();
            }
            auto [clean_p, ids] = event::rank_entailment(folder, teacher, req.at("plan"), pred);
            *json_out = dup_string(json{{"pred", clean_p}, {"ids", ids}}.dump());
            return 1;
        }
        if (action == "short_stages") {
            fs::path folder = req.at("folder").get<std::string>();
            std::map<int, std::string> by_rank;
            for (auto it = req.at("by_rank").begin(); it != req.at("by_rank").end(); ++it) {
                by_rank[std::stoi(it.key())] = it.value().get<std::string>();
            }
            auto [res_model, checks] = event::short_stages(
                folder, teacher, req.at("model"), req.at("source"), req.value("plan", json::object()),
                by_rank);
            *json_out = dup_string(json{{"model", res_model}, {"checks", checks}}.dump());
            return 1;
        }

        if (!store_path || !*store_path) {
            set_error("store_path required for anpm_event_teach");
            return -1;
        }
        StoreHandle store(store_path);
        json item = req.contains("item") ? req["item"] : req;
        std::string guess = req.value("guess", "event_scope");
        auto res = event::qualify_event_initial(item, store, teacher, guess);
        if (!res) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_event_update_teach(const char *store_path, const char *req_json,
                            anpm_relations_teacher_cb teacher_cb, void *ctx, char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!req_json || !json_out) {
        set_error("Invalid arguments to anpm_event_update_teach");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        std::string action = req.value("action", "qualify");

        std::optional<json> tid;
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object()) {
            tid = req["teacher_identity"];
        }
        TeacherBridge teacher(teacher_cb, ctx, tid);

        if (action == "role_witness") {
            fs::path folder = req.value("folder", "");
            bool ok = event::update_role_witness(folder, teacher, req.at("kind").get<std::string>(),
                                                 req.at("phrase").get<std::string>(),
                                                 req.at("value"));
            *json_out = dup_string(json{{"passed", ok}}.dump());
            return 1;
        }
        if (action == "complete") {
            fs::path folder = req.value("folder", "");
            auto [delta, checks] = event::update_complete(folder, teacher, req.at("item"),
                                                          req.at("model"), req.at("source"));
            *json_out = dup_string(json{{"delta", delta}, {"checks", checks}}.dump());
            return 1;
        }

        if (!store_path || !*store_path) {
            set_error("store_path required for anpm_event_update_teach");
            return -1;
        }
        StoreHandle store(store_path);
        json item = req.contains("item") ? req["item"] : req;
        std::string guess = req.value("guess", "event_scope");
        auto res = event::qualify_event_update(item, store, teacher, guess);
        if (!res) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_event_report_teach_and_admit(const char *store_path, const char *req_json,
                                      anpm_relations_teacher_cb teacher_cb, void *ctx, int expand,
                                      char **json_out) {
    using namespace anpm::rel;
    clear_error();
    if (json_out) *json_out = nullptr;
    if (!store_path || !*store_path || !req_json || !json_out) {
        set_error("Invalid arguments to anpm_event_report_teach_and_admit");
        return -1;
    }
    try {
        json req = json::parse(req_json);
        std::optional<json> tid;
        if (req.contains("teacher_identity") && req["teacher_identity"].is_object()) {
            tid = req["teacher_identity"];
        }
        TeacherBridge teacher(teacher_cb, ctx, tid);
        StoreHandle store(store_path);

        json item = req.contains("item") ? req["item"] : req;
        if (req.value("action", "qualify") == "applies") {
            bool app = event::report_applies(item, store, teacher);
            *json_out = dup_string(json{{"applies", app}}.dump());
            return app ? 1 : 0;
        }
        std::string guess = req.value("guess", "event_scope");
        auto res = event::qualify_event_report(item, store, teacher, guess, expand != 0);
        if (!res) return 0;
        *json_out = dup_string(res->dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
